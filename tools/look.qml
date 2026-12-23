import QtQuick
import QtTest
import Quickshell
import qs.Commons
import qs.Commons as Commons
import "plugin/ui"

// Draws the panel off-screen with made-up schedules. See tools/look.
ShellRoot {
  id: root

  readonly property var steps: JSON.parse(Quickshell.env("LOOK_STEPS"))
  property int step: -1
  property var asking: null  // the schedule the approval window is drawn for
  readonly property alias approval: approval

  function at(days, hours, minutes) {
    var date = new Date()
    date.setDate(date.getDate() + days)
    date.setHours(hours, minutes, 0, 0)
    return date.toISOString()
  }

  Commons.Translations { id: words; directory: Qt.resolvedUrl("plugin/i18n") }

  QtObject {
    id: fake
    property string home: "/home/you"
    property string error: ""
    property bool busy: false
    property bool picking: false
    property bool loggedOut: true
    property var log: []
    property var problem: null
    property var runs: [
      { id: "r5", schedule: "deps", name: "Dependency check", folder: "/home/you/Projects/webshop", agent: "claude", status: "needs_you", started: root.at(0, 8, 30), message: "Waiting for permission.", session: "s5" },
      { id: "r4", schedule: "review", name: "Morning review", folder: "/home/you/Projects/webshop", agent: "claude", status: "done", started: root.at(0, 9, 0), message: "", session: "s4" },
      { id: "r3", schedule: "notes", name: "Weekly notes", folder: "/home/you/Notes", agent: "claude", status: "failed", started: root.at(-1, 17, 0), message: "Claude Code doesn't trust this folder yet.", session: "", fix: "trust" },
      { id: "r2", schedule: "review", name: "Morning review", folder: "/home/you/Projects/webshop", agent: "claude", status: "skipped", started: root.at(-1, 9, 0), message: "The previous run was still going.", session: "" },
      { id: "r1", schedule: "review", name: "Morning review", folder: "/home/you/Projects/webshop", agent: "claude", status: "done", started: root.at(-4, 9, 0), message: "", session: "s1" }
    ]
    property var schedules: [
      sample("review", "Morning review", { type: "simple", days: [1, 2, 3, 4, 5], times: ["09:00"] }, "webshop", root.at(1, 9, 0), runs[1], {}),
      sample("deps", "Dependency check", { type: "simple", days: [1, 4], times: ["08:30", "16:00"] }, "webshop", root.at(2, 8, 30), runs[0], { added_by: "Claude Code" }),
      sample("clean", "Clean up old branches", { type: "cron", cron: "0 18 * * 5" }, "webshop", "", null, { added_by: "Claude Code", needs_approval: true, permission: "bypassPermissions" }),
      sample("notes", "Weekly notes", { type: "simple", days: [0], times: ["17:00"] }, "notes", "", runs[2], { enabled: false })
    ]
    property var options: ({
      "default": "claude",
      agents: [{
        id: "claude", name: "Claude Code",
        models: [
          { id: "", name: "Default (recommended)", detail: "The model Claude picks for your plan", efforts: ["low", "medium", "high", "xhigh", "max"], auto: true },
          { id: "haiku", name: "Haiku", detail: "Fastest for quick answers", efforts: [], auto: false }
        ],
        permissions: [["", ""], ["auto", ""], ["acceptEdits", ""], ["plan", ""], ["manual", ""], ["dontAsk", ""], ["bypassPermissions", ""]].map(function(p) { return { id: p[0], name: p[1] } })
      }]
    })
    function sample(id, name, when, project, next, last, more) {
      return Object.assign({
        id: id, name: name, folder: "/home/you/Projects/" + project, when: when, next: next, last: last, enabled: true,
        needs_approval: false, added_by: "", agent: "default", model: "", effort: "high", permission: "auto", missed: "run",
        overlap: "skip", workspace: "folder", files: ["/home/you/Notes/review-checklist.md"],
        prompt: "Look through yesterday's commits.\n\n- Anything risky or half finished?\n- Any TODO that should be an issue?\n\nEnd with the three things I should do first."
      }, more)
    }
    function refresh() {}
    function act(command, done) { log = log.concat([command.join(" ")]); if (done) done({}) }
    function call(command, done, input, failed) {
      log = log.concat([command.join(" ") + " " + JSON.stringify(input)])
      if (command[0] === "preview") done({ error: input.when.cron === "bad" ? "A cron expression has 5 fields." : "", next: [root.at(1, 9, 0), root.at(2, 9, 0), root.at(3, 9, 0)], problem: problem })
      else done({})
    }
    function approve(id) { act(["approve", id]) }
    function pick(folder, start, done) { done([]) }
  }

  FloatingWindow {
    id: win
    implicitWidth: Style.space(496)
    implicitHeight: 1100
    color: "transparent"

    Rectangle {
      id: card
      width: Style.space(460) + Style.spacing.popupPadding * 2
      height: (approval.item || view).implicitHeight + Style.spacing.popupPadding * 2
      color: Commons.Color.popups.background
      border.color: Commons.Color.popups.border
      border.width: 2
      radius: Style.cornerRadius

      View {
        id: view
        anchors.fill: parent
        anchors.margins: Style.spacing.popupPadding
        visible: root.asking === null
        service: fake
        strings: words
      }

      Loader {
        id: approval
        anchors.fill: parent
        anchors.margins: Style.spacing.popupPadding
        active: root.asking !== null
        focus: active
        sourceComponent: Approval {
          focus: true
          schedule: root.asking
          strings: words
          home: fake.home
          onAnswered: function(approved) { fake.log = fake.log.concat(["answered " + approved]) }
        }
      }
    }
  }

  // Each step is JavaScript run against the panel, then a picture of it.
  Timer {
    interval: 350
    running: true
    repeat: true
    onTriggered: {
      if (root.step >= 0 && root.steps[root.step].file) {
        running = false
        card.grabToImage(function(picture) {
          picture.saveToFile(root.steps[root.step].file)
          running = true
          root.next()
        }, Qt.size(card.width * 2, card.height * 2))
      } else root.next()
    }
  }

  TestCase { id: keyboard; when: false; name: "keys" }

  function typed() { return view.formItem.draft.prompt }

  function focused() {
    var item = view.Window.window ? view.Window.window.activeFocusItem : win.contentItem.Window.window.activeFocusItem
    return String(item).split("_QMLTYPE")[0].split("(")[0] + ":" + String(item.text || "").slice(0, 24)
  }

  // "n", "Tab", "ctrl+Return": pressed one after another in the real window.
  function press(keys) {
    keys.forEach(function(key) {
      var control = key.indexOf("ctrl+") === 0
      var shift = key.indexOf("shift+") === 0
      var name = key.replace(/^(ctrl|shift)\+/, "")
      var modifiers = control ? Qt.ControlModifier : shift ? Qt.ShiftModifier : Qt.NoModifier
      if (Qt["Key_" + name] !== undefined && name.length > 1) keyboard.keyClick(Qt["Key_" + name], modifiers)
      else keyboard.keyClick(name, modifiers)
    })
  }

  function next() {
    step++
    if (step >= steps.length) { console.log("LOOK_DONE"); Qt.quit(); return }
    if (step === 0) view.forceActiveFocus()
    try {
      var answer = new Function("view", "service", "root", "press", steps[step].run)(view, fake, root, root.press)
      if (answer !== undefined) console.log("LOOK " + (steps[step].name || step) + ": " + JSON.stringify(answer))
    } catch (error) { console.log("LOOK_ERROR " + error) }
  }
}
