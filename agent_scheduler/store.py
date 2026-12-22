"""Schedules and runs on disk: one JSON file each, always written whole."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import unicodedata
from contextlib import contextmanager
from datetime import datetime
from fcntl import LOCK_EX, flock
from pathlib import Path

from . import paths, schedule
from .schedule import ScheduleError

# Linux passes a program at most 128 KiB in one argument, and the prompt is one.
MAX_PROMPT_BYTES = 100_000
MAX_NAME = 80
MAX_FILES = 50
KEEP_RUNS = 200

ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RUN_ID = re.compile(r"^\d{8}-\d{6}-[a-z0-9-]+$")

DEFAULTS = {
    "agent": "default",
    "model": "",
    "effort": "",
    "permission": "auto",
    "missed": "run",
    "overlap": "skip",
    "workspace": "folder",
    "files": [],
    "enabled": True,
    # Whether a person wrote or approved what this schedule does now, and
    # whether it is held back until one does.
    "approved": False,
    "needs_approval": False,
    "added_by": "",
}
CHOICES = {
    "missed": ("run", "skip"),
    "overlap": ("skip", "allow"),
    "workspace": ("folder", "copy"),
}


class NotFound(LookupError):
    pass


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


_held = False


@contextmanager
def lock():
    """One writer at a time: the panel, timers and agents all use this store.

    Read, change and save inside one lock, or someone else's change in between
    is lost. Taking it again while holding it is fine.
    """
    global _held
    if _held:
        yield
        return
    paths.state().mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(paths.state() / "lock", "w") as handle:
        flock(handle, LOCK_EX)
        _held = True
        try:
            yield
        finally:
            _held = False


def write_text(path: Path, text: str) -> None:
    """Replace a file in one go. If a link is there, it's replaced, not followed."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---- Schedules


def validate(raw: dict) -> dict:
    """A clean schedule from untrusted input, or a ScheduleError saying what's wrong."""
    if not isinstance(raw, dict):
        raise ScheduleError("That isn't a schedule.")
    clean = {**DEFAULTS, "id": raw.get("id") or ""}
    name = _line(raw.get("name"))
    if not name:
        raise ScheduleError("Give the schedule a name.")
    clean["name"] = name[:MAX_NAME]

    folder = str(raw.get("folder") or "").strip()
    if not folder:
        raise ScheduleError("Pick a folder for the threads to appear under.")
    folder = os.path.abspath(os.path.expanduser(folder))
    if not os.path.isdir(folder):
        raise ScheduleError(f"There is no folder at {folder}.")
    clean["folder"] = folder

    clean["when"] = schedule.normalize_when(raw.get("when"))
    if not schedule.next_runs(clean["when"], 1):
        raise ScheduleError("This never runs: no date matches the cron expression.")

    prompt = str(raw.get("prompt") or "").replace("\0", "").strip()
    if not prompt:
        raise ScheduleError("Write a prompt.")
    if len(prompt.encode()) > MAX_PROMPT_BYTES:
        raise ScheduleError("The prompt is too long. Put the details in a file and attach it.")
    clean["prompt"] = prompt

    files = raw.get("files") or []
    if not isinstance(files, list) or len(files) > MAX_FILES:
        raise ScheduleError(f"Attach at most {MAX_FILES} files.")
    attached = []
    for item in files:
        path = os.path.abspath(os.path.expanduser(str(item).strip()))
        if not os.path.exists(path):
            raise ScheduleError(f"There is no file at {path}.")
        if path not in attached:
            attached.append(path)
    clean["files"] = attached

    for key in ("agent", "model", "effort", "permission", "added_by"):
        value = raw.get(key, clean[key])
        clean[key] = _line(value)[:200]
        if clean[key].startswith("-"):
            raise ScheduleError(f"“{clean[key]}” isn't a valid {key.replace('_', ' ')}.")
    clean["agent"] = clean["agent"] or DEFAULTS["agent"]
    for key, allowed in CHOICES.items():
        value = raw.get(key, clean[key])
        if value not in allowed:
            raise ScheduleError(f"“{value}” isn't a choice for {key}. Use {' or '.join(allowed)}.")
        clean[key] = value
    for key in ("enabled", "approved", "needs_approval"):
        clean[key] = bool(raw.get(key, clean[key]))
    return clean


