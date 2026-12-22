import QtQuick
import qs.Commons
import qs.Ui
import "Model.js" as Model

CursorSurface {
  id: root

  property var run
  property var view
  property int line: 0

  readonly property bool pointed: view.cursorShown && view.row === line
  readonly property var actions: Model.runActions(run, view.newestRuns)
  readonly property bool fixable: actions.indexOf("fix") >= 0
  readonly property bool troubled: run.status === "failed" || run.status === "needs_you"

  foreground: view.foreground
  hasCursor: pointed && view.column === 0
  outline: pointed && view.column > 0
  implicitHeight: words.implicitHeight + Style.spacing.rowPaddingX * 1.5

  MouseArea {
    anchors.fill: parent
    hoverEnabled: true
    cursorShape: root.actions.length > 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
    // Only when the pointer moves, not when a new list appears beneath it.
    onPositionChanged: function(mouse) { if (root.view.pointer.moved(this, mouse)) root.view.point(root.line, 0) }
    onClicked: if (root.actions.length > 0) root.view.perform(root.actions[0], root.run)
  }

  PlainText {
    id: icon
    anchors { left: parent.left; top: words.top; leftMargin: Style.space(10) }
    text: Model.statusIcon(root.run.status)
    foreground: root.view.foreground
    color: root.troubled ? root.view.urgent : root.view.foreground
    opacity: root.run.status === "skipped" || root.run.status === "stopped" ? 0.6 : 1
    font.pixelSize: Style.font.icon
  }

  Column {
    id: words
    anchors { left: icon.right; right: side.left; verticalCenter: parent.verticalCenter; leftMargin: Style.spacing.controlGap; rightMargin: Style.spacing.controlGap }
    spacing: Style.spacing.xs

    PlainText {
      width: parent.width
      text: root.run.name
      foreground: root.view.foreground
      elide: Text.ElideRight
    }
    PlainText {
      width: parent.width
      text: root.view.strings.t("run.facts")
        .arg(root.view.strings.t("status." + root.run.status))
        .arg(Model.moment(root.run.started, root.view.locale, root.view.strings.t))
      dim: true
      foreground: root.view.foreground
      elide: Text.ElideRight
    }
    PlainText {
      visible: text !== ""
      width: parent.width
      text: root.run.message
      dim: true
      foreground: root.view.foreground
      color: root.troubled ? root.view.urgent : Util.alpha(root.view.foreground, 0.62)
      wrapMode: Text.WordWrap
      maximumLineCount: 3
      elide: Text.ElideRight
    }
  }

  Item {
    id: side
    anchors { right: parent.right; rightMargin: Style.space(8); verticalCenter: parent.verticalCenter }
    implicitWidth: root.fixable ? repair.implicitWidth : buttons.implicitWidth
    implicitHeight: Math.max(repair.implicitHeight, buttons.implicitHeight)

    RowActions {
      id: buttons
      visible: !root.fixable
      anchors { right: parent.right; verticalCenter: parent.verticalCenter }
      actions: root.fixable ? [] : root.actions
      view: root.view
      item: root.run
      line: root.line
      shown: root.pointed
    }

    Button {
      id: repair
      visible: root.fixable
      anchors { right: parent.right; verticalCenter: parent.verticalCenter }
      bordered: true
      text: root.fixable ? root.view.strings.t("fix." + root.run.fix) : ""
      foreground: root.view.foreground
      fontFamily: root.view.fontFamily
      fontSize: Style.font.bodySmall
      verticalPadding: Style.spacing.xs
      hasCursor: root.pointed && root.view.column === 1
      onHovered: function(on) { if (on) root.view.point(root.line, 1) }
      onClicked: root.view.perform("fix", root.run)
    }
  }
}
