"""When a schedule runs.

Every schedule, simple or cron, becomes a list of `Rule`s. A rule can say when
it fires next and write itself as a systemd calendar expression. Nothing in
here touches the system, so it works the same on any platform.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
WEEKDAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
SYSTEMD_WEEKDAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")

ALIASES = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@weekly": "0 0 * * 0",
    "@monthly": "0 0 1 * *",
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
}

# 29 February is at most 8 years away (around 2100), so a rule with nothing to
# show for this many days in a row never fires.
SEARCH_DAYS = 366 * 9

TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class ScheduleError(ValueError):
    """A schedule that can't be understood, worded for the person who typed it."""


@dataclass(frozen=True)
class Rule:
    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]  # 0 is Sunday, as in cron
    either_day: bool = False  # cron: day of month OR weekday, when both are given

    def matches_date(self, day: date) -> bool:
        if day.month not in self.months:
            return False
        in_month = day.day in self.days
        in_week = (day.weekday() + 1) % 7 in self.weekdays
        return (in_month or in_week) if self.either_day else (in_month and in_week)

    def calendar_lines(self) -> list[str]:
        """This rule as systemd OnCalendar values, which are all ANDed inside."""
        every_day = self.days == frozenset(range(1, 32))
        every_weekday = self.weekdays == frozenset(range(7))
        clock = f"{_list(self.hours, 24, 0)}:{_list(self.minutes, 60, 0)}:00"
        month = _list(self.months, 12, 1)
        week = "" if every_weekday else ",".join(SYSTEMD_WEEKDAYS[d] for d in sorted(self.weekdays)) + " "
        monthday = "*" if every_day else _list(self.days, 31, 1)
        if self.either_day:
            # systemd has no OR, but a timer fires on any of its lines.
            return [f"{week}*-{month}-* {clock}", f"*-{month}-{monthday} {clock}"]
        return [f"{week}*-{month}-{monthday} {clock}"]


def _list(values: frozenset[int], size: int, first: int) -> str:
    if values == frozenset(range(first, first + size)):
        return "*"
    return ",".join(f"{v:02d}" for v in sorted(values))


def parse_cron(expression: str) -> Rule:
    text = " ".join(str(expression).split())
    text = ALIASES.get(text.lower(), text)
    if text.startswith("@"):
        raise ScheduleError(f"“{text}” isn't supported. Use five fields, like 0 9 * * 1-5.")
    fields = text.split(" ") if text else []
    if len(fields) != 5:
        raise ScheduleError(
            f"A cron expression has 5 fields (minute hour day month weekday), this has {len(fields)}."
        )
    minute, hour, day, month, weekday = fields
    weekdays = frozenset(d % 7 for d in _field(weekday, 0, 7, "weekday", WEEKDAYS, 0))
    return Rule(
        minutes=_field(minute, 0, 59, "minute"),
        hours=_field(hour, 0, 23, "hour"),
        days=_field(day, 1, 31, "day"),
        months=_field(month, 1, 12, "month", MONTHS, 1),
        weekdays=weekdays,
        # As in cron itself: a field that starts with * doesn't count as given.
        either_day=day[0] not in "*?" and weekday[0] not in "*?",
    )


def _field(text: str, low: int, high: int, label: str, names: tuple[str, ...] = (), names_from: int = 0) -> frozenset[int]:
    def number(part: str) -> int:
        lowered = part.lower()
        if lowered in names:
            return names.index(lowered) + names_from
        if not re.fullmatch(r"\d{1,2}", part):
            raise ScheduleError(f"“{text}” isn't a valid {label}.")
        value = int(part)
        if not low <= value <= high:
            raise ScheduleError(f"The {label} must be between {low} and {high}, not {value}.")
        return value

    found: set[int] = set()
    for part in text.split(","):
        span, slash, step_text = part.partition("/")
        if slash and (not re.fullmatch(r"\d{1,2}", step_text) or int(step_text) == 0):
            raise ScheduleError(f"“{text}” isn't a valid {label}.")
        step = int(step_text) if slash else 1
        if span in ("*", "?"):
            # 7 is a second name for Sunday, so * stops at 6 for weekdays.
            start, end = low, 6 if label == "weekday" else high
        elif "-" in span:
            first, _, last = span.partition("-")
            start, end = number(first), number(last)
            if start > end:
                raise ScheduleError(f"“{span}” goes backwards. Write the smaller {label} first.")
        else:
            start = number(span)
            end = high if slash else start
        found.update(range(start, end + 1, step))
    return frozenset(found)


def parse_time(text: str) -> tuple[int, int]:
    match = TIME.match(str(text).strip())
    if not match:
        raise ScheduleError(f"“{text}” isn't a time. Use 24-hour times, like 09:00.")
    return int(match[1]), int(match[2])


