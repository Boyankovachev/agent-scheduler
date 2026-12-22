"""When schedules run, including a comparison with systemd's own answers."""

import os
import shutil
import subprocess
import time
import unittest
from datetime import datetime

from tests import support  # noqa: F401  (puts the package on the path)
from agent_scheduler import schedule
from agent_scheduler.schedule import ScheduleError


def simple(days, *times):
    return {"type": "simple", "days": days, "times": list(times)}


def cron(expression):
    return {"type": "cron", "cron": expression}


class InSofia(unittest.TestCase):
    """A zone whose clocks change, whatever machine the tests run on."""

    def setUp(self):
        self.saved = os.environ.get("TZ")
        os.environ["TZ"] = "Europe/Sofia"
        time.tzset()

    def tearDown(self):
        if self.saved is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self.saved
        time.tzset()

    def upcoming(self, when, after, count=3):
        runs = schedule.next_runs(when, count, datetime.fromisoformat(after))
        return [run.strftime("%Y-%m-%d %H:%M") for run in runs]


class NextRuns(InSofia):
    def test_weekdays_skip_the_weekend(self):
        self.assertEqual(
            self.upcoming(simple([1, 2, 3, 4, 5], "09:00"), "2026-12-25 10:00"),
            ["2026-12-28 09:00", "2026-12-29 09:00", "2026-12-30 09:00"],
        )

    def test_twice_every_monday(self):
        self.assertEqual(
            self.upcoming(simple([1], "17:30", "09:00"), "2026-12-28 09:00"),
            ["2026-12-28 17:30", "2027-01-04 09:00", "2027-01-04 17:30"],
        )

    def test_cron_day_of_month_or_weekday(self):
        # The 13th, and also every Friday.
        self.assertEqual(
            self.upcoming(cron("0 9 13 * 5"), "2027-01-07 00:00", 4),
            ["2027-01-08 09:00", "2027-01-13 09:00", "2027-01-15 09:00", "2027-01-22 09:00"],
        )

    def test_cron_star_step_day_still_needs_the_weekday(self):
        rule = schedule.parse_cron("0 9 */2 * 5")
        self.assertFalse(rule.either_day)

    def test_leap_day(self):
        self.assertEqual(self.upcoming(cron("0 9 29 2 *"), "2026-12-22 00:00", 2),
                         ["2028-02-29 09:00", "2032-02-29 09:00"])

    def test_a_date_that_never_comes(self):
        self.assertEqual(self.upcoming(cron("0 9 30 2 *"), "2026-12-22 00:00", 1), [])

    def test_time_skipped_by_the_clocks(self):
        self.assertEqual(self.upcoming(simple(list(range(7)), "03:30"), "2027-03-27 12:00", 2),
                         ["2027-03-29 03:30", "2027-03-30 03:30"])

    def test_time_repeated_by_the_clocks_runs_once(self):
        self.assertEqual(self.upcoming(simple(list(range(7)), "03:30"), "2027-10-30 12:00", 2),
                         ["2027-10-31 03:30", "2027-11-01 03:30"])

    def test_previous_run(self):
        when = simple([1, 2, 3, 4, 5], "09:00")
        found = schedule.previous_run(when, datetime.fromisoformat("2026-12-27 12:00"))
        self.assertEqual(found.strftime("%Y-%m-%d %H:%M"), "2026-12-25 09:00")
        exact = schedule.previous_run(when, datetime.fromisoformat("2026-12-25 09:00"))
        self.assertEqual(exact.strftime("%Y-%m-%d %H:%M"), "2026-12-25 09:00")


