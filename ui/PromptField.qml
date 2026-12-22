import QtQuick
import QtQuick.Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// A multi-line field that looks like the kit's TextField, which has no such
// thing. Tab moves on, as in the rest of the form.
BorderSurface {
  id: root

  property alias text: area.text
  property alias placeholderText: area.placeholderText
  property alias area: area
  property color foreground: Commons.Color.popups.text
  property color accent: Commons.Color.accent
  property int minimumLines: 5
  property int maximumLines: 12
  signal edited()

  readonly property var _border: Border.controlSpec(area.activeFocus ? "focus" : (area.hovered ? "hover-cursor" : "normal"), foreground, accent)
  readonly property real _line: metrics.lineSpacing
  readonly property real _chrome: Style.spacing.inputPaddingY * 2 + Border.top(_border) + Border.bottom(_border)

  implicitHeight: Math.ceil(Math.max(minimumLines * _line, Math.min(maximumLines * _line, area.contentHeight)) + _chrome)
  color: Style.controlFill(area.activeFocus, area.hovered, foreground, accent)
  borderSpec: _border
  radius: Style.cornerRadius

  FontMetrics { id: metrics; font: area.font }

  Flickable {
    id: flick
    anchors.fill: parent
    anchors.topMargin: Border.top(root._border)
    anchors.bottomMargin: Border.bottom(root._border)
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    interactive: contentHeight > height
    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    TextArea.flickable: TextArea {
      id: area
      textFormat: TextEdit.PlainText
      wrapMode: TextEdit.Wrap
      selectByMouse: true
      font.family: Style.font.family
      font.pixelSize: Style.font.body
      color: root.foreground
      selectionColor: Style.selectionFillFor(root.foreground, root.accent)
      selectedTextColor: root.foreground
      placeholderTextColor: Util.alpha(root.foreground, 0.62)
      leftPadding: Style.spacing.controlPaddingX + Border.left(root._border)
      rightPadding: Style.spacing.controlPaddingX + Border.right(root._border)
      topPadding: Style.spacing.inputPaddingY
      bottomPadding: Style.spacing.inputPaddingY
      background: null
      onTextChanged: root.edited()
      Keys.priority: Keys.BeforeItem
      Keys.onTabPressed: nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
      Keys.onBacktabPressed: nextItemInFocusChain(false).forceActiveFocus(Qt.BacktabFocusReason)
    }
  }
}
