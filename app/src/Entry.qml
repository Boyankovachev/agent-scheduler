import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: root
    color: theme.foreground
    placeholderTextColor: Qt.alpha(theme.foreground, 0.45)
    selectionColor: theme.accent
    selectedTextColor: theme.accentForeground
    selectByMouse: true
    font.family: "monospace"
    font.pixelSize: theme.textSize + 1
    leftPadding: 10
    rightPadding: 10
    topPadding: 7
    bottomPadding: 7
    background: Rectangle {
        radius: theme.radius
        color: Qt.alpha(theme.foreground, 0.05)
        border.width: 1
        border.color: root.activeFocus ? theme.accent : Qt.alpha(theme.foreground, 0.3)
    }
}
