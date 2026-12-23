import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: root

    property bool narrow: false
    property bool editing: false
    property alias form: editor
    property var marked: []  // ids
    readonly property var current: list.currentIndex >= 0 ? backend.schedules[list.currentIndex] : undefined

    // Whatever is no longer shown is no longer marked either.
    readonly property var chosen: marked.filter(function(id) { return backend.schedules.some(function(s) { return s.id === id }) })

    function edit(schedule) { editing = true; editor.load(schedule) }
    function create(folder) { editing = true; editor.blank(folder) }
    function mark(id) { marked = marked.indexOf(id) >= 0 ? marked.filter(function(other) { return other !== id }) : marked.concat([id]) }
    function markAll() { marked = chosen.length === backend.schedules.length ? [] : backend.schedules.map(function(s) { return s.id }) }
    function move(by) { if (list.count > 0) list.currentIndex = Math.max(0, Math.min(list.count - 1, list.currentIndex + by)) }
    // What a key acts on: the marked ones, or else the one under the cursor.
    function targets() { return chosen.length > 0 ? chosen : current ? [current.id] : [] }
    function flip() {
        const ids = targets()
        const on = ids.some(function(id) { return !backend.schedule(id).enabled })
        backend.act(on ? "resume" : "pause", ids)
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        ColumnLayout {
            visible: !(root.narrow && root.editing)
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            spacing: 0

            RowLayout {
                Layout.fillWidth: true
                Layout.margins: 16
                Layout.bottomMargin: 12
                spacing: 8
                Txt {
                    Layout.fillWidth: true
                    text: root.chosen.length > 0 ? qsTr("%Ln marked", "", root.chosen.length) : qsTr("Schedules")
                    font.pixelSize: theme.textSize + 5
                    font.bold: true
                    elide: Text.ElideRight
                }
                Btn { visible: root.chosen.length > 0; objectName: "bulkOn"; text: qsTr("Turn on"); onClicked: backend.act("resume", root.chosen) }
                Btn { visible: root.chosen.length > 0; objectName: "bulkOff"; text: qsTr("Turn off"); onClicked: backend.act("pause", root.chosen) }
                Btn { visible: root.chosen.length > 0; glyph: "󰐊"; tip: qsTr("Run now"); onClicked: backend.act("run-now", root.chosen) }
                Btn { visible: root.chosen.length > 0; glyph: "󰩺"; tint: theme.colors.red; tip: qsTr("Delete"); onClicked: win.askDelete(root.chosen) }
                Btn { visible: root.chosen.length > 0; glyph: "󰅖"; tip: qsTr("Unmark all"); onClicked: root.marked = [] }
                Btn { visible: root.chosen.length === 0; primary: true; glyph: "󰐕"; text: qsTr("New schedule"); onClicked: win.create() }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Qt.alpha(theme.foreground, 0.15) }

            ListView {
                id: list
                objectName: "schedules"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.leftMargin: 8
                Layout.rightMargin: 8
                clip: true
                topMargin: 8
                bottomMargin: 8
                spacing: 4
                boundsBehavior: Flickable.StopAtBounds
                highlightMoveDuration: 0
                ScrollBar.vertical: Bar {}

                function take() {
                    const at = root.current ? root.current.id : ""
                    const y = contentY
                    model = backend.schedules
                    contentY = y
                    currentIndex = Math.max(0, backend.schedules.findIndex(function(s) { return s.id === at }))
                }
                Component.onCompleted: take()
                Connections { target: backend; function onChanged() { list.take() } }

                delegate: Rectangle {
                    id: line
                    required property var modelData
                    required property int index
                    readonly property bool marked: root.marked.indexOf(modelData.id) >= 0
                    readonly property bool waits: modelData.needs_approval
                    width: ListView.view.width
                    implicitHeight: facts.implicitHeight + 24
                    radius: theme.radius
                    color: ListView.isCurrentItem ? theme.colors.selection : over.hovered ? Qt.alpha(theme.foreground, 0.06) : "transparent"

                    HoverHandler { id: over }
                    TapHandler { onTapped: { list.currentIndex = line.index; win.edit(line.modelData) } }

                    RowLayout {
                        id: facts
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.leftMargin: 8
                        anchors.rightMargin: 12
                        spacing: 10
                        Btn {
                            objectName: "mark"
                            focusPolicy: Qt.NoFocus
                            bordered: false
                            glyph: line.marked ? "󰄲" : "󰄱"
                            tint: line.marked ? theme.accent : Qt.alpha(theme.foreground, 0.5)
                            tip: qsTr("Mark")
                            onClicked: { list.currentIndex = line.index; root.mark(line.modelData.id) }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            opacity: line.modelData.enabled ? 1 : 0.6
                            Txt { Layout.fillWidth: true; text: line.modelData.name; font.bold: true; font.pixelSize: theme.textSize + 2; elide: Text.ElideRight }
                            Txt { Layout.fillWidth: true; text: words.when(line.modelData.when) + " · " + words.path(line.modelData.folder); dim: true; elide: Text.ElideRight }
                            Txt {
                                visible: !!line.modelData.blocked
                                Layout.fillWidth: true
                                text: qsTr("Won't run: %1").arg(line.modelData.blocked || "")
                                color: theme.colors.red
                                wrapMode: Text.Wrap
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Txt {
                                    visible: text !== ""
                                    text: line.waits ? qsTr("Waiting for your approval") : !line.modelData.enabled ? qsTr("Off")
                                        : line.modelData.next ? qsTr("Next %1").arg(words.moment(line.modelData.next)) : ""
                                    dim: true
                                    color: line.waits ? theme.colors.red : Qt.alpha(theme.foreground, 0.62)
                                }
                                Txt {
                                    visible: !!line.modelData.last
                                    readonly property string status: line.modelData.last ? line.modelData.last.status : ""
                                    text: words.glyph(status) + " " + words.status(status)
                                    color: words.tint(status)
                                }
                                Txt {
                                    visible: !!line.modelData.added_by
                                    Layout.fillWidth: true
                                    text: qsTr("Added by %1").arg(line.modelData.added_by)
                                    dim: true
                                    elide: Text.ElideRight
                                }
                            }
                        }
                        Btn {
                            focusPolicy: Qt.NoFocus
                            bordered: false
                            glyph: "󰐊"
                            tip: qsTr("Run now")
                            enabled: !line.waits
                            onClicked: backend.act("run-now", [line.modelData.id])
                        }
                        Toggle {
                            visible: !line.waits
                            objectName: "switch"
                            focusPolicy: Qt.NoFocus
                            on: line.modelData.enabled
                            Accessible.name: line.modelData.name
                            onClicked: backend.act(line.modelData.enabled ? "pause" : "resume", [line.modelData.id])
                        }
                        // Opens a window that shows all of it, and asks there.
                        Btn { visible: line.waits; objectName: "review"; focusPolicy: Qt.NoFocus; text: qsTr("Review"); onClicked: backend.approve(line.modelData.id) }
                    }
                }

                Txt {
                    anchors.centerIn: parent
                    width: parent.width - 48
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    visible: backend.ready && list.count === 0
                    dim: true
                    text: backend.filters.folder ? qsTr("Nothing is scheduled in this folder.") : qsTr("Nothing scheduled yet. Press N to add your first schedule.")
                }
            }
        }
        Rectangle { visible: root.editing && !root.narrow; Layout.fillHeight: true; implicitWidth: 1; color: Qt.alpha(theme.foreground, 0.15) }
        ScheduleForm {
            id: editor
            visible: root.editing
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            onClosed: root.editing = false
        }
    }
}
