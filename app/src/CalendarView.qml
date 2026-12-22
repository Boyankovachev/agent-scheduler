import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: root
    property bool narrow: false

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            Layout.bottomMargin: 12
            spacing: 8
            Txt {
                objectName: "weekTitle"
                Layout.fillWidth: true
                text: qsTr("%1 to %2").arg(words.date(backend.weekStart).toLocaleString(words.locale(), "d MMMM")).arg(words.date(backend.weekStart, 6).toLocaleString(words.locale(), "d MMMM yyyy"))
                font.pixelSize: theme.textSize + 5
                font.bold: true
                elide: Text.ElideRight
            }
            Btn { glyph: win.rightToLeft ? "󰅂" : "󰅁"; tip: qsTr("Week before"); onClicked: backend.showWeek(-1) }
            Btn { text: qsTr("Today"); onClicked: backend.showWeek(0) }
            Btn { glyph: win.rightToLeft ? "󰅁" : "󰅂"; tip: qsTr("Week after"); onClicked: backend.showWeek(1) }
            Btn { primary: true; glyph: "󰐕"; text: qsTr("New schedule"); onClicked: win.create() }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Qt.alpha(theme.foreground, 0.15) }

        Flickable {
            id: page
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentHeight: Math.max(height, week.implicitHeight)
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}

            GridLayout {
                id: week
                width: page.width
                height: page.contentHeight
                columns: root.narrow ? 1 : 7
                columnSpacing: 0
                rowSpacing: 0
                Repeater {
                    model: backend.week
                    Rectangle {
                        id: day
                        required property var modelData
                        readonly property bool today: words.away(words.date(modelData.day)) === 0
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        // The same share for every day, whatever its names need.
                        Layout.preferredWidth: 1
                        Layout.minimumWidth: 0
                        implicitHeight: entries.implicitHeight + 20
                        color: today ? Qt.alpha(theme.accent, 0.08) : "transparent"
                        border.width: 0

                        Rectangle {
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            width: root.narrow ? parent.width : 1
                            height: root.narrow ? 1 : parent.height
                            color: Qt.alpha(theme.foreground, 0.12)
                        }
                        Column {
                            id: entries
                            x: 8
                            y: 10
                            width: parent.width - 16
                            spacing: 6
                            Txt {
                                objectName: day.today ? "today" : "day"
                                width: parent.width
                                bottomPadding: 6
                                text: words.date(day.modelData.day).toLocaleString(words.locale(), "ddd d")
                                color: day.today ? theme.accent : Qt.alpha(theme.foreground, 0.62)
                                font.bold: true
                                elide: Text.ElideRight
                            }
                            Repeater {
                                model: day.modelData.entries
                                AbstractButton {
                                    id: entry
                                    required property var modelData
                                    readonly property bool coming: modelData.status === "coming"
                                    readonly property bool takesReturn: true
                                    objectName: coming ? "coming" : "past"
                                    width: entries.width
                                    padding: 7
                                    hoverEnabled: true
                                    focusPolicy: Qt.TabFocus
                                    Accessible.name: modelData.name
                                    Keys.onReturnPressed: click()
                                    Tip { visible: entry.hovered; text: entry.modelData.name + "\n" + words.status(entry.modelData.status) }
                                    onClicked: coming ? win.editId(modelData.schedule) : win.read(modelData.run)
                                    contentItem: Column {
                                        spacing: 2
                                        Txt {
                                            width: parent.width
                                            text: words.glyph(entry.modelData.status) + " " + words.time(entry.modelData.at)
                                            color: words.tint(entry.modelData.status)
                                            font.pixelSize: theme.textSize
                                            elide: Text.ElideRight
                                        }
                                        Txt { width: parent.width; text: entry.modelData.name; font.pixelSize: theme.textSize; elide: Text.ElideRight; dim: entry.coming }
                                        Txt {
                                            visible: entry.modelData.more > 0
                                            width: parent.width
                                            text: visible ? qsTr("and %Ln more", "", entry.modelData.more) : ""
                                            dim: true
                                            font.pixelSize: theme.textSize - 1
                                            elide: Text.ElideRight
                                        }
                                    }
                                    background: Rectangle {
                                        radius: theme.radius
                                        color: entry.hovered ? theme.colors.selection : entry.coming ? "transparent" : Qt.alpha(theme.foreground, 0.07)
                                        border.width: entry.visualFocus ? 2 : entry.coming ? 1 : 0
                                        border.color: entry.visualFocus ? theme.accent : Qt.alpha(theme.foreground, 0.25)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
