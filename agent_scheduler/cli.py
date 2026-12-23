"""The command line tool: what you, your agents, the panel and the timers all use."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from . import __version__, agents, approval, dialogs, notify, paths, runner, schedule, store, summary
from .agents import AgentError
from .schedule import ScheduleError
from .schedulers import SCHEDULER
from .schedulers.systemd import SchedulerError, active

PROBLEMS = (AgentError, ScheduleError, SchedulerError, store.NotFound)
STATUS_WORDS = {"needs_you": "needs you"}
SHOWN_TIMES = 3


def calling_agent() -> str:
    """The agent running this command, or empty when a person is.

    Agents mark the commands they run. This is for telling you who did what,
    and for stopping an honest agent early. No permission may rest on it: an
    agent can leave the mark out.
    """
    if os.environ.get("CLAUDECODE"):
        return "Claude Code"
    return os.environ.get("AI_AGENT", "").split("/")[0][:40]


# ---- Changing schedules


def commit(fields: dict) -> dict:
    """Save a new schedule, or the changed fields of one that exists, and set its timer."""
    by = calling_agent()
    with store.lock():
        before = store.get_schedule(fields["id"]) if fields.get("id") else None
        raw = {**(before or {"added_by": by}), **fields}
        raw["when"] = _whole(raw.get("when"), before)
        clean = store.validate(raw)
        if before:
            SCHEDULER.check({**clean, "id": before["id"]})
        saved = store.save_schedule(clean)
        # An approval ends with what it was for, and doesn't come back when
        # the schedule does.
        if (not before or store.fingerprint(before) != store.fingerprint(saved)
                or saved["enabled"] and not before["enabled"]):
            approval.withdraw(saved["id"])
        try:
            runner.sync_timers(restart=saved["id"])
        except SchedulerError:
            if not before:
                store.delete_schedule(saved["id"])
            raise
    saved = _shown(saved)
    _tell(f"{by} changed a schedule" if before else f"{by} added a schedule", saved)
    return saved


def _shown(s: dict) -> dict:
    """A schedule as we answer with it: also whether it's off until you approve it."""
    return {**s, "needs_approval": s["enabled"] and approval.waits(s)}


def _whole(when, before: dict | None):
    """Fill in what --days or --at left out: from the schedule as it was, or every day."""
    if not isinstance(when, dict) or when.get("type") != "simple":
        return when
    was = before["when"] if before and before["when"]["type"] == "simple" else {}
    parts = {"days": was.get("days", schedule.parse_days("daily")), "times": was.get("times", [])}
    return {**when, **{key: value if when.get(key) is None else when[key] for key, value in parts.items()}}


def _tell(what: str, s: dict) -> None:
    """Let the user know what an agent did. Their own changes need no telling."""
    if calling_agent():
        body = f"{s['name']}: {schedule.describe(s['when'])}"
        notify.send("added", what, body + (". Approve it in the panel to turn it on." if s["needs_approval"] else ""))


def switch(schedule_id: str, enabled: bool) -> dict:
    with store.lock():
        s = store.get_schedule(schedule_id)
        if enabled and not s["enabled"]:
            # Turning it back on is as good as adding it.
            approval.withdraw(schedule_id)
        SCHEDULER.check({**s, "enabled": enabled})
        saved = store.change_schedule(schedule_id, enabled=enabled)
        runner.sync_timers(restart=saved["id"])
    return _shown(saved)


def when_from(args) -> dict | None:
    if args.cron:
        if args.days or args.at:
            raise ScheduleError("Use either --cron, or --days and --at.")
        return {"type": "cron", "cron": args.cron}
    if args.at or args.days:
        times = [t for value in args.at or [] for t in value.split(",") if t.strip()]
        return {"type": "simple", "days": schedule.parse_days(args.days) if args.days else None,
                "times": times if args.at else None}
    return None


