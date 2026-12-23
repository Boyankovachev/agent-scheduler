"""Runs, from the timer firing to the notification."""

import json
import os
import time
from unittest import mock

from tests.support import Sandbox
from agent_scheduler import agents, approval, runner, store


class Runs(Sandbox):
    def make(self, **fields):
        return store.save_schedule({
            "name": "Morning review", "folder": str(self.project), "prompt": "Look around",
            "when": {"type": "simple", "days": list(range(7)), "times": ["09:00"]}, **fields,
        })

    def start(self, s, **options):
        return runner.run(s["id"], **options)

    def test_starts_a_thread_the_user_can_find(self):
        record = self.start(self.make(model="tiny", effort="high"))
        self.assertEqual((record["status"], record["session"]), ("running", "00000001-session"))
        call = self.launched()[0]
        self.assertEqual(call["cwd"], str(self.project))
        args = call["args"]
        self.assertRegex(args[args.index("--name") + 1], r"^Morning review · \d{1,2} \w{3} \d\d:\d\d$")
        for flag, value in (("--model", "tiny"), ("--effort", "high"), ("--permission-mode", "auto")):
            self.assertEqual(args[args.index(flag) + 1], value)
        self.assertIn("bgIsolation", args[args.index("--settings") + 1])
        self.assertEqual(args[-2:], ["--", "Look around"])
        self.assertIn(["follow", record["id"]], [c[-2:] for c in self.log("systemd-run")])

    def test_defaults_are_left_to_claude(self):
        self.start(self.make(permission="", workspace="copy"))
        args = self.launched()[0]["args"]
        for flag in ("--model", "--effort", "--permission-mode", "--settings", "--add-dir"):
            self.assertNotIn(flag, args)

    def test_awkward_text_stays_text(self):
        prompt = "--dangerously-skip-permissions\n$(touch pwned) `id` \"quoted\" 'it''s' <img src=x> %h ü"
        self.start(self.make(name="-rf \"$HOME\" <b>%n</b>", prompt=prompt))
        args = self.launched()[0]["args"]
        self.assertEqual(args[-2:], ["--", prompt])
        self.assertTrue(args[args.index("--name") + 1].startswith("-rf \"$HOME\" <b>%n</b> · "))
        self.assertFalse((self.project / "pwned").exists())

    def test_hides_nothing_when_run_from_inside_claude(self):
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1", "CLAUDE_CODE_CHILD_SESSION": "1"}):
            self.start(self.make())
        self.assertEqual(self.launched()[0]["env"], [])

    def test_files_are_copied_as_they_are_now(self):
        notes, other = self.home / "notes.md", self.home / "other"
        notes.write_text("old")
        other.mkdir()
        (other / "notes.md").write_text("second")
        s = self.make(files=[str(notes), str(other / "notes.md"), str(other)])
        notes.write_text("new")
        record = self.start(s)
        copies = store.run_dir(record["id"]) / "files"
        self.assertEqual((copies / "notes.md").read_text(), "new")
        self.assertEqual((copies / "notes-2.md").read_text(), "second")
        args = self.launched()[0]["args"]
        self.assertNotIn("--add-dir", args)
        self.assertEqual(json.loads(args[args.index("--settings") + 1])["permissions"],
                         {"allow": [f"Read(/{copies}/**)", f"Read(/{other}/**)"]})
        self.assertIn(f"- {copies / 'notes.md'} (copy of {notes})", args[-1])

    def test_special_characters_in_a_folder_are_not_patterns(self):
        rule = agents.AGENTS["claude"]._may_read("/a/b [x]*")
        self.assertEqual(rule, r"Read(//a/b \[x\]\*/**)")

    def test_missing_file_or_folder_fails_and_says_so(self):
        notes = self.home / "notes.md"
        notes.write_text("x")
        s = self.make(files=[str(notes)])
        notes.unlink()
        record = self.start(s)
        self.assertEqual(record["status"], "failed")
        self.assertIn("notes.md is gone", record["message"])
        self.project.rmdir()
        self.assertIn("folder", self.start(self.make_without_folder(s))["message"])
        self.assertEqual(self.launched(), [])
        self.assertEqual(len(self.log("omarchy-notification-send")), 2)

    def make_without_folder(self, s):
        return store.change_schedule(s["id"], files=[])

    def test_refusals_offer_the_fix(self):
        for said, fix in (("Workspace not trusted. Run `claude` in /x once", "trust"),
                          ("Please log in with /login", "login"),
                          ("bypassPermissions needs the disclaimer", "bypass"),
                          ("Kaboom", "")):
            with self.subTest(said):
                (self.fake / "refuse").write_text(said)
                record = self.start(self.make())
                self.assertEqual((record["status"], record["fix"]), ("failed", fix))
        self.assertIn("Kaboom", record["message"])

    def test_unsupported_default_agent(self):
        with mock.patch.dict(os.environ, {"FAKE_DEFAULT": "codex"}):
            self.assertIn("isn't supported yet", self.start(self.make())["message"])
            self.assertEqual(self.start(self.make(agent="claude"))["status"], "running")

    def test_overlap_is_skipped_until_the_first_finishes(self):
        s = self.make()
        self.start(s)
        self.assertEqual(self.start(s)["status"], "skipped")
        self.assertEqual(self.start(s, manual=True)["status"], "running")
        self.sessions(state="done")
        self.assertEqual(self.start(s)["status"], "running")

    def test_prompts_reach_the_agent_untouched_by_systemd(self):
        self.start(self.make(prompt="Replace ${VERSION} and $$"))
        launch = next(call for call in self.log("systemd-run") if "--scope" in call)
        self.assertIn("--expand-environment=no", launch[:launch.index("--")])

    def test_a_thread_that_started_is_never_lost(self):
        claude = agents.AGENTS["claude"]
        s = self.make()
        with mock.patch.object(claude, "_list", side_effect=agents.AgentError("no")):
            record = self.start(s)
        self.assertEqual((record["status"], record["job"], record["session"]), ("running", "00000001", ""))
        self.assertEqual(self.start(s)["status"], "skipped")
        self.assertEqual(store.get_run(record["id"])["session"], "00000001-session")

    def test_held_back_when_it_comes_to_bypass_permissions(self):
        s = self.make(permission="")
        (self.home / ".claude").mkdir()
        runner.sync_timers()
        (self.home / ".claude/settings.json").write_text('{"permissions": {"defaultMode": "bypassPermissions"}}')
        with self.assertRaises(ValueError):
            self.start(s)
        self.assertTrue(approval.waits(store.get_schedule(s["id"])))
        self.assertEqual(self.launched(), [])
        with self.assertRaises(ValueError):
            self.start(s)
        self.assertEqual(len(self.log("omarchy-notification-send")), 1)  # said once
        self.assertIn("on hold", " ".join(self.log("omarchy-notification-send")[0]))
        approval.grant(store.get_schedule(s["id"]))
        self.assertEqual(self.start(s)["status"], "running")

    def test_a_finished_run_stays_finished(self):
        record = self.start(self.make())
        stale = dict(record)
        store.save_run({**record, "status": "done", "ended": store.now()})
        self.assertFalse(runner._apply(stale, agents.Progress("running")))
        self.assertEqual(store.get_run(record["id"])["status"], "done")

    def test_overlap_can_be_allowed(self):
        s = self.make(overlap="allow")
        self.assertEqual([self.start(s)["status"], self.start(s)["status"]], ["running", "running"])

    def test_late_runs(self):
        from datetime import datetime, timedelta
        for minutes, missed, expected in ((3, "skip", "running"), (45, "skip", "skipped"), (45, "run", "running")):
            with self.subTest(minutes=minutes, missed=missed):
                due = datetime.now().astimezone() - timedelta(minutes=minutes)
                with mock.patch("agent_scheduler.schedule.previous_run", return_value=due):
                    self.assertEqual(self.start(self.make(missed=missed, overlap="allow"))["status"], expected)

    def test_waiting_for_approval_never_runs(self):
        s = self.make(permission="bypassPermissions")
        with self.assertRaises(ValueError):
            self.start(s, manual=True)
        self.assertEqual(self.launched(), [])

    def test_following_a_run(self):
        record = self.start(self.make())
        self.sessions(state="blocked", waitingFor="permission prompt")
        steps = iter([lambda: None, lambda: self.sessions(state="working"), lambda: self.sessions(state="done")])
        # Only the runner's own waiting: subprocess sleeps too when the computer is busy.
        with mock.patch("agent_scheduler.runner.time", mock.Mock(wraps=time, sleep=lambda _s: next(steps)())):
            finished = runner.follow(record["id"])
        self.assertEqual(finished["status"], "done")
        self.assertTrue(finished["ended"])
        sent = self.log("omarchy-notification-send")
        self.assertEqual([("Waiting" in " ".join(s), "Finished" in " ".join(s)) for s in sent], [(True, False), (False, True)])
        self.assertEqual(sent[0][-2:], ["open", record["id"]])

    def test_thread_removed_in_claude(self):
        record = self.start(self.make())
        (self.fake / "sessions.json").write_text("[]")
        self.assertEqual(runner.follow(record["id"])["status"], "stopped")

    def test_claude_not_answering_changes_nothing(self):
        record = self.start(self.make())
        with mock.patch.object(agents.AGENTS["claude"], "progress", side_effect=agents.AgentError("no")):
            self.assertFalse(runner.refresh())
        self.assertEqual(store.get_run(record["id"])["status"], "running")

    def test_old_runs_are_forgotten_but_not_live_ones(self):
        s = self.make(overlap="allow")
        first = self.start(s)
        for _ in range(4):
            store.save_run({**store.new_run(s), "status": "done"})
        with mock.patch.object(store, "KEEP_RUNS", 2):
            store.prune_runs()
        left = store.list_runs()
        self.assertEqual(len(left), 3)
        self.assertEqual(left[-1]["id"], first["id"])
