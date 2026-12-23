"""systemd user timers: one timer per schedule, all starting the same service.

The timer is the only thing that waits. Nothing of ours stays running between
runs, so there is no daemon to crash and no app to keep open.
"""

from __future__ import annotations

import os
import subprocess
from contextlib import suppress
from pathlib import Path

from .. import approval, paths, schedule, store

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

        A unit we didn't write is never changed or removed, whatever its name.
        That only stops the schedules that need the name: see `blocked`.
        """
        for s in schedules:
            if s["id"] == restart:
                self.check(s)
        units = paths.systemd_units()
        wanted = {self.timer(s["id"]) for s in schedules if active(s)}
        possible = {self.timer(s["id"]): self._timer_text(s) for s in schedules if active(s) and not self.blocked(s)}
        gone = [p.name for p in units.glob(f"{paths.APP}-*.timer") if p.name not in possible and _ours(p)]
        changed: list[str] = []
        service_changed = False
        try:
            for name in sorted(gone):
                _unsettle(name)
                self._systemctl("disable", "--now", name, check=False)
                _drop(units / name)
            for name, text in possible.items():
                if _read(units / name) != text:
                    _unsettle(name)
                # Every timer we started has a stamp, so one without isn't settled.
                if _write(units / name, text) or not _stamp(name).exists():
                    changed.append(name)
            if restart and (name := self.timer(restart)) in possible and name not in changed:
                changed.append(name)
            if possible:
                service_changed = _write(units / SERVICE, self._service_text())
            elif not wanted:
                service_changed = _drop(units / SERVICE)
            if gone or changed or service_changed:
                self._systemctl("daemon-reload")
            self._start(changed)
        except BaseException as error:
            # Files that match would look settled next time. Without them, the
            # next sync tries again. A link stays, but goes without its stamp.
            for name in [*changed, *([SERVICE] if service_changed else [])]:
                _unsettle(name)
                with suppress(OSError):
                    _drop(units / name)
            if isinstance(error, OSError):
                raise SchedulerError(f"The timers couldn't be changed: {error}") from None
            raise

    def blocked(self, s: dict) -> str:
        """Why this schedule can't have its timer, or nothing if it can.

        Someone else's file is only in the way when it says something else than
        ours would. A link to our own timer, in someone's dotfiles, is fine.
        """
        if not active(s):
            return ""
        for name, text in ((SERVICE, self._service_text()), (self.timer(s["id"]), self._timer_text(s))):
            path = paths.systemd_units() / name
            if os.path.lexists(path) and not _ours(path) and _read(path) != text:
                return f"{path} wasn't made by Agent Scheduler, so it was left alone. Move or rename it, then try again."
        return ""

    def check(self, s: dict) -> None:
        """Refuse a schedule that can't have its timer. Do this before saving it."""
        if reason := self.blocked(s):
            raise SchedulerError(reason)

    def has_timer(self, s: dict) -> bool:
        return _ours(paths.systemd_units() / self.timer(s["id"]))

    def not_ours(self) -> list[str]:
        """Units that have a name like ours, but that we didn't write."""
        units = paths.systemd_units()
        return sorted(p.name for p in [*units.glob(f"{paths.APP}-*.timer"), *units.glob(SERVICE)] if not _ours(p))

    def _start(self, names: list[str]) -> None:
        for name in names:
            # A persistent timer catches up from its last run. For one that was
            # just made, edited or resumed that would be a run nobody asked for.
            _unsettle(name)
            self._systemctl("stop", name, check=False)
            stamp = _stamp(name)
            stamp.parent.mkdir(parents=True, exist_ok=True)
            if stamp.is_symlink():  # touch would follow it
                stamp.unlink()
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
    return bool(s["enabled"]) and not approval.waits(s)


def _text(value: str) -> str:
    return value.replace("%", "%%").replace("\\", "\\\\")


def _quoted(path: str) -> str:
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'


def _stamp(name: str) -> Path:
    return paths.systemd_stamps() / f"stamp-{name}"


def _unsettle(name: str) -> None:
    """Have the next sync start this timer again, however far this one gets."""
    with suppress(OSError):
        _stamp(name).unlink()


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None


def _ours(path: Path) -> bool:
    """Whether we wrote this file.

    We never make links, so a link isn't ours. Nor is a timer that starts
    something else than its name says: that is a copy someone made of one.
    """
    text = None if path.is_symlink() else _read(path)
    if text is None or not text.startswith(MARK):
        return False
    schedule_id = path.stem.removeprefix(f"{paths.APP}-")
    return path.name == SERVICE or f"Unit={paths.APP}@{schedule_id}.service" in text.splitlines()


def _drop(path: Path) -> bool:
    if not _ours(path):
        return False
    path.unlink(missing_ok=True)
    return True


def _write(path: Path, text: str) -> bool:
    if _read(path) == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(path, text)
    return True