def fields_from(args) -> dict:
    fields = {k: getattr(args, k) for k in ("name", "folder", "agent", "model", "effort", "permission", "missed",
                                            "overlap", "workspace") if getattr(args, k) is not None}
    if args.prompt is not None and args.prompt_file is not None:
        raise ScheduleError("Use either --prompt or --prompt-file.")
    if args.prompt is not None:
        fields["prompt"] = args.prompt
    elif args.prompt_file is not None:
        try:
            fields["prompt"] = sys.stdin.read() if args.prompt_file == "-" else Path(args.prompt_file).expanduser().read_text()
        except (OSError, UnicodeDecodeError) as error:
            raise ScheduleError(f"The prompt file can't be read: {error}") from None
    if args.file is not None:
        fields["files"] = [f for f in args.file if f]
    if when := when_from(args):
        fields["when"] = when
    return fields


def cmd_add(args):
    fields = fields_from(args)
    fields.setdefault("folder", os.getcwd())
    saved = commit(fields)
    return saved, "\n".join([f"Added “{saved['name']}” ({saved['id']})", *_facts(saved)])


def cmd_edit(args):
    saved = commit({**fields_from(args), "id": args.id})
    return saved, "\n".join([f"Changed “{saved['name']}” ({saved['id']})", *_facts(saved)])


def _facts(s: dict) -> list[str]:
    lines = [f"  When    {schedule.describe(s['when'])}", f"  Folder  {s['folder']}"]
    if s["needs_approval"]:
        lines.append("  Off until you approve it, because it runs without asking for permission.")
        lines.append(f"          Do that in the panel, or with: agent-scheduler approve {s['id']}")
    elif not s["enabled"]:
        lines.append("  Paused")
    elif reason := SCHEDULER.blocked(s):
        lines.append(f"  Won't run. {reason}")
    else:
        coming = schedule.next_runs(s["when"], 1)
        lines.append(f"  Next    {coming[0]:%a %-d %b %Y %H:%M}" if coming else "  Next    never")
    try:
        problem = agents.resolve(s["agent"]).problem(s["folder"], s["permission"])
    except AgentError as error:
        problem = {"message": str(error)}
    if problem:
        lines.append(f"  Note    {problem['message']}")
        if problem.get("fix"):
            lines.append(f"          Settle it with: agent-scheduler fix {problem['fix']} {_shell(s['folder'])}")
    return lines


def _shell(text: str) -> str:
    return shlex.quote(text)


def cmd_save(_args):
    try:
        raw = json.load(sys.stdin)
    except ValueError:
        raise ScheduleError("That isn't valid JSON.") from None
    if not isinstance(raw, dict):
        raise ScheduleError("That isn't a schedule.")
    saved = commit(raw)
    return saved, saved["id"]


def _left(*names: str) -> str:
    """What to say about units that stay, because we didn't make them."""
    said = ""
    for name in filter(set(SCHEDULER.not_ours()).__contains__, names):
        said += f"\nLeft {paths.systemd_units() / name} alone, because Agent Scheduler didn't make it."
        if name.endswith(".timer"):
            said += f" To turn it off, and remove it if it is a link: systemctl --user disable --now {_shell(name)}"
    return said


def cmd_pause(args):
    saved = switch(args.id, enabled=False)
    _tell(f"{calling_agent()} paused a schedule", saved)
    left = _left(SCHEDULER.timer(args.id))
    return {**saved, "left": left}, f"Paused “{saved['name']}”.{left}"


def cmd_resume(args):
    saved = switch(args.id, enabled=True)
    _tell(f"{calling_agent()} turned on a schedule", saved)
    if saved["needs_approval"]:
        return saved, (f"“{saved['name']}” stays off until you approve it. "
                       f"Do that in the panel, or with: agent-scheduler approve {saved['id']}")
    return saved, f"“{saved['name']}” is on."


def cmd_approve(args):
    if calling_agent():
        raise ScheduleError("Only a person can approve a schedule. Do it in the panel.")
    s = store.get_schedule(args.id)
    if not approval.waits(s):
        runner.sync_timers()  # what is shown may be from before that changed
        return _shown(s), f"“{s['name']}” doesn't need your approval."
    if not approval.ask(s):  # not under the lock: this can take minutes
        return _shown(s), f"“{s['name']}” wasn't approved."
    with store.lock():
        now = store.get_schedule(args.id)
        if store.fingerprint(now) != store.fingerprint(s):
            raise ScheduleError(f"“{s['name']}” was changed while you were reading it. Read it again before you approve it.")
        approval.grant(now)
        try:
            runner.sync_timers(restart=args.id)
        except BaseException:
            approval.withdraw(args.id)
            raise
    return _shown(now), f"Approved “{s['name']}”."


