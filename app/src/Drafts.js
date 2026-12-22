.pragma library

// A schedule the way the form edits it, and back.

const EVERY_DAY = [1, 2, 3, 4, 5, 6, 0]
const WEEKDAYS = [1, 2, 3, 4, 5]
const WEEKENDS = [6, 0]
const KEPT = ["id", "name", "prompt", "files", "agent", "model", "effort", "permission", "missed", "overlap", "workspace"]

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

function blank(folder) {
    return {
        id: "", name: "", folder: folder, repeat: "weekdays", days: WEEKDAYS, times: "09:00", cron: "0 9 * * 1-5",
        prompt: "", files: [], agent: "default", model: "", effort: "", permission: "auto",
        missed: "run", overlap: "skip", workspace: "folder"
    }
}

function draftOf(s, shorten) {
    const simple = s.when.type === "simple"
    const draft = {
        folder: shorten(s.folder), repeat: repeatOf(s.when), days: simple ? s.when.days : WEEKDAYS,
        times: simple ? s.when.times.join(", ") : "09:00", cron: simple ? "0 9 * * 1-5" : s.when.cron
    }
    KEPT.forEach(function(key) { draft[key] = s[key] })
    return draft
}

function scheduleOf(draft) {
    const s = { folder: draft.folder }
    KEPT.forEach(function(key) { s[key] = draft[key] })
    if (!s.id) delete s.id
    const days = draft.repeat === "daily" ? EVERY_DAY : draft.repeat === "weekdays" ? WEEKDAYS
        : draft.repeat === "weekends" ? WEEKENDS : draft.days
    s.when = draft.repeat === "cron" ? { type: "cron", cron: draft.cron }
        : { type: "simple", days: days, times: draft.times.split(/[\s,;]+/).filter(Boolean) }
    return s
}
