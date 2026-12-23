"""Your approval of schedules that may do anything without asking.

Each approval is a record of its own, outside the schedule, and stands for
exactly what the schedule said when you approved it. Who seems to be calling
plays no part: without a matching record it doesn't run, whoever added it.

Only the window that `ask` opens leads to a record. It can't stop a program
that sets out to forge one: that runs as you, so it could as well start the
agent itself.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unicodedata
from pathlib import Path

from . import agents, paths, store
from .schedule import ScheduleError

# Fixed places, unlike everything else we start: neither PATH nor
# AGENT_SCHEDULER_PATH gets to choose the program that says you approved.
SYSTEMD_RUN = "/usr/bin/systemd-run"
SYSTEMCTL = "/usr/bin/systemctl"
QUICKSHELL = "/usr/bin/quickshell"
SHELL = Path("/usr/share/omarchy/shell")
APPROVED = 42  # what ui/approval-shell.qml exits with; anything else is a no
OPEN_SECONDS = 15 * 60
# Letters and marks that are drawn as nothing.
BLANK = "\u034f\u115f\u1160\u17b4\u17b5\u180b\u180c\u180d\u180f\u2800\u3164\uffa0"


def waits(s: dict) -> bool:
    """Whether this schedule may not run until you approve it."""
    if not agents.unrestricted(s["agent"], s["permission"], s["folder"]):
        return False
    record = store.read_json(_path(s["id"]))
    return not isinstance(record, dict) or record.get("approved") != store.fingerprint(s)


def grant(s: dict) -> None:
    store.write_json(_path(s["id"]), {"approved": store.fingerprint(s), "at": store.now()})


def withdraw(schedule_id: str) -> None:
    _path(schedule_id).unlink(missing_ok=True)


def _path(schedule_id: str) -> Path:
    return paths.approvals() / f"{schedule_id}.json"


def _seen(value):
    """The same, with characters that don't show written out, so they can't hide something from you."""
    if isinstance(value, list):
        return [_seen(item) for item in value]
    if not isinstance(value, str):
        return value
    return "".join(f"‹U+{ord(c):04X}›" if _hidden(c, before) else c for before, c in zip(" " + value, value))


def _hidden(c: str, before: str) -> bool:
    if c in "\n\t":
        return False
    if c in "\ufe0e\ufe0f":  # after a symbol, this only picks how it is drawn
        return not unicodedata.category(before).startswith("S")
    return unicodedata.category(c) in ("Cc", "Cf", "Cn", "Co", "Cs", "Zl", "Zp") or c in BLANK \
        or "\ufe00" <= c <= "\ufe0d" or "\U000e0100" <= c <= "\U000e01ef"


def ask(s: dict) -> bool:
    """Show the whole schedule in a window of its own, and wait for the answer.

    systemd starts the window, so nothing in the environment of whoever ran
    this command reaches it.
    """
    unit = f"agent-scheduler-approval-{os.getpid()}.service"
    try:
        with tempfile.TemporaryDirectory(prefix="agent-scheduler-") as work:
            # Quickshell finds the desktop's own look and controls next to the file it runs.
            for item in SHELL.iterdir():
                if item.name != "shell.qml":
                    Path(work, item.name).symlink_to(item)
            Path(work, "plugin").symlink_to(paths.REPO)
            Path(work, "shell.qml").write_text((paths.REPO / "ui/approval-shell.qml").read_text(encoding="utf-8"),
                                               encoding="utf-8")
            store.write_json(Path(work, "schedule.json"), {key: _seen(value) for key, value in s.items()})
            code = subprocess.run(
                [SYSTEMD_RUN, "--user", "--wait", "--collect", "--quiet", "--unit", unit, f"--property=RuntimeMaxSec={OPEN_SECONDS}",
                 "--description", "Ask you to approve a schedule", "--", QUICKSHELL, "-p", work],
                stdin=subprocess.DEVNULL, capture_output=True).returncode
    except OSError as error:
        raise ScheduleError(f"The window to approve it in couldn't open: {error}") from None
    except KeyboardInterrupt:  # nobody is left to hear the answer
        subprocess.run([SYSTEMCTL, "--user", "stop", unit], capture_output=True)
        raise
    if code not in (0, APPROVED):
        raise ScheduleError("It wasn't approved: the window couldn't open, or was open for too long.")
    return code == APPROVED