def cmd_remove(args):
    with store.lock():
        gone = store.get_schedule(args.id)
        store.delete_schedule(args.id)
        approval.withdraw(args.id)
        runner.sync_timers()
    _tell(f"{calling_agent()} removed a schedule", {**gone, "needs_approval": False})
    left = _left(SCHEDULER.timer(args.id))
    return {"id": args.id, "left": left}, f"Removed “{gone['name']}”. Its past threads stay in your agent.{left}"


# ---- Looking


def cmd_list(_args):
    found = summary.build()["schedules"]
    if not found:
        return found, "No schedules yet. Add one with: agent-scheduler add --help"
    lines = []
    for s in found:
        state = ("needs approval" if s["needs_approval"] else "paused" if not s["enabled"]
                 else f"won't run: {s['blocked']}" if s["blocked"] else "")
        coming = f"next {datetime.fromisoformat(s['next']):%a %-d %b %H:%M}" if s["next"] else state
        last = f", last {_status(s['last'])}" if s["last"] else ""
        lines.append(f"{s['id']:<28} {s['described']:<30} {coming}{last}")
    return found, "\n".join(lines)


def cmd_show(args):
    s = _shown(store.get_schedule(args.id))
    extra = [f"  {k.capitalize():<11} {s[k] or 'default'}" for k in ("agent", "model", "effort", "permission")]
    extra += [f"  File        {f}" for f in s["files"]]
    return s, "\n".join([s["name"], *_facts(s), *extra, "", s["prompt"]])


def _status(record: dict) -> str:
    return STATUS_WORDS.get(record["status"], record["status"])


def cmd_runs(args):
    if runner.refresh():
        summary.write()
    found = [r for r in store.list_runs() if not args.id or r["schedule"] == args.id][: args.limit]
    lines = [f"{r['id']:<46} {_status(r):<10} {r['message']}".rstrip() for r in found]
    return found, "\n".join(lines) or "No runs yet."


def _thread(record: dict) -> list[agents.Message]:
    agent = agents.AGENTS.get(record["agent"])
    return agent.thread(record) if agent and record.get("session") else []


def cmd_thread(args):
    found = _thread(store.get_run(args.id))[-args.limit:]
    who = {"you": "You", "agent": "Agent", "tool": "  ·"}
    text = "\n\n".join(f"{who[m.role]}: {m.text}" if m.role != "tool" else f"  · {m.text}" for m in found)
    return [vars(m) for m in found], text or "There's no conversation to show."


def cmd_search(args):
    """Runs whose name, folder or conversation has every word, each with the line that shows it."""
    words = args.text.lower().split()
    found = []
    for record in store.list_runs() if words else []:
        facts = f"{record['name']} {record['folder']}".lower()
        left = [word for word in words if word not in facts]
        line = ""
        if left:
            said = [m.text for m in _thread(record) if m.role != "tool"]
            whole = "\n".join(said).lower()
            if not all(word in whole for word in left):
                continue
            line = _around(next(text for text in said if left[0] in text.lower()), left[0])
        found.append({"id": record["id"], "line": line})
    return found, "\n".join(f"{f['id']:<46} {f['line']}".rstrip() for f in found) or "Nothing found."


