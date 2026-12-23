"""The agents that can run a schedule."""

from __future__ import annotations

import subprocess

from .. import paths
from .base import Agent, AgentError, Launch, Message, Progress, Started
from .claude import Claude

__all__ = ["AGENTS", "Agent", "AgentError", "Launch", "Message", "Progress", "Started", "default_id", "resolve",
           "unrestricted"]

AGENTS: dict[str, Agent] = {agent.id: agent for agent in (Claude(),)}


def default_id() -> str:
    """The agent Omarchy is set to use, supported here or not. Empty when unset."""
    command = paths.find("omarchy-default-agent")
    if not command:
        return ""
    try:
        done = subprocess.run([command], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip()


def unrestricted(choice: str, permission: str, folder: str) -> bool:
    """Whether a run could do anything without asking.

    If it isn't clear which agent that would be, any that could counts.
    """
    free = [agent for agent in AGENTS.values() if agent.unrestricted(permission, folder)]
    if not free:
        return False
    chosen = AGENTS.get(default_id() if choice in ("", "default") else choice)
    return chosen is None or chosen in free


def resolve(choice: str) -> Agent:
    wanted = default_id() if choice in ("", "default") else choice
    if not wanted:
        raise AgentError("Omarchy has no default agent yet. Pick an agent for this schedule.")
    if wanted not in AGENTS:
        raise AgentError(f"“{wanted}” isn't supported yet. Pick another agent for this schedule.")
    agent = AGENTS[wanted]
    if not agent.installed():
        raise AgentError(f"{agent.name} isn't installed.")
    return agent
