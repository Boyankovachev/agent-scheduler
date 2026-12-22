"""systemd user timers: one timer per schedule, all starting the same service.

The timer is the only thing that waits. Nothing of ours stays running between
runs, so there is no daemon to crash and no app to keep open.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .. import paths, schedule

SERVICE = f"{paths.APP}@.service"
MARK = "# Written by agent-scheduler. Changes here are overwritten.\n"


class SchedulerError(RuntimeError):
    pass


class Systemd:
    def available(self) -> bool:
        return paths.find("systemctl") is not None and self._systemctl("show-environment", check=False).returncode == 0

    @staticmethod
    def timer(schedule_id: str) -> str:
        return f"{paths.APP}-{schedule_id}.timer"

    def sync(self, schedules: list[dict], restart: str = "") -> None:
        """Make the timers match the schedules.

        Only what differs is touched, so this can run often. `restart` names a
        schedule whose timer starts afresh even if its times are the same.
        """
        units = paths.systemd_units()
        wanted = {self.timer(s["id"]): self._timer_text(s) for s in schedules if active(s)}
        present = {p.name for p in units.glob(f"{paths.APP}-*.timer")} if units.is_dir() else set()

        gone = present - set(wanted)
        for name in sorted(gone):
            self._systemctl("disable", "--now", name, check=False)
            (units / name).unlink(missing_ok=True)
            (paths.systemd_stamps() / f"stamp-{name}").unlink(missing_ok=True)

        changed = [n for n, text in wanted.items() if _write(units / n, text)]
        if restart and (name := self.timer(restart)) in wanted and name not in changed:
            changed.append(name)
        service_changed = bool(wanted) and _write(units / SERVICE, self._service_text())
        if not wanted:
            service_changed = (units / SERVICE).exists()
            (units / SERVICE).unlink(missing_ok=True)
        try:
            if gone or changed or service_changed:
                self._systemctl("daemon-reload")
            self._start(changed)
        except SchedulerError:
            # Files that match would look settled next time. Without them, the
            # next sync tries again.
            for name in [*changed, SERVICE]:
                (units / name).unlink(missing_ok=True)
            raise

    def _start(self, names: list[str]) -> None:
        for name in names:
            # A persistent timer catches up from its last run. For one that was
            # just made, edited or resumed that would be a run nobody asked for.
            self._systemctl("stop", name, check=False)
            stamp = paths.systemd_stamps() / f"stamp-{name}"
            stamp.parent.mkdir(parents=True, exist_ok=True)
            stamp.touch()
            os.utime(stamp)
            self._systemctl("enable", "--now", name)

    @staticmethod
    def _timer_text(s: dict) -> str:
        calendar = "".join(f"OnCalendar={line}\n" for line in schedule.calendar_lines(s["when"]))
        return (
            f"{MARK}[Unit]\nDescription=Agent schedule: {_text(s['name'])}\n\n"
            f"[Timer]\n{calendar}AccuracySec=1s\n"
            f"Persistent={'true' if s['missed'] == 'run' else 'false'}\n"
            f"Unit={paths.APP}@{s['id']}.service\n\n"
            "[Install]\nWantedBy=timers.target\n"
        )

    @staticmethod
    def _service_text() -> str:
        return (
            f"{MARK}[Unit]\nDescription=Start the agent thread for %i\n\n"
            "[Service]\nType=oneshot\n"
            f"ExecStart={_quoted(str(paths.program()))} run %i\n"
        )

    def start_detached(self, arguments: list[str], label: str) -> None:
        """Run one of our own commands on its own, outside whatever called us."""
        done = subprocess.run(
            [paths.find("systemd-run") or "systemd-run", "--user", "--collect", "--quiet", "--expand-environment=no",
             "--description", label, "--", str(paths.program()), *arguments],
            capture_output=True, text=True, timeout=30,
        )
        if done.returncode != 0:
            raise SchedulerError(f"systemd couldn't start it: {done.stderr.strip()[:300]}")

    # ---- Running while logged out

    def runs_logged_out(self) -> bool:
        done = self._login("show-user", str(os.getuid()), "--property=Linger", "--value")
        return done.stdout.strip() == "yes"

    def set_runs_logged_out(self, on: bool) -> None:
        done = self._login("enable-linger" if on else "disable-linger")
        if done.returncode != 0:
            raise SchedulerError(done.stderr.strip()[:300] or "The setting couldn't be changed.")

    @staticmethod
    def _login(*arguments: str):
        return subprocess.run([paths.find("loginctl") or "loginctl", *arguments], capture_output=True, text=True, timeout=60)

    @staticmethod
    def _systemctl(*arguments: str, check: bool = True):
        try:
            done = subprocess.run([paths.find("systemctl") or "systemctl", "--user", *arguments],
                                  capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise SchedulerError(f"systemd didn't answer: {error}") from None
        if check and done.returncode != 0:
            raise SchedulerError(f"systemd refused the timer: {done.stderr.strip()[:300]}")
        return done


def active(s: dict) -> bool:
    return bool(s["enabled"]) and not s["needs_approval"]


def _text(value: str) -> str:
    return value.replace("%", "%%").replace("\\", "\\\\")


def _quoted(path: str) -> str:
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'


def _write(path: Path, text: str) -> bool:
    try:
        if path.read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True