def _around(text: str, word: str, width: int = 140) -> str:
    """One line of the text with the word in it."""
    text = " ".join(text.split())
    start = max(0, text.lower().find(word) - width // 3)
    return ("…" if start else "") + text[start:start + width] + ("…" if start + width < len(text) else "")


def cmd_upcoming(args):
    """Coming runs by day. A busy day lists its first few times and how many there are."""
    now = datetime.now().astimezone()
    try:
        first = max(date.fromisoformat(args.start), now.date()) if args.start else now.date()
        last = (date.fromisoformat(args.start) if args.start else now.date()) + timedelta(days=args.days)
    except (ValueError, OverflowError):
        raise ScheduleError("Give the first day as YYYY-MM-DD.") from None
    found = []
    for s in store.list_schedules():
        if not active(s) or SCHEDULER.blocked(s):
            continue
        day = first
        while day < last:
            times = [m for m in schedule.runs_on(s["when"], day) if m > now]
            if times:
                found.append({"schedule": s["id"], "name": s["name"], "day": day.isoformat(), "count": len(times),
                              "times": [m.isoformat() for m in times[:SHOWN_TIMES]]})
            day += timedelta(days=1)
    found.sort(key=lambda entry: entry["times"][0])
    lines = [f"{datetime.fromisoformat(f['times'][0]):%a %-d %b %H:%M}  {f['name']}"
             + (f" ({f['count']} times that day)" if f["count"] > 1 else "") for f in found]
    return found, "\n".join(lines) or "Nothing is coming up."


def cmd_state(_args):
    runner.sync_timers()
    runner.refresh()
    found = summary.write()
    return found, json.dumps(found, ensure_ascii=False)


def cmd_options(args):
    """The agents, models, effort levels and permissions the form offers."""
    default = agents.default_id()
    found = {"default": default, "agents": []}
    for agent in agents.AGENTS.values():
        if not agent.installed():
            continue
        entry = {"id": agent.id, "name": agent.name, "models": [], "permissions": [], "error": ""}
        try:
            entry.update(agent.options(refresh=args.refresh))
        except AgentError as error:
            entry["error"] = str(error)
        found["agents"].append(entry)
    lines = []
    for agent in found["agents"]:
        lines.append(agent["name"] + (" (Omarchy default)" if agent["id"] == default else ""))
        lines += [f"  model {m['id'] or 'default':<28} effort {' '.join(m['efforts']) or '-'}" for m in agent["models"]]
        lines.append("  permission " + ", ".join(p["id"] or "default" for p in agent["permissions"]))
    return found, "\n".join(lines) or "No supported agent is installed."


def cmd_preview(args):
    """The next runs of a schedule that isn't saved yet, and what would stop it."""
    try:
        raw = json.load(sys.stdin)
        when = schedule.normalize_when(raw.get("when"))
    except (ValueError, AttributeError) as error:
        return {"error": str(error), "next": [], "problem": None}, str(error)
    coming = [m.isoformat() for m in schedule.next_runs(when, args.count)]
    problem = None
    folder = os.path.expanduser(str(raw.get("folder") or ""))
    try:
        problem = agents.resolve(str(raw.get("agent") or "")).problem(folder, str(raw.get("permission") or ""))
    except AgentError as error:
        problem = {"message": str(error), "fix": error.fix}
    error = "" if coming else "This never runs: no date matches the cron expression."
    return {"error": error, "next": coming, "problem": problem}, "\n".join(coming) or error


# ---- Running and continuing


def cmd_run(args):
    record = runner.run(args.id, manual=args.now)
    return record, f"{_status(record)} {record['message']}".strip()


def cmd_run_now(args):
    s = store.get_schedule(args.id)
    if approval.waits(s):
        how = "" if s["enabled"] else f" Turn it on first, or use: agent-scheduler approve {s['id']}"
        raise ScheduleError(f"“{s['name']}” is waiting for your approval.{how}")
    SCHEDULER.start_detached(["run", args.id, "--now"], f"Run {s['name']} now")
    return {"id": args.id}, f"Starting “{s['name']}”."


def cmd_follow(args):
    record = runner.follow(args.id)
    return record, _status(record)


def cmd_open(args):
    record = store.get_run(args.id)
    if not record["session"]:
        runner.refresh()
        record = store.get_run(args.id)
    if not record["session"]:
        raise ScheduleError("This run never started a thread, so there's nothing to open.")
    agent = agents.AGENTS.get(record["agent"])
    if not agent:
        raise AgentError(f"“{record['agent']}” isn't supported here.")
    # A separate copy may be cleaned up later; the folder is where it began.
    places = (record.get("cwd", ""), record["folder"], str(Path.home()))
    folder = next(p for p in places if p and os.path.isdir(p))
    if args.desktop and not args.print:
        agent.open_desktop(record, folder)
        return {"id": args.id}, "Opened."
    command = agent.resume_command(record, desktop=args.desktop)
    if args.print:
        return {"folder": folder, "command": command}, f"cd {_shell(folder)} && " + " ".join(map(_shell, command))
    _launch(command, folder)
    return {"id": args.id}, "Opened."


def cmd_fix(args):
    """Open the agent so you can settle something only you may: trust, a warning, a login."""
    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        raise ScheduleError(f"There is no folder at {folder}.")
    _launch(agents.resolve(args.agent).fix_command(args.what), folder)
    return {}, "Opened a terminal."


def _launch(command: list[str], folder: str) -> None:
    """Open a terminal with this command in it."""
    if launcher := paths.find("omarchy-launch-tui"):
        command = [launcher, "--app-id=org.omarchy.agent", *command]
    elif launcher := paths.find("xdg-terminal-exec"):
        command = [launcher, *command]
    else:
        raise ScheduleError("No terminal launcher found. Use “open --print” and run the command yourself.")
    environment = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    environment["PATH"] = paths.search_path()
    subprocess.Popen(command, cwd=folder, env=environment, start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def cmd_pick(args):
    try:
        found = dialogs.pick(args.folder, "Pick a folder" if args.folder else "Attach files", args.start)
    except Exception:  # no PyGObject, no portal: typing a path still works
        raise ScheduleError("The file picker isn't available. Type the path instead.") from None
    return found, "\n".join(found)


# ---- Setup


def cmd_logged_out(args):
    if args.value:
        if calling_agent():
            raise ScheduleError("Only a person can change this. Do it in the panel.")
        SCHEDULER.set_runs_logged_out(args.value == "on")
        summary.write()
    on = SCHEDULER.runs_logged_out()
    return {"loggedOut": on}, f"Runs while you're logged out: {'on' if on else 'off'}"


def cmd_doctor(_args):
    checks = [("systemd user timers", SCHEDULER.available(), "Log in through systemd, or start its user manager.")]
    default = agents.default_id()
    for agent in agents.AGENTS.values():
        checks.append((agent.name, agent.installed(), "Install it and sign in."))
    if default and default not in agents.AGENTS:
        checks.append((f"Omarchy's default agent ({default})", False, "Not supported yet. Pick an agent per schedule."))
    checks.append(("Notifications", bool(paths.find("omarchy-notification-send") or paths.find("notify-send")),
                   "Install libnotify."))
    checks.append(("The timers' command", paths.program().is_file(), f"Missing: {paths.program()}"))
    with store.lock():
        runner.sync_timers()
        checks += [(f"The timer of “{s['name']}”", False, reason)
                   for s in store.list_schedules() if (reason := SCHEDULER.blocked(s))]
    lines = [f"{'ok  ' if ok else 'FAIL'} {name}{'' if ok else ': ' + hint}" for name, ok, hint in checks]
    lines.append(f"     Runs while you're logged out: {'on' if SCHEDULER.runs_logged_out() else 'off'}")
    return [{"name": n, "ok": ok} for n, ok, _ in checks], "\n".join(lines)


def cmd_uninstall(_args):
    with store.lock():
        SCHEDULER.sync([])
        summary.write(timers=False)
    left = _left(*SCHEDULER.not_ours())
    return {"left": left}, (f"Removed the timers. Your schedules are still in {paths.config()} and past runs in {paths.state()}. "
                f"Delete those folders if you don't want them.{left}")


# ---- Arguments


def _positive(text: str) -> int:
    value = int(text)
    if not 1 <= value <= 1000:
        raise argparse.ArgumentTypeError("use a number from 1 to 1000")
    return value


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="agent-scheduler", description="Start AI agent threads on a schedule.")
    top.add_argument("--version", action="version", version=f"agent-scheduler {__version__}")
    commands = top.add_subparsers(dest="command", required=True, metavar="command")

    def command(name, handler, text=None, *arguments):
        sub = commands.add_parser(name, description=text, **({"help": text} if text else {}))
        sub.add_argument("--json", action="store_true", help="answer in JSON")
        sub.set_defaults(handler=handler)
        for flags, options in arguments:
            sub.add_argument(*flags, **options)
        return sub

    def arg(*flags, **options):
        return flags, options

    schedule_id = arg("id", help="the schedule's id, from “list”")
    run_id = arg("id", help="the run's id, from “runs”")
    fields = (
        arg("--folder", help="project folder the threads appear under (default: this one)"),
        arg("--days", help="daily, weekdays, weekend, or names like mon,wed,fri (default: daily)"),
        arg("--at", action="append", metavar="HH:MM", help="time of day, more than once for several"),
        arg("--cron", help="a cron expression instead of --days and --at, like “0 9 * * 1-5”"),
        arg("--prompt", help="what the agent should do"),
        arg("--prompt-file", metavar="PATH", help="read the prompt from a file, or - for standard input"),
        arg("--file", action="append", metavar="PATH", help="attach a file, more than once for several"),
        arg("--agent", help="default, or an agent from “options”"),
        arg("--model", help="a model from “options”"),
        arg("--effort", help="a reasoning effort from “options”"),
        arg("--permission", help="a permission mode from “options” (default: auto)"),
        arg("--missed", choices=store.CHOICES["missed"], help="after the computer was off: run late, or skip"),
        arg("--overlap", choices=store.CHOICES["overlap"], help="when the previous run is still working"),
        arg("--workspace", choices=store.CHOICES["workspace"], help="work in the folder, or in a separate git copy"),
    )
    command("add", cmd_add, "Add a schedule", arg("--name", required=True), *fields)
    command("edit", cmd_edit, "Change a schedule", schedule_id, arg("--name"), *fields)
    command("list", cmd_list, "List the schedules")
    command("show", cmd_show, "Show one schedule in full", schedule_id)
    command("pause", cmd_pause, "Stop a schedule without removing it", schedule_id)
    command("resume", cmd_resume, "Turn a paused schedule on again", schedule_id)
    command("approve", cmd_approve, "Show a schedule that runs without asking, for you to approve", schedule_id,
            arg("--seen", help=argparse.SUPPRESS))  # the app of 0.2.0 sends it
    command("remove", cmd_remove, "Remove a schedule", schedule_id)
    command("run-now", cmd_run_now, "Start a run right now", schedule_id)
    command("runs", cmd_runs, "List past and current runs", arg("id", nargs="?", help="only this schedule's"),
            arg("--limit", type=int, default=20))
    command("thread", cmd_thread, "Read a run's conversation", run_id, arg("--limit", type=_positive, default=500))
    command("search", cmd_search, "Find runs by name, folder or what was said", arg("text"))
    command("upcoming", cmd_upcoming, "List the coming runs, day by day",
            arg("--start", default="", metavar="YYYY-MM-DD", help="first day (default: today)"),
            arg("--days", type=_positive, default=7))
    command("open", cmd_open, "Open a run's thread to continue it", run_id,
            arg("--desktop", action="store_true", help="in the agent's desktop app instead of a terminal"),
            arg("--print", action="store_true", help="only print the command"))
    command("options", cmd_options, "List agents, models, effort levels and permissions",
            arg("--refresh", action="store_true", help="ask the agents again"))
    command("fix", cmd_fix, "Open the agent to trust a folder, accept a warning or sign in",
            arg("what", choices=("trust", "bypass", "login")), arg("folder", nargs="?", default="."),
            arg("--agent", default="default"))
    command("logged-out", cmd_logged_out, "Show or set whether schedules run while you're logged out",
            arg("value", nargs="?", choices=("on", "off")))
    command("doctor", cmd_doctor, "Check that everything needed is here")
    command("uninstall", cmd_uninstall, "Remove the timers, before removing the plugin")
    # For the timers and the panel.
    command("run", cmd_run, None, schedule_id, arg("--now", action="store_true"))
    command("follow", cmd_follow, None, run_id)
    command("save", cmd_save, None)
    command("state", cmd_state, None)
    command("preview", cmd_preview, None, arg("--count", type=int, default=3))
    command("pick", cmd_pick, None, arg("--folder", action="store_true"), arg("--start", default=""))
    return top


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        value, text = args.handler(args)
    except PROBLEMS as error:
        if args.json:
            print(json.dumps({"error": str(error)}, ensure_ascii=False))
        else:
            print(f"agent-scheduler: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    print(json.dumps(value, ensure_ascii=False) if args.json else text)
    return 0