def normalize_when(when: dict) -> dict:
    """Check a schedule's `when` and return it in the one shape we store."""
    if not isinstance(when, dict):
        raise ScheduleError("Say when it runs: days and times, or a cron expression.")
    kind = when.get("type")
    if kind == "cron":
        expression = " ".join(str(when.get("cron", "")).split())
        parse_cron(expression)
        return {"type": "cron", "cron": expression}
    if kind == "simple":
        days = sorted({_weekday(d) for d in when.get("days") or []}, key=lambda d: (d - 1) % 7)
        if not days:
            raise ScheduleError("Pick at least one day.")
        times = sorted({"%02d:%02d" % parse_time(t) for t in when.get("times") or []})
        if not times:
            raise ScheduleError("Add at least one time.")
        return {"type": "simple", "days": days, "times": times}
    raise ScheduleError("Say when it runs: days and times, or a cron expression.")


def _weekday(value) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 6:
        return value
    raise ScheduleError(f"“{value}” isn't a day.")


def parse_days(text: str) -> list[int]:
    """Days as typed on the command line: weekdays, daily, or mon,wed,fri."""
    groups = {
        "daily": range(7), "everyday": range(7), "all": range(7),
        "weekdays": range(1, 6), "weekend": (6, 0), "weekends": (6, 0),
    }
    days: set[int] = set()
    for word in str(text).lower().replace(" ", "").split(","):
        if word in groups:
            days.update(groups[word])
        elif len(word) >= 3 and word[:3] in WEEKDAYS and _full_weekday(word).startswith(word):
            days.add(WEEKDAYS.index(word[:3]))
        else:
            raise ScheduleError(f"“{word}” isn't a day. Use daily, weekdays, weekend, or names like mon,wed.")
    return sorted(days)


def _full_weekday(word: str) -> str:
    names = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")
    return names[WEEKDAYS.index(word[:3])]


def rules_for(when: dict) -> list[Rule]:
    when = normalize_when(when)
    if when["type"] == "cron":
        return [parse_cron(when["cron"])]
    every = frozenset(range(1, 32)), frozenset(range(1, 13)), frozenset(when["days"])
    # Times that share a minute share a rule: 09:00 and 17:00 are one, 17:30 another.
    by_minute: dict[int, set[int]] = {}
    for text in when["times"]:
        hour, minute = parse_time(text)
        by_minute.setdefault(minute, set()).add(hour)
    return [Rule(frozenset({m}), frozenset(h), *every) for m, h in sorted(by_minute.items())]


def calendar_lines(when: dict) -> list[str]:
    return [line for rule in rules_for(when) for line in rule.calendar_lines()]


def next_runs(when: dict, count: int = 1, after: datetime | None = None) -> list[datetime]:
    """The next `count` run times after `after`, in local time."""
    return _runs(when, count, _local(after), forward=True)


def previous_run(when: dict, before: datetime | None = None) -> datetime | None:
    """The latest run time at or before `before`: the one a run is for."""
    runs = _runs(when, 1, _local(before), forward=False)
    return runs[0] if runs else None


def runs_on(when: dict, day: date) -> list[datetime]:
    """Every run time of one day."""
    return sorted(_on(rules_for(when), day))


def _on(rules: list[Rule], day: date) -> set[datetime]:
    return {
        moment
        for rule in rules if rule.matches_date(day)
        for hour in rule.hours for minute in rule.minutes
        if (moment := _real(day, hour, minute)) is not None
    }


def _local(moment: datetime | None) -> datetime:
    return (moment or datetime.now()).astimezone()


def _runs(when: dict, count: int, origin: datetime, forward: bool) -> list[datetime]:
    rules = rules_for(when)
    found: list[datetime] = []
    day = origin.date()
    empty_days = 0
    while empty_days < SEARCH_DAYS:
        moments = _on(rules, day)
        for moment in sorted(moments, reverse=not forward):
            if (moment > origin) if forward else (moment <= origin):
                found.append(moment)
                if len(found) == count:
                    return found
        empty_days = 0 if moments else empty_days + 1
        day += timedelta(days=1 if forward else -1)
    return found


def _real(day: date, hour: int, minute: int) -> datetime | None:
    """A wall-clock time as a moment, or None when the clocks skip over it.

    When the clocks go back and a time happens twice, the first one counts.
    Both choices are systemd's.
    """
    naive = datetime(day.year, day.month, day.day, hour, minute)
    moment = naive.astimezone()
    back = datetime.fromtimestamp(moment.timestamp())
    return moment if back == naive else None


def describe(when: dict) -> str:
    """A short English description, for the command line and notifications."""
    when = normalize_when(when)
    if when["type"] == "cron":
        return f"cron {when['cron']}"
    days = set(when["days"])
    if days == set(range(7)):
        label = "Every day"
    elif days == set(range(1, 6)):
        label = "Weekdays"
    elif days == {0, 6}:
        label = "Weekends"
    else:
        label = ", ".join(SYSTEMD_WEEKDAYS[d] for d in when["days"])
    return f"{label} at {', '.join(when['times'])}"
