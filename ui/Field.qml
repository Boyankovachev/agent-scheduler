import QtQuick
import qs.Commons

// A form field: its label above, and under it a hint or what is wrong.
Column {
  id: root

  property string label: ""
  property string hint: ""
  property bool wrong: false
  property color foreground
  property color urgent
  default property alias content: holder.data

  spacing: Style.spacing.labelGap

  PlainText {
    visible: root.label !== ""
    width: parent.width
    text: root.label
    foreground: Util.alpha(root.foreground, 0.62)
    font.pixelSize: Style.font.caption
    font.bold: true
    elide: Text.ElideRight
  }

  Item {
    id: holder
    width: parent.width
    implicitHeight: childrenRect.height
  }

  PlainText {
    visible: root.hint !== ""
    width: parent.width
    text: root.hint
    dim: true
    foreground: root.foreground
    color: root.wrong ? root.urgent : Util.alpha(root.foreground, 0.62)
    wrapMode: Text.WordWrap
  }
}
