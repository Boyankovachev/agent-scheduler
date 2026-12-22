import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

AbstractButton {
    id: root
    property string glyph
    property bool chosen: false
    property int count: -1
    property int alerts: 0
    property bool small: false
    readonly property bool takesReturn: true

    Layout.fillWidth: true
    focusPolicy: Qt.TabFocus
    hoverEnabled: true
    leftPadding: small ? 0 : 12
    rightPadding: small ? 0 : 12
    topPadding: 8
    bottomPadding: 8
    Keys.onReturnPressed: click()
    property string tip: text
    Tip {
        // Beside the narrow sidebar, not over the item below.
        x: root.small ? (root.mirrored ? -width - 8 : root.width + 8) : 12
        y: root.small ? (root.height - height) / 2 : root.height
        visible: root.hovered && (root.small || root.tip !== root.text || label.truncated)
        text: root.tip
    }

    contentItem: RowLayout {
        spacing: 10
        Txt {
            Layout.fillWidth: root.small
            Layout.preferredWidth: root.small ? -1 : theme.textSize + 8
            horizontalAlignment: Text.AlignHCenter
            visible: root.glyph !== ""
            text: root.glyph
            color: root.small && root.alerts > 0 ? theme.colors.red : root.chosen ? theme.accent : theme.foreground
            font.pixelSize: theme.textSize + 5
        }
        Txt {
            id: label
            visible: !root.small
            Layout.fillWidth: true
            text: root.text
            font.bold: root.chosen
            elide: Text.ElideRight
        }
        Txt {
            visible: !root.small && root.alerts > 0
            text: "󱜻 " + root.alerts.toLocaleString(Qt.locale(), "f", 0)
            color: theme.colors.red
            font.pixelSize: theme.textSize
        }
        Txt {
            visible: !root.small && root.count >= 0
            text: root.count.toLocaleString(Qt.locale(), "f", 0)
            dim: true
            font.pixelSize: theme.textSize
        }
    }
    background: Rectangle {
        radius: theme.radius
        color: root.chosen ? theme.colors.selection : root.hovered ? Qt.alpha(theme.foreground, 0.08) : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: theme.accent
    }
}
