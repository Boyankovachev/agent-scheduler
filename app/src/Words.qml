import QtQuick

// How things are said: dates, times, statuses and settings.
QtObject {
    id: root

    property var today: new Date()

    readonly property var everyDay: [1, 2, 3, 4, 5, 6, 0]

    // Reading the language makes whatever shows a date follow a switch.
    function locale() { return translator.language !== undefined ? Qt.locale() : null }

    function days(date) { return Math.round(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86400000) }

    function away(date) { return days(date) - days(root.today) }

    function time(at) { return new Date(at).toLocaleString(locale(), "HH:mm") }

    function moment(at) {
        const date = new Date(at)
        if (!at || isNaN(date.getTime()))
            return ""
        const when = time(date)
        switch (away(date)) {
        case 0: return qsTr("today %1").arg(when)
        case 1: return qsTr("tomorrow %1").arg(when)
        case -1: return qsTr("yesterday %1").arg(when)
        }
        return date.toLocaleString(locale(), "ddd d MMM HH:mm")
    }

    // The day "2026-12-22" here, some days later.
    function date(iso, later) {
        const p = iso.split("-")
        return new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]) + (later || 0))
    }

    // A day as a heading.
    function day(iso) {
        const date = root.date(iso)
        const far = away(date)
        if (far === 0) return qsTr("Today")
        if (far === -1) return qsTr("Yesterday")
        return date.toLocaleString(locale(), date.getFullYear() === root.today.getFullYear() ? "dddd d MMMM" : "d MMMM yyyy")
    }

    function took(run) {
        if (!run.started || !run.ended) return ""
        const seconds = Math.max(0, Math.round((new Date(run.ended) - new Date(run.started)) / 1000))
        if (seconds < 60) return qsTr("%1 s").arg(seconds)
        const minutes = Math.round(seconds / 60)
        return minutes < 60 ? qsTr("%1 min").arg(minutes) : qsTr("%1 h %2 min").arg(Math.floor(minutes / 60)).arg(minutes % 60)
    }

    function path(p) {
        p = String(p || "")
        return p === backend.home || p.indexOf(backend.home + "/") === 0 ? "~" + p.slice(backend.home.length) : p
    }

    function folder(p) { return String(p || "").replace(/\/+$/, "").split("/").pop() || String(p) }

    function status(id) {
        switch (id) {
        case "starting": return qsTr("Starting")
        case "running": return qsTr("Running")
        case "needs_you": return qsTr("Needs you")
        case "done": return qsTr("Done")
        case "failed": return qsTr("Failed")
        case "stopped": return qsTr("Stopped")
        case "skipped": return qsTr("Skipped")
        case "coming": return qsTr("Coming up")
        }
        return id || ""
    }

    function glyph(id) {
        return ({ starting: "󰦖", running: "󰦖", needs_you: "󱜻", done: "󰗡", failed: "󰗖", stopped: "󰙧", skipped: "󰙢" })[id] || "󰅐"
    }

    function tint(id) {
        return id === "needs_you" || id === "failed" ? theme.colors.red
            : id === "done" ? theme.colors.green
            : id === "running" || id === "starting" ? theme.accent : Qt.alpha(theme.foreground, 0.62)
    }

    function sameDays(a, b) { return a.length === b.length && a.every(function(day) { return b.indexOf(day) >= 0 }) }

    function when(w) {
        if (!w) return ""
        if (w.type === "cron") return qsTr("Cron %1").arg(w.cron)
        const times = w.times.join(", ")
        if (sameDays(w.days, everyDay)) return qsTr("Every day at %1").arg(times)
        if (sameDays(w.days, [1, 2, 3, 4, 5])) return qsTr("Weekdays at %1").arg(times)
        if (sameDays(w.days, [6, 0])) return qsTr("Weekends at %1").arg(times)
        const names = everyDay.filter(function(day) { return w.days.indexOf(day) >= 0 })
            .map(function(day) { return locale().dayName(day, Locale.ShortFormat) })
        return qsTr("%1 at %2").arg(names.join(", ")).arg(times)
    }

    function effort(id) {
        switch (id) {
        case "low": return qsTr("Low")
        case "medium": return qsTr("Medium")
        case "high": return qsTr("High")
        case "xhigh": return qsTr("Extra high")
        case "max": return qsTr("Max")
        }
        return id
    }

    function permission(id, name) {
        switch (id) {
        case "": return qsTr("My Claude settings")
        case "auto": return qsTr("Auto")
        case "acceptEdits": return qsTr("Accept edits")
        case "plan": return qsTr("Plan only")
        case "manual": return qsTr("Ask every time")
        case "dontAsk": return qsTr("Deny instead of asking")
        case "bypassPermissions": return qsTr("Bypass permissions")
        }
        return name || id
    }

    function permissionHint(id) {
        switch (id) {
        case "": return qsTr("Whatever Claude does when you start a thread yourself.")
        case "auto": return qsTr("Claude works on its own and checks risky steps first.")
        case "acceptEdits": return qsTr("Edits files freely. Waits for you before most commands.")
        case "plan": return qsTr("Reads and plans, and changes nothing.")
        case "manual": return qsTr("Waits for you before each change.")
        case "dontAsk": return qsTr("Never waits. Anything you haven't already allowed is refused.")
        case "bypassPermissions": return qsTr("Does anything without asking, while nobody is watching.")
        }
        return ""
    }

    function fix(id) {
        switch (id) {
        case "trust": return qsTr("Trust this folder")
        case "bypass": return qsTr("Read Claude's warning")
        case "login": return qsTr("Sign in to Claude")
        }
        return ""
    }

    // The name an agent gives a model, or its id once it's gone from the list.
    function model(id) {
        const agents = backend.options.agents || []
        for (let i = 0; i < agents.length; ++i)
            for (let j = 0; j < agents[i].models.length; ++j)
                if (agents[i].models[j].id === id) return agents[i].models[j].name
        return id
    }
}
