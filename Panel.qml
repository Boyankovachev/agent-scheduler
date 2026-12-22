import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "ui"
import "ui/Model.js" as Model

// The bar icon and the popup it opens. What the popup shows is in ui/View.qml.
Panel {
  id: root
  moduleName: "boyankovachev.agent-scheduler"
  ipcTarget: "boyankovachev.agent-scheduler"
  manageIpc: false

  readonly property int waiting: Model.waitingCount(service.schedules, service.runs)
  readonly property var upcoming: Model.nextUp(service.schedules)

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  onOpenedChanged: if (opened) {
    service.refresh()
    if (panel.loadedContent) panel.loadedContent.shown()
  }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Service {
    id: service
    failedText: strings.t("error.failed")
  }

  ShellIpc {
    target: root.ipcTarget
    function open(): void { root.open() }
    function close(): void { root.close() }
    function show(): void { root.open() }
    function hide(): void { root.close() }
    function toggle(): void { root.toggle() }
    function refresh(): void { service.refresh() }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰃰"
    active: root.waiting > 0
    dimmed: root.waiting === 0 && !root.upcoming
    tooltipText: {
      if (root.waiting > 0) return strings.tn("bar.waiting", root.waiting).arg(Commons.I18n.formatNumber(root.waiting))
      if (!root.upcoming) return strings.t("bar.idle")
      return strings.t("bar.next")
        .arg(Model.unmarked(root.upcoming.name))
        .arg(Model.moment(root.upcoming.next, Qt.locale(Commons.I18n.formatLocale), strings.t))
    }
    onPressed: root.toggle()
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    // The file picker is a window of its own: let it have the keyboard, and
    // keep the half-filled form open behind it.
    yielding: service.picking
    focusTarget: panel.loadedContent ? panel.loadedContent.focusItem : null
    contentWidth: panel.fittedContentWidth(Style.space(460))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight, Style.space(680))

    content: View {
      anchors.fill: parent
      service: service
      strings: strings
      foreground: root.bar ? root.bar.foreground : Commons.Color.popups.text
      fontFamily: root.bar ? root.bar.fontFamily : Style.font.family
      onCloseRequested: root.close()
      onPanelSwitchRequested: function(direction) { root.switchPanel(direction) }
    }
  }
}
