import QtQuick
import QtQuick.Controls.Basic

ScrollBar {
    id: root
    policy: ScrollBar.AsNeeded
    contentItem: Rectangle {
        implicitWidth: 6
        implicitHeight: 6
        radius: Math.min(3, theme.radius)
        color: Qt.alpha(theme.foreground, root.pressed || root.hovered ? 0.5 : 0.25)
        visible: root.size < 1
    }
}
