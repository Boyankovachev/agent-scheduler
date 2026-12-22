import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: root
    property bool small: false
    signal helpRequested()

    color: theme.colors.dark_background || Qt.darker(theme.background, theme.light ? 1.04 : 1.25)
    implicitWidth: small ? 56 : 240

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.small ? 6 : 12
        spacing: 2

        SideItem {
            objectName: "sideRuns"
            small: root.small
            glyph: "󰋚"
            text: qsTr("Runs")
            count: backend.runCount
            alerts: backend.waitingRuns
            chosen: win.view === "runs"
            onClicked: win.show("runs")
        }
        SideItem {
            objectName: "sideCalendar"
            small: root.small
            glyph: "󰃭"
            text: qsTr("Calendar")
            chosen: win.view === "calendar"
            onClicked: win.show("calendar")
        }
        SideItem {
            objectName: "sideSchedules"
            small: root.small
            glyph: "󰅐"
            text: qsTr("Schedules")
            count: backend.allSchedules.length
            alerts: backend.waitingSchedules
            chosen: win.view === "schedules"
            onClicked: win.show("schedules")
        }

        Txt {
            visible: !root.small
            Layout.topMargin: 18
            Layout.bottomMargin: 4
            Layout.leftMargin: 12
            text: qsTr("Folders")
            dim: true
            font.bold: true
            font.pixelSize: theme.textSize
        }

        ListView {
            id: folders
            visible: !root.small
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}
            model: [{ path: "", runs: backend.runCount, waiting: 0 }].concat(backend.folders)
            delegate: SideItem {
                required property var modelData
                width: ListView.view.width
                text: modelData.path === "" ? qsTr("All folders") : words.folder(modelData.path)
                tip: modelData.path === "" ? text : words.path(modelData.path)
                count: modelData.runs || 0
                alerts: modelData.waiting || 0
                chosen: (backend.filters.folder || "") === modelData.path
                onClicked: backend.filter("folder", modelData.path)
            }
        }
        Item { visible: root.small; Layout.fillHeight: true }

        RowLayout {
            visible: !root.small
            Layout.fillWidth: true
            Layout.margins: 12
            spacing: 10
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Txt { Layout.fillWidth: true; text: qsTr("Run while I'm logged out"); wrapMode: Text.Wrap; font.pixelSize: theme.textSize }
                Txt { Layout.fillWidth: true; text: qsTr("The computer still has to be on."); dim: true; wrapMode: Text.Wrap; font.pixelSize: theme.textSize - 1 }
            }
            Toggle {
                objectName: "loggedOut"
                on: backend.loggedOut
                Accessible.name: qsTr("Run while I'm logged out")
                onClicked: backend.setLoggedOut(!backend.loggedOut)
            }
        }
        SideItem {
            small: root.small
            glyph: "󰌌"
            text: qsTr("Shortcuts")
            onClicked: root.helpRequested()
        }
    }
}
