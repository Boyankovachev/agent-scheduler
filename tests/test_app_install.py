"""The desktop app's installer, with a stand-in for cmake so nothing is built."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from shutil import rmtree

REPO = Path(__file__).resolve().parent.parent
FILES = ["bin/agent-scheduler-app", "share/applications/agent-scheduler-app.desktop",
         "share/icons/hicolor/scalable/apps/agent-scheduler-app.svg", "share/licenses/agent-scheduler-app/LICENSE"]
RECORD = "share/agent-scheduler-app/installed"

# As they were in 0.2.0, which kept no record. These never change, even if ours do.
OLD_LAUNCHER = """[Desktop Entry]
Type=Application
Name=Agent Scheduler
Comment=Schedule AI agent threads, and read what they did
Exec=agent-scheduler-app
Icon=agent-scheduler-app
Terminal=false
Categories=Development;
Keywords=claude;agent;schedule;cron;thread;
StartupWMClass=agent-scheduler-app
"""
OLD_ICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <rect width="64" height="64" rx="14" fill="#1a1b26"/>
  <g fill="none" stroke="#7aa2f7" stroke-width="4" stroke-linecap="square">
    <path d="M14 18h36v32H14zM14 27h36M23 12v8M41 12v8"/>
  </g>
  <path d="M28 32l11 6.500-11 6.500z" fill="#9ece6a"/>
</svg>
"""

FAKE_CMAKE = r'''#!/bin/bash
set -e
build="$HOME/.cache/agent-scheduler-app"
case "$1" in
-S) mkdir -p "$build" ;;
--build)
  echo "app $VERSION" >"$build/agent-scheduler-app"
  if [[ -n "${MEANWHILE:-}" ]]; then mkdir -p "$(dirname "$MEANWHILE")"; echo mine >"$MEANWHILE"; fi
  ;;
--install)
  if [[ -n "${REFUSE:-}" ]]; then exit 1; fi
  install -D "$build/agent-scheduler-app" "$4/bin/agent-scheduler-app"
  install -Dm644 "$APP/share/agent-scheduler-app.desktop" -t "$4/share/applications"
  install -Dm644 "$APP/share/agent-scheduler-app.svg" -t "$4/share/icons/hicolor/scalable/apps"
  install -Dm644 "$APP/../LICENSE" -t "$4/share/licenses/agent-scheduler-app"
  ;;
esac
'''


