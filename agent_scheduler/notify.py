"""Desktop notifications. Never worth failing over: often nobody is logged in."""

from __future__ import annotations

import subprocess

from . import paths

GLYPHS = {"done": "󰄬", "needs_you": "󰂞", "failed": "󰀦", "added": "󰃰"}


def send(kind: str, title: str, body: str = "", click: list[str] | None = None) -> None:
    urgent = kind in ("needs_you", "failed")
    if command := paths.find("omarchy-notification-send"):
        call = [command, "--app-name", "Agent Scheduler", "-g", GLYPHS[kind], "-u", "critical" if urgent else "normal",
                title, body]
        if click:
            call += ["--exec", *click]
    elif command := paths.find("notify-send"):
        call = [command, "--app-name", "Agent Scheduler", "-u", "critical" if urgent else "normal", "--", title, body]
    else:
        return
    try:
        subprocess.run(call, capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass
