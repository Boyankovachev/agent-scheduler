import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ApplicationWindow {
    id: win
    width: 1280
    height: 820
    minimumWidth: 560
    minimumHeight: 420
    visible: true
    title: "Agent Scheduler"
    color: theme.background

    // For what the controls draw themselves: tooltips and selections.
    palette.window: theme.background
    palette.windowText: theme.foreground
    palette.base: theme.background
    palette.text: theme.foreground
    palette.toolTipBase: theme.background
    palette.toolTipText: theme.foreground
    palette.highlight: theme.accent
    palette.highlightedText: theme.accentForeground
    font.family: "monospace"
    font.pixelSize: theme.textSize + 1

    readonly property bool rightToLeft: Qt.application.layoutDirection === Qt.RightToLeft
    readonly property bool narrow: width < 1000
    property string view: "runs"
    readonly property bool editing: view === "schedules" && schedules.editing

    // Single keys are for typing while a field has the keyboard.
    readonly property bool typing: activeFocusItem !== null && "cursorPosition" in activeFocusItem && !activeFocusItem.readOnly
    readonly property bool asking: help.visible || remove.visible || discard.visible
    readonly property bool free: !typing && !asking && backend.problem === ""
    readonly property bool onButton: activeFocusItem !== null && activeFocusItem.takesReturn === true

    // Leaving a form with changes in it asks first.
    property var afterDiscard: null
    function leaving(then) {
        if (editing && schedules.form.dirty) { afterDiscard = then; discard.open() }
        else then()
    }
    function show(name) {
        if (name === view && !editing) return
        leaving(function() { schedules.editing = false; win.view = name; runs.reading = false; main.forceActiveFocus() })
    }
    function edit(schedule) { leaving(function() { win.view = "schedules"; schedules.edit(schedule) }) }
    function editId(id) { const found = backend.schedule(id); if (found.id !== undefined) edit(found) }
    function create() { leaving(function() { win.view = "schedules"; schedules.create(backend.filters.folder || "") }) }
    function closeForm() { leaving(function() { schedules.editing = false; main.forceActiveFocus() }) }
    // Clears what could hide it, then opens a run's conversation.
    function read(run) { runs.clear(); show("runs"); backend.selected = run; runs.reading = true }
    function askDelete(ids) { remove.ids = ids; remove.open() }
    function move(by) { if (view === "schedules") schedules.move(by); else if (view === "runs") runs.move(by) }

    // A form that is gone gives the keyboard back, however it was closed.
    onEditingChanged: if (!editing) main.forceActiveFocus()
    onActiveChanged: {
        if (!active) return
        if (words.days(new Date()) !== words.days(words.today)) words.today = new Date()
        // They may just have installed it.
        if (backend.problem !== "") backend.refresh()
    }
    onClosing: function(close) {
        if (!(editing && schedules.form.dirty)) return
        close.accepted = false
        // Not Qt.quit(), here or for Q: that wouldn't wait for a change that is
        // still being saved.
        leaving(function() { win.close() })
    }
    Component.onCompleted: { main.forceActiveFocus(); backend.refresh() }

    // The engine says when a run changes state, but not when its conversation
    // grows, so an open one that is still going is read again now and then.
    Timer {
        interval: 3000
        repeat: true
        running: win.active && win.view === "runs" && backend.run.status === "running"
        onTriggered: backend.readThread()
    }

    Words { id: words }

    Shortcut { sequence: "1"; enabled: win.free; onActivated: win.show("runs") }
    Shortcut { sequence: "2"; enabled: win.free; onActivated: win.show("calendar") }
    Shortcut { sequence: "3"; enabled: win.free; onActivated: win.show("schedules") }
    Shortcut { sequence: "/"; enabled: win.free; onActivated: win.leaving(function() { schedules.editing = false; win.view = "runs"; runs.focusSearch() }) }
    Shortcut { sequence: "N"; enabled: win.free; onActivated: win.create() }
    Shortcut { sequences: ["Down", "J"]; enabled: win.free && !win.editing; onActivated: win.move(1) }
    Shortcut { sequences: ["Up", "K"]; enabled: win.free && !win.editing; onActivated: win.move(-1) }
    Shortcut { sequence: "Left"; enabled: win.free && win.view === "calendar"; onActivated: backend.showWeek(win.rightToLeft ? 1 : -1) }
    Shortcut { sequence: "Right"; enabled: win.free && win.view === "calendar"; onActivated: backend.showWeek(win.rightToLeft ? -1 : 1) }
    Shortcut { sequence: "T"; enabled: win.free && win.view === "calendar"; onActivated: backend.showWeek(0) }
    Shortcut {
        sequence: "Return"
        enabled: win.free && !win.onButton && !win.editing
        onActivated: {
            if (win.view === "schedules" && schedules.current) win.edit(schedules.current)
            else if (win.view === "runs" && win.narrow && !runs.reading) runs.reading = true
            else if (win.view === "runs" && backend.run.session) backend.open(backend.run.id, false)
        }
    }
    Shortcut {
        sequence: "C"
        enabled: win.free && win.view === "runs" && !!backend.run.session
        onActivated: backend.open(backend.run.id, true)
    }
    Shortcut {
        sequence: "E"
        enabled: win.free && !win.editing && win.view !== "calendar"
        onActivated: if (win.view === "runs") win.editId(backend.run.schedule); else if (schedules.current) win.edit(schedules.current)
    }
    Shortcut {
        sequence: "R"
        enabled: win.free && !win.editing && win.view !== "calendar"
        onActivated: {
            if (win.view === "schedules") backend.act("run-now", schedules.targets())
            else if (backend.schedule(backend.run.schedule || "").id !== undefined) backend.act("run-now", [backend.run.schedule])
        }
    }
    Shortcut { sequence: "X"; enabled: win.free && win.view === "schedules" && !win.editing && !!schedules.current; onActivated: schedules.mark(schedules.current.id) }
    Shortcut { sequence: "A"; enabled: win.free && win.view === "schedules" && !win.editing; onActivated: schedules.markAll() }
    Shortcut { sequence: "S"; enabled: win.free && win.view === "schedules" && !win.editing && schedules.targets().length > 0; onActivated: schedules.flip() }
    Shortcut { sequence: "Delete"; enabled: win.free && win.view === "schedules" && !win.editing && schedules.targets().length > 0; onActivated: win.askDelete(schedules.targets()) }
    Shortcut { sequence: "Ctrl+S"; enabled: win.editing && !win.asking; onActivated: schedules.form.save() }
    Shortcut { sequence: "Ctrl+Return"; enabled: win.editing && !win.asking; onActivated: schedules.form.save() }
    Shortcut {
        sequence: "Escape"
        enabled: !win.asking && !(win.typing && win.view === "runs")
        onActivated: {
            if (backend.error !== "") backend.dismissError()
            else if (win.editing) win.closeForm()
            else if (runs.reading) runs.reading = false
            else if (schedules.marked.length > 0) schedules.marked = []
            else if (runs.filtered) runs.clear()
        }
    }
    Shortcut { sequence: "?"; enabled: win.free || help.visible; onActivated: help.visible ? help.close() : help.open() }
    Shortcut { sequence: "F1"; enabled: !win.asking || help.visible; onActivated: help.visible ? help.close() : help.open() }
    Shortcut { sequence: "Q"; enabled: win.free && !win.editing; onActivated: win.close() }
    Shortcut { sequence: "Ctrl+Q"; onActivated: win.close() }

    // Right-to-left languages mirror the window; the Translator sets the
    // application's layout direction.
    Item {
        id: main
        anchors.fill: parent
        focus: true
        LayoutMirroring.enabled: win.rightToLeft
        LayoutMirroring.childrenInherit: true

        RowLayout {
            anchors.fill: parent
            visible: backend.problem === ""
            spacing: 0

            Sidebar {
                Layout.fillHeight: true
                small: win.width < 820
                onHelpRequested: help.open()
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0

                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: ["runs", "calendar", "schedules"].indexOf(win.view)
                    RunsView { id: runs; narrow: win.narrow }
                    CalendarView { narrow: win.width < 900 }
                    SchedulesView { id: schedules; narrow: win.narrow }
                }
                Rectangle {
                    visible: backend.error !== ""
                    Layout.fillWidth: true
                    implicitHeight: wrong.implicitHeight + 20
                    color: Qt.alpha(theme.colors.red, 0.14)
                    RowLayout {
                        id: wrong
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.leftMargin: 20
                        anchors.rightMargin: 12
                        Txt { objectName: "error"; Layout.fillWidth: true; text: backend.error; color: theme.colors.red; wrapMode: Text.Wrap }
                        Btn { bordered: false; glyph: "󰅖"; tip: qsTr("Dismiss"); onClicked: backend.dismissError() }
                    }
                }
            }
        }

        ColumnLayout {
            anchors.centerIn: parent
            width: Math.min(620, parent.width - 48)
            visible: backend.problem !== ""
            spacing: 16
            Txt {
                objectName: "problem"
                Layout.fillWidth: true
                text: backend.problem === "old" ? qsTr("Your Agent Scheduler plugin is older than this app needs.") : qsTr("This app needs the Agent Scheduler plugin for Omarchy.")
                font.pixelSize: theme.textSize + 5
                font.bold: true
                wrapMode: Text.Wrap
            }
            Txt {
                Layout.fillWidth: true
                text: backend.problem === "old" ? qsTr("Update it with this command, then come back here:") : qsTr("It does the scheduling. Install it with this command, then come back here:")
                wrapMode: Text.Wrap
            }
            Entry {
                Layout.fillWidth: true
                readOnly: true
                text: backend.problem === "old" ? "omarchy plugin update boyankovachev.agent-scheduler"
                    : "omarchy plugin add https://github.com/Boyankovachev/agent-scheduler --enable"
                onActiveFocusChanged: if (activeFocus) selectAll()
            }
            Btn { primary: true; text: qsTr("Check again"); onClicked: backend.refresh() }
        }
    }

    Ask {
        id: discard
        objectName: "discard"
        question: qsTr("Leave without saving? What you changed in this schedule is lost.")
        yes: qsTr("Leave")
        onAccepted: { schedules.editing = false; const then = win.afterDiscard; win.afterDiscard = null; if (then) then() }
    }
    Ask {
        id: remove
        objectName: "remove"
        property var ids: []
        question: ids.length === 1 ? qsTr("Delete “%1”? Threads it already started stay in Claude.").arg(backend.schedule(ids[0]).name || "")
            : qsTr("Delete %Ln schedules? Threads they already started stay in Claude.", "", ids.length)
        yes: qsTr("Delete")
        onAccepted: { backend.act("remove", ids); schedules.marked = []; if (ids.indexOf(schedules.form.draft.id) >= 0) schedules.editing = false }
    }

    Popup {
        id: help
        objectName: "help"
        anchors.centerIn: Overlay.overlay
        modal: true
        focus: true
        padding: 24
        background: Rectangle { color: theme.background; radius: theme.radius; border.color: Qt.alpha(theme.foreground, 0.4) }
        contentItem: GridLayout {
            columns: 2
            columnSpacing: 28
            rowSpacing: 7
            // A popup is not an Item and doesn't inherit the window's mirroring.
            LayoutMirroring.enabled: win.rightToLeft
            LayoutMirroring.childrenInherit: true
            Repeater {
                model: [
                    ["1  2  3", qsTr("Runs, calendar, schedules")], ["/", qsTr("Search")], ["↑ ↓  J K", qsTr("Move")],
                    ["Return", qsTr("Open in terminal, or edit a schedule")], ["C", qsTr("Open in the Claude app")],
                    ["R", qsTr("Run now")], ["E", qsTr("Edit schedule")], ["N", qsTr("New schedule")],
                    ["S", qsTr("Turn on or off")], ["X  A", qsTr("Mark one, mark all")], ["Delete", qsTr("Delete")],
                    ["← →  T", qsTr("Other weeks, this week")], ["Ctrl+S", qsTr("Save the schedule")], ["Esc", qsTr("Back")],
                    ["?", qsTr("Show or hide the shortcuts")], ["Q", qsTr("Quit")]
                ].reduce(function(all, line) { return all.concat([{ text: line[0], key: true }, { text: line[1], key: false }]) }, [])
                Txt {
                    required property var modelData
                    text: modelData.text
                    color: modelData.key ? theme.accent : theme.foreground
                    font.bold: modelData.key
                }
            }
        }
    }
}
