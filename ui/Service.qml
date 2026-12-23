import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons

// The panel's only way to the outside: it runs bin/agent-scheduler, and reads
// the summary that every run and every change rewrites. Nothing here polls.
Item {
  id: root
  visible: false

  property string failedText: ""
  readonly property string program: decodeURIComponent(String(Qt.resolvedUrl("../bin/agent-scheduler")).replace(/^file:\/\//, ""))
  readonly property string home: Quickshell.env("HOME") || ""
  readonly property string stateHome: Quickshell.env("XDG_STATE_HOME") || home + "/.local/state"

  readonly property var summary: parse(file.text) || ({})
  readonly property var schedules: summary.schedules || []
  readonly property var runs: summary.runs || []
  readonly property bool loggedOut: summary.loggedOut === true

  property var options: ({ "default": "", agents: [] })
  property string error: ""
  property int running: 0
  property bool picking: false
  property bool asking: false
  readonly property bool busy: running > 0

  function parse(text) {
    try { return JSON.parse(text) } catch (e) { return null }
  }

  // Run a command. `done` gets its answer, and only when it worked, unless
  // `failed` is left out: then the error is shown at the top of the panel.
  function call(command, done, input, failed) {
    root.running++
    runner.createObject(root, {
      command: [root.program].concat(command, ["--json"]),
      input: input === undefined ? "" : JSON.stringify(input),
      finish: function(answer, message) {
        root.running--
        if (message !== "") {
          if (failed) failed(message)
          else root.error = message
          return
        }
        if (done) done(answer)
      }
    }).running = true
  }

  function act(command, done) {
    root.error = ""
    call(command, done)
  }

  // Once at the start: it brings the timers back after the plugin was
  // installed again, and catches up with runs that went on without us.
  Component.onCompleted: call(["state"], function() { file.reread() })

  function refresh() {
    call(["state"], function() { file.reread() })
    call(["options"], function(answer) { root.options = answer })
  }

  function pick(folder, start, done) {
    if (root.picking) return
    root.picking = true
    call(["pick", "--start=" + start].concat(folder ? ["--folder"] : []), function(paths) {
      root.picking = false
      done(paths)
    }, undefined, function(message) {
      root.picking = false
      root.error = message
    })
  }

  // Waits until you answered in the window that opens. One at a time.
  function approve(id) {
    if (root.asking) return
    root.asking = true
    root.error = ""
    call(["approve", id], function() { root.asking = false }, undefined, function(message) {
      root.asking = false
      root.error = message
    })
  }

  Commons.WatchedFile {
    id: file
    path: root.stateHome + "/agent-scheduler/summary.json"
  }

  Component {
    id: runner

    Process {
      id: process
      property string input: ""
      property var finish: null
      property bool finished: false

      function end(code) {
        if (finished) return
        finished = true
        var answer = root.parse(output.text)
        var message = code === 0 && answer !== null ? ""
          : answer && answer.error ? String(answer.error)
          : String(errors.text).trim().split("\n").pop() || root.failedText
        finish(answer, message)
        destroy()
      }

      stdinEnabled: true
      stdout: StdioCollector { id: output; waitForEnd: true }
      stderr: StdioCollector { id: errors; waitForEnd: true }
      onStarted: {
        if (input !== "") write(input)
        stdinEnabled = false
      }
      onExited: function(code) { end(code) }
      // A program that can't be started never exits.
      onRunningChanged: if (!running) Qt.callLater(function() { if (process) process.end(1) })
    }
  }
}
