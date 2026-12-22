import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: root

    property bool narrow: false
    // On a narrow window the list and the conversation take turns.
    property bool reading: false

    readonly property var statuses: ["needs_you", "running", "done", "failed", "skipped", "stopped"]
    readonly property bool filtered: ["folder", "status", "schedule", "model", "text"].some(function(key) { return !!backend.filters[key] })

    function focusSearch() { reading = false; search.forceActiveFocus(); search.selectAll() }
    function leaveSearch() { list.forceActiveFocus() }
    function move(by) {
        const next = Math.max(0, Math.min(list.count - 1, list.currentIndex + by))
        if (list.count > 0) backend.selected = backend.runs[next].id
    }
    function clear() { search.text = ""; backend.clearFilters() }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Flow {
            id: tools
            visible: !(root.narrow && root.reading)
            Layout.fillWidth: true
            Layout.margins: 16
            Layout.bottomMargin: 12
            spacing: 8

            Entry {
                id: search
                objectName: "search"
                // Fills what the filters leave of the line, or takes one of its own.
                readonly property real room: tools.width - picks.implicitWidth - tools.spacing
                width: room < 220 ? tools.width : room
                placeholderText: qsTr("Search names, folders and conversations")
                onTextEdited: backend.filter("text", text)
                Keys.onEscapePressed: { if (text !== "") { text = ""; backend.filter("text", "") } root.leaveSearch() }
                Keys.onDownPressed: root.leaveSearch()
                Keys.onReturnPressed: root.leaveSearch()
            }
            Row {
                id: picks
                spacing: 8
                Pick {
                    objectName: "statusPick"
                    width: 140
                    options: [{ value: "", label: qsTr("Any status") }].concat(root.statuses.map(function(id) { return { value: id, label: words.status(id) } }))
                    current: backend.filters.status || ""
                    onChosen: function(value) { backend.filter("status", value) }
                }
                Pick {
                    width: 160
                    options: [{ value: "", label: qsTr("Any schedule") }].concat(backend.schedules.map(function(s) { return { value: s.id, label: s.name } }))
                    current: backend.filters.schedule || ""
                    onChosen: function(value) { backend.filter("schedule", value) }
                }
                Pick {
                    visible: backend.models.length > 0
                    width: 140
                    options: [{ value: "", label: qsTr("Any model") }].concat(backend.models.map(function(id) { return { value: id, label: words.model(id) } }))
                    current: backend.filters.model || ""
                    onChosen: function(value) { backend.filter("model", value) }
                }
                Pick {
                    objectName: "groupPick"
                    width: 150
                    options: [{ value: "time", label: qsTr("By day") }, { value: "folder", label: qsTr("By folder") }, { value: "schedule", label: qsTr("By schedule") }]
                    current: backend.grouping
                    onChosen: function(value) { backend.grouping = value }
                }
            }
        }
        Rectangle { visible: tools.visible; Layout.fillWidth: true; implicitHeight: 1; color: Qt.alpha(theme.foreground, 0.15) }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            Item {
                visible: !(root.narrow && root.reading)
                Layout.fillHeight: true
                Layout.fillWidth: root.narrow
                Layout.preferredWidth: root.narrow ? -1 : Math.min(430, root.width * 0.4)

                ListView {
                    id: list
                    objectName: "runs"
                    anchors.fill: parent
                    anchors.leftMargin: 8
                    anchors.rightMargin: 8
                    clip: true
                    focus: true
                    topMargin: 8
                    bottomMargin: 8
                    boundsBehavior: Flickable.StopAtBounds
                    highlightMoveDuration: 0
                    ScrollBar.vertical: Bar {}

                    // A new list keeps its place, since it changes under you.
                    function take() {
                        const y = contentY
                        model = backend.runs
                        contentY = Math.max(-topMargin, Math.min(y, contentHeight - height + bottomMargin))
                        follow()
                    }
                    function follow() {
                        currentIndex = backend.runs.findIndex(function(run) { return run.id === backend.selected })
                        if (currentIndex === 0) positionViewAtBeginning()
                        else if (currentIndex > 0) positionViewAtIndex(currentIndex, ListView.Contain)
                    }
                    Component.onCompleted: take()
                    Connections {
                        target: backend
                        function onChanged() { list.take() }
                        function onSelectedChanged() { list.follow() }
                    }

                    delegate: Column {
                        id: line
                        required property var modelData
                        required property int index
                        width: ListView.view.width

                        Txt {
                            visible: line.modelData.first
                            width: parent.width
                            leftPadding: 10
                            topPadding: line.index === 0 ? 6 : 18
                            bottomPadding: 6
                            text: backend.grouping === "time" ? words.day(line.modelData.group)
                                : backend.grouping === "folder" ? words.path(line.modelData.group) : line.modelData.group
                            dim: true
                            font.bold: true
                            font.pixelSize: theme.textSize
                            elide: Text.ElideMiddle
                        }
                        Rectangle {
                            width: parent.width
                            implicitHeight: facts.implicitHeight + 18
                            radius: theme.radius
                            color: line.ListView.isCurrentItem ? theme.colors.selection
                                : over.hovered ? Qt.alpha(theme.foreground, 0.06) : "transparent"

                            HoverHandler { id: over }
                            TapHandler {
                                onTapped: { backend.selected = line.modelData.id; root.reading = true; list.forceActiveFocus() }
                                onDoubleTapped: if (line.modelData.session) backend.open(line.modelData.id, false)
                            }

                            Txt {
                                id: mark
                                anchors.left: parent.left
                                anchors.leftMargin: 10
                                y: 9
                                text: words.glyph(line.modelData.status)
                                color: words.tint(line.modelData.status)
                                font.pixelSize: theme.textSize + 4
                            }
                            Column {
                                id: facts
                                anchors.left: mark.right
                                anchors.right: parent.right
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                y: 9
                                spacing: 3
                                Txt { width: parent.width; text: line.modelData.name; elide: Text.ElideRight }
                                Txt {
                                    width: parent.width
                                    text: [backend.grouping === "time" ? words.time(line.modelData.started) : words.moment(line.modelData.started),
                                           backend.grouping === "folder" ? words.status(line.modelData.status) : words.folder(line.modelData.folder)].join(" · ")
                                    dim: true
                                    font.pixelSize: theme.textSize
                                    elide: Text.ElideRight
                                }
                                Txt {
                                    visible: text !== ""
                                    width: parent.width
                                    text: line.modelData.line || line.modelData.message || ""
                                    color: line.modelData.line ? theme.accent : words.tint(line.modelData.status)
                                    font.pixelSize: theme.textSize
                                    elide: Text.ElideRight
                                    maximumLineCount: 2
                                    wrapMode: Text.Wrap
                                }
                            }
                        }
                    }
                }

                ColumnLayout {
                    anchors.centerIn: parent
                    width: parent.width - 48
                    visible: backend.ready && list.count === 0 && !backend.searching
                    spacing: 14
                    Txt {
                        objectName: "noRuns"
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        dim: true
                        text: root.filtered ? qsTr("Nothing matches.")
                            : backend.allSchedules.length > 0 ? qsTr("No runs yet. They appear here when a schedule starts one.")
                            : qsTr("Nothing scheduled yet. Press N to add your first schedule.")
                    }
                    Btn {
                        visible: root.filtered
                        Layout.alignment: Qt.AlignHCenter
                        text: qsTr("Show everything")
                        onClicked: root.clear()
                    }
                }
            }
            Rectangle { visible: !root.narrow; Layout.fillHeight: true; implicitWidth: 1; color: Qt.alpha(theme.foreground, 0.15) }
            ThreadPane {
                visible: !root.narrow || root.reading
                Layout.fillWidth: true
                Layout.fillHeight: true
                showBack: root.narrow
                onBackRequested: root.reading = false
            }
        }
    }
}
