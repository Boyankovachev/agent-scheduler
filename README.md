# Agent Scheduler

**Start AI agent threads on a schedule, and carry on with them whenever you like.** Built for [Omarchy](https://omarchy.org) first.

![The panel: schedules and past runs on the left, the form for editing one on the right](preview.png)

## Why

Some prompts are worth running every day: review what changed yesterday, check for outdated dependencies, sort the notes from last week. You could type them each morning. Or you could find the answer waiting for you.

Agent Scheduler starts a **real thread** in the project folder you choose, at the times you choose. It isn't a log file or a one-off answer: open it, ask a follow-up, and it still knows everything it just did.

- **No app has to be open.** Your system starts the runs, even while you're logged out if you want.
- **As simple or as precise as you like.** Weekdays at 09:00, three times a day, or a cron expression. You see the next runs as you type.
- **You decide how each one works.** Its files, model, effort and permissions, all read live from your agent.
- **It tells you.** You get a notification when a thread finishes, fails, or needs you.

It works with [Claude Code](https://claude.com/claude-code) today. Other agents are [on the list](#to-do).

## Install

```bash
omarchy plugin add https://github.com/Boyankovachev/agent-scheduler --enable
```

A calendar icon appears in your bar. You need Omarchy 4.6 or newer, with Claude Code installed and signed in. Everything else (Python and systemd) is already there.

## Your first schedule

1. Click the calendar icon, then **New schedule**.
2. Give it a name, a project folder, a time and a prompt.
3. Press **Add schedule**.

That's it. To see it work without waiting, point at the schedule and press ▶.

The first time you use a folder, Claude may not trust it yet. The form tells you, and has a button that opens Claude so you can.

## Carry on with a thread

Open **Runs** and pick one. The buttons open it in your terminal or in the Claude desktop app. It's also in Claude's own list: run `claude --resume` in that folder.

The desktop app shows a thread in its sidebar, under its folder, once you've opened it there. A thread that is still working or waiting for your answer opens only in the terminal.

## The desktop app

The panel is for quick things. For more room there is an app, a full window on the same schedules:

![The app: runs grouped by day on the left, the conversation of one of them on the right](app/preview.png)

- **Read** what an agent did without opening the thread.
- **Search** every scheduled conversation, and filter by folder, status, schedule or model.
- **Look ahead** in a calendar with past and coming runs side by side.
- **Change** one schedule in a big form, or several at once.

It's optional and already comes with the plugin. This builds it and puts **Agent Scheduler** in your app launcher:

```bash
~/.config/omarchy/plugins/boyankovachev.agent-scheduler/app/bin/install
```

Run it again after updating the plugin, so both are the same version. Press `?` in the app for its shortcuts, or [read about them here](app/README.md).

## Let Claude schedule things for you

The repo has a skill that teaches Claude to use your scheduler. It isn't installed unless you do so:

```bash
mkdir -p ~/.claude/skills && ln -s ~/.config/omarchy/plugins/boyankovachev.agent-scheduler/skills/agent-scheduler ~/.claude/skills/
```

Then, in any Claude Code thread:

> Schedule this for every weekday at 9.

You get a notification for everything an agent adds or changes.

## Schedules that may do anything

A schedule with *Bypass permissions* does whatever its prompt says while nobody is watching. So it stays off until you approve it, whoever added it, you included:

- A window shows its name, times, folder, files and whole prompt, and asks you. Panel, app and commands all lead to that window.
- Your approval is for exactly what the window showed. After any change to the schedule, or after turning it off and on again, you're asked again. Attached files are given to each run as they are at that moment, so changing what's in them doesn't ask again.
- Approvals are kept apart from the schedules, and are checked again each time a run starts.
- It also counts when a schedule follows Claude settings that bypass permissions, yours, the folder's or the system's.

This is there to make sure you know, and it isn't a lock. A program that already runs as you, and sets out to get around it, could forge an approval. It could also start Claude without Agent Scheduler.

## Good to know

**What if my computer is off or asleep?**
Nothing can run then. A missed run starts once when the computer is back, or is skipped if you choose that under *Advanced*.

**Can it run while I'm logged out?**
Yes, if you turn on *Run while I'm logged out* in the panel. This part is new and hasn't been tested much yet, so check it once before you rely on it.

**What if the previous run is still going?**
The new one is skipped, and you can see that under *Runs*. You can change this under *Advanced* too. A thread that is waiting for you doesn't count, so one unanswered question never blocks tomorrow's run.

**What does it cost?**
The scheduler is free. Each run uses your Claude plan or API credit just like a thread you start yourself, so a big prompt every hour adds up.

**Which permissions should I pick?**
Start with *Auto*: Claude works on its own and checks risky steps first. Pick *Plan only* for reviews that should never change anything. *Bypass permissions* lets it do anything while nobody is watching, so keep that for folders where nothing can go wrong.

**What happens when Claude needs permission?**
The thread waits, and you get a notification that opens it.

**Can it run once, on one date?**
Not yet. Every schedule repeats until you turn it off.

**Can I use it from the terminal?**
Yes. Everything the panel does is one command away:

```bash
~/.config/omarchy/plugins/boyankovachev.agent-scheduler/bin/agent-scheduler --help
```

**What does it put on my computer?**

| Where | What |
|---|---|
| `~/.config/agent-scheduler/` | Your schedules |
| `~/.local/state/agent-scheduler/` | The last 200 runs, with their copies of attached files, and your approvals |
| `~/.cache/agent-scheduler/` | The list of models |
| `~/.cache/agent-scheduler-app/` | The desktop app's build, if you install it. Removing the app deletes this folder |
| `~/.config/systemd/user/agent-scheduler*` | One timer per schedule |
| `~/.local/` | The desktop app, if you install it: the program, its launcher, icon and license, and a list of those files |

It never replaces or removes a file it didn't make, even one with the same name. It tells you about it instead.

It sends nothing anywhere itself. Only your agent goes online.

## Remove it

If you installed the desktop app, remove that first:

```bash
~/.config/omarchy/plugins/boyankovachev.agent-scheduler/app/bin/install --remove
```

Then the plugin:

```bash
~/.config/omarchy/plugins/boyankovachev.agent-scheduler/bin/agent-scheduler uninstall
```

```bash
omarchy plugin remove boyankovachev.agent-scheduler
```

The first of these two removes the timers, so don't swap them. Your schedules and threads stay, so installing it again picks up where you left off. For a clean slate, delete the first three folders above as well.

## To-do

- [ ] More agents: Codex, OpenCode, Pi, Grok and Antigravity
- [ ] Runs that happen once, on a date
- [ ] An MCP server, for apps that can't run commands
- [ ] macOS and Windows
- [ ] More languages

## Contributing

Ideas, bug reports and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) explains how the project fits together and how to add an agent.

[MIT](LICENSE) licensed. Not affiliated with Anthropic or Omarchy.
