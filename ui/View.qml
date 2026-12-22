import QtQuick
import QtQuick.Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Model.js" as Model

// Everything inside the popup: the two lists, the form, and the keys.
//
// In the lists a cursor moves with the arrows: `row` picks the line, with -1
// for the header, and `column` picks a button on it, with 0 for the line
// itself. The form uses ordinary Tab focus instead.
PanelKeyCatcher {
  id: root

  property var service
  property var strings
  property color foreground: Commons.Color.popups.text
  property color urgent: Commons.Color.urgent
  property string fontFamily: Style.font.family

  property string page: "schedules"
  property var draft: null
  property var original: null  // the schedule as it was when the form opened
  readonly property bool editing: draft !== null
  property int row: -1
  property int column: 0
  property bool cursorShown: false
  property var doomed: null

  readonly property var locale: Qt.locale(Commons.I18n.formatLocale)
  readonly property var rows: page === "runs" ? service.runs : service.schedules
  // The switch for running while logged out sits below the schedules.
  readonly property int lastRow: page === "runs" || rows.length === 0 ? rows.length - 1 : rows.length
  readonly property var newestRuns: Model.newest(service.runs)

  // What the popup hands the keyboard to when it opens.
  readonly property var formItem: form.item
  readonly property Item focusItem: editing && form.item ? form.item.firstField : root

  signal panelSwitchRequested(int direction)

  blocked: editing || confirm.opened
  implicitHeight: header.implicitHeight + Style.spacing.panelGap + body.contentHeight
    + (footer.visible ? footer.implicitHeight + Style.spacing.panelGap : 0)

  // Called each time the popup opens. A half-filled form is still there.
  function shown() {
    cursorShown = false
    row = -1
    column = page === "runs" ? 1 : 0
    if (editing) { if (form.item) form.item.check() }
    else body.contentY = 0
  }

  function focusForm() {
    if (form.item) form.item.firstField.forceActiveFocus()
  }

  function show(name) {
    page = name
    row = -1
    column = name === "runs" ? 1 : 0
    body.contentY = 0
  }

  function edit(schedule) {
    var last = service.schedules.length > 0 ? service.schedules[service.schedules.length - 1].folder : ""
    service.error = ""
    original = schedule
    draft = schedule ? Model.draftOf(schedule, service.home) : Model.blank(Model.shortPath(last, service.home))
    body.contentY = 0
    Qt.callLater(focusForm)
  }

  function leaveForm() {
    draft = null
    service.error = ""
    body.contentY = 0
    forceActiveFocus()
  }

  // Approves what the form showed, which the engine compares with what is
  // stored by now. Refused or not, the list says how it stands.
  function approve() {
    service.error = ""
    service.call(["approve", original.id, "--seen", original.seen], leaveForm, undefined, function(message) {
      root.leaveForm()
      root.service.error = message
    })
  }

  function actionsOf(index) {
    if (page === "runs") return Model.runActions(rows[index], newestRuns)
    if (index === rows.length) return ["loggedOut"]
    return Model.scheduleActions(rows[index])
  }

  function perform(action, item) {
    if (action === "edit" || action === "review") edit(item)
    else if (action === "run") service.act(["run-now", item.id], function() { root.show("runs"); service.refresh() })
    else if (action === "delete") { doomed = item; confirm.selectedIndex = 0 }
    else if (action === "switch") service.act([item.enabled ? "pause" : "resume", item.id])
    else if (action === "loggedOut") service.act(["logged-out", service.loggedOut ? "off" : "on"])
    else if (action === "terminal") service.act(["open", item.id], function() { root.closeRequested() })
    else if (action === "desktop") service.act(["open", item.id, "--desktop"], function() { root.closeRequested() })
    else if (action === "fix") service.act(["fix", item.fix, item.folder, "--agent", item.agent], function() { root.closeRequested() })
  }

  function point(toRow, toColumn) {
    cursorShown = true
    row = toRow
    column = toColumn
  }

  onMoveRequested: function(dx, dy) {
    if (!cursorShown) {
      point(rows.length > 0 ? 0 : -1, rows.length > 0 ? 0 : 2)
      return
    }
    if (dy !== 0) {
      var next = Math.max(-1, Math.min(lastRow, row + dy))
      if (next === row) return
      row = next
      column = next === -1 ? (page === "runs" ? 1 : 0) : 0
      if (next === -1) body.contentY = 0
      else if (list.item) reveal(list.item.rowAt(next))
      return
    }
    var most = row === -1 ? 2 : row === rows.length ? 0 : actionsOf(row).length
    column = Math.max(0, Math.min(most, column + dx))
  }
  onActivateRequested: {
    if (!cursorShown) return
    if (row === -1) {
      if (column === 2) edit(null)
      else show(column === 1 ? "runs" : "schedules")
      return
    }
    var actions = actionsOf(row)
    if (page === "schedules" && row < rows.length && column === 0) perform("edit", rows[row])
    else if (actions.length > 0) perform(actions[Math.max(0, column - 1)], rows[row])
  }
  onDeleteRequested: if (cursorShown && page === "schedules" && row >= 0 && row < rows.length) perform("delete", rows[row])
  onTabRequested: function(direction) { panelSwitchRequested(direction) }
  onTextKey: function(key) {
    if (key === "n") edit(null)
    else if (key === "1") show("schedules")
    else if (key === "2") show("runs")
    else if (key === "r" && cursorShown && page === "schedules" && row >= 0 && row < rows.length && !rows[row].needs_approval)
      perform("run", rows[row])
  }

  // Lists change while you look at them. The cursor stays with its item, so
  // Enter never acts on whatever moved into its place.
  property string rowId: ""
  function rememberRow() { rowId = row >= 0 && row < rows.length ? rows[row].id : "" }
  onRowChanged: rememberRow()
  onRowsChanged: {
    if (row < 0) return
    var most = page === "runs" || rows.length === 0 ? rows.length - 1 : rows.length
    var found = rowId === "" ? most : rows.findIndex(function(item) { return item.id === root.rowId })
    if (found < 0) column = 0
    row = found < 0 ? Math.min(row, most) : found
    rememberRow()
  }
  readonly property alias pointer: pointer
  PointerMoveGate { id: pointer; referenceItem: root }

  function reveal(item) {
    if (!item) return
    var margin = Style.space(6)
    var top = item.mapToItem(body.contentItem, 0, 0).y
    var bottom = top + item.height
    var furthest = Math.max(0, body.contentHeight - body.height)
    if (top - margin < body.contentY) body.contentY = Math.max(0, top - margin)
    else if (bottom + margin > body.contentY + body.height) body.contentY = Math.min(furthest, bottom + margin - body.height)
  }

  Column {
    id: header
    anchors { top: parent.top; left: parent.left; right: parent.right }
    spacing: Style.spacing.rowGap

    Item {
      width: parent.width
      implicitHeight: Math.max(tabs.implicitHeight, create.implicitHeight)

      ButtonGroup {
        id: tabs
        visible: !root.editing
        anchors.verticalCenter: parent.verticalCenter
        anchors.left: parent.left
        focusable: false
        foreground: root.foreground
        fontFamily: root.fontFamily
        options: [
          { value: "schedules", label: root.strings.t("tab.schedules") },
          { value: "runs", label: root.strings.t("tab.runs") }
        ]
        value: root.page
        cursorIndex: root.cursorShown && root.row === -1 && root.column < 2 ? root.column : -1
        onChanged: function(value) { root.show(value) }
      }

      Button {
        id: create
        visible: !root.editing
        anchors.verticalCenter: parent.verticalCenter
        anchors.right: parent.right
        bordered: true
        iconText: "󰐕"
        text: root.strings.t("schedule.new")
        foreground: root.foreground
        fontFamily: root.fontFamily
        hasCursor: root.cursorShown && root.row === -1 && root.column === 2
        onClicked: root.edit(null)
      }

      PlainText {
        visible: root.editing
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
        text: root.editing && root.draft.id ? root.strings.t("form.edit") : root.strings.t("form.new")
        foreground: root.foreground
        font.pixelSize: Style.font.heading
        font.bold: true
        elide: Text.ElideRight
      }
    }

    PlainText {
      visible: root.service.error !== ""
      width: parent.width
      text: root.service.error
      color: root.urgent
      wrapMode: Text.WordWrap
    }
  }

  Flickable {
    id: body
    anchors { top: header.bottom; topMargin: Style.spacing.panelGap; left: parent.left; right: parent.right
              bottom: footer.visible ? footer.top : parent.bottom; bottomMargin: footer.visible ? Style.spacing.panelGap : 0 }
    contentWidth: width
    contentHeight: root.editing ? (form.item ? form.item.implicitHeight : 0) : (list.item ? list.item.implicitHeight : 0)
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    flickableDirection: Flickable.VerticalFlick
    interactive: contentHeight > height
    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    Loader {
      id: list
      width: body.width
      active: !root.editing
      visible: active
      sourceComponent: root.page === "runs" ? runList : scheduleList
    }

    Loader {
      id: form
      width: body.width
      active: root.editing
      visible: active
      sourceComponent: ScheduleForm {
        draft: root.draft
        original: root.original
        service: root.service
        strings: root.strings
        locale: root.locale
        foreground: root.foreground
        urgent: root.urgent
        fontFamily: root.fontFamily
        onRevealRequested: function(item) { root.reveal(item) }
        onApproved: root.approve()
        onSaved: { root.leaveForm(); root.show("schedules"); root.service.refresh() }
        onFixRequested: function(what, folder, agent) { root.service.act(["fix", what, folder, "--agent", agent], function() { root.closeRequested() }) }
        Keys.onPressed: function(event) {
          if (event.key === Qt.Key_Escape) root.closeRequested()
          else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && (event.modifiers & Qt.ControlModifier)) save()
          else return
          event.accepted = true
        }
      }
    }
  }

  Row {
    id: footer
    visible: root.editing
    anchors { bottom: parent.bottom; right: parent.right }
    spacing: Style.spacing.controlGap

    Button {
      bordered: true
      focusable: true
      text: root.strings.t("form.cancel")
      foreground: root.foreground
      fontFamily: root.fontFamily
      onClicked: root.leaveForm()
      Keys.onEscapePressed: root.closeRequested()
    }
    Button {
      bordered: true
      focusable: true
      selected: true
      enabled: !root.service.busy || !form.item || !form.item.saving
      text: root.editing && root.draft.id ? root.strings.t("form.save") : root.strings.t("form.create")
      foreground: root.foreground
      fontFamily: root.fontFamily
      onClicked: if (form.item) form.item.save()
      Keys.onEscapePressed: root.closeRequested()
    }
  }

  Component {
    id: scheduleList

    Column {
      spacing: Style.spacing.rowGap
      function rowAt(index) { return index < lines.count ? lines.itemAt(index) : loggedOut }

      PlainText {
        visible: root.rows.length === 0
        width: parent.width
        topPadding: Style.space(24)
        bottomPadding: Style.space(24)
        text: root.strings.t("schedule.none")
        dim: true
        foreground: root.foreground
        font.pixelSize: Style.font.body
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
      }

      Repeater {
        id: lines
        model: root.page === "schedules" ? root.service.schedules : []

        ScheduleRow {
          required property var modelData
          required property int index
          width: parent.width
          schedule: modelData
          view: root
          line: index
        }
      }

      PanelSeparator { visible: root.rows.length > 0; width: parent.width; foreground: root.foreground }

      CursorSurface {
        id: loggedOut
        visible: root.rows.length > 0
        width: parent.width
        implicitHeight: Math.max(words.implicitHeight, power.implicitHeight) + Style.spacing.rowPaddingX
        foreground: root.foreground
        hasCursor: root.cursorShown && root.row === root.rows.length

        HoverHandler { onHoveredChanged: if (hovered) root.point(root.rows.length, 0) }

        Column {
          id: words
          anchors { left: parent.left; right: power.left; verticalCenter: parent.verticalCenter; margins: Style.space(10) }
          spacing: Style.spacing.xxs
          PlainText { width: parent.width; text: root.strings.t("loggedOut.title"); foreground: root.foreground; elide: Text.ElideRight }
          PlainText { width: parent.width; text: root.strings.t("loggedOut.detail"); dim: true; foreground: root.foreground; wrapMode: Text.WordWrap }
        }
        ToggleSwitch {
          id: power
          anchors { right: parent.right; verticalCenter: parent.verticalCenter; rightMargin: Style.space(4) }
          checked: root.service.loggedOut
          foreground: root.foreground
          onToggled: root.perform("loggedOut", null)
        }
      }
    }
  }

  Component {
    id: runList

    Column {
      spacing: Style.spacing.rowGap
      function rowAt(index) { return lines.itemAt(index) }

      PlainText {
        visible: root.rows.length === 0
        width: parent.width
        topPadding: Style.space(24)
        bottomPadding: Style.space(24)
        text: root.strings.t("run.none")
        dim: true
        foreground: root.foreground
        font.pixelSize: Style.font.body
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
      }

      Repeater {
        id: lines
        model: root.page === "runs" ? root.service.runs : []

        RunRow {
          required property var modelData
          required property int index
          width: parent.width
          run: modelData
          view: root
          line: index
        }
      }
    }
  }

  Item {
    anchors.fill: parent
    focus: confirm.opened
    Keys.onPressed: function(event) { if (confirm.handleKey(event)) event.accepted = true }

    ConfirmDialog {
      id: confirm
      anchors.fill: parent
      opened: root.doomed !== null
      background: Commons.Color.popups.background
      foreground: root.foreground
      fontFamily: root.fontFamily
      message: root.doomed ? root.strings.t("schedule.confirmDelete").arg(root.doomed.name) : ""
      confirmText: root.strings.t("action.delete")
      onOpenedChanged: if (opened) parent.forceActiveFocus(); else root.forceActiveFocus()
      onCanceled: root.doomed = null
      onConfirmed: {
        var gone = root.doomed
        root.doomed = null
        root.service.act(["remove", gone.id])
      }
    }
  }
}
