"""The commands, and what they do to the timers."""

import json
import os
import unittest
from datetime import date, timedelta
from unittest import mock

from tests.support import Sandbox
from agent_scheduler.schedulers import systemd

BY_AGENT = {"CLAUDECODE": "1"}


def no_space():
    raise OSError("No space left on device")


class Commands(Sandbox):
    def units(self):
        folder = self.home / ".config/systemd/user"
        return {p.name: p.read_text() for p in folder.glob("agent-scheduler*")} if folder.is_dir() else {}

    def notes(self):
        return [" ".join(call) for call in self.log("omarchy-notification-send")]

    def test_add_sets_a_timer(self):
        saved = self.add("--at", "17:30", "--missed", "skip")
        self.assertEqual(saved["id"], "morning-review")
        self.assertEqual(saved["folder"], str(self.project))
        timer = self.units()["agent-scheduler-morning-review.timer"]
        self.assertIn("OnCalendar=Mon,Tue,Wed,Thu,Fri *-*-* 09:00:00\n", timer)
        self.assertIn("OnCalendar=Mon,Tue,Wed,Thu,Fri *-*-* 17:30:00\n", timer)
        self.assertIn("Persistent=false\n", timer)
        self.assertIn("Unit=agent-scheduler@morning-review.service\n", timer)
        self.assertIn(["--user", "enable", "--now", "agent-scheduler-morning-review.timer"], self.log("systemctl"))
        self.assertEqual(self.notes(), [])
        self.assertEqual((saved["added_by"], saved["needs_approval"]), ("", False))

    def test_new_timers_do_not_catch_up(self):
        self.add()
        self.assertTrue((self.home / ".local/share/systemd/timers/stamp-agent-scheduler-morning-review.timer").exists())

    def test_same_names_get_their_own_ids(self):
        self.assertEqual([self.add()["id"], self.add()["id"]], ["morning-review", "morning-review-2"])
        named = self.tool("add", "--name", "Сутрешен преглед", "--cron", "0 9 * * *", "--prompt", "x")
        self.assertEqual((named["id"], named["name"]), ("schedule", "Сутрешен преглед"))

    def test_names_cannot_break_the_unit(self):
        self.tool("add", "--name", "x\n[Service]\nExecStart=/bin/evil %h", "--at", "9:00", "--prompt", "x")
        timer = next(text for name, text in self.units().items() if name.endswith(".timer"))
        self.assertEqual([line for line in timer.splitlines() if line.startswith("ExecStart")], [])
        self.assertIn("%%h", timer)

    def test_edit_pause_resume_remove(self):
        saved = self.add()
        self.assertEqual(self.tool("edit", saved["id"], "--cron", "0 7 * * 1")["prompt"], "Look around")
        self.assertIn("Mon *-*-* 07:00:00", self.units()["agent-scheduler-morning-review.timer"])
        self.tool("pause", saved["id"])
        self.assertEqual(self.units(), {})
        self.assertIn(["--user", "disable", "--now", "agent-scheduler-morning-review.timer"], self.log("systemctl"))
        self.tool("resume", saved["id"])
        self.assertEqual(len(self.units()), 2)
        self.tool("remove", saved["id"])
        self.assertEqual((self.units(), self.tool("list")), ({}, []))
        self.assertIn("no schedule", self.tool("show", saved["id"], ok=False)["error"])

    def test_edit_changes_only_what_you_name(self):
        saved = self.add()
        when = self.tool("edit", saved["id"], "--at", "08:30")["when"]
        self.assertEqual(when, {"type": "simple", "days": [1, 2, 3, 4, 5], "times": ["08:30"]})
        when = self.tool("edit", saved["id"], "--days", "mon")["when"]
        self.assertEqual(when, {"type": "simple", "days": [1], "times": ["08:30"]})

    def form(self, saved, **changes):
        """What the panel sends: what the form shows, and nothing else."""
        hidden = ("enabled", "approved", "needs_approval", "added_by", "created", "updated")
        return self.tool("save", stdin=json.dumps({**{k: v for k, v in saved.items() if k not in hidden}, **changes}))

    def test_saving_the_form_leaves_a_paused_schedule_paused(self):
        saved = self.add(**BY_AGENT)
        self.tool("pause", saved["id"])
        after = self.form(saved, name="Renamed")
        self.assertEqual((after["name"], after["enabled"], after["added_by"]), ("Renamed", False, "Claude Code"))
        self.assertEqual(self.units(), {})
        no_days = {"type": "simple", "days": [], "times": ["09:00"]}
        self.assertIn("day", self.tool("save", stdin=json.dumps({**saved, "when": no_days}), ok=False)["error"])

    def test_saving_the_form_is_not_approval(self):
        saved = self.add("--permission", "bypassPermissions", **BY_AGENT)
        self.assertTrue(self.form(saved, name="Renamed")["needs_approval"])
        self.assertEqual(self.units(), {})
        self.assertFalse(self.form(saved, permission="auto")["needs_approval"])
        self.assertEqual(len(self.units()), 2)

    def test_an_agent_cannot_turn_a_bypass_schedule_back_on(self):
        saved = self.add("--permission", "bypassPermissions")
        self.tool("pause", saved["id"])
        self.assertTrue(self.tool("resume", saved["id"], **BY_AGENT)["needs_approval"])
        self.assertEqual(self.units(), {})

    def test_an_unclear_agent_still_needs_approval(self):
        self.assertTrue(self.add("--agent", "", "--permission", "bypassPermissions", **BY_AGENT)["needs_approval"])
        for default in ("codex", ""):
            saved = self.add("--permission", "bypassPermissions", **BY_AGENT, FAKE_DEFAULT=default)
            self.assertTrue(saved["needs_approval"])

    def test_approval_cannot_be_claimed(self):
        saved = self.add("--permission", "bypassPermissions", **BY_AGENT)
        claim = json.dumps({**saved, "approved": True, "needs_approval": False})
        self.assertTrue(self.tool("save", stdin=claim, **BY_AGENT)["needs_approval"])

    def test_you_are_told_what_an_agent_does(self):
        saved = self.add()
        for command in ("pause", "resume", "remove"):
            self.tool(command, saved["id"], **BY_AGENT)
        self.assertEqual([note.split("Claude Code ")[1].split(" a ")[0] for note in self.notes()],
                         ["paused", "turned on", "removed"])

    def test_a_timer_systemd_refused_is_tried_again(self):
        saved = self.add()
        self.tool("pause", saved["id"])
        (self.fake / "refuse-systemctl").touch()
        self.assertIn("systemd", self.tool("resume", saved["id"], ok=False)["error"])
        (self.fake / "refuse-systemctl").unlink()
        before = len(self.log("systemctl"))
        self.tool("state")
        self.assertIn(["--user", "enable", "--now", "agent-scheduler-morning-review.timer"], self.log("systemctl")[before:])
        self.assertEqual(len(self.units()), 2)

    def test_units_we_did_not_write_are_left_alone(self):
        folder = self.home / ".config/systemd/user"
        folder.mkdir(parents=True)
        (self.home / "dotfile").write_text("# Mine\n")
        (folder / "agent-scheduler-mine.timer").write_text("# Mine\n")
        (folder / "agent-scheduler-linked.timer").symlink_to(self.home / "dotfile")
        before = self.units()
        saved = self.add()
        # Someone's own timer, that began as a copy of ours.
        copied = self.units()["agent-scheduler-morning-review.timer"]
        (folder / "agent-scheduler-copy.timer").write_text(copied)
        before["agent-scheduler-copy.timer"] = copied
        self.tool("remove", saved["id"])
        self.tool("uninstall")
        self.assertEqual(self.units(), before)
        self.assertNotIn("mine", json.dumps(self.log("systemctl")))
        self.assertNotIn("linked", json.dumps(self.log("systemctl")))

    def test_a_name_that_is_taken_is_not_overwritten(self):
        folder = self.home / ".config/systemd/user"
        folder.mkdir(parents=True)
        (self.home / "dotfile").write_text("# Mine\n")
        for name in ("agent-scheduler-morning-review.timer", "agent-scheduler@.service"):
            for link in (False, True):
                with self.subTest(name, link=link):
                    unit = folder / name
                    if link:
                        unit.symlink_to(self.home / "dotfile")
                    else:
                        unit.write_text("# Mine\n")
                    before = self.units()
                    self.assertIn(str(unit), self.add(ok=False)["error"])
                    self.assertEqual((self.units(), self.tool("list")), (before, []))
                    self.assertEqual((self.home / "dotfile").read_text(), "# Mine\n")
                    unit.unlink()

    def linked(self, saved):
        """Move a schedule's timer elsewhere and link to it, as people do with their dotfiles."""
        unit = self.home / f".config/systemd/user/agent-scheduler-{saved['id']}.timer"
        unit.rename(self.home / "dotfile")
        unit.symlink_to(self.home / "dotfile")
        return unit

    def test_a_paused_schedule_does_not_run_even_if_its_timer_stays(self):
        first = self.add()
        self.add()
        unit = self.linked(first)
        self.assertIn(f"disable --now {unit.name}", self.tool("pause", first["id"])["left"])
        self.assertTrue(unit.is_symlink())
        self.assertIn("turned off", self.tool("run", first["id"], ok=False)["error"])
        self.assertEqual(self.launched(), [])
        # Nor is it put on hold, when it would now run without asking.
        path = self.home / f".config/agent-scheduler/schedules/{first['id']}.json"
        saved = json.loads(path.read_text())
        path.write_text(json.dumps({**saved, "permission": "bypassPermissions", "approved": False}))
        self.assertIn("turned off", self.tool("run", first["id"], ok=False)["error"])
        self.assertEqual((self.tool("show", first["id"])["needs_approval"], self.notes()), (False, []))
        path.write_text(json.dumps(saved))
        self.tool("run", first["id"], "--now")
        self.assertEqual(len(self.launched()), 1)

    def test_a_taken_name_only_stops_the_schedule_that_needs_it(self):
        first, second = self.add(), self.add()
        unit = self.linked(first)
        self.tool("edit", first["id"], "--prompt", "Look elsewhere")  # the linked timer still says the same
        self.assertEqual(self.shown(), {first["id"]: True, second["id"]: True})
        self.assertIn(str(unit), self.tool("edit", first["id"], "--at", "17:00", ok=False)["error"])
        self.assertEqual(self.tool("show", first["id"])["when"], first["when"])
        unit.write_text("# Mine\n")
        self.tool("state")
        self.assertEqual(self.shown(), {first["id"]: False, second["id"]: True})
        self.assertEqual({f["schedule"] for f in self.tool("upcoming")}, {second["id"]})
        refused = self.tool("run", first["id"])
        self.assertEqual((refused["status"], self.launched()), ("failed", []))
        self.assertIn(str(unit), refused["message"])
        self.assertEqual(len(self.notes()), 1)
        self.tool("edit", second["id"], "--at", "17:00")
        self.assertIn("17:00:00", self.units()["agent-scheduler-morning-review-2.timer"])
        self.tool("state")
        self.assertEqual([c["name"] for c in self.tool("doctor") if not c["ok"] and "timer" in c["name"]],
                         ["The timer of “Morning review”"])
        self.tool("pause", second["id"])
        self.assertNotIn("agent-scheduler-morning-review-2.timer", self.units())
        self.assertIn("agent-scheduler@.service", self.units())
        self.assertIn(str(unit), self.tool("remove", first["id"])["left"])
        self.assertTrue(unit.is_symlink())
        self.assertEqual(self.tool("remove", second["id"])["left"], "")

    def shown(self):
        """Which schedules the panel shows a next run for."""
        found = json.loads((self.home / ".local/state/agent-scheduler/summary.json").read_text())
        self.assertTrue(all(bool(s["next"]) != bool(s["blocked"]) for s in found["schedules"]))
        return {s["id"]: bool(s["next"]) for s in found["schedules"]}

    def test_a_refused_resume_stays_paused(self):
        saved = self.add()
        self.tool("pause", saved["id"])
        (self.home / ".config/systemd/user/agent-scheduler@.service").write_text("# Mine\n")
        self.assertIn("@.service", self.tool("resume", saved["id"], ok=False)["error"])
        self.assertFalse(self.tool("show", saved["id"])["enabled"])

    def test_a_linked_timer_gets_its_service_back(self):
        self.linked(self.add())
        self.tool("uninstall")
        self.assertNotIn("agent-scheduler@.service", self.units())
        self.tool("state")
        self.assertIn("agent-scheduler@.service", self.units())

    def test_someone_elses_service_survives_systemd_failing(self):
        service = self.home / ".config/systemd/user/agent-scheduler@.service"
        saved = self.add()
        service.write_text("# Mine\n")
        (self.fake / "refuse-systemctl").write_text("daemon-reload")
        self.tool("pause", saved["id"], ok=False)
        self.assertEqual(service.read_text(), "# Mine\n")

    def test_timers_stop_while_their_service_is_someone_elses(self):
        saved = self.add()
        service = self.home / ".config/systemd/user/agent-scheduler@.service"
        service.write_text("# Mine\n")
        self.tool("state")
        self.assertEqual(self.units(), {service.name: "# Mine\n"})
        self.assertEqual(self.shown(), {saved["id"]: False})
        service.unlink()
        self.tool("state")
        self.assertEqual((len(self.units()), self.shown()), (2, {saved["id"]: True}))

    def test_one_damaged_schedule_does_not_stop_the_others(self):
        good, bad = self.add(), self.add()
        path = self.home / f".config/agent-scheduler/schedules/{bad['id']}.json"
        path.write_text(json.dumps({**bad, "when": {"type": "cron", "cron": "bad"}}))
        self.assertEqual({s["id"]: bool(s["next"]) for s in self.tool("list")}, {good["id"]: True, bad["id"]: False})
        self.assertEqual(self.tool("run", good["id"])["status"], "running")
        self.assertIn("follow", json.dumps(self.log("systemd-run")))

    def read_only(self, name):
        folder = self.home / name
        folder.chmod(0o500)
        self.addCleanup(folder.chmod, 0o700)
        return folder

    def started_again(self, before):
        """Whether the next look at the panel turns the timer back on."""
        self.tool("state")
        return ["--user", "enable", "--now", "agent-scheduler-morning-review.timer"] in self.log("systemctl")[before:]

    @unittest.skipIf(os.getuid() == 0, "root can write anywhere")
    def test_a_removal_that_stops_halfway_is_settled_later(self):
        self.add()
        units = self.read_only(".config/systemd/user")
        self.assertIn("couldn't be changed", self.tool("uninstall", ok=False)["error"])
        units.chmod(0o700)
        self.assertTrue(self.started_again(len(self.log("systemctl"))))

    def test_an_edit_that_is_killed_is_settled_later(self):
        saved = self.add()
        for change in (["--at", "17:00"], ["--prompt", "Look elsewhere"]):
            with self.subTest(change):
                (self.fake / "kill-systemctl").write_text("stop")
                self.assertRaises(ValueError, self.tool, "edit", saved["id"], *change, ok=None)
                (self.fake / "kill-systemctl").unlink()
                self.assertTrue(self.started_again(len(self.log("systemctl"))))

    @unittest.skipIf(os.getuid() == 0, "root can write anywhere")
    def test_stamps_that_cannot_be_removed(self):
        saved = self.add()
        self.read_only(".local/share/systemd/timers")
        self.tool("edit", saved["id"], "--at", "17:00")
        (self.fake / "refuse-systemctl").touch()
        self.assertIn("systemd", self.tool("edit", saved["id"], "--at", "18:00", ok=False)["error"])
        (self.fake / "refuse-systemctl").unlink()
        self.assertTrue(self.started_again(len(self.log("systemctl"))))

    def test_a_failed_write_is_tried_again(self):
        saved = self.add()
        self.tool("pause", saved["id"])
        schedules = [{**saved, "enabled": True}]
        write = systemd._write
        with mock.patch.object(systemd, "_write", lambda path, text: write(path, text) if path.suffix == ".timer" else no_space()):
            self.assertRaises(systemd.SchedulerError, systemd.Systemd().sync, schedules)
        self.assertEqual(self.units(), {})
        before = len(self.log("systemctl"))
        systemd.Systemd().sync(schedules)
        self.assertIn(["--user", "enable", "--now", "agent-scheduler-morning-review.timer"], self.log("systemctl")[before:])

    def test_an_interrupted_start_is_tried_again(self):
        saved = self.add()
        self.tool("pause", saved["id"])
        with mock.patch.object(systemd.Systemd, "_start", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, systemd.Systemd().sync, [{**saved, "enabled": True}])
        self.assertEqual(self.units(), {})

    def test_a_linked_timer_systemd_refused_is_tried_again(self):
        saved = self.add()
        unit = self.linked(saved)
        (self.fake / "refuse-systemctl").touch()
        self.tool("edit", saved["id"], "--prompt", "Look elsewhere", ok=False)
        (self.fake / "refuse-systemctl").unlink()
        before = len(self.log("systemctl"))
        self.tool("state")
        self.assertIn(["--user", "enable", "--now", unit.name], self.log("systemctl")[before:])
        self.assertTrue(unit.is_symlink())

    def test_uninstall_says_what_it_leaves(self):
        self.add()
        service = self.home / ".config/systemd/user/agent-scheduler@.service"
        service.write_text("# Mine\n")
        self.assertIn(str(service), self.tool("uninstall")["left"])
        self.assertEqual(list(self.units()), [service.name])

    def test_a_stamp_is_not_written_through_a_link(self):
        stamp = self.home / ".local/share/systemd/timers/stamp-agent-scheduler-morning-review.timer"
        stamp.parent.mkdir(parents=True)
        stamp.symlink_to(self.home / "elsewhere")
        self.add()
        self.assertFalse((self.home / "elsewhere").exists())

    def test_nothing_is_touched_when_nothing_changed(self):
        self.add()
        before = len(self.log("systemctl"))
        self.tool("state")
        self.assertEqual(len(self.log("systemctl")), before)

    def test_mistakes(self):
        for arguments, said in (
            (["--name", "x", "--at", "9:00"], "Write a prompt"),
            (["--name", "x", "--prompt", "x"], "days and times"),
            (["--name", "x", "--prompt", "x", "--at", "25:00"], "isn't a time"),
            (["--name", "x", "--prompt", "x", "--cron", "0 9 30 2 *"], "never runs"),
            (["--name", "x", "--prompt", "x", "--cron", "0 9 * * *", "--at", "9:00"], "Use either"),
            (["--name", "x", "--prompt", "x", "--at", "9:00", "--folder", "/nope"], "no folder"),
            (["--name", "x", "--prompt", "x", "--at", "9:00", "--file", "/nope"], "no file"),
            (["--name", "x", "--prompt", "x" * 100_001, "--at", "9:00"], "too long"),
            (["--name", "x", "--prompt", "x", "--at", "9:00", "--model=--help"], "isn't a valid model"),
        ):
            with self.subTest(said):
                self.assertIn(said, self.tool("add", *arguments, ok=False)["error"])
        self.assertEqual(self.units(), {})

    def test_ids_are_not_paths(self):
        for bad in ("../../etc/passwd", "a/b", "", ".."):
            with self.subTest(bad):
                self.assertIn("no schedule", self.tool("remove", bad, ok=False)["error"])
                self.assertIn("no run", self.tool("open", bad, ok=False)["error"])

    def test_an_agent_can_add_and_you_are_told(self):
        saved = self.add(**BY_AGENT)
        self.assertEqual((saved["added_by"], saved["needs_approval"]), ("Claude Code", False))
        self.assertEqual(len(self.units()), 2)
        self.assertIn("Claude Code added a schedule Morning review", self.notes()[0])

    def test_an_agent_needs_approval_to_bypass_permissions(self):
        saved = self.add("--permission", "bypassPermissions", **BY_AGENT)
        self.assertTrue(saved["needs_approval"])
        self.assertEqual(self.units(), {})
        self.assertIn("approval", self.tool("run-now", saved["id"], ok=False)["error"])
        self.assertIn("Only a person", self.tool("approve", saved["id"], ok=False, **BY_AGENT)["error"])
        self.tool("resume", saved["id"], **BY_AGENT)
        self.assertEqual(self.units(), {})
        self.tool("approve", saved["id"])
        self.assertEqual(len(self.units()), 2)
        # Approval was for that prompt, so an agent changing it asks again.
        self.assertTrue(self.tool("edit", saved["id"], "--prompt", "Other", **BY_AGENT)["needs_approval"])
        self.assertEqual(self.units(), {})

    def test_approval_covers_only_what_was_read(self):
        def seen():
            return self.tool("list")[0]["seen"]

        saved = self.add("--permission", "bypassPermissions", **BY_AGENT)
        read = seen()
        # Turning it on or off isn't a change to what it does.
        self.tool("pause", saved["id"])
        self.tool("resume", saved["id"])
        self.assertEqual(seen(), read)
        # Changed within the same second, while the person was still reading.
        self.tool("edit", saved["id"], "--prompt", "Something else", **BY_AGENT)
        self.assertIn("changed after you opened it", self.tool("approve", saved["id"], "--seen", read, ok=False)["error"])
        self.assertEqual(self.units(), {})
        self.assertTrue(self.tool("list")[0]["needs_approval"])
        self.assertFalse(self.tool("approve", saved["id"], "--seen", seen())["needs_approval"])
        self.assertEqual(len(self.units()), 2)

    def test_bypass_through_your_own_settings_counts_too(self):
        (self.home / ".claude").mkdir()
        (self.home / ".claude/settings.json").write_text('{"permissions": {"defaultMode": "bypassPermissions"}}')
        self.assertTrue(self.add("--permission", "", **BY_AGENT)["needs_approval"])
        self.assertFalse(self.add("--permission", "")["needs_approval"])

    def test_only_a_person_turns_on_logged_out_runs(self):
        self.assertIn("Only a person", self.tool("logged-out", "on", ok=False, **BY_AGENT)["error"])
        self.tool("logged-out", "on")
        self.assertIn(["enable-linger"], self.log("loginctl"))

    def test_options_are_live_and_remembered(self):
        found = self.tool("options")
        self.assertEqual(found["default"], "claude")
        models = found["agents"][0]["models"]
        self.assertEqual([(m["id"], m["efforts"], m["auto"]) for m in models],
                         [("", ["low", "high"], True), ("tiny", [], False)])
        self.tool("options")
        asked = [c for c in self.log("claude") if "--input-format" in c["args"]]
        self.assertEqual(len(asked), 1)

    def test_preview(self):
        def preview(**draft):
            return self.tool("preview", stdin=json.dumps({"folder": str(self.project), **draft}))
        cron = {"type": "cron", "cron": "0 9 * * *"}
        found = preview(when=cron)
        self.assertEqual((len(found["next"]), found["error"], found["problem"]), (3, "", None))
        self.assertIn("5 fields", preview(when={"type": "cron", "cron": "9"})["error"])
        self.assertEqual(preview(when=cron, folder=str(self.home))["problem"]["fix"], "trust")
        self.assertEqual(preview(when=cron, permission="bypassPermissions")["problem"]["fix"], "bypass")

    def test_repositories_need_trust_of_their_own(self):
        inside = self.project / "repo"
        (inside / ".git").mkdir(parents=True)
        cron = {"type": "cron", "cron": "0 9 * * *"}
        draft = json.dumps({"when": cron, "folder": str(inside)})
        self.assertEqual(self.tool("preview", stdin=draft)["problem"]["fix"], "trust")

    def test_open(self):
        saved = self.add()
        self.tool("run", saved["id"], "--now")
        run = self.tool("runs")[0]
        shown = self.tool("open", run["id"], "--print")
        self.assertEqual(shown["folder"], str(self.project))
        self.assertEqual(shown["command"][-2:], ["attach", "00000001"], "still working, so join it")
        self.sessions(state="done", pid=123)
        self.assertEqual(self.tool("open", run["id"], "--print")["command"][-2:], ["attach", "00000001"])
        self.sessions(pid=None)
        self.assertEqual(self.tool("open", run["id"], "--print")["command"][-2:], ["--resume", "00000001-session"])
        self.assertEqual(self.tool("open", run["id"], "--print", "--desktop")["command"][-3:],
                         ["--desktop", "--resume", "00000001-session"])

    def test_open_in_the_desktop_app(self):
        saved = self.add()
        self.tool("run", saved["id"], "--now")
        run = self.tool("runs")[0]["id"]
        calls = lambda: [c["args"][0] for c in self.log("claude") if c["args"][0] in ("stop", "--desktop")]
        # Opening would cut these off, so it says so and leaves them alone.
        self.assertIn("still working", self.tool("open", run, "--desktop", ok=False)["error"])
        self.sessions(state="blocked")
        self.assertIn("waiting for your answer", self.tool("open", run, "--desktop", ok=False)["error"])
        self.assertEqual(calls(), [])
        # Claude keeps a finished thread loaded, and only opens it once let go.
        self.sessions(state="done", pid=123)
        self.tool("open", run, "--desktop")
        self.assertEqual(calls(), ["stop", "--desktop"])
        self.tool("open", run, "--desktop")
        self.assertEqual(calls(), ["stop", "--desktop", "--desktop"])
        (self.fake / "open-elsewhere").touch()
        self.assertIn("already open", self.tool("open", run, "--desktop", ok=False)["error"])

    def converse(self, session, *entries):
        folder = self.home / ".claude/projects/-project"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{session}.jsonl").write_text("\n".join(["not json", *map(json.dumps, entries)]))

    def test_thread_and_search(self):
        saved = self.add()
        self.tool("run", saved["id"], "--now")
        run = self.tool("runs")[0]
        self.assertEqual((run["model"], run["permission"]), ("", "auto"))
        self.assertEqual(self.tool("thread", run["id"]), [], "no file yet")
        self.converse(run["session"],
            {"type": "user", "timestamp": "T1", "message": {"content": "Look <b>around</b>"}},
            {"type": "user", "isMeta": True, "message": {"content": "hidden"}},
            {"type": "user", "message": {"content": "<system-reminder>hidden</system-reminder>"}},
            {"type": "assistant", "isSidechain": True, "message": {"content": [{"type": "text", "text": "hidden"}]}},
            {"type": "assistant", "message": {"content": [
                {"type": "thinking", "thinking": "hidden"},
                {"type": "tool_use", "name": "Read", "input": {"file_path": "/a/notes.md"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "hidden"}]}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "Two  dependencies\nare OLD."}]}},
            {"type": "assistant", "message": None}, {"type": "user"}, ["assistant"])
        self.assertEqual([(m["role"], m["text"]) for m in self.tool("thread", run["id"])], [
            ("you", "Look <b>around</b>"), ("tool", "Read /a/notes.md"), ("agent", "Two  dependencies\nare OLD.")])
        self.assertEqual(len(self.tool("thread", run["id"], "--limit", "1")), 1)
        self.assertEqual(self.tool("search", "old dependencies"), [{"id": run["id"], "line": "Two dependencies are OLD."}])
        self.assertEqual(self.tool("search", "morning"), [{"id": run["id"], "line": ""}])
        self.assertEqual(len(self.tool("search", "morning around")), 1, "part name, part conversation")
        for absent in ("hidden", "notes.md", "morning nothing", "  "):
            self.assertEqual(self.tool("search", absent), [], absent)

    def test_upcoming(self):
        self.add("--days", "daily", "--at", "00:00")
        busy = self.tool("add", "--name", "Busy", "--cron", "* * * * *", "--prompt", "x")
        paused = self.tool("add", "--name", "Off", "--cron", "* * * * *", "--prompt", "x")
        self.tool("pause", paused["id"])
        start = date.today() + timedelta(days=3)
        found = self.tool("upcoming", "--start", start.isoformat(), "--days", "2")
        self.assertEqual({f["name"] for f in found}, {"Morning review", "Busy"})
        self.assertEqual({f["day"] for f in found}, {start.isoformat(), (start + timedelta(days=1)).isoformat()})
        most = max(f["count"] for f in found if f["schedule"] == busy["id"])
        self.assertGreaterEqual(most, 23 * 60)
        self.assertTrue(all(len(f["times"]) <= 3 for f in found))
        past = date.today() - timedelta(days=7)
        self.assertEqual(self.tool("upcoming", "--start", past.isoformat(), "--days", "7"), [])
        self.assertIn("YYYY-MM-DD", self.tool("upcoming", "--start", "soon", ok=False)["error"])

    def test_summary_for_the_panel(self):
        saved = self.add()
        self.tool("run", saved["id"], "--now")
        found = json.loads((self.home / ".local/state/agent-scheduler/summary.json").read_text())
        self.assertEqual(found["schedules"][0]["last"]["status"], "running")
        self.assertTrue(found["schedules"][0]["next"])
        self.assertEqual(found["runs"][0]["schedule"], saved["id"])

    def test_damaged_files_are_stepped_over(self):
        self.add()
        (self.home / ".config/agent-scheduler/schedules/broken.json").write_text("{")
        (self.home / ".local/state/agent-scheduler/runs/20260101-000000-x").mkdir(parents=True)
        self.assertEqual(len(self.tool("state")["schedules"]), 1)

    def test_uninstall_leaves_no_timers(self):
        self.add()
        self.tool("uninstall")
        self.assertEqual(self.units(), {})
        summary = json.loads((self.home / ".local/state/agent-scheduler/summary.json").read_text())
        self.assertEqual(summary["schedules"][0]["next"], "")
        self.assertEqual(len(self.tool("list")), 1)
