"""Claude Code.

Runs are background sessions (`claude --bg`), not `claude -p`: Claude leaves
`-p` sessions out of its resume list, and a scheduled thread has to look like
one you started yourself.
"""

from __future__ import annotations

import json
import os
import pty
import re
import select
import subprocess
import threading
import time
from pathlib import Path

from .. import paths, store
from .base import Agent, AgentError, Launch, Message, Progress, Started

BACKGROUNDED = re.compile(r"backgrounded · ([0-9a-f]{6,})")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
SESSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*$")
# Text in your turn that Claude Code put there, such as the output of a slash command.
NOTE = re.compile(r"<(system-reminder|command-|local-command|task-notification|bash-)")
# What to say about a tool call, the first of these it has.
TOOL_ABOUT = ("description", "file_path", "path", "pattern", "query", "url", "command", "skill", "prompt")
# Where whoever manages the computer sets what Claude may do.
MANAGED = Path("/etc/claude-code")
OPTIONS_MAX_AGE = 24 * 60 * 60

PERMISSIONS = [
    {"id": "", "name": "My Claude settings"},
    {"id": "auto", "name": "Auto"},
    {"id": "acceptEdits", "name": "Accept edits"},
    {"id": "plan", "name": "Plan only"},
    {"id": "manual", "name": "Ask every time"},
    {"id": "dontAsk", "name": "Deny instead of asking"},
    {"id": "bypassPermissions", "name": "Bypass permissions"},
]

STATUS = {
    "working": "running",
    "blocked": "needs_you",
    "done": "done",
    "failed": "failed",
    "stopped": "stopped",
}


