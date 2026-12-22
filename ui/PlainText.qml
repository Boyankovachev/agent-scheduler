import QtQuick
import qs.Commons
import qs.Commons as Commons

// Text that is only ever text: names and prompts can hold anything.
Text {
  property bool dim: false
  property color foreground: Commons.Color.popups.text

  textFormat: Text.PlainText
  color: dim ? Util.alpha(foreground, 0.62) : foreground
  font.family: Style.font.family
  font.pixelSize: dim ? Style.font.bodySmall : Style.font.body
}
