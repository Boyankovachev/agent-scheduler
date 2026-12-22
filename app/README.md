# The desktop app

A full window on the schedules of the [plugin](../README.md). The plugin does the work, so everything still runs while the app is closed.

![The app: runs grouped by day on the left, the conversation of one of them on the right](preview.png)

![The calendar: a week with finished runs and coming ones](calendar.png)

[How to install it](../README.md#the-desktop-app) is in the main README.

## Shortcuts

| Keys | What they do |
|---|---|
| `1` `2` `3` | Runs, calendar, schedules |
| `/` | Search |
| `↑` `↓` or `J` `K` | Move |
| `Return` | Open the thread in a terminal, or edit the schedule |
| `C` | Open the thread in the Claude app |
| `R` | Run now |
| `E` `N` | Edit the schedule, add one |
| `S` | Turn on or off |
| `X` `A` | Mark one, mark all |
| `Delete` | Delete, after asking |
| `←` `→` `T` | Other weeks, this week |
| `Ctrl+S` | Save the schedule |
| `Esc` | Back |
| `?` | Show the shortcuts |
| `Q` | Quit |

## Good to know

**Which threads does it show?** Only those your schedules started, never your other ones. It goes back 200 runs, which is what the plugin keeps.

**Does it go online?** No. It never loads images from a conversation either; they show up as links.

**Why can't I open some threads in the Claude app?** A thread that is still working, or waiting for your answer, would be cut off by that. Open it in a terminal instead.