class AppInstall(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="agent-scheduler-test-"))
        self.addCleanup(rmtree, self.home, ignore_errors=True)
        self.local = self.home / ".local"
        cmake = self.home / "tools/cmake"
        cmake.parent.mkdir()
        cmake.write_text(FAKE_CMAKE)
        cmake.chmod(0o755)

    def install(self, *arguments, version="1", ok=True, **environment):
        path = f"{self.home / 'tools'}:{os.environ['PATH']}"
        done = subprocess.run([str(REPO / "app/bin/install"), *arguments], capture_output=True, text=True, timeout=60,
                              env={"HOME": str(self.home), "PATH": path, "APP": str(REPO / "app"), "VERSION": version,
                                   **environment})
        self.assertEqual(done.returncode, 0 if ok else 1, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def left(self):
        """Every file and link in ~/.local."""
        return sorted(str(p.relative_to(self.local)) for p in self.local.rglob("*") if p.is_symlink() or p.is_file())

    def put(self, name, text="mine\n"):
        path = self.local / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def test_install_update_and_remove(self):
        self.install()
        self.assertEqual(self.left(), sorted([*FILES, RECORD]))
        self.assertTrue(os.access(self.local / FILES[0], os.X_OK))
        self.assertEqual((self.local / FILES[1]).stat().st_mode & 0o777, 0o644)
        self.install(version="2")
        self.assertEqual((self.local / FILES[0]).read_text(), "app 2\n")
        self.install("--remove")
        self.assertEqual(self.left(), [])
        self.assertFalse((self.local / "share/licenses/agent-scheduler-app").exists())
        self.assertFalse((self.home / ".cache/agent-scheduler-app").exists())

    def test_a_file_that_is_not_ours_stops_the_install(self):
        for name in FILES:
            with self.subTest(name):
                mine = self.put(name)
                self.assertIn(str(mine), self.install(ok=False))
                self.assertEqual((self.left(), mine.read_text()), ([name], "mine\n"))
                mine.unlink()

    def test_a_link_is_not_ours_whatever_it_points_to(self):
        self.install()
        app = self.local / FILES[0]
        elsewhere = self.home / "elsewhere"
        app.rename(elsewhere)
        app.symlink_to(elsewhere)
        self.assertIn(str(app), self.install(version="2", ok=False))
        self.assertIn(str(app), self.install("--remove"))
        self.assertEqual((app.is_symlink(), elsewhere.read_text()), (True, "app 1\n"))

    def test_a_file_that_appears_during_the_build_is_kept(self):
        mine = self.local / FILES[1]
        self.install(ok=False, MEANWHILE=str(mine))
        self.assertEqual((self.left(), mine.read_text()), ([FILES[1]], "mine\n"))

    def test_remove_without_an_install_touches_nothing(self):
        for name in FILES:
            self.put(name)
        self.assertIn("left alone", self.install("--remove"))
        self.assertEqual(self.left(), sorted(FILES))

    def test_remove_keeps_what_was_changed_since(self):
        self.install()
        changed = self.put(FILES[1], "changed\n")
        self.assertIn(str(changed), self.install("--remove"))
        self.assertEqual(self.left(), [FILES[1]])

    def test_linked_folders_are_left_alone(self):
        self.install()
        license = (self.local / FILES[3]).parent
        license.rename(self.home / "licenses")
        license.symlink_to(self.home / "licenses")
        self.assertIn("The app is removed.", self.install("--remove"))
        self.assertTrue(license.is_symlink())
        build = self.home / ".cache/agent-scheduler-app"
        (self.home / "elsewhere").mkdir()
        build.symlink_to(self.home / "elsewhere")
        self.assertIn(str(build), self.install(ok=False))
        self.install("--remove")
        self.assertTrue(build.is_symlink())
        self.assertEqual(list((self.home / "elsewhere").iterdir()), [])

    def version_0_2_0(self):
        """What 0.2.0 left behind, once its build has been cleaned from the cache."""
        self.put(FILES[0], "\x7fELF AGENT_SCHEDULER_COMMAND").chmod(0o755)
        self.put(FILES[1], OLD_LAUNCHER)
        self.put(FILES[2], OLD_ICON)
        self.put(FILES[3], (REPO / "LICENSE").read_text())

    def test_version_0_2_0_updates(self):
        self.version_0_2_0()
        self.install(version="2")
        self.assertEqual((self.local / FILES[0]).read_text(), "app 2\n")

    def test_version_0_2_0_updates_after_a_failed_try(self):
        self.version_0_2_0()
        self.install(ok=False, REFUSE="1")
        self.install(version="2")
        self.assertEqual((self.local / FILES[0]).read_text(), "app 2\n")

    def test_version_0_2_0_is_removed(self):
        self.version_0_2_0()
        self.assertIn("The app is removed.", self.install("--remove"))
        self.assertEqual(self.left(), [])

    def test_another_program_next_to_0_2_0_is_kept(self):
        self.version_0_2_0()
        mine = self.put(FILES[0], "#!/bin/sh\nAGENT_SCHEDULER_COMMAND=x exec app\n")
        self.assertIn(str(mine), self.install(ok=False))
        self.assertNotIn("The app is removed.", self.install("--remove"))
        self.assertEqual(self.left(), [FILES[0]])

    def test_a_record_that_is_not_ours_is_kept(self):
        mine = self.put(RECORD)
        self.assertIn(str(mine), self.install(ok=False))
        self.assertIn(str(mine), self.install("--remove"))
        self.assertEqual((self.left(), mine.read_text()), ([RECORD], "mine\n"))

    @unittest.skipIf(os.getuid() == 0, "root can write anywhere")
    def test_stopping_halfway_can_be_run_again(self):
        self.install()
        # The new program gets in place, and then the icon's folder can't be written.
        folder = (self.local / FILES[2]).parent
        folder.chmod(0o500)
        self.addCleanup(lambda: folder.is_dir() and folder.chmod(0o700))
        self.install(version="2", ok=False)
        self.assertEqual((self.local / FILES[0]).read_text(), "app 2\n")
        folder.chmod(0o700)
        self.install(version="3")
        self.assertEqual((self.local / FILES[0]).read_text(), "app 3\n")
        self.assertEqual(self.left(), sorted([*FILES, RECORD]))
