import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import "plugin/ui"

// The window around Approval.qml. agent_scheduler/approval.py puts this next to
// the desktop's own controls, starts it, and reads the answer from how it exits.
ShellRoot {
  Commons.Translations { id: words; directory: Qt.resolvedUrl("plugin/i18n") }
  FileView { id: file; path: Qt.resolvedUrl("schedule.json"); blockLoading: true }

  FloatingWindow {
    id: win
    title: words.t("approval.title")
    implicitWidth: Style.space(560)
    implicitHeight: approval.implicitHeight + Style.spacing.popupPadding * 2
    // A window of one size floats, instead of being tiled.
    minimumSize: Qt.size(implicitWidth, implicitHeight)
    maximumSize: Qt.size(implicitWidth, implicitHeight)
    color: Commons.Color.popups.background
    onClosed: Qt.exit(0)

    Approval {
      id: approval
      anchors.fill: parent
      anchors.margins: Style.spacing.popupPadding
      focus: true
      schedule: JSON.parse(file.text())
      strings: words
      home: Quickshell.env("HOME") || ""
      onAnswered: function(approved) { Qt.exit(approved ? 42 : 0) }
    }
  }
}
