import QtQuick
import QtQuick.Layouts

// A label, the control below it, and a line about it.
ColumnLayout {
    id: root
    property string label
    property string hint
    property bool wrong: false
    default property alias content: holder.data

    Layout.fillWidth: true
    spacing: 5

    Txt { text: root.label; dim: true; font.bold: true; font.pixelSize: theme.textSize }
    ColumnLayout { id: holder; Layout.fillWidth: true; spacing: 6 }
    Txt {
        visible: text !== ""
        Layout.fillWidth: true
        text: root.hint
        dim: true
        color: root.wrong ? theme.colors.red : Qt.alpha(theme.foreground, 0.62)
        font.pixelSize: theme.textSize
        wrapMode: Text.Wrap
    }
}
