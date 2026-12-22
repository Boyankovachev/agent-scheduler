import QtQuick
import QtQuick.Controls.Basic

ToolTip {
    id: root
    delay: 500
    padding: 7
    contentItem: Txt { text: root.text; font.pixelSize: theme.textSize }
    background: Rectangle { color: theme.background; radius: theme.radius; border.color: Qt.alpha(theme.foreground, 0.4) }
}