class Parsing(unittest.TestCase):
    def test_names_ranges_steps_and_lists(self):
        rule = schedule.parse_cron("*/20 8-18/5 1,15 jan-mar mon-fri")
        self.assertEqual(sorted(rule.minutes), [0, 20, 40])
        self.assertEqual(sorted(rule.hours), [8, 13, 18])
        self.assertEqual(sorted(rule.days), [1, 15])
        self.assertEqual(sorted(rule.months), [1, 2, 3])
        self.assertEqual(sorted(rule.weekdays), [1, 2, 3, 4, 5])

    def test_seven_is_sunday(self):
        self.assertEqual(schedule.parse_cron("0 0 * * 7"), schedule.parse_cron("0 0 * * 0"))
        self.assertEqual(sorted(schedule.parse_cron("0 0 * * 5-7").weekdays), [0, 5, 6])

    def test_mistakes_are_explained(self):
        for text in ("", "* * * *", "60 * * * *", "* 24 * * *", "* * 0 * *", "* * * 13 *", "* * * * 8",
                     "a * * * *", "*/0 * * * *", "5-1 * * * *", "1,,2 * * * *", "-1 * * * *", "@reboot",
                     "0 9 * * *; rm -rf /"):
            with self.subTest(text), self.assertRaises(ScheduleError):
                schedule.parse_cron(text)

    def test_simple_mistakes(self):
        for when in (simple([], "09:00"), simple([1]), simple([1], "25:00"), simple([1], "9"), simple([7], "09:00"),
                     simple([True], "09:00"), {}, {"type": "sometimes"}, None, "daily"):
            with self.subTest(when=when), self.assertRaises(ScheduleError):
                schedule.normalize_when(when)

    def test_days_as_typed(self):
        self.assertEqual(schedule.parse_days("weekdays"), [1, 2, 3, 4, 5])
        self.assertEqual(schedule.parse_days("Mon, thursday"), [1, 4])
        self.assertEqual(schedule.parse_days("weekend"), [0, 6])
        for text in ("", "someday", "monkey", "mo"):
            with self.subTest(text), self.assertRaises(ScheduleError):
                schedule.parse_days(text)

    def test_descriptions(self):
        self.assertEqual(schedule.describe(simple([5, 1, 2, 3, 4], "9:00")), "Weekdays at 09:00")
        self.assertEqual(schedule.describe(simple([0, 3], "09:00", "17:30")), "Wed, Sun at 09:00, 17:30")


@unittest.skipUnless(shutil.which("systemd-analyze"), "needs systemd")
class AgreesWithSystemd(InSofia):
    """Our times against `systemd-analyze calendar`, which decides for real."""

    RULES = (
        simple(list(range(7)), "03:30"), simple([1, 2, 3, 4, 5], "09:00", "17:00", "17:45"), simple([0], "00:00"),
        cron("*/15 * * * *"), cron("0 */6 * * *"), cron("0 9 13 * 5"), cron("0 0 31 * *"), cron("0 9 29 2 *"),
        cron("5,35 9-17/4 1-7 * *"), cron("0 9 1-7 * 1"), cron("30 3 * 3,10 0"), cron("59 23 31 12 *"),
        cron("0 9 */10 * 1-3"), cron("@weekly"),
    )
    MOMENTS = ("2026-12-22 11:22:33", "2027-03-27 23:59:00", "2027-10-30 23:59:00", "2028-02-28 09:00:00")

    @staticmethod
    def systemd(line, after, count):
        shown = subprocess.run(
            ["systemd-analyze", "calendar", f"--base-time={after}", f"--iterations={count}", line],
            capture_output=True, text=True, check=True, env={**os.environ, "LC_ALL": "C"},
        ).stdout
        rows = [r for r in shown.splitlines() if "Next elapse" in r or "Iteration" in r]
        return {" ".join(row.split(": ", 1)[1].split()[1:3])[:16] for row in rows if "never" not in row}

    def test_same_times(self):
        for when in self.RULES:
            for after in self.MOMENTS:
                with self.subTest(when=when, after=after):
                    theirs = set()
                    for line in schedule.calendar_lines(when):
                        theirs |= self.systemd(line, after, 4)
                    self.assertEqual(self.upcoming(when, after, 4), sorted(theirs)[:4])


if __name__ == "__main__":
    unittest.main()
