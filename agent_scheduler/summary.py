"""Everything the panel shows, as one JSON document."""

from __future__ import annotations

from datetime import datetime

from . import approval, paths, schedule, store
from .schedulers import SCHEDULER
from .schedulers.systemd import active

SHOWN_RUNS = 50


def build(timers: bool = True) -> dict:
    runs = store.list_runs()
    last: dict[str, dict] = {}
    for record in runs:
        last.setdefault(record["schedule"], record)
    schedules = []
    for s in store.list_schedules():
        blocked = ""  # why it won't run although it's on
        try:
            blocked = SCHEDULER.blocked(s) if timers else ""
            coming = [m.isoformat() for m in schedule.next_runs(s["when"], 1)] if timers and active(s) and not blocked else []
            described = schedule.describe(s["when"])
        except schedule.ScheduleError as error:
            coming, described = [], str(error)
        schedules.append({**s, "next": coming[0] if coming else "", "described": described, "last": last.get(s["id"]),
                          "blocked": blocked, "needs_approval": s["enabled"] and approval.waits(s)})
    return {
        "version": 1,
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "schedules": schedules,
        "runs": runs[:SHOWN_RUNS],
        "loggedOut": SCHEDULER.runs_logged_out(),
    }


def write(timers: bool = True) -> dict:
    # Under the lock, so an older picture never replaces a newer one.
    with store.lock():
        found = build(timers)
        store.write_json(paths.summary(), found)
    return found
