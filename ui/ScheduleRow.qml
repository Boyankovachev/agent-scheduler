import QtQuick
import qs.Commons
import qs.Ui
import "Model.js" as Model

CursorSurface {
  id: root

  property var schedule
  property var view
  property int line: 0

  readonly property bool pointed: view.cursorShown && view.row === line
  readonly property bool waiting: schedule.needs_approval === true
  readonly property var actions: Model.scheduleActions(schedule)
  readonly property var last: schedule.last

  foreground: view.foreground
  hasCursor: pointed && view.column === 0
  outline: pointed && view.column > 0
  implicitHeight: words.implicitHeight + Style.spacing.rowPaddingX * 1.5

  MouseArea {
    anchors.fill: parent
    hoverEnabled: true
    cursorShape: Qt.PointingHandCursor
    // Only when the pointer moves, not when a new list appears beneath it.
    onPositionChanged: function(mouse) { if (root.view.pointer.moved(this, mouse)) root.view.point(root.line, 0) }
    onClicked: root.view.perform("edit", root.schedule)
  }

  Column {
    id: words
    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: Style.space(10); rightMargin: Style.space(4) }
    spacing: Style.spacing.xs

    Item {
      width: parent.width
      implicitHeight: Math.max(name.implicitHeight, power.implicitHeight, review.implicitHeight)

      PlainText {
        id: name
        anchors { left: parent.left; right: buttons.left; rightMargin: Style.spacing.controlGap; verticalCenter: parent.verticalCenter }
        text: root.schedule.name
        dim: !root.schedule.enabled && !root.waiting
        foreground: root.view.foreground
        font.pixelSize: Style.font.subtitle
        font.bold: true
        elide: Text.ElideRight
      }

      RowActions {
        id: buttons
        anchors { right: root.waiting ? review.left : power.left; verticalCenter: parent.verticalCenter; rightMargin: Style.spacing.xs }
        actions: root.actions.slice(0, -1)
        view: root.view
        item: root.schedule
        line: root.line
        shown: root.pointed
      }

      ToggleSwitch {
        id: power
        visible: !root.waiting
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        checked: root.schedule.enabled
        foreground: root.view.foreground
        hasCursor: root.pointed && root.view.column === root.actions.length
        onHovered: function(on) { if (on) root.view.point(root.line, root.actions.length) }
        onToggled: root.view.perform("switch", root.schedule)
      }

      // Opens it, so the prompt is in sight when approving.
      Button {
        id: review
        visible: root.waiting
        anchors { right: parent.right; rightMargin: Style.space(6); verticalCenter: parent.verticalCenter }
        bordered: true
        text: root.view.strings.t("action.review")
        foreground: root.view.foreground
        fontFamily: root.view.fontFamily
        fontSize: Style.font.bodySmall
        verticalPadding: Style.spacing.xs
        hasCursor: root.pointed && root.view.column === root.actions.length
        onHovered: function(on) { if (on) root.view.point(root.line, root.actions.length) }
        onClicked: root.view.perform("review", root.schedule)
      }
    }

    PlainText {
      width: parent.width - Style.space(6)
      text: root.view.strings.t("schedule.facts")
        .arg(Model.describe(root.schedule.when, root.view.locale, root.view.strings.t))
        .arg(Model.shortPath(root.schedule.folder, root.view.service.home))
      dim: true
      foreground: root.view.foreground
      elide: Text.ElideMiddle
    }

    PlainText {
      visible: root.waiting
      width: parent.width - Style.space(6)
      text: root.view.strings.t("schedule.waiting").arg(root.schedule.added_by || root.view.strings.t("schedule.anAgent"))
      color: root.view.urgent
      font.pixelSize: Style.font.bodySmall
      wrapMode: Text.WordWrap
    }

    PlainText {
      visible: !root.waiting && !!root.schedule.blocked
      width: parent.width - Style.space(6)
      text: root.view.strings.t("schedule.blocked").arg(root.schedule.blocked || "")
      color: root.view.urgent
      font.pixelSize: Style.font.bodySmall
      wrapMode: Text.Wrap
    }

    Row {
      visible: !root.waiting
      width: parent.width - Style.space(6)
      spacing: Style.spacing.md

      PlainText {
        visible: !root.schedule.blocked
        text: root.schedule.next
          ? root.view.strings.t("schedule.next").arg(Model.moment(root.schedule.next, root.view.locale, root.view.strings.t))
          : root.view.strings.t("schedule.off")
        dim: true
        foreground: root.view.foreground
      }
      PlainText {
        visible: !!root.last
        text: root.last ? Model.statusIcon(root.last.status) + " " + root.view.strings.t("status." + root.last.status) : ""
        dim: true
        foreground: root.view.foreground
        color: root.last && (root.last.status === "failed" || root.last.status === "needs_you")
          ? root.view.urgent : Util.alpha(root.view.foreground, 0.62)
      }
      PlainText {
        visible: root.schedule.added_by !== ""
        text: root.view.strings.t("schedule.addedBy").arg(root.schedule.added_by)
        dim: true
        foreground: root.view.foreground
      }
    }
  }
}