class Claude(Agent):
    id = "claude"
    name = "Claude Code"

    # ---- What's available

    def installed(self) -> bool:
        return paths.find("claude") is not None

    def options(self, refresh: bool = False) -> dict:
        saved_at = paths.cache() / "claude.json"
        version = self._run(["--version"], timeout=20).stdout.strip()
        # Accounts can differ in the models they offer.
        key = {"version": version, "home": self._home()}
        saved = store.read_json(saved_at) or {}
        fresh = saved.get("key") == key and time.time() - saved.get("at", 0) < OPTIONS_MAX_AGE
        if fresh and not refresh:
            return {"models": saved["models"], "permissions": PERMISSIONS}
        models = self._ask_models()
        store.write_json(saved_at, {"key": key, "at": time.time(), "models": models})
        return {"models": models, "permissions": PERMISSIONS}

    def _ask_models(self) -> list[dict]:
        """Claude's own model list.

        This is the handshake an editor does when it starts Claude. No prompt
        follows it, so it costs nothing and leaves no session behind.
        """
        request = {"type": "control_request", "request_id": "1", "request": {"subtype": "initialize"}}
        process = subprocess.Popen(
            [self._program(), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
             "--no-session-persistence", "--strict-mcp-config", "--settings", '{"disableAllHooks":true}'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, env=self._env(self._home()), cwd=Path.home(),
        )
        timer = threading.Timer(30, process.kill)
        timer.start()
        try:
            process.stdin.write(json.dumps(request) + "\n")
            process.stdin.flush()
            for line in process.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict) and message.get("type") == "control_response":
                    found = ((message.get("response") or {}).get("response") or {}).get("models")
                    return [self._model(m) for m in found or [] if isinstance(m, dict) and m.get("value")]
        except OSError:
            pass
        finally:
            timer.cancel()
            process.kill()
            process.wait()
        raise AgentError("Claude Code didn't list its models. Try running claude in a terminal once.")

    @staticmethod
    def _model(raw: dict) -> dict:
        levels = raw.get("supportedEffortLevels") if raw.get("supportsEffort") else []
        return {
            # "default" follows whatever Claude is set to, which is sending no model at all.
            "id": "" if raw["value"] == "default" else str(raw["value"]),
            "name": str(raw.get("displayName") or raw["value"]),
            "detail": str(raw.get("description") or ""),
            "efforts": [str(level) for level in levels or []],
            "auto": bool(raw.get("supportsAutoMode")),
        }

    def problem(self, folder: str, permission: str) -> dict | None:
        if permission == "bypassPermissions" and not self._accepted_bypass():
            return {"message": "Claude Code shows a warning about bypass mode that you have to accept once.",
                    "fix": "bypass"}
        if folder and os.path.isdir(folder) and self._trusts(folder) is False:
            return {"message": "Claude Code doesn't trust this folder yet, and won't run there until it does.",
                    "fix": "trust"}
        return None

    def _config_file(self, name: str) -> dict:
        home = self._home()
        if name == ".claude.json":
            found = store.read_json(Path(home) / name if home else Path.home() / name)
        else:
            found = store.read_json((Path(home) if home else Path.home() / ".claude") / name)
        return found if isinstance(found, dict) else {}

    def _accepted_bypass(self) -> bool:
        return self._config_file("settings.json").get("skipDangerousModePermissionPrompt") is True

    def _trusts(self, folder: str) -> bool | None:
        """True, False, or None when only Claude can tell.

        This reads Claude's own notes, only to warn early. Claude decides
        again when a run starts.
        """
        projects = self._config_file(".claude.json").get("projects")
        if not isinstance(projects, dict):
            return None
        trusted = {p for p, v in projects.items() if isinstance(v, dict) and v.get("hasTrustDialogAccepted")}
        here = Path(os.path.realpath(folder))
        places = [here, *here.parents]
        for place in places:
            if str(place) in trusted:
                return True if place == here or (place / ".git").exists() else None
            if (place / ".git").exists():
                return False  # a repository needs trust of its own
        return False

    def unrestricted(self, permission: str, folder: str) -> bool:
        if permission:
            return permission == "bypassPermissions"
        # Yours, the folder's and the system's. Claude has rules for which one
        # wins, and they change; here any one is enough.
        settings = [self._config_file("settings.json"),
                    *(store.read_json(Path(folder, ".claude", name)) for name in ("settings.json", "settings.local.json")),
                    *map(store.read_json, [MANAGED / "managed-settings.json", *MANAGED.glob("managed-settings.d/*.json")])]
        rules = [s["permissions"] for s in settings if isinstance(s, dict) and isinstance(s.get("permissions"), dict)]
        return any(r.get("defaultMode") == "bypassPermissions" for r in rules)

    # ---- Running

    def start(self, launch: Launch) -> Started:
        command = ["--bg", "--name", launch.title]
        if launch.model:
            command += ["--model", launch.model]
        if launch.effort:
            command += ["--effort", launch.effort]
        if launch.permission:
            command += ["--permission-mode", launch.permission]
        settings = {}
        if not launch.separate_copy:
            # Background sessions otherwise move to a git worktree, and the
            # thread is then listed under that instead of the folder.
            settings["worktree"] = {"bgIsolation": "none"}
        if launch.readable:
            # Not --add-dir: that needs the folder trusted, and would also load
            # any Claude settings in it. Reading is all an attachment needs.
            settings["permissions"] = {"allow": [self._may_read(path) for path in launch.readable]}
        if settings:
            command += ["--settings", json.dumps(settings)]
        command += ["--", launch.prompt]

        home = self._home()
        done = self._run(command, timeout=120, cwd=launch.folder, home=home, scope=launch.title)
        said = ANSI.sub("", f"{done.stdout}\n{done.stderr}").strip()
        found = BACKGROUNDED.search(said)
        if done.returncode != 0 or not found:
            raise self._explain(said)
        job = found[1]
        try:
            entry = next((e for e in self._list(home) if e.get("id") == job), {})
        except AgentError:
            entry = {}  # the thread is running all the same; its session ID can follow later
        return Started(session=str(entry.get("sessionId") or ""), job=job, home=home)

    @staticmethod
    def _may_read(folder: str) -> str:
        """A permission rule for a folder; a leading // is how Claude writes an absolute path."""
        escaped = re.sub(r"[][*?!\\]", lambda found: "\\" + found[0], folder)
        return f"Read(/{escaped}/**)"

    @staticmethod
    def _explain(said: str) -> AgentError:
        lowered = said.lower()
        if "workspace not trusted" in lowered:
            return AgentError("Claude Code doesn't trust this folder yet.", "trust")
        if "bypass" in lowered:
            return AgentError("Claude Code's bypass mode warning hasn't been accepted yet.", "bypass")
        if "log in" in lowered or "login" in lowered or "logged in" in lowered:
            return AgentError("Claude Code is signed out.", "login")
        last = next((line.strip() for line in reversed(said.splitlines()) if line.strip()), "")
        return AgentError(f"Claude Code didn't start: {last[:300]}" if last else "Claude Code didn't start.")

    def progress(self, runs: list[dict]) -> dict[str, Progress]:
        found: dict[str, Progress] = {}
        for home in {run.get("home", "") for run in runs}:
            entries = {e.get("id"): e for e in self._list(home)}
            for run in runs:
                entry = entries.get(run.get("job"))
                if run.get("home", "") == home and entry:
                    found[run["id"]] = Progress(
                        status=STATUS.get(str(entry.get("state")), "running"),
                        message=str(entry.get("waitingFor") or ""),
                        folder=str(entry.get("cwd") or ""),
                        session=str(entry.get("sessionId") or ""),
                    )
        return found

    def _list(self, home: str) -> list[dict]:
        done = self._run(["agents", "--json", "--all"], timeout=30, home=home)
        try:
            found = json.loads(done.stdout)
        except ValueError:
            raise AgentError("Claude Code didn't list its sessions.") from None
        return [entry for entry in found if isinstance(entry, dict)] if isinstance(found, list) else []

    # ---- Reading

    def thread(self, run: dict) -> list[Message]:
        """Read from Claude's own file of the conversation.

        Its format isn't documented and can change, so anything unfamiliar is
        stepped over and nothing here is needed to run or open a thread.
        """
        if not SESSION.match(run.get("session") or ""):
            return []
        projects = (Path(run["home"]) if run.get("home") else Path.home() / ".claude") / "projects"
        found: list[Message] = []
        for path in projects.glob(f"*/{run['session']}.jsonl"):
            try:
                with open(path, encoding="utf-8", errors="replace") as lines:
                    for line in lines:
                        # Most of the file is bookkeeping, not worth parsing.
                        if '"user"' in line or '"assistant"' in line:
                            found += self._messages(line)
            except OSError:
                continue
            break
        return found

    @staticmethod
    def _messages(line: str) -> list[Message]:
        try:
            entry = json.loads(line)
        except ValueError:
            return []
        if not isinstance(entry, dict) or entry.get("type") not in ("user", "assistant"):
            return []
        if entry.get("isSidechain") or entry.get("isMeta") or entry.get("isCompactSummary"):
            return []  # subagents, and notes Claude writes to itself
        message = entry.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        role, at = "you" if entry["type"] == "user" else "agent", str(entry.get("timestamp") or "")
        found = []
        for block in blocks if isinstance(blocks, list) else []:
            if not isinstance(block, dict):
                continue
            text = str(block.get("text") or "").strip()
            if block.get("type") == "text" and text and not (role == "you" and NOTE.match(text)):
                found.append(Message(role, text, at))
            elif block.get("type") == "tool_use":
                given = block.get("input") if isinstance(block.get("input"), dict) else {}
                about = next((str(given[key]) for key in TOOL_ABOUT if given.get(key)), "")
                found.append(Message("tool", " ".join(f"{block.get('name') or ''} {about}".split())[:300], at))
        return found

    # ---- Continuing

    def resume_command(self, run: dict, desktop: bool = False) -> list[str]:
        account = [f"{key}={value}" for key, value in self._account(run.get("home", "")).items()]
        if desktop:
            arguments = ["--desktop", "--resume", run["session"]]
        elif self._held(self._entry(run)):
            arguments = ["attach", run["job"]]
        else:
            arguments = ["--resume", run["session"]]
        return ["env", *account, self._program(), *arguments]

    def open_desktop(self, run: dict, folder: str) -> None:
        entry = self._entry(run)
        if entry.get("state") == "working":
            raise AgentError("This thread is still working. Open it in a terminal, or wait until it's done.")
        if entry.get("state") == "blocked":
            raise AgentError("This thread is waiting for your answer. Open it in a terminal to reply.")
        if self._held(entry):
            # Claude keeps a finished thread loaded for a while, and won't hand
            # it over until it's let go. The conversation is kept.
            self._run(["stop", run["job"]], timeout=30, home=run.get("home", ""))
        code, said = self._in_terminal(["--desktop", "--resume", run["session"]], folder, run.get("home", ""), timeout=30)
        if code == 0:
            return
        if "open in another terminal" in said:
            raise AgentError("This thread is already open, in the Claude app or in a terminal.")
        last = next((line.strip() for line in reversed(said.splitlines()) if line.strip()), "")
        raise AgentError(f"The Claude app didn't open: {last[:300]}" if last else "The Claude app didn't open.")

    def _entry(self, run: dict) -> dict:
        """What Claude says about a run's thread now, empty when it can't tell."""
        try:
            return next((e for e in self._list(run.get("home", "")) if run.get("job") and e.get("id") == run["job"]), {})
        except AgentError:
            return {}

    @staticmethod
    def _held(entry: dict) -> bool:
        """Whether Claude's background service has the thread open, so `--resume` would be refused."""
        return bool(entry.get("pid")) or entry.get("state") in ("working", "blocked")

    def _in_terminal(self, arguments: list[str], folder: str, home: str, timeout: int) -> tuple[int, str]:
        """Run Claude where it insists on a terminal without showing one."""
        ours, theirs = pty.openpty()
        try:
            process = subprocess.Popen([self._program(), *arguments], cwd=folder, start_new_session=True,
                                       stdin=theirs, stdout=theirs, stderr=theirs,
                                       env={"TERM": "xterm-256color", **self._env(home)})
        except OSError as error:
            os.close(ours)
            raise AgentError(f"Claude Code couldn't be started: {error.strerror}.") from None
        finally:
            os.close(theirs)
        said, until = b"", time.monotonic() + timeout
        try:
            while (left := until - time.monotonic()) > 0:
                if not select.select([ours], [], [], left)[0]:
                    break
                try:
                    data = os.read(ours, 4096)
                except OSError:  # Linux's way of saying the other end is closed
                    break
                if not data:
                    break
                said += data
            code = process.wait(timeout=max(1, until - time.monotonic()))
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise AgentError("Claude Code took too long to answer.") from None
        finally:
            os.close(ours)
        return code, ANSI.sub("", said.decode(errors="replace")).strip()

    def fix_command(self, fix: str) -> list[str]:
        if fix == "bypass":
            return [self._program(), "--permission-mode", "bypassPermissions"]
        return [self._program()]

    # ---- Plumbing

    @staticmethod
    def _program() -> str:
        found = paths.find("claude")
        if not found:
            raise AgentError("Claude Code isn't installed.")
        return found

    @staticmethod
    def _home() -> str:
        """The config folder of the active account, empty for the usual ~/.claude."""
        if os.environ.get("CLAUDE_CONFIG_DIR"):
            return os.environ["CLAUDE_CONFIG_DIR"]
        command = paths.find("omarchy-agent-account-home")
        if not command:
            return ""
        try:
            return subprocess.run([command, "claude"], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""

    @staticmethod
    def _account(home: str) -> dict:
        """Pin an account, so a thread is found again after you switch to another.

        Omarchy's `claude` picks the active account unless this says otherwise,
        and an empty value means the main one.
        """
        return {"OMARCHY_AGENT_CLAUDE_HOME": home, **({"CLAUDE_CONFIG_DIR": home} if home else {})}

    @staticmethod
    def _env(home: str) -> dict:
        # Started from inside a Claude session (someone testing a schedule), its
        # markers would make this look like a child session and hide the thread.
        kept = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        kept.pop("AI_AGENT", None)
        return {**kept, "PATH": paths.search_path(), **Claude._account(home)}

    def _run(self, arguments: list[str], timeout: int, cwd: str | None = None, home: str | None = None,
             scope: str = ""):
        command = [self._program(), *arguments]
        home = self._home() if home is None else home
        if scope and (systemd_run := paths.find("systemd-run")):
            # Claude's background service starts with the first session and
            # hosts later ones too. In a scope of its own it outlives this run;
            # inside ours, systemd would stop every session along with us.
            # Without --expand-environment=no it fills in ${...} in the prompt.
            command = [systemd_run, "--user", "--scope", "--collect", "--quiet", "--expand-environment=no",
                       "--description", f"Agent thread: {scope}", "--", *command]
        try:
            return subprocess.run(command, capture_output=True, text=True, timeout=timeout, cwd=cwd,
                                  env=self._env(home), stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise AgentError("Claude Code took too long to answer.") from None
        except OSError as error:
            raise AgentError(f"Claude Code couldn't be started: {error.strerror}.") from None
