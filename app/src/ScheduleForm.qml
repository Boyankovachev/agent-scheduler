import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "Drafts.js" as Drafts

// The form for a new or changed schedule. What matters (is this time valid,
// when does it run next, will the agent refuse) the engine answers as you type.
Item {
    id: root

    property var draft: Drafts.blank("")
    property var before: draft
    property var original: ({})  // the saved schedule, empty for a new one
    property bool advanced: false
    property var sent: null  // what is being saved, and the number of that save
    readonly property bool saving: sent !== null
    signal closed()

    readonly property bool dirty: JSON.stringify(draft) !== JSON.stringify(before) || typed.text.trim() !== ""

    readonly property var agents: backend.options.agents || []
    readonly property string defaultAgent: backend.options["default"] || ""
    readonly property var agent: agents.find(function(a) { return a.id === (root.draft.agent === "default" ? root.defaultAgent : root.draft.agent) }) || agents[0] || null
    readonly property var models: agent ? agent.models : []
    readonly property var model: models.find(function(m) { return m.id === root.draft.model }) || null
    readonly property var efforts: model ? model.efforts : []
    readonly property var permissions: agent ? agent.permissions : []

    readonly property var checked: backend.preview
    readonly property var problem: checked.problem || ({ message: "", fix: "" })
    readonly property bool bypassProblem: problem.fix === "bypass"

    function load(schedule) {
        original = schedule
        start(Drafts.draftOf(schedule, words.path))
    }
    function blank(folder) {
        original = ({})
        start(Drafts.blank(words.path(folder)))
    }
    function start(from) {
        draft = from
        before = from
        advanced = false
        sent = null
        typed.text = ""
        prompt.text = from.prompt
        page.contentY = 0
        backend.check(Drafts.scheduleOf(from))
        name.forceActiveFocus()
    }
    function set(changes) {
        draft = Object.assign({}, draft, changes)
        soon.restart()
    }
    function attach(paths) {
        const found = draft.files.slice()
        paths.forEach(function(path) { if (path !== "" && found.indexOf(path) < 0) found.push(path) })
        set({ files: found })
    }
    // A path left in the box counts, even without pressing Return.
    function addTyped() {
        const path = typed.text.trim()
        typed.text = ""
        if (path !== "") attach([path])
    }
    function save() {
        if (saving) return
        addTyped()
        sent = { draft: draft, asked: backend.save(Drafts.scheduleOf(draft)) }
    }
    function pickModel(id) {
        const chosen = models.find(function(m) { return m.id === id })
        set({ model: id, effort: chosen && chosen.efforts.indexOf(draft.effort) < 0 ? "" : draft.effort })
    }

    function reveal() {
        const item = win.activeFocusItem
        for (let up = item; up; up = up.parent) {
            if (up !== fields) continue
            const top = item.mapToItem(fields, 0, 0).y
            if (top < page.contentY + 40) page.contentY = Math.max(0, top - 40)
            else if (top + item.height > page.contentY + page.height - 20)
                page.contentY = Math.max(0, Math.min(page.contentHeight - page.height, top + item.height - page.height + 40))
            return
        }
    }

    Timer { id: soon; interval: 250; onTriggered: backend.check(Drafts.scheduleOf(root.draft)) }

    Connections {
        target: backend
        enabled: root.visible
        // The answer may come when this form shows another schedule already, or
        // when more was typed since. Neither may be lost.
        function onSaved(asked, id) {
            if (!root.sent || root.sent.asked !== asked) return
            root.before = Object.assign({}, root.sent.draft, { id: id })
            root.draft = Object.assign({}, root.draft, { id: id })
            root.sent = null
            if (!root.dirty) root.closed()
        }
        function onNotSaved(asked) { if (root.sent && root.sent.asked === asked) root.sent = null }
        function onPicked(folder, paths) {
            if (folder) root.set({ folder: words.path(paths[0]) })
            else root.attach(paths)
        }
    }
    Connections {
        target: win
        enabled: root.visible
        // Tabbing to a field below the edge brings it into view.
        function onActiveFocusItemChanged() { Qt.callLater(root.reveal) }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Txt {
            Layout.margins: 20
            Layout.bottomMargin: 14
            Layout.fillWidth: true
            text: root.draft.id ? qsTr("Edit schedule") : qsTr("New schedule")
            font.pixelSize: theme.textSize + 7
            font.bold: true
        }

        Flickable {
            id: page
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentHeight: fields.implicitHeight + 24
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}

            ColumnLayout {
                id: fields
                x: 20
                width: page.width - 40
                spacing: 18

                Rectangle {
                    visible: root.original.needs_approval === true
                    Layout.fillWidth: true
                    implicitHeight: ask.implicitHeight + 24
                    radius: theme.radius
                    color: Qt.alpha(theme.colors.red, 0.1)
                    border.color: theme.colors.red
                    ColumnLayout {
                        id: ask
                        x: 12
                        y: 12
                        width: parent.width - 24
                        spacing: 10
                        Txt {
                            Layout.fillWidth: true
                            text: qsTr("%1 added this, and it may do anything without asking. Read the prompt before you approve it.").arg(root.original.added_by || qsTr("An agent"))
                            wrapMode: Text.Wrap
                        }
                        Btn {
                            objectName: "approve"
                            // What is approved is what was saved, not what is typed here.
                            enabled: !root.dirty
                            text: qsTr("Approve")
                            onClicked: { backend.approve(root.original.id, root.original.seen); root.closed() }
                        }
                    }
                }

                Field {
                    label: qsTr("Name")
                    Entry {
                        id: name
                        objectName: "formName"
                        Layout.fillWidth: true
                        text: root.draft.name
                        placeholderText: qsTr("Morning review")
                        onTextEdited: root.set({ name: text })
                    }
                }
                Field {
                    label: qsTr("Folder")
                    wrong: root.problem.message !== "" && !root.bypassProblem
                    hint: wrong ? root.problem.message : qsTr("Threads appear under this project.")
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Entry {
                            objectName: "formFolder"
                            Layout.fillWidth: true
                            text: root.draft.folder
                            placeholderText: "~/Projects/app"
                            onTextEdited: root.set({ folder: text })
                        }
                        Btn { text: qsTr("Choose…"); onClicked: backend.pick(true, root.draft.folder) }
                    }
                }
                Btn {
                    visible: !!root.problem.fix && !root.bypassProblem
                    text: words.fix(root.problem.fix)
                    onClicked: backend.fix(root.problem.fix, root.draft.folder, root.draft.agent)
                }
                Field {
                    label: qsTr("When")
                    wrong: !!root.checked.error
                    hint: root.checked.error ? root.checked.error
                        : (root.checked.next || []).length === 0 ? ""
                        : qsTr("Next: %1").arg(root.checked.next.map(function(at) { return words.moment(at) }).join(", "))
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Pick {
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            options: [{ value: "daily", label: qsTr("Every day at") }, { value: "weekdays", label: qsTr("Weekdays at") },
                                { value: "weekends", label: qsTr("Weekends at") }, { value: "days", label: qsTr("Chosen days at") },
                                { value: "cron", label: qsTr("Cron expression") }]
                            current: root.draft.repeat
                            onChosen: function(value) { root.set({ repeat: value }) }
                        }
                        Entry {
                            readonly property bool cron: root.draft.repeat === "cron"
                            objectName: "formTimes"
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            text: cron ? root.draft.cron : root.draft.times
                            placeholderText: cron ? "0 9 * * 1-5" : "09:00, 17:30"
                            onTextEdited: root.set(cron ? { cron: text } : { times: text })
                        }
                    }
                    Flow {
                        visible: root.draft.repeat === "days"
                        Layout.fillWidth: true
                        spacing: 6
                        Repeater {
                            model: Drafts.EVERY_DAY
                            Btn {
                                required property int modelData
                                chosen: root.draft.days.indexOf(modelData) >= 0
                                text: words.locale().dayName(modelData, Locale.ShortFormat)
                                onClicked: root.set({ days: chosen ? root.draft.days.filter(function(day) { return day !== modelData }) : root.draft.days.concat([modelData]) })
                            }
                        }
                    }
                }
                Field {
                    label: qsTr("Prompt")
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: Math.max(150, prompt.implicitHeight)
                        radius: theme.radius
                        color: Qt.alpha(theme.foreground, 0.05)
                        border.color: prompt.activeFocus ? theme.accent : Qt.alpha(theme.foreground, 0.3)
                        TextArea {
                            id: prompt
                            objectName: "formPrompt"
                            anchors.fill: parent
                            padding: 10
                            wrapMode: TextEdit.Wrap
                            textFormat: TextEdit.PlainText
                            color: theme.foreground
                            placeholderText: qsTr("Look through yesterday's commits and tell me what needs attention.")
                            placeholderTextColor: Qt.alpha(theme.foreground, 0.45)
                            selectionColor: theme.accent
                            selectedTextColor: theme.accentForeground
                            font.family: "monospace"
                            font.pixelSize: theme.textSize + 1
                            background: null
                            onTextChanged: if (text !== root.draft.prompt) root.set({ prompt: text })
                            KeyNavigation.priority: KeyNavigation.BeforeItem
                            KeyNavigation.tab: typed
                        }
                    }
                }
                Field {
                    label: qsTr("Files")
                    hint: root.draft.files.length > 0 ? qsTr("Each run gets these files as they are at that moment.") : ""
                    Repeater {
                        model: root.draft.files
                        RowLayout {
                            id: attached
                            required property string modelData
                            Layout.fillWidth: true
                            Txt { Layout.fillWidth: true; text: "󰏢 " + words.path(attached.modelData); elide: Text.ElideMiddle }
                            Btn {
                                bordered: false
                                glyph: "󰅖"
                                tip: qsTr("Remove")
                                onClicked: root.set({ files: root.draft.files.filter(function(path) { return path !== attached.modelData }) })
                            }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Entry { id: typed; Layout.fillWidth: true; placeholderText: qsTr("Paste a path"); onAccepted: root.addTyped() }
                        Btn { text: qsTr("Choose…"); onClicked: backend.pick(false, root.draft.folder) }
                    }
                }
                Field {
                    label: qsTr("Agent")
                    Pick {
                        Layout.fillWidth: true
                        options: [{ value: "default", label: root.defaultAgent === "" ? qsTr("Omarchy default")
                            : qsTr("Omarchy default (%1)").arg((root.agents.find(function(a) { return a.id === root.defaultAgent }) || { name: root.defaultAgent }).name) }]
                            .concat(root.agents.map(function(a) { return { value: a.id, label: a.name } }))
                        current: root.draft.agent
                        onChosen: function(value) { if (value !== root.draft.agent) root.set({ agent: value, model: "", effort: "" }) }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Field {
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                        label: qsTr("Model")
                        hint: root.model ? root.model.detail || "" : ""
                        Pick {
                            Layout.fillWidth: true
                            // A model that is gone from the list stays chosen until you change it.
                            options: root.models.map(function(m) { return { value: m.id, label: m.name } })
                                .concat(root.model || root.draft.model === "" ? [] : [{ value: root.draft.model, label: root.draft.model }])
                            current: root.draft.model
                            onChosen: function(value) { root.pickModel(value) }
                        }
                    }
                    Field {
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                        label: qsTr("Effort")
                        Pick {
                            Layout.fillWidth: true
                            enabled: root.efforts.length > 0
                            options: [{ value: "", label: root.efforts.length > 0 ? qsTr("Default") : qsTr("Not adjustable") }]
                                .concat(root.efforts.map(function(id) { return { value: id, label: words.effort(id) } }))
                            current: root.draft.effort
                            onChosen: function(value) { root.set({ effort: value }) }
                        }
                    }
                }
                Field {
                    label: qsTr("Permissions")
                    wrong: root.draft.permission === "bypassPermissions"
                    hint: root.bypassProblem ? root.problem.message
                        : root.draft.permission === "auto" && root.model && !root.model.auto
                        ? qsTr("%1 has no auto mode. Claude will ask before changes instead.").arg(root.model.name)
                        : words.permissionHint(root.draft.permission)
                    Pick {
                        Layout.fillWidth: true
                        options: root.permissions.map(function(p) { return { value: p.id, label: words.permission(p.id, p.name) } })
                        current: root.draft.permission
                        onChosen: function(value) { root.set({ permission: value }) }
                    }
                }
                Btn {
                    visible: root.bypassProblem
                    text: words.fix("bypass")
                    onClicked: backend.fix("bypass", root.draft.folder, root.draft.agent)
                }
                Btn {
                    bordered: false
                    horizontalPadding: 0
                    glyph: root.advanced ? "󰅀" : win.rightToLeft ? "󰅁" : "󰅂"
                    text: qsTr("Advanced")
                    onClicked: root.advanced = !root.advanced
                }
                Repeater {
                    model: root.advanced ? [
                        { key: "missed", label: qsTr("If the computer was off or asleep"), choices: [
                            { value: "run", label: qsTr("Run when it's back"), hint: qsTr("Several missed runs become one.") }, { value: "skip", label: qsTr("Skip it"), hint: "" }] },
                        { key: "overlap", label: qsTr("If the previous run is still going"), choices: [
                            { value: "skip", label: qsTr("Skip the new one"), hint: "" }, { value: "allow", label: qsTr("Start it anyway"), hint: "" }] },
                        { key: "workspace", label: qsTr("Where it works"), choices: [
                            { value: "folder", label: qsTr("In the folder"), hint: "" },
                            { value: "copy", label: qsTr("In a separate git copy"), hint: qsTr("Claude makes a git worktree, and the thread is listed under that worktree.") }] }
                    ] : []
                    Field {
                        id: setting
                        required property var modelData
                        label: modelData.label
                        hint: modelData.choices.find(function(c) { return c.value === root.draft[setting.modelData.key] }).hint
                        Flow {
                            Layout.fillWidth: true
                            spacing: 8
                            Repeater {
                                model: setting.modelData.choices
                                Btn {
                                    required property var modelData
                                    chosen: root.draft[setting.modelData.key] === modelData.value
                                    text: modelData.label
                                    onClicked: { const change = {}; change[setting.modelData.key] = modelData.value; root.set(change) }
                                }
                            }
                        }
                    }
                }
            }
        }

        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Qt.alpha(theme.foreground, 0.15) }
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 14
            spacing: 8
            Btn {
                visible: !!root.draft.id
                glyph: "󰩺"
                text: qsTr("Delete")
                tint: theme.colors.red
                onClicked: win.askDelete([root.draft.id])
            }
            Item { Layout.fillWidth: true }
            Btn { text: qsTr("Cancel"); onClicked: win.closeForm() }
            Btn {
                objectName: "formSave"
                primary: true
                enabled: !root.saving
                text: root.draft.id ? qsTr("Save") : qsTr("Add schedule")
                onClicked: root.save()
            }
        }
    }
}
