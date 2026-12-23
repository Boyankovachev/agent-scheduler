"""Shared by the tests: the repo on the import path, and a home of their own.

`Sandbox` gives a test an empty home folder and stand-ins for claude, systemd
and notifications, so nothing real is started, changed or paid for.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

FAKE_CLAUDE = r'''
import json, os, sys
from pathlib import Path
fake = Path(os.environ["FAKE"])
args = sys.argv[1:]
sessions = fake / "sessions.json"
listed = json.loads(sessions.read_text()) if sessions.exists() else []
with open(fake / "claude.log", "a") as log:
    log.write(json.dumps({"args": args, "cwd": os.getcwd(), "env": sorted(k for k in os.environ if k.startswith("CLAUDE"))}) + "\n")
if args == ["--version"]:
    print("9.9.9 (Claude Code)")
elif args[:1] == ["agents"]:
    print(json.dumps(listed))
elif "--input-format" in args:
    sys.stdin.readline()
    print(json.dumps({"type": "system"}))
    print(json.dumps({"type": "control_response", "response": {"response": {"models": [
        {"value": "default", "displayName": "Default", "supportsEffort": True, "supportedEffortLevels": ["low", "high"], "supportsAutoMode": True},
        {"value": "tiny", "displayName": "Tiny"}]}}}), flush=True)
    sys.stdin.read()
elif args[:1] == ["--bg"]:
    if (fake / "refuse").exists():
        print((fake / "refuse").read_text(), file=sys.stderr); sys.exit(1)
    job = "%08x" % (len(listed) + 1)
    listed.append({"id": job, "sessionId": job + "-session", "name": args[2], "cwd": os.getcwd(), "state": "working"})
    sessions.write_text(json.dumps(listed))
    print("backgrounded \u00b7 " + job + " \u00b7 " + args[2])
elif args[:1] == ["stop"]:
    for entry in listed:
        if entry["id"] == args[1]:
            entry.pop("pid", None)
    sessions.write_text(json.dumps(listed))
elif args[:1] == ["--desktop"]:
    # The real one refuses in the same three cases.
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit("--desktop opens the Claude Desktop app and can't run non-interactively")
    if any(entry["sessionId"] == args[2] and entry.get("pid") for entry in listed):
        sys.exit("That session is running in the background")
    if (fake / "open-elsewhere").exists():
        sys.exit("Session " + args[2] + " is open in another terminal. Run /desktop there instead.")
    print("Opening session " + args[2] + " in Claude Desktop")
'''

FAKE_LOG = r'''
import json, os, subprocess, sys
name = os.path.basename(sys.argv[0])
with open(os.path.join(os.environ["FAKE"], name + ".log"), "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\n")
refuse = os.path.join(os.environ["FAKE"], "refuse-systemctl")
if name == "systemctl" and os.path.exists(refuse) and (open(refuse).read() or "enable") in sys.argv:
    sys.exit("Failed to connect to bus")
kill = os.path.join(os.environ["FAKE"], "kill-systemctl")
if name == "systemctl" and os.path.exists(kill) and open(kill).read() in sys.argv:
    os.kill(os.getppid(), 9)
if name == "systemd-run" and "--scope" in sys.argv:
    sys.exit(subprocess.run(sys.argv[sys.argv.index("--") + 1:]).returncode)
if name == "loginctl" and "show-user" in sys.argv:
    print("no")
if name == "omarchy-default-agent":
    print(os.environ.get("FAKE_DEFAULT", "claude"))
'''


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="agent-scheduler-test-"))
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        self.fake, self.project = self.home / "fake", self.home / "project"
        tools = self.fake / "bin"
        tools.mkdir(parents=True)
        self.project.mkdir()
        for name, body in {
            "claude": FAKE_CLAUDE,
            **dict.fromkeys(("systemctl", "systemd-run", "loginctl", "omarchy-notification-send",
                             "omarchy-default-agent", "omarchy-launch-tui"), FAKE_LOG),
        }.items():
            (tools / name).write_text(f"#!{sys.executable} -I\n{body}")
            (tools / name).chmod(0o755)
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        for name in list(os.environ):
            if name.startswith(("CLAUDE", "XDG_", "OMARCHY", "AI_AGENT")):
                del os.environ[name]
        os.environ.update(HOME=str(self.home), FAKE=str(self.fake), AGENT_SCHEDULER_PATH=str(tools))
        self.trust(self.project)

    def trust(self, *folders):
        (self.home / ".claude.json").write_text(
            json.dumps({"projects": {str(f): {"hasTrustDialogAccepted": True} for f in folders}}))

    def log(self, name):
        path = self.fake / f"{name}.log"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def launched(self):
        return [call for call in self.log("claude") if call["args"][:1] == ["--bg"]]

    def sessions(self, **changes):
        path = self.fake / "sessions.json"
        entries = json.loads(path.read_text())
        for entry in entries:
            entry.update(changes)
        path.write_text(json.dumps(entries))

    def tool(self, *arguments, stdin="", ok=True, **environment):
        """Run the real command, and return its JSON answer."""
        done = subprocess.run([sys.executable, str(REPO / "bin/agent-scheduler"), *arguments, "--json"],
                              capture_output=True, text=True, input=stdin, env={**os.environ, **environment},
                              cwd=self.project, timeout=60)
        if ok is None:  # it was killed, so there is no answer
            self.assertLess(done.returncode, 0)
        elif ok:
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        else:
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def approve(self, schedule_id, answer=True, ok=True, meanwhile="", **environment):
        """Run the real command, with an answer in place of the window."""
        # Replaced from inside: there is no setting or variable that could do it.
        code = ("import json, sys; from agent_scheduler import approval, cli, store\n"
                f"def ask(s):\n    open({str(self.fake / 'asked')!r}, 'a').write(json.dumps(s) + chr(10))\n    {meanwhile or 'pass'}\n"
                f"    return {answer}\n"
                "approval.ask = ask; sys.exit(cli.main(sys.argv[1:]))")
        done = subprocess.run([sys.executable, "-c", code, "approve", schedule_id, "--json"], capture_output=True, text=True,
                              env={**os.environ, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1", **environment},
                              cwd=self.project, timeout=60)
        self.assertEqual(done.returncode, 0 if ok else 1, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def asked(self):
        path = self.fake / "asked"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def add(self, *arguments, **environment):
        return self.tool("add", "--name", "Morning review", "--days", "weekdays", "--at", "09:00",
                         "--prompt", "Look around", *arguments, **environment)
