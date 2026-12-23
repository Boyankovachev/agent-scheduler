# Contributing

Thanks for having a look. Small fixes can go straight to a pull request. For anything bigger, open an issue first, so nobody builds something that doesn't fit.

## How changes get in

1. Fork the repo and make a branch.
2. Make your change, with a test if it changes what the program does.
3. Open a pull request. The checks have to pass, and [@Boyankovachev](https://github.com/Boyankovachev) reviews every one.

Commit messages and pull request titles follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/), like `fix: skip a run when the folder is gone`.

## Run it from your copy

```bash
git clone https://github.com/YOU/agent-scheduler
cd agent-scheduler
ln -s "$PWD" ~/.config/omarchy/plugins/boyankovachev.agent-scheduler
omarchy bar put boyankovachev.agent-scheduler --section right
```

After changing QML, run `omarchy restart shell`: the shell doesn't notice changes behind a link.

```bash
python -m unittest        # no agent, timer or notification is real, so this is free and safe
python tools/check        # the plugin's files and texts
tools/look /tmp/look      # pictures of every view, off-screen, with made-up schedules
tools/look /tmp/look catppuccin-latte
```

The plugin has nothing to install or build: Python's standard library and QML only. Please keep it that way.

The desktop app in `app/` is C++ and Qt Quick:

```bash
app/bin/build
app/bin/test              # drives the real window without showing it
AGENT_SCHEDULER_COMMAND=app/tests/fake-engine app/build/agent-scheduler-app   # with made-up schedules
```

## How it fits together

```
Panel (QML) ──JSON──> bin/agent-scheduler (Python) ──> systemd user timers
                                                          │ at the set time
Agent thread <──────── own systemd scope <──── agent-scheduler run ID
```

| Path | What it does |
|---|---|
| `agent_scheduler/schedule.py` | When things run. Simple schedules and cron both become the same rules |
| `agent_scheduler/runner.py` | One run, from checks to notification |
| `agent_scheduler/approval.py` | Whether you approved a schedule that may do anything, and the window that asks |
| `agent_scheduler/agents/` | One file per agent |
| `agent_scheduler/schedulers/` | One file per system: systemd for now |
| `agent_scheduler/store.py` | Schedules and runs, as JSON files |
| `agent_scheduler/cli.py` | The commands, for people, agents and the panel |
| `Panel.qml`, `ui/` | The bar icon and the panel. They work nothing out about dates themselves |
| `i18n/en.json` | Every text in the panel |
| `app/` | The desktop app. Like the panel, it only asks `bin/agent-scheduler`, and decides nothing about dates, permissions or agents |
| `skills/agent-scheduler/` | Teaches agents to use the commands |

Some decisions that look odd until you know why:

- **`claude --bg`, not `claude -p`.** Threads started with `-p` are hidden from Claude's resume list.
- **Each launch gets its own systemd scope.** Claude's background service lives as long as whatever started it. Inside our service, systemd would stop every thread with it.
- **`bgIsolation: none`.** Background threads otherwise move to a git worktree and are listed under that, not under the project.
- **Attached files are allowed with a `Read(...)` rule, not `--add-dir`.** That needs the folder to be trusted, and loads Claude settings from it.
- **Conversations are read from Claude's own files.** Claude has no command for it, and the format isn't documented. Only `thread` and `search` depend on it: anything unfamiliar is stepped over, and running and opening threads never needs it.
- **We never accept anything for the user.** Trusting a folder, Claude's bypass warning and signing in all open the agent itself.
- **Approval never depends on who is calling.** Agents mark their commands with `CLAUDECODE`, but they can leave it out. So everyone gets the same window, systemd starts it outside the caller's environment, and no setting replaces the programs behind it. Tests replace `approval.ask` inside Python instead.
- **Names and prompts are untrusted text.** In the panel they go through `PlainText`, and to programs as separate arguments, never through a shell.

## Add a language

Copy `i18n/en.json` to your language's code, such as `i18n/da.json`, and translate the values. Leave out what you're unsure of: it falls back to English. The app has its own texts in `app/src/i18n/en.json`; list a new file there in `app/src/resources.qrc` too.

## Add an agent

Subclass `Agent` from `agents/base.py`, and add it to `AGENTS` in `agents/__init__.py`. `agents/claude.py` is the example. An agent fits when a thread started without a window can be found again and continued by the user.

These notes come from each project's documentation and source in December 2026. **They haven't been tried out**, so check them against the version you have.

<details>
<summary><b>Codex</b></summary>

- Start: `codex exec -C DIR --json "PROMPT"`. The first event has the thread's ID. Outside a git repo it needs `--skip-git-repo-check`.
- Continue: `codex resume ID`. These threads are hidden from the default resume list. Starting them through `codex app-server` (`thread/start`, `turn/start`) probably avoids that, and allows a title (`thread/name/set`).
- Models: `codex app-server`, then `model/list`, with the effort levels per model.
- Options: `-m MODEL`, `-c model_reasoning_effort="high"`, `-s read-only|workspace-write|danger-full-access`, `-i IMAGE`.

</details>

<details>
<summary><b>OpenCode</b></summary>

- Start: `opencode run --title NAME -m PROVIDER/MODEL#VARIANT -f FILE "PROMPT"`, in the project folder.
- Continue: `opencode --session ID`.
- Models: `opencode models`.
- Permissions: `--auto`, or `--agent plan`.

</details>

<details>
<summary><b>Pi</b></summary>

- Start: `pi -p --session-id ID --name NAME --model PROVIDER/ID --thinking LEVEL @FILE "PROMPT"`.
- Continue: `pi --session ID`.
- Models: `pi --mode rpc --no-session`, then `get_available_models`.
- Pi never asks for permission. `--tools` limits what it can do.

</details>

<details>
<summary><b>Grok</b></summary>

- Start: `grok --prompt-file FILE -s UUID --cwd DIR -m MODEL --effort LEVEL --permission-mode MODE`. It ignores standard input.
- Continue: `grok --resume ID`.
- Models: `grok models`.

</details>

<details>
<summary><b>Antigravity</b></summary>

- Start: `agy -p "PROMPT" --output-format json --model MODEL --effort LEVEL --mode accept-edits|auto|plan`. Always set `--print-timeout`.
- Continue: `agy --conversation ID`, from the `conversation_id` in the output.
- Models: `agy models`.

</details>

## Add a system

Write a class with the same methods as `schedulers/systemd.py`, and choose it in `schedulers/__init__.py`. The commands work without the panel, which is Omarchy only.
