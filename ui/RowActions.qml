import QtQuick
import qs.Commons
import qs.Ui

// The buttons at the end of a line, which show when it is pointed at.
Row {
  id: root

  property var actions: []
  property var view
  property var item
  property int line: 0
  property bool shown: false

  readonly property var icons: ({
    run: "󰐊", edit: "󰏫", "delete": "󰩺", terminal: "󰆍", desktop: "󰍹"
  })

  spacing: Style.spacing.xxs
  opacity: shown ? 1 : 0
  Behavior on opacity { NumberAnimation { duration: Style.duration(120); easing.type: Easing.OutCubic } }

  Repeater {
    model: root.actions

    PanelActionButton {
      required property string modelData
      required property int index
      iconText: root.icons[modelData]
      tooltipText: root.view.strings.t("action." + modelData)
      foreground: root.view.foreground
      hoverColor: modelData === "delete" ? root.view.urgent : root.view.foreground
      fontFamily: root.view.fontFamily
      hasCursor: root.shown && root.view.column === index + 1
      onHovered: function(on) { if (on) root.view.point(root.line, index + 1) }
      onClicked: root.view.perform(modelData, root.item)
    }
  }
}
