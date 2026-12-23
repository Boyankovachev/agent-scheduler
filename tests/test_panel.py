"""The panel, driven with real key presses off-screen. Needs Omarchy, so it is skipped elsewhere."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.support import REPO

LAST = "service.log[service.log.length - 1]"

STEPS = [
    ("arrows move, Enter edits", "press(['Down', 'Down', 'Return']); return [view.row, view.draft.name]",
     [1, "Dependency check"]),
    ("the form starts in the name", "return root.focused()", "FormText:Dependency check"),
    ("Escape closes but keeps the form",
     "var closed = 0; view.closeRequested.connect(function() { closed++ }); press(['Escape']); return [closed, view.editing]",
     [1, True]),
    ("cancel", "view.leaveForm(); return view.editing", False),
    ("N adds", "press(['n']); return view.editing", True),
    ("the prompt takes several lines, and Tab leaves it",
     "press(['H', 'i', 'Tab', 'Tab', 'Tab', 'Tab', 'Tab', 'j', 'Return', 'x', 'Tab']); return root.typed()",
     "j\nx"),
    ("Ctrl+Enter saves", f"press(['ctrl+Return']); var said = {LAST}; var sent = JSON.parse(said.slice(5));"
                         "return [view.editing, said.slice(0, 4), sent.name, sent.when]",
     [False, "save", "Hi", {"type": "simple", "days": [1, 2, 3, 4, 5], "times": ["09:00"]}]),
    ("Delete asks", "press(['Down', 'Delete']); return view.doomed.name", "Morning review"),
    ("Escape keeps it", f"press(['Escape']); return [view.doomed, {LAST}.slice(0, 4)]", [None, "save"]),
    ("Cancel is chosen first", f"press(['Delete', 'Return']); return [view.doomed, {LAST}.slice(0, 4)]", [None, "save"]),
    ("confirming deletes", f"press(['Delete', 'Tab', 'Return']); return {LAST}", "remove review"),
    ("R runs now, and shows the runs", f"press(['r']); return [{LAST}, view.page]", ["run-now review", "runs"]),
    ("Enter opens in the terminal", f"press(['Down', 'Return']); return {LAST}", "open r5"),
    ("the second button opens the desktop app", f"press(['Right', 'Right', 'Return']); return {LAST}", "open r5 --desktop"),
    ("the cursor stays with its run when a new one arrives",
     "service.runs = [Object.assign({}, service.runs[1], {id: 'new', session: 'new'})].concat(service.runs); return [view.row, view.rowId]",
     [1, "r5"]),
    ("a failed run offers its fix", f"press(['Down', 'Down', 'Return']); return {LAST}",
     "fix trust /home/you/Notes --agent claude"),
    ("one that needs approval can't be run", f"press(['1', 'Down', 'Down', 'Down', 'r']); return [view.row, {LAST}.slice(0, 3)]",
     [2, "fix"]),
    ("Review has the engine ask", f"press(['Right', 'Right', 'Right', 'Return']); return {LAST}", "approve clean"),
    ("the last line is the logged-out switch", f"press(['Down', 'Down', 'Return']); return {LAST}", "logged-out off"),
    ("approving starts at no, and yes can't be reached yet",
     f"root.asking = Object.assign({{}}, service.schedules[2], {{prompt: Array(60).join('x\\n')}}); press(['Tab', 'Right', 'Return']);"
     f"return {LAST}", "answered false"),
    ("reading to the end isn't enough in the first moment",
     f"press(['End', 'Right', 'Return']); return [root.approval.item.reachedEnd, root.approval.item.ready, {LAST}]",
     [True, False, "answered false"]),
    ("then it can be approved",
     f"root.approval.item.rested = true; press(['Right', 'Return']); return {LAST}", "answered true"),
    ("Escape is no", f"press(['Escape']); return {LAST}", "answered false"),
]


@unittest.skipUnless(shutil.which("quickshell") and Path("/usr/share/omarchy/shell").is_dir(), "needs Omarchy")
class PanelKeys(unittest.TestCase):
    def test_everything_works_by_keyboard(self):
        with tempfile.TemporaryDirectory() as folder:
            steps = Path(folder, "steps.json")
            steps.write_text(json.dumps([{"name": name, "run": run} for name, run, _ in STEPS]))
            done = subprocess.run([str(REPO / "tools/look"), "--keys", str(steps)], capture_output=True, text=True,
                                  timeout=60, env=os.environ)
        self.assertNotIn("LOOK_ERROR", done.stdout)
        found = {}
        for line in done.stdout.splitlines():
            if line.startswith("LOOK "):
                name, _, answer = line[5:].partition(": ")
                found[name] = json.loads(answer)
        for name, _run, expected in STEPS:
            with self.subTest(name):
                self.assertEqual(found.get(name), expected)
