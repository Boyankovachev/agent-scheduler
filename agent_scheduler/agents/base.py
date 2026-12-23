"""What the scheduler needs from an agent.

To support another agent, subclass `Agent` in a file next to this one and add
it to `AGENTS` in `__init__.py`. CONTRIBUTING.md has notes on several.
"""

from __future__ import annotations

from dataclasses import dataclass, field


class AgentError(RuntimeError):
    """Something the user can act on, in words they can follow."""

    def __init__(self, message: str, fix: str = ""):
        super().__init__(message)
        # What the panel offers to do about it: "trust", "bypass", "login" or nothing.
        self.fix = fix


@dataclass
class Launch:
    """One thread to start."""

    title: str
    prompt: str
    folder: str
    model: str = ""
    effort: str = ""
    permission: str = ""
    separate_copy: bool = False
    readable: list[str] = field(default_factory=list)


@dataclass
class Started:
    """How to find the thread again."""

    session: str
    job: str = ""
    home: str = ""


@dataclass
class Progress:
    status: str  # running, needs_you, done, failed or stopped
    message: str = ""
    folder: str = ""
    session: str = ""


@dataclass
class Message:
    """One line of a conversation."""

    role: str  # you, agent, or tool for what the agent did in between
    text: str
    at: str = ""


class Agent:
    id = ""
    name = ""

    def installed(self) -> bool:
        raise NotImplementedError

    def options(self, refresh: bool = False) -> dict:
        """{"models": [{id, name, detail, efforts, auto}], "permissions": [{id, name}]}"""
        raise NotImplementedError

    def problem(self, folder: str, permission: str) -> dict | None:
        """Why a run in this folder would be refused: {"message", "fix"}."""
        return None

    def unrestricted(self, permission: str, folder: str) -> bool:
        """Whether this permission lets a run in this folder do anything without asking."""
        return False

    def start(self, launch: Launch) -> Started:
        raise NotImplementedError

    def progress(self, runs: list[dict]) -> dict[str, Progress]:
        """Progress by run id. Leave out runs the agent no longer knows."""
        raise NotImplementedError

    def thread(self, run: dict) -> list[Message]:
        """The conversation of a run so far, oldest first. Empty when there's none to read."""
        raise NotImplementedError

    def resume_command(self, run: dict, desktop: bool = False) -> list[str]:
        """The command that continues a run's thread in a terminal, or in the agent's desktop app."""
        raise NotImplementedError

    def open_desktop(self, run: dict, folder: str) -> None:
        """Open a run's thread in the agent's desktop app, or say why that didn't work."""
        raise NotImplementedError

    def fix_command(self, fix: str) -> list[str]:
        """An interactive command that lets the user settle a `problem` themselves."""
        raise NotImplementedError
