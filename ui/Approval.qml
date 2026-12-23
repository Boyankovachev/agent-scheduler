import QtQuick
import QtQuick.Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Model.js" as Model

// Asks you to approve a schedule that may do anything without asking. It
// shows what the schedule does, and Approve only works once you could have
// read it: not in the first moment, and not before the end was in sight.
FocusScope {
  id: root

  property var schedule: ({ name: "", folder: "", prompt: "", files: [], when: null, added_by: "", agent: "", model: "" })
  property var strings
  property string home: ""
  property color foreground: Commons.Color.popups.text
  property color urgent: Commons.Color.urgent
  property real longest: Style.space(460)  // of the part that scrolls

  property bool rested: false
  property bool reachedEnd: false
  readonly property bool ready: rested && reachedEnd

  signal answered(bool approved)

  implicitHeight: heading.height + body.height + buttons.height + Style.spacing.panelGap * 2

  function scroll(by) { body.contentY = Math.max(0, Math.min(body.contentHeight - body.height, body.contentY + by)) }

  Timer { interval: 1000; running: true; onTriggered: root.rested = true }

  Keys.onPressed: function(event) {
    var page = body.height * 0.9
    if (event.key === Qt.Key_Escape) root.answered(false)
    else if (event.key === Qt.Key_Down) scroll(Style.space(40))
    else if (event.key === Qt.Key_Up) scroll(-Style.space(40))
    else if (event.key === Qt.Key_PageDown) scroll(page)
    else if (event.key === Qt.Key_PageUp) scroll(-page)
    else if (event.key === Qt.Key_End) scroll(body.contentHeight)
    else if (event.key === Qt.Key_Home) scroll(-body.contentHeight)
    else return
    event.accepted = true
  }

  component Fact: Field {
    property alias text: value.text
    visible: value.text !== ""
    width: parent.width
    foreground: root.foreground
    urgent: root.urgent
    PlainText { id: value; width: parent.width; foreground: root.foreground; wrapMode: Text.Wrap }
  }

  Column {
    id: heading
    width: parent.width
    spacing: Style.spacing.rowGap

    PlainText {
      width: parent.width
      text: root.strings.t("approval.title")
      foreground: root.foreground
      font.pixelSize: Style.font.heading
      font.bold: true
      wrapMode: Text.Wrap
    }
    PlainText {
      width: parent.width
      text: (root.schedule.added_by ? root.strings.t("approval.addedBy").arg(root.schedule.added_by) + " " : "")
        + root.strings.t("approval.warning")
      color: root.urgent
      wrapMode: Text.Wrap
    }
  }

  Flickable {
    id: body
    anchors { top: heading.bottom; topMargin: Style.spacing.panelGap; left: parent.left; right: parent.right }
    height: Math.min(contentHeight, root.longest)
    contentWidth: width
    contentHeight: facts.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar { policy: body.contentHeight > body.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }

    readonly property bool atEnd: contentHeight > 0 && height > 0 && contentY + height >= contentHeight - 1
    onAtEndChanged: if (atEnd) root.reachedEnd = true
    Component.onCompleted: if (atEnd) root.reachedEnd = true

    Column {
      id: facts
      width: body.width - Style.space(12)
      spacing: Style.spacing.panelGap

      Fact { label: root.strings.t("form.name"); text: root.schedule.name }
      Fact { label: root.strings.t("form.when"); text: Model.describe(root.schedule.when, Qt.locale(Commons.I18n.formatLocale), root.strings.t) }
      Fact { label: root.strings.t("form.folder"); text: Model.shortPath(root.schedule.folder, root.home) }
      Fact { label: root.strings.t("form.files"); hint: root.strings.t("form.files.hint"); text: root.schedule.files.map(function(f) { return Model.shortPath(f, root.home) }).join("\n") }
      Fact { label: root.strings.t("form.prompt"); text: root.schedule.prompt }
    }
  }

  Item {
    id: buttons
    anchors { top: body.bottom; topMargin: Style.spacing.panelGap; left: parent.left; right: parent.right }
    height: no.implicitHeight

    PlainText {
      visible: !root.reachedEnd
      anchors { left: parent.left; right: no.left; rightMargin: Style.spacing.controlGap; verticalCenter: parent.verticalCenter }
      text: root.strings.t("approval.scroll")
      dim: true
      foreground: root.foreground
      elide: Text.ElideRight
    }
    Button {
      id: no
      focus: true
      anchors { right: yes.left; rightMargin: Style.spacing.controlGap }
      bordered: true
      focusable: true
      text: root.strings.t("approval.no")
      foreground: root.foreground
      KeyNavigation.right: yes
      onClicked: root.answered(false)
    }
    Button {
      id: yes
      anchors.right: parent.right
      bordered: true
      focusable: true
      enabled: root.ready
      opacity: enabled ? 1 : 0.5
      text: root.strings.t("action.approve")
      foreground: root.urgent
      KeyNavigation.left: no
      onClicked: if (root.ready) root.answered(true)
    }
  }
}
