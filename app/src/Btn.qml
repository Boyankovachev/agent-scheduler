import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: root

    property string glyph
    property bool bordered: true
    property bool primary: false
    property bool chosen: false
    property color tint: theme.foreground
    property string tip
    // Lets the window leave Return to a button that has the keyboard.
    readonly property bool takesReturn: true

    focusPolicy: Qt.TabFocus
    hoverEnabled: true
    opacity: enabled ? 1 : 0.45
    horizontalPadding: glyph !== "" && text === "" ? 7 : 11
    verticalPadding: 6
    Accessible.name: text !== "" ? text : tip
    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()

    Tip { visible: root.tip !== "" && root.hovered; text: root.tip }

    contentItem: Row {
        spacing: 7
        Txt {
            visible: root.glyph !== ""
            anchors.verticalCenter: parent.verticalCenter
            text: root.glyph
            color: root.primary ? theme.accentForeground : root.tint
            font.pixelSize: theme.textSize + 4
        }
        Txt {
            visible: root.text !== ""
            anchors.verticalCenter: parent.verticalCenter
            text: root.text
            color: root.primary ? theme.accentForeground : root.tint
        }
    }
    background: Rectangle {
        radius: theme.radius
        color: root.primary ? theme.accent
            : root.chosen ? theme.colors.selection
            : root.hovered || root.down ? Qt.alpha(theme.foreground, 0.1) : "transparent"
        border.width: root.visualFocus ? 2 : root.bordered && !root.primary ? 1 : 0
        border.color: root.visualFocus ? (root.primary ? theme.foreground : theme.accent) : Qt.alpha(theme.foreground, 0.3)
    }
}