def _line(value) -> str:
    text = "" if value is None else str(value)
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def _new_id(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40].strip("-") or "schedule"
    taken = {path.stem for path in paths.schedules().glob("*.json")}
    candidate, number = base, 2
    while candidate in taken:
        candidate, number = f"{base}-{number}", number + 1
    return candidate


def _schedule_path(schedule_id: str) -> Path:
    if not ID.match(str(schedule_id)):
        raise NotFound(f"There is no schedule called “{schedule_id}”.")
    return paths.schedules() / f"{schedule_id}.json"


def save_schedule(raw: dict) -> dict:
    clean = validate(raw)
    if clean["id"]:
        created = get_schedule(clean["id"])["created"]
    else:
        clean["id"], created = _new_id(clean["name"]), now()
    clean["created"], clean["updated"] = created, now()
    write_json(_schedule_path(clean["id"]), clean)
    return clean


def change_schedule(schedule_id: str, **fields) -> dict:
    """Flip switches without validating: a schedule whose folder has gone can still be paused."""
    found = {**get_schedule(schedule_id), **fields, "updated": now()}
    write_json(_schedule_path(schedule_id), found)
    return found


def get_schedule(schedule_id: str) -> dict:
    found = read_json(_schedule_path(schedule_id))
    if not isinstance(found, dict):
        raise NotFound(f"There is no schedule called “{schedule_id}”.")
    return {**DEFAULTS, **found, "id": schedule_id}


def list_schedules() -> list[dict]:
    found = []
    for path in sorted(paths.schedules().glob("*.json")):
        if ID.match(path.stem) and isinstance(read_json(path), dict):
            found.append(get_schedule(path.stem))
    return sorted(found, key=lambda s: str(s.get("name", "")).lower())


def fingerprint(s: dict) -> str:
    """Stands for what a schedule does, so approving it covers what was read and nothing else.

    A time wouldn't do: two changes can happen within the same second.
    """
    switches = ("enabled", "approved", "needs_approval", "created", "updated")
    does = {key: value for key, value in s.items() if key not in switches}
    return hashlib.sha256(json.dumps(does, sort_keys=True).encode()).hexdigest()[:32]


def delete_schedule(schedule_id: str) -> None:
    get_schedule(schedule_id)
    _schedule_path(schedule_id).unlink()


# ---- Runs


def run_dir(run_id: str) -> Path:
    if not RUN_ID.match(str(run_id)):
        raise NotFound(f"There is no run called “{run_id}”.")
    return paths.runs() / run_id


def new_run(of: dict, **fields) -> dict:
    stamp = datetime.now()
    while True:
        run_id = f"{stamp:%Y%m%d-%H%M%S}-{of['id']}"
        try:
            run_dir(run_id).mkdir(parents=True, mode=0o700)
            break
        except FileExistsError:
            stamp = datetime.fromtimestamp(stamp.timestamp() + 1)
    run = {
        "id": run_id, "schedule": of["id"], "name": of["name"], "folder": of["folder"],
        "agent": of["agent"], "model": of["model"], "effort": of["effort"], "permission": of["permission"],
        "status": "starting", "started": now(), "ended": "", "message": "",
        "session": "", "job": "", "home": "", **fields,
    }
    save_run(run)
    return run


def save_run(run: dict) -> None:
    write_json(run_dir(run["id"]) / "run.json", run)


def get_run(run_id: str) -> dict:
    found = read_json(run_dir(run_id) / "run.json")
    if not isinstance(found, dict):
        raise NotFound(f"There is no run called “{run_id}”.")
    return found


def list_runs(limit: int | None = None) -> list[dict]:
    """Newest first. Run ids start with their time, so names sort by age."""
    found = []
    if paths.runs().is_dir():
        for path in sorted(paths.runs().iterdir(), key=lambda p: p.name, reverse=True):
            if RUN_ID.match(path.name) and isinstance(run := read_json(path / "run.json"), dict):
                found.append(run)
                if len(found) == limit:
                    break
    return found


def prune_runs() -> None:
    """Forget the oldest runs. The threads themselves belong to the agent and stay."""
    for run in list_runs()[KEEP_RUNS:]:
        if run["status"] not in ("starting", "running", "needs_you"):
            shutil.rmtree(run_dir(run["id"]), ignore_errors=True)
