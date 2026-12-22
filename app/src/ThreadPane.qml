import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// One run: what it was, what you can do with it, and what was said.
Item {
    id: root

    property bool showBack: false
    signal backRequested()

    readonly property var run: backend.run
    readonly property bool some: run.id !== undefined
    readonly property var from: some && backend.allSchedules.length > 0 ? backend.schedule(run.schedule) : ({})
    readonly property bool busy: run.status === "running" || run.status === "starting"

    Txt {
        anchors.centerIn: parent
        visible: !root.some
        text: qsTr("Pick a run to read its conversation.")
        dim: true
    }

    ColumnLayout {
        anchors.fill: parent
        visible: root.some
        spacing: 0

        ColumnLayout {
            Layout.fillWidth: true
            Layout.margins: 20
            Layout.bottomMargin: 14
            spacing: 6

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Btn {
                    visible: root.showBack
                    bordered: false
                    glyph: win.rightToLeft ? "󰁔" : "󰁍"
                    tip: qsTr("Back")
                    onClicked: root.backRequested()
                }
                Txt {
                    objectName: "runTitle"
                    Layout.fillWidth: true
                    text: root.run.name || ""
                    font.pixelSize: theme.textSize + 7
                    font.bold: true
                    elide: Text.ElideRight
                }
            }
            RowLayout {
                spacing: 6
                Txt { text: words.glyph(root.run.status); color: words.tint(root.run.status); font.pixelSize: theme.textSize + 3 }
                Txt { text: words.status(root.run.status); color: words.tint(root.run.status) }
                Txt { text: "· " + words.moment(root.run.started); dim: true }
                Txt { visible: words.took(root.run) !== "" && root.run.status !== "skipped"; text: "· " + words.took(root.run); dim: true }
            }
            Txt {
                Layout.fillWidth: true
                text: [words.path(root.run.folder), root.run.model ? words.model(root.run.model) : "",
                       root.run.effort ? words.effort(root.run.effort) : ""].filter(Boolean).join(" · ")
                dim: true
                elide: Text.ElideMiddle
            }
            Txt {
                visible: text !== ""
                Layout.fillWidth: true
                text: root.run.message || ""
                color: root.run.status === "skipped" ? Qt.alpha(theme.foreground, 0.62) : theme.colors.red
                wrapMode: Text.Wrap
            }
            Flow {
                Layout.fillWidth: true
                Layout.topMargin: 6
                spacing: 8
                Btn {
                    visible: !!root.run.session
                    objectName: "openTerminal"
                    primary: true
                    glyph: "󰆍"
                    text: qsTr("Open in terminal")
                    onClicked: backend.open(root.run.id, false)
                }
                Btn {
                    visible: !!root.run.session
                    objectName: "openDesktop"
                    glyph: "󰍹"
                    text: qsTr("Open in Claude app")
                    // Opening it there would cut the work off.
                    enabled: !root.busy && root.run.status !== "needs_you"
                    onClicked: backend.open(root.run.id, true)
                }
                Btn {
                    visible: !!root.run.fix && !root.run.session
                    primary: true
                    text: words.fix(root.run.fix)
                    onClicked: backend.fix(root.run.fix, root.run.folder, root.run.agent)
                }
                Btn {
                    visible: root.from.id !== undefined
                    glyph: "󰐊"
                    text: qsTr("Run again")
                    enabled: !root.from.needs_approval
                    onClicked: backend.act("run-now", [root.from.id])
                }
                Btn {
                    visible: root.from.id !== undefined
                    glyph: "󰏫"
                    text: qsTr("Edit schedule")
                    onClicked: win.edit(root.from)
                }
            }
        }

        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Qt.alpha(theme.foreground, 0.15) }

        ListView {
            id: list
            objectName: "thread"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            topMargin: 18
            bottomMargin: 18
            spacing: 16
            boundsBehavior: Flickable.StopAtBounds
            // Long answers differ a lot in height; laying more of them out
            // ahead keeps the scroll bar steady.
            cacheBuffer: 4000
            ScrollBar.vertical: Bar {}

            // A reload while reading must not move the page.
            property string shown
            property int known: 0
            function take() {
                if (backend.threadLoading) return
                const sameRun = shown === backend.selected
                const atEnd = atYEnd
                const y = contentY
                model = backend.thread
                if (!sameRun) positionViewAtIndex(count - 1, ListView.Beginning)
                else if (count > known && atEnd) positionViewAtEnd()
                else contentY = y
                shown = backend.selected
                known = count
            }
            Component.onCompleted: take()
            Connections { target: backend; function onThreadChanged() { list.take() } }

            delegate: Item {
                id: said
                required property var modelData
                readonly property bool you: modelData.role === "you"
                readonly property bool steps: modelData.role === "tool"
                property bool open: false
                width: ListView.view.width
                implicitHeight: steps ? stepList.implicitHeight : bubble.implicitHeight

                Column {
                    id: stepList
                    visible: said.steps
                    x: 20
                    width: parent.width - 40
                    spacing: 3
                    Btn {
                        anchors.left: parent.left
                        bordered: false
                        horizontalPadding: 0
                        verticalPadding: 0
                        tint: Qt.alpha(theme.foreground, 0.62)
                        glyph: said.open ? "󰅀" : win.rightToLeft ? "󰅁" : "󰅂"
                        text: said.steps ? qsTr("%Ln steps", "", said.modelData.steps.length) : ""
                        onClicked: said.open = !said.open
                    }
                    Repeater {
                        model: said.open && said.steps ? said.modelData.steps : []
                        Txt {
                            required property string modelData
                            x: 24
                            width: stepList.width - 24
                            text: modelData
                            dim: true
                            font.pixelSize: theme.textSize
                            wrapMode: Text.Wrap
                        }
                    }
                }

                Rectangle {
                    id: bubble
                    visible: !said.steps
                    x: 20
                    width: parent.width - 40
                    implicitHeight: words_.implicitHeight + (said.you ? 20 : 0)
                    radius: theme.radius
                    color: said.you ? Qt.alpha(theme.foreground, 0.07) : "transparent"

                    Rectangle {
                        visible: said.you
                        anchors.left: parent.left
                        width: 2
                        height: parent.height
                        color: theme.accent
                    }
                    TextEdit {
                        id: words_
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.leftMargin: said.you ? 14 : 0
                        anchors.rightMargin: said.you ? 14 : 0
                        readOnly: true
                        selectByMouse: true
                        activeFocusOnTab: false
                        textFormat: TextEdit.PlainText
                        color: theme.foreground
                        selectionColor: theme.accent
                        selectedTextColor: theme.accentForeground
                        font.family: "monospace"
                        font.pixelSize: theme.textSize + 1
                        wrapMode: TextEdit.Wrap
                        // Only the agent writes Markdown. Your prompt is shown as typed.
                        function render() {
                            if (said.steps) return
                            if (said.you) text = said.modelData.text
                            else backend.showMarkdown(textDocument, said.modelData.text, Qt.alpha(theme.foreground, 0.1))
                        }
                        Component.onCompleted: render()
                        Connections { target: theme; function onChanged() { words_.render() } }
                        onLinkActivated: function(link) { if (/^https?:\/\//.test(link)) Qt.openUrlExternally(link) }
                        HoverHandler { cursorShape: words_.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.IBeamCursor }
                    }
                }
            }

            footer: Item {
                width: ListView.view.width
                implicitHeight: root.busy ? 40 : 0
                Txt { visible: root.busy; x: 20; anchors.bottom: parent.bottom; text: "󰦖 " + qsTr("Still working…"); color: theme.accent }
            }

            Txt {
                anchors.centerIn: parent
                width: parent.width - 80
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                visible: list.count === 0 && !root.busy
                text: backend.threadLoading ? qsTr("Loading…")
                    : root.run.session ? qsTr("The conversation can't be shown here. You can still open it with the buttons above.")
                    : qsTr("No thread was started.")
                dim: true
            }
        }
    }
}
