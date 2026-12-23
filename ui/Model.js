.pragma library

// What the panel works out for itself. Everything about when runs happen
// comes from bin/agent-scheduler, so the panel and the timers can't disagree.

const EVERY_DAY = [1, 2, 3, 4, 5, 6, 0]
const WEEKDAYS = [1, 2, 3, 4, 5]
const WEEKENDS = [6, 0]

function same(a, b) {
  return a.length === b.length && a.every(function(day) { return b.indexOf(day) >= 0 })
}

function repeatOf(when) {
  if (when.type === "cron") return "cron"
  if (same(when.days, EVERY_DAY)) return "daily"
  if (same(when.days, WEEKDAYS)) return "weekdays"
  if (same(when.days, WEEKENDS)) return "weekends"
  return "days"
}

function daysOf(repeat, chosen) {
  return repeat === "daily" ? EVERY_DAY : repeat === "weekdays" ? WEEKDAYS : repeat === "weekends" ? WEEKENDS : chosen
}

function dayNames(days, locale) {
  return EVERY_DAY.filter(function(day) { return days.indexOf(day) >= 0 })
    .map(function(day) { return locale.dayName(day, 1) }).join(", ")
}

function describe(when, locale, t) {
  if (!when) return ""
  if (when.type === "cron") return t("when.cron").arg(when.cron)
  const times = when.times.join(", ")
  const repeat = repeatOf(when)
  if (repeat === "days") return t("when.days").arg(dayNames(when.days, locale)).arg(times)
  return t("when." + repeat).arg(times)
}

function dayNumber(date) {
  return Math.round(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86400000)
}

function moment(iso, locale, t) {
  if (!iso) return ""
  const date = new Date(iso)
  if (isNaN(date.getTime())) return ""
  const time = date.toLocaleString(locale, "HH:mm")
  const away = dayNumber(date) - dayNumber(new Date())
  if (away === 0) return t("moment.today").arg(time)
  if (away === 1) return t("moment.tomorrow").arg(time)
  if (away === -1) return t("moment.yesterday").arg(time)
  return date.toLocaleString(locale, "ddd d MMM HH:mm")
}

function shortPath(path, home) {
  path = String(path || "")
  return home && (path === home || path.indexOf(home + "/") === 0) ? "~" + path.slice(home.length) : path
}

function fileName(path) {
  return String(path).replace(/\/+$/, "").split("/").pop() || String(path)
}

// For the bar's tooltip, whose text format isn't ours to set.
function unmarked(text) {
  return String(text).replace(/</g, "‹").replace(/>/g, "›").replace(/&/g, "＆").slice(0, 80)
}

function newest(runs) {
  const seen = {}
  return runs.filter(function(run) {
    if (seen[run.schedule]) return false
    seen[run.schedule] = true
    return true
  })
}

function waitingCount(schedules, runs) {
  return runs.filter(function(run) { return run.status === "needs_you" }).length
    + schedules.filter(function(s) { return s.needs_approval }).length
}

function nextUp(schedules) {
  let first = null
  schedules.forEach(function(s) {
    if (s.next && (!first || new Date(s.next) < new Date(first.next))) first = s
  })
  return first
}

function statusIcon(status) {
  return ({
    starting: "󰦖", running: "󰦖", needs_you: "󱜻", done: "󰗡",
    failed: "󰗖", stopped: "󰙧", skipped: "󰙢"
  })[status] || "󰅐"
}

function blank(folder) {
  return {
    id: "", name: "", folder: folder, repeat: "weekdays", days: WEEKDAYS, times: "09:00", cron: "0 9 * * 1-5",
    prompt: "", files: [], agent: "default", model: "", effort: "", permission: "auto",
    missed: "run", overlap: "skip", workspace: "folder"
  }
}

function draftOf(s, home) {
  const simple = s.when.type === "simple"
  return {
    id: s.id, name: s.name, folder: shortPath(s.folder, home), repeat: repeatOf(s.when),
    days: simple ? s.when.days : WEEKDAYS, times: simple ? s.when.times.join(", ") : "09:00",
    cron: simple ? "0 9 * * 1-5" : s.when.cron, prompt: s.prompt, files: s.files, agent: s.agent, model: s.model,
    effort: s.effort, permission: s.permission, missed: s.missed, overlap: s.overlap, workspace: s.workspace
  }
}

function scheduleOf(draft) {
  const s = {}
  for (const key in draft) if (["repeat", "days", "times", "cron"].indexOf(key) < 0) s[key] = draft[key]
  if (!s.id) delete s.id
  s.when = draft.repeat === "cron" ? { type: "cron", cron: draft.cron }
    : { type: "simple", days: daysOf(draft.repeat, draft.days), times: draft.times.split(/[\s,;]+/).filter(Boolean) }
  return s
}

// Whether the form holds something other than what it was opened with. The
// prompt's box turns every kind of line ending into its own.
function changed(draft, before) {
  const plain = function(d) { return JSON.stringify(Object.assign({}, d, { prompt: d.prompt.replace(/\r\n?/g, "\n") })) }
  return plain(draft) !== plain(before)
}

// The buttons of a line, in order. The last one of a schedule is its switch,
// or the one that asks you to approve it.
function scheduleActions(s) {
  if (!s) return []
  return s.needs_approval ? ["edit", "delete", "review"] : ["run", "edit", "delete", "switch"]
}

// A problem is only worth fixing on the schedule's latest run.
function runActions(run, newest) {
  if (!run) return []
  if (run.session) return ["terminal", "desktop"]
  return run.fix && newest.some(function(other) { return other.id === run.id }) ? ["fix"] : []
}
