"""Where things live. Everything follows the XDG base directories."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

APP = "agent-scheduler"
PLUGIN_ID = "boyankovachev.agent-scheduler"
REPO = Path(__file__).resolve().parent.parent


def _base(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable, "")
    return Path(value) if value.startswith("/") else Path.home() / fallback


def config() -> Path:
    return _base("XDG_CONFIG_HOME", ".config") / APP


def state() -> Path:
    return _base("XDG_STATE_HOME", ".local/state") / APP


def cache() -> Path:
    return _base("XDG_CACHE_HOME", ".cache") / APP


def schedules() -> Path:
    return config() / "schedules"


def runs() -> Path:
    return state() / "runs"


def approvals() -> Path:
    return state() / "approvals"


def summary() -> Path:
    """What the panel shows, rewritten after every change so it can just watch it."""
    return state() / "summary.json"


def systemd_units() -> Path:
    return _base("XDG_CONFIG_HOME", ".config") / "systemd/user"


def systemd_stamps() -> Path:
    return _base("XDG_DATA_HOME", ".local/share") / "systemd/timers"


def program() -> Path:
    """The command the timers call: the installed plugin's, so updates apply."""
    installed = _base("XDG_CONFIG_HOME", ".config") / "omarchy/plugins" / PLUGIN_ID / "bin" / APP
    return installed if installed.is_file() else REPO / "bin" / APP


def search_path() -> str:
    """PATH for programs we start.

    A timer that fires while you're logged out has none of your shell's or
    desktop's environment, so the usual places are listed outright.
    AGENT_SCHEDULER_PATH replaces the lot, which the tests use.
    """
    if fixed := os.environ.get("AGENT_SCHEDULER_PATH"):
        return fixed
    home = Path.home()
    usual = [
        "/usr/share/omarchy/bin",
        home / ".local/state/omarchy/agent-accounts/bin",
        home / ".local/share/mise/shims",
        home / ".local/bin",
        home / ".npm-global/bin",
        home / ".bun/bin",
        "/usr/local/bin",
        "/usr/bin",
    ]
    present = [str(d) for d in usual if Path(d).is_dir()]
    mine = [d for d in os.environ.get("PATH", "").split(":") if d.startswith("/")]
    return ":".join(dict.fromkeys(present + mine))


def find(command: str) -> str | None:
    return shutil.which(command, path=search_path())
