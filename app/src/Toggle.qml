import QtQuick
import QtQuick.Controls.Basic

// Shows `on` and asks to change it. It moves once that has really happened.
AbstractButton {
    id: root
    property bool on: false
    readonly property bool takesReturn: true
    focusPolicy: Qt.TabFocus
    implicitWidth: 40
    implicitHeight: 22
    Accessible.role: Accessible.CheckBox
    Accessible.checked: on
    Keys.onReturnPressed: click()
    background: Rectangle {
        radius: theme.radius
        color: root.on ? theme.colors.selection : "transparent"
        border.width: root.visualFocus ? 2 : 1
        border.color: root.visualFocus ? theme.accent : Qt.alpha(theme.foreground, 0.3)
    }
    contentItem: Item {
        Rectangle {
            x: root.on !== root.mirrored ? parent.width - width - 4 : 4
            anchors.verticalCenter: parent.verticalCenter
            width: 14
            height: 14
            radius: Math.min(4, theme.radius)
            color: root.on ? theme.accent : Qt.alpha(theme.foreground, 0.5)
        }
    }
}
