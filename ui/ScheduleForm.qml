import QtQuick
import qs.Commons
import qs.Ui
import "Model.js" as Model

// The form for a new or changed schedule. It edits `draft`; the answers that
// matter (is this time valid, when does it run next, will the agent refuse)
// come from bin/agent-scheduler as you type.
Column {
  id: root

  property var draft
  property var original: null  // the saved schedule, null for a new one
  property var service
  property var strings
  property var locale
  property color foreground
  property color urgent
  property string fontFamily: Style.font.family

  property bool advanced: false
  property bool saving: false
  property var checked: ({ error: "", next: [], problem: null })
  property int _asked: 0

  signal saved()
  signal approved()
  signal revealRequested(Item item)
  signal fixRequested(string what, string folder, string agent)

  readonly property Item firstField: name
  readonly property var agents: service.options.agents || []
  readonly property string agentId: draft && draft.agent !== "default" ? draft.agent : service.options["default"] || ""
  readonly property var agent: agents.find(function(a) { return a.id === root.agentId }) || agents[0] || null
  readonly property var models: agent ? agent.models : []
  readonly property var model: models.find(function(m) { return m.id === root.draft.model }) || null
  readonly property var efforts: model ? model.efforts : []
  readonly property var permissions: agent ? agent.permissions : []

  // What would stop the agent, shown beside the field it is about.
  readonly property var problem: checked.problem || ({ message: "", fix: "" })
  readonly property string bypassProblem: problem.fix === "bypass" ? problem.message : ""
  readonly property string folderProblem: bypassProblem === "" ? problem.message : ""

  spacing: Style.spacing.panelGap

  function set(changes) {
    draft = Object.assign({}, draft, changes)
    checkSoon.restart()
  }

  function check() {
    checkSoon.stop()
    var asked = ++root._asked
    service.call(["preview"], function(answer) {
      if (asked === root._asked) root.checked = answer
    }, Model.scheduleOf(draft), function() {})
  }

  function save() {
    if (saving) return
    addTyped()
    saving = true
    service.error = ""
    service.call(["save"], function() { root.saving = false; root.saved() }, Model.scheduleOf(draft), function(message) {
      root.saving = false
      service.error = message
    })
  }

  // A path left in the box counts, even without pressing Enter.
  function addTyped() {
    var path = typed.text.trim()
    if (path === "") return
    typed.text = ""
    attach([path])
  }

  function attach(paths) {
    var found = draft.files.slice()
    paths.forEach(function(path) { if (found.indexOf(path) < 0) found.push(path) })
    set({ files: found })
  }

  function pickModel(id) {
    var chosen = models.find(function(m) { return m.id === id })
    set({ model: id, effort: chosen && chosen.efforts.indexOf(draft.effort) < 0 ? "" : draft.effort })
  }

  function pickAgent(id) {
    if (id !== draft.agent) set({ agent: id, model: "", effort: "" })
  }

  Component.onCompleted: check()

  Timer { id: checkSoon; interval: 250; onTriggered: root.check() }

  Connections {
    target: root.Window.window
    ignoreUnknownSignals: true
    function onActiveFocusItemChanged() {
      var item = root.Window.window ? root.Window.window.activeFocusItem : null
      for (var up = item; up; up = up.parent) if (up === root) { Qt.callLater(root.revealRequested, item); return }
    }
  }

  component FormChoice: Choice {
    width: parent.width
    foreground: root.foreground
    fontFamily: root.fontFamily
  }

  component FormText: TextField {
    placeholderTextColor: Util.alpha(root.foreground, 0.5)
    foreground: root.foreground
    font.family: root.fontFamily
  }

  component FormField: Field {
    width: parent.width
    foreground: root.foreground
    urgent: root.urgent
  }

  component FixButton: Button {
    property bool fits: false
    visible: fits && root.problem.fix !== ""
    bordered: true
    focusable: true
    text: visible ? root.strings.t("fix." + root.problem.fix) : ""
    foreground: root.foreground
    fontFamily: root.fontFamily
    onClicked: root.fixRequested(root.problem.fix, root.draft.folder, root.draft.agent)
  }

  Column {
    visible: root.original !== null && root.original.needs_approval === true
    width: parent.width
    spacing: Style.spacing.controlGap

    PlainText {
      width: parent.width
      text: root.original ? root.strings.t("schedule.waiting").arg(root.original.added_by || root.strings.t("schedule.anAgent")) : ""
      color: root.urgent
      wrapMode: Text.WordWrap
    }
    Button {
      bordered: true
      focusable: true
      // What is approved is what was saved, not what is typed here.
      enabled: root.original !== null && !Model.changed(root.draft, Model.draftOf(root.original, root.service.home))
      opacity: enabled ? 1 : 0.5
      text: root.strings.t("action.approve")
      foreground: root.foreground
      fontFamily: root.fontFamily
      onClicked: root.approved()
    }
  }

  FormField {
    label: root.strings.t("form.name")
    FormText {
      id: name
      width: parent.width
      text: root.draft.name
      placeholderText: root.strings.t("form.name.example")
      onTextEdited: root.set({ name: text })
    }
  }

  FormField {
    label: root.strings.t("form.folder")
    hint: root.folderProblem || root.strings.t("form.folder.hint")
    wrong: root.folderProblem !== ""

    Row {
      width: parent.width
      spacing: Style.spacing.controlGap
      FormText {
        width: parent.width - browse.width - parent.spacing
        text: root.draft.folder
        placeholderText: "~/Projects/app"
        onTextEdited: root.set({ folder: text })
      }
      Button {
        id: browse
        anchors.verticalCenter: parent.verticalCenter
        bordered: true
        focusable: true
        text: root.strings.t("form.browse")
        foreground: root.foreground
        fontFamily: root.fontFamily
        onClicked: root.service.pick(true, "", function(paths) {
          if (paths.length > 0) root.set({ folder: Model.shortPath(paths[0], root.service.home) })
        })
      }
    }
  }

  FixButton { fits: root.folderProblem !== "" }

  FormField {
    label: root.strings.t("form.when")
    wrong: root.checked.error !== ""
    hint: root.checked.error !== "" ? root.checked.error
      : root.checked.next.length === 0 ? ""
      : root.strings.t("form.next").arg(root.checked.next.map(function(at) { return Model.moment(at, root.locale, root.strings.t) }).join(", "))

    Column {
      width: parent.width
      spacing: Style.spacing.rowGap

      Row {
        width: parent.width
        spacing: Style.spacing.controlGap
        FormChoice {
          width: (parent.width - parent.spacing) / 2
          rowHeight: times.implicitHeight
          options: ["daily", "weekdays", "weekends", "days", "cron"].map(function(id) {
            return { value: id, label: root.strings.t("repeat." + id) }
          })
          current: root.draft.repeat
          onChanged: function(value) { root.set({ repeat: value }) }
        }
        FormText {
          id: times
          readonly property bool cron: root.draft.repeat === "cron"
          width: (parent.width - parent.spacing) / 2
          text: cron ? root.draft.cron : root.draft.times
          placeholderText: cron ? "0 9 * * 1-5" : "09:00, 17:30"
          onTextEdited: root.set(cron ? { cron: text } : { times: text })
        }
      }

      Row {
        visible: root.draft.repeat === "days"
        spacing: Style.spacing.xs
        Repeater {
          model: Model.EVERY_DAY
          Button {
            required property int modelData
            readonly property bool chosen: root.draft.days.indexOf(modelData) >= 0
            bordered: true
            focusable: true
            selected: chosen
            horizontalPadding: Style.spacing.lg
            text: root.locale.dayName(modelData, Locale.ShortFormat)
            foreground: root.foreground
            fontFamily: root.fontFamily
            onClicked: root.set({
              days: chosen ? root.draft.days.filter(function(day) { return day !== modelData }) : root.draft.days.concat([modelData])
            })
          }
        }
      }
    }
  }

  FormField {
    label: root.strings.t("form.prompt")
    PromptField {
      id: prompt
      width: parent.width
      foreground: root.foreground
      placeholderText: root.strings.t("form.prompt.example")
      Component.onCompleted: text = root.draft.prompt
      onEdited: if (text !== root.draft.prompt) root.set({ prompt: text })
    }
  }

  FormField {
    label: root.strings.t("form.files")
    hint: root.draft.files.length > 0 ? root.strings.t("form.files.hint") : ""

    Column {
      width: parent.width
      spacing: Style.spacing.xs

      Repeater {
        model: root.draft.files
        Item {
          id: attached
          required property string modelData
          width: parent.width
          implicitHeight: remove.implicitHeight
          PlainText {
            anchors { left: parent.left; right: remove.left; verticalCenter: parent.verticalCenter; rightMargin: Style.spacing.controlGap }
            text: "󰏢 " + Model.shortPath(attached.modelData, root.service.home)
            foreground: root.foreground
            elide: Text.ElideMiddle
          }
          PanelActionButton {
            id: remove
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            focusable: true
            iconText: "󰅖"
            tooltipText: root.strings.t("form.files.remove")
            foreground: root.foreground
            fontFamily: root.fontFamily
            onClicked: root.set({ files: root.draft.files.filter(function(path) { return path !== attached.modelData }) })
          }
        }
      }

      Row {
        width: parent.width
        spacing: Style.spacing.controlGap
        FormText {
          id: typed
          width: parent.width - choose.width - parent.spacing
          placeholderText: root.strings.t("form.files.example")
          onAccepted: root.addTyped()
        }
        Button {
          id: choose
          anchors.verticalCenter: parent.verticalCenter
          bordered: true
          focusable: true
          text: root.strings.t("form.browse")
          foreground: root.foreground
          fontFamily: root.fontFamily
          onClicked: root.service.pick(false, root.draft.folder, root.attach)
        }
      }
    }
  }

  FormField {
    label: root.strings.t("form.agent")
    FormChoice {
      options: [{ value: "default", label: root.agentId === "" ? root.strings.t("form.agent.default")
        : root.strings.t("form.agent.defaultIs").arg((root.agents.find(function(a) { return a.id === root.service.options["default"] }) || { name: root.service.options["default"] }).name) }]
        .concat(root.agents.map(function(a) { return { value: a.id, label: a.name } }))
      current: root.draft.agent
      onChanged: function(value) { root.pickAgent(value) }
    }
  }

  Row {
    width: parent.width
    spacing: Style.spacing.controlGap

    FormField {
      width: (parent.width - parent.spacing) / 2
      label: root.strings.t("form.model")
      hint: root.model ? root.model.detail || "" : ""
      FormChoice {
        // A model that is gone from the list stays chosen until you change it.
        options: root.models.map(function(m) { return { value: m.id, label: m.name } })
          .concat(root.model || root.draft.model === "" ? [] : [{ value: root.draft.model, label: root.draft.model }])
        current: root.draft.model
        onChanged: function(value) { root.pickModel(value) }
      }
    }
    FormField {
      width: (parent.width - parent.spacing) / 2
      label: root.strings.t("form.effort")
      FormChoice {
        enabled: root.efforts.length > 0
        opacity: enabled ? 1 : 0.5
        options: [{ value: "", label: root.strings.t(root.efforts.length > 0 ? "effort.default" : "effort.none") }]
          .concat(root.efforts.map(function(level) { return { value: level, label: root.strings.t("effort." + level, level) } }))
        current: root.draft.effort
        onChanged: function(value) { root.set({ effort: value }) }
      }
    }
  }

  FormField {
    label: root.strings.t("form.permission")
    hint: root.bypassProblem !== "" ? root.bypassProblem
      : root.draft.permission === "auto" && root.model && !root.model.auto
      ? root.strings.t("permission.noAuto").arg(root.model.name)
      : root.strings.t("permission." + (root.draft.permission || "own") + ".hint", "")
    wrong: root.draft.permission === "bypassPermissions"
    FormChoice {
      options: root.permissions.map(function(p) { return { value: p.id, label: root.strings.t("permission." + (p.id || "own"), p.name) } })
      current: root.draft.permission
      onChanged: function(value) { root.set({ permission: value }) }
    }
  }

  FixButton { fits: root.bypassProblem !== "" }

  Button {
    focusable: true
    horizontalPadding: 0
    iconText: root.advanced ? "󰅀" : "󰅂"
    text: root.strings.t("form.advanced")
    foreground: root.foreground
    fontFamily: root.fontFamily
    onClicked: root.advanced = !root.advanced
  }

  Repeater {
    model: root.advanced ? [["missed", ["run", "skip"]], ["overlap", ["skip", "allow"]], ["workspace", ["folder", "copy"]]] : []
    FormField {
      id: setting
      required property var modelData
      readonly property string key: modelData[0]
      label: root.strings.t("form." + key)
      hint: root.strings.t("form." + key + "." + root.draft[key] + ".hint", "")
      ButtonGroup {
        foreground: root.foreground
        fontFamily: root.fontFamily
        options: setting.modelData[1].map(function(id) { return { value: id, label: root.strings.t("form." + setting.key + "." + id) } })
        value: root.draft[setting.key]
        onChanged: function(value) {
          var change = {}
          change[setting.key] = value
          root.set(change)
        }
      }
    }
  }
}
