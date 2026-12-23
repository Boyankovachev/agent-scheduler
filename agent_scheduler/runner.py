"""Starting a run, and following it until it's finished or needs you."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from . import agents, approval, notify, paths, schedule, store, summary
from .agents import AgentError, Launch
from .schedulers import SCHEDULER

# With "skip if missed", a run this late counts as missed. Waking up or logging
# in takes a moment, so a little late is still on time.
LATE_AFTER_SECONDS = 10 * 60
MAX_COPY_BYTES = 50 * 1024 * 1024
FOLLOW_SECONDS = 24 * 60 * 60
UNFINISHED = ("starting", "running", "needs_you")


def run(schedule_id: str, manual: bool = False) -> dict:
    """What a timer calls. Always leaves a run behind that says what happened."""
    s = store.get_schedule(schedule_id)
    # Timers we didn't make are left alone, so one can still call this.
    if not manual and not s["enabled"]:
        raise schedule.ScheduleError(f"“{s['name']}” is turned off.")
    if approval.waits(s):
        if not manual:
            sync_timers()
        raise schedule.ScheduleError(f"“{s['name']}” is waiting for your approval.")
    record = store.new_run(s, manual=manual)
    try:
        if not manual and (reason := _skip_reason(s, record)):
            record.update(status="skipped", message=reason, ended=store.now())
        elif not manual and (reason := SCHEDULER.blocked(s)):
            record.update(status="failed", message=reason, ended=store.now())
        else:
            agent = agents.resolve(s["agent"])
            record["agent"] = agent.id
            started = agent.start(_launch(s, record))
            record.update(status="running", session=started.session, job=started.job, home=started.home)
    except AgentError as error:
        record.update(status="failed", message=str(error), fix=error.fix, ended=store.now())
    except Exception as error:  # a timer has nobody watching, so the run has to say it
        record.update(status="failed", message=f"Something went wrong: {error}", ended=store.now())
    store.save_run(record)
    store.prune_runs()
    summary.write()
    if record["status"] == "failed":
        _announce(record)
    elif record["status"] == "running":
        SCHEDULER.start_detached(["follow", record["id"]], f"Follow the agent thread {record['name']}")
    return record


def sync_timers(restart: str = "") -> None:
    """Make the timers match the schedules, and say so when that puts one on hold.

    A schedule can come to need approval without anyone touching it: when it
    follows Claude's settings or the default agent and those change, or when it
    was approved by 0.2.0. `restart` is the one being changed right now, where
    whoever changes it is told directly.
    """
    with store.lock():
        schedules = store.list_schedules()
        held = [s for s in schedules if s["enabled"] and s["id"] != restart and SCHEDULER.has_timer(s) and approval.waits(s)]
        try:
            SCHEDULER.sync(schedules, restart=restart)
            summary.write()
        finally:  # a timer that is gone won't be noticed again
            for s in held:
                if not SCHEDULER.has_timer(s):
                    notify.send("added", f"{s['name']} is on hold",
                                "It would run without asking for permission. Approve it in the panel first.")


def _skip_reason(s: dict, record: dict) -> str:
    if s["missed"] == "skip" and (due := schedule.previous_run(s["when"])):
        if (datetime.now().astimezone() - due).total_seconds() > LATE_AFTER_SECONDS:
            return f"Missed at {due:%H:%M}, because the computer was off or asleep."
    if s["overlap"] == "skip":
        refresh()
        for other in store.list_runs():
            if other["schedule"] == s["id"] and other["id"] != record["id"] and other["status"] == "running":
                return "The previous run was still working."
    return ""


def _launch(s: dict, record: dict) -> Launch:
    if not os.path.isdir(s["folder"]):
        raise AgentError(f"The folder {s['folder']} is gone.")
    copies, readable = _attach(s["files"], store.run_dir(record["id"]) / "files")
    _wait_for_network()
    return Launch(
        title=f"{s['name']} · {datetime.now():%-d %b %H:%M}",
        prompt=_prompt(s["prompt"], copies),
        folder=s["folder"],
        model=s["model"],
        effort=s["effort"],
        permission=s["permission"],
        separate_copy=s["workspace"] == "copy",
        readable=readable,
    )


def _attach(files: list[str], into: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """Copy the files as they are now, so the thread keeps what it was given.

    The agent is allowed to read the copies' folder. Granting the originals'
    folder would open up everything next to them.
    """
    attached: list[tuple[str, str]] = []
    readable: list[str] = []
    for original in files:
        if os.path.isdir(original):
            attached.append((original, original))
            readable.append(original)
            continue
        if not os.path.isfile(original):
            raise AgentError(f"The attached file {original} is gone.")
        if os.path.getsize(original) > MAX_COPY_BYTES:
            attached.append((original, original))
            continue
        into.mkdir(parents=True, exist_ok=True, mode=0o700)
        copy = into / os.path.basename(original)
        number = 2
        while copy.exists():
            copy = into / f"{Path(original).stem}-{number}{Path(original).suffix}"
            number += 1
        try:
            shutil.copyfile(original, copy)
        except OSError as error:
            raise AgentError(f"The attached file {original} can't be read: {error.strerror}.") from None
        attached.append((str(copy), original))
        if str(into) not in readable:
            readable.append(str(into))
    return attached, readable


def _prompt(prompt: str, attached: list[tuple[str, str]]) -> str:
    if not attached:
        return prompt
    lines = [f"- {copy}" + ("" if copy == original else f" (copy of {original})") for copy, original in attached]
    return f"{prompt}\n\nAttached files, read them first:\n" + "\n".join(lines)


def _wait_for_network() -> None:
    """After waking up or booting, the network can be a few seconds behind the timer."""
    if command := paths.find("nm-online"):
        try:
            subprocess.run([command, "-q", "-t", "30"], timeout=40, capture_output=True)
        except (OSError, subprocess.TimeoutExpired):
            pass


# ---- Following


def refresh() -> bool:
    """Bring unfinished runs up to date with what their agents say. True if any changed."""
    changed = False
    by_agent: dict[str, list[dict]] = {}
    for record in store.list_runs():
        if record["status"] in UNFINISHED and record.get("job"):
            by_agent.setdefault(record["agent"], []).append(record)
    for agent_id, records in by_agent.items():
        agent = agents.AGENTS.get(agent_id)
        if not agent:
            continue
        try:
            progress = agent.progress(records)
        except AgentError:
            continue  # it can't say right now, so what we knew stands
        for record in records:
            changed = _apply(record, progress.get(record["id"])) or changed
    return changed


def _apply(record: dict, progress) -> bool:
    with store.lock():
        try:
            record.update(store.get_run(record["id"]))
        except store.NotFound:
            return False
        # Someone else may have seen it finish while we were asking.
        return record["status"] in UNFINISHED and _save_progress(record, progress)


def _save_progress(record: dict, progress) -> bool:
    before = dict(record)
    if progress is None:
        # Removed from the agent's list. The conversation may still exist.
        record.update(status="stopped", message="Removed from the agent's session list.")
    else:
        record.update(status=progress.status, message=progress.message)
        record["session"] = progress.session or record["session"]
        record["cwd"] = progress.folder or record.get("cwd", "")
    if record["status"] not in UNFINISHED and not record["ended"]:
        record["ended"] = store.now()
    if record == before:
        return False
    store.save_run(record)
    return True


def follow(run_id: str, every: float = 5) -> dict:
    """Watch one run and say when it finishes or needs you."""
    deadline = time.monotonic() + FOLLOW_SECONDS
    told = ""
    while True:
        if refresh():
            summary.write()
        record = store.get_run(run_id)
        status = record["status"]
        if status != told and status in ("done", "needs_you", "failed"):
            _announce(record)
        told = status
        if status not in UNFINISHED or time.monotonic() > deadline:
            return record
        time.sleep(every)


def _announce(record: dict) -> None:
    status = record["status"]
    body = {
        "done": "Finished. Click to open the thread.",
        "needs_you": "Waiting for you. Click to answer.",
        "failed": record["message"] or "The run failed.",
    }[status]
    click = [str(paths.program()), "open", record["id"]] if record["session"] else None
    notify.send(status, record["name"], body, click)
