#include "backend.h"

#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocale>
#include <QPalette>
#include <QTextBlock>
#include <QTextCursor>
#include <QTextDocument>
#include <QTextDocumentFragment>
#include <QTextFragment>
#include <QTextList>
#include <algorithm>
#include <memory>

namespace {

// The most the engine keeps.
constexpr auto AllRuns = "200";

QDateTime moment(const QVariant &iso) {
    return QDateTime::fromString(iso.toString(), Qt::ISODate).toLocalTime();
}

QDate weekOf(QDate day) {
    const int first = QLocale().firstDayOfWeek();
    return day.addDays(-((day.dayOfWeek() - first + 7) % 7));
}

// The steps an agent took between two things it said, as one entry.
QVariantList folded(const QVariantList &messages) {
    QVariantList found;
    for (const QVariant &item : messages) {
        QVariantMap message = item.toMap();
        if (message.value("role") != "tool") {
            found << message;
            continue;
        }
        QVariantMap steps = found.isEmpty() ? QVariantMap() : found.last().toMap();
        if (steps.value("role") == "tool")
            found.removeLast();
        else
            steps = {{"role", "tool"}};
        steps["steps"] = steps.value("steps").toStringList() << message.value("text").toString();
        found << steps;
    }
    return found;
}

// Turns every image into a link to it. Nobody watched this being written, and
// showing an image would fetch it.
void imagesToLinks(QTextDocument *page) {
    QTextCursor cursor(page);
    for (QTextBlock block = page->begin(); block.isValid(); block = block.next()) {
        QList<QTextFragment> images;
        for (auto part = block.begin(); !part.atEnd(); ++part)
            if (part.fragment().charFormat().isImageFormat())
                images << part.fragment();
        // From the last one, so the places of the others stay right.
        for (auto image = images.crbegin(); image != images.crend(); ++image) {
            const QTextImageFormat was = image->charFormat().toImageFormat();
            const QString alt = was.property(QTextFormat::ImageAltText).toString();
            QTextCharFormat link;
            link.setAnchor(true);
            link.setAnchorHref(was.name());
            link.setForeground(QGuiApplication::palette().link());
            link.setFontUnderline(true);
            cursor.setPosition(image->position());
            cursor.setPosition(image->position() + image->length(), QTextCursor::KeepAnchor);
            cursor.insertText(alt.isEmpty() ? was.name() : alt, link);
        }
    }
}

} // namespace

Backend::Backend(Engine *engine, const QString &summaryFile, QObject *parent)
    : QObject(parent), m_engine(engine), m_summaryFile(summaryFile.isEmpty() ? Engine::summaryFile() : summaryFile),
      m_weekStart(weekOf(QDate::currentDate())) {
    m_changedSoon.setSingleShot(true);
    m_changedSoon.setInterval(50);
    connect(&m_changedSoon, &QTimer::timeout, this, &Backend::readSummary);
    connect(&m_watcher, &QFileSystemWatcher::directoryChanged, &m_changedSoon, qOverload<>(&QTimer::start));
    connect(&m_watcher, &QFileSystemWatcher::fileChanged, &m_changedSoon, qOverload<>(&QTimer::start));
    m_searchSoon.setSingleShot(true);
    m_searchSoon.setInterval(150);
    connect(&m_searchSoon, &QTimer::timeout, this, &Backend::search);
}

QString Backend::home() const {
    return QDir::homePath();
}

void Backend::setProblem(const QString &problem) {
    if (m_problem == problem)
        return;
    m_problem = problem;
    emit problemChanged();
}

void Backend::setError(const QString &error) {
    if (m_error == error)
        return;
    m_error = error;
    emit errorChanged();
}

// ---- Loading

void Backend::refresh() {
    if (!m_engine->installed()) {
        setProblem("missing");
        return;
    }
    // An engine from before this app doesn't know the command. Asking for its
    // smallest answer tells, whatever the version numbers say.
    m_engine->call({"upcoming", "--days", "1"}, [this](const QJsonValue &answer, const QString &) {
        setProblem(answer.isArray() ? "" : "old");
        if (m_problem.isEmpty())
            load();
    });
}

void Backend::load() {
    m_engine->call({"state"}, [this](const QJsonValue &answer, const QString &error) {
        setError(error);
        watch();
        if (error.isEmpty())
            apply(answer.toObject().toVariantMap());
    });
    m_engine->call({"options"}, [this](const QJsonValue &answer, const QString &error) {
        if (!error.isEmpty())
            return;
        m_options = answer.toObject().toVariantMap();
        emit optionsChanged();
    });
}

void Backend::watch() {
    // The file is replaced rather than written to, which ends a watch on it,
    // so its folder is watched too.
    const QString folder = QFileInfo(m_summaryFile).path();
    if (QFileInfo::exists(folder) && !m_watcher.directories().contains(folder))
        m_watcher.addPath(folder);
    if (QFileInfo::exists(m_summaryFile) && !m_watcher.files().contains(m_summaryFile))
        m_watcher.addPath(m_summaryFile);
}

void Backend::readSummary() {
    watch();
    QFile file(m_summaryFile);
    if (!file.open(QIODevice::ReadOnly))
        return;
    const QJsonObject summary = QJsonDocument::fromJson(file.readAll()).object();
    if (summary.contains("schedules"))
        apply(summary.toVariantMap());
}

void Backend::apply(const QVariantMap &summary) {
    m_schedules = summary.value("schedules").toList();
    m_loggedOut = summary.value("loggedOut").toBool();
    // The summary carries only the latest runs.
    loadRuns();
    loadWeek();
}

void Backend::loadRuns() {
    m_engine->call({"runs", "--limit", AllRuns}, [this](const QJsonValue &answer, const QString &error) {
        if (error.isEmpty())
            m_runs = answer.toVariant().toList();
        else
            setError(error);
        m_ready = true;
        if (!m_filters.value("text").toString().isEmpty())
            m_searchSoon.start();
        rebuild();
    });
}

// ---- Runs and filters

bool Backend::shows(const QVariantMap &run) const {
    for (const char *key : {"folder", "status", "schedule", "model"}) {
        const QString wanted = m_filters.value(key).toString();
        if (!wanted.isEmpty() && run.value(key).toString() != wanted)
            return false;
    }
    return !m_searched || m_found.contains(run.value("id").toString());
}

void Backend::rebuild() {
    // Folders, with how much is in each, before any filter narrows them.
    QMap<QString, QVariantMap> folders;
    auto count = [&](const QVariant &of, const char *what) {
        const QVariantMap item = of.toMap();
        const QString path = item.value("folder").toString();
        QVariantMap &folder = folders[path];
        folder["path"] = path;
        folder[what] = folder.value(what).toInt() + 1;
        const bool waits = item.value("status") == "needs_you" || item.value("needs_approval").toBool();
        folder["waiting"] = folder.value("waiting").toInt() + (waits ? 1 : 0);
        return waits;
    };
    m_waitingRuns = m_waitingSchedules = 0;
    QStringList models;
    for (const QVariant &run : std::as_const(m_runs)) {
        m_waitingRuns += count(run, "runs");
        const QString model = run.toMap().value("model").toString();
        if (!model.isEmpty() && !models.contains(model))
            models << model;
    }
    for (const QVariant &schedule : std::as_const(m_schedules))
        m_waitingSchedules += count(schedule, "schedules");
    m_folders.clear();
    for (const QVariantMap &folder : std::as_const(folders))
        m_folders << folder;
    std::sort(m_folders.begin(), m_folders.end(), [](const QVariant &a, const QVariant &b) {
        auto name = [](const QVariant &f) { return QFileInfo(f.toMap().value("path").toString()).fileName().toLower(); };
        return name(a) < name(b);
    });
    models.sort();
    m_models = models;

    m_shownSchedules.clear();
    const QString folder = m_filters.value("folder").toString();
    for (const QVariant &schedule : std::as_const(m_schedules))
        if (folder.isEmpty() || schedule.toMap().value("folder").toString() == folder)
            m_shownSchedules << schedule;

    // Groups come in the order of their newest run.
    QStringList order;
    QHash<QString, QVariantList> groups;
    for (const QVariant &item : std::as_const(m_runs)) {
        QVariantMap run = item.toMap();
        if (!shows(run))
            continue;
        const QString group = m_grouping == "folder" ? run.value("folder").toString()
            : m_grouping == "schedule"               ? run.value("name").toString()
                                                     : moment(run.value("started")).date().toString(Qt::ISODate);
        if (!groups.contains(group))
            order << group;
        run["group"] = group;
        run["first"] = !groups.contains(group);
        run["line"] = m_found.value(run.value("id").toString());
        groups[group] << run;
    }
    m_shownRuns.clear();
    for (const QString &group : std::as_const(order))
        m_shownRuns << groups.value(group);

    const bool still = std::any_of(m_shownRuns.cbegin(), m_shownRuns.cend(),
                                   [this](const QVariant &run) { return run.toMap().value("id") == m_selected; });
    if (!still)
        select(m_shownRuns.isEmpty() ? QString() : m_shownRuns.first().toMap().value("id").toString());
    else
        updateRun();
    rebuildWeek();
    emit changed();
}

void Backend::filter(const QString &key, const QString &value) {
    if (m_filters.value(key).toString() == value)
        return;
    m_filters[key] = value;
    if (key == "text") {
        // What was found stays until the new answer is there, so the list
        // doesn't flicker with every letter.
        m_searching = !value.trimmed().isEmpty();
        if (m_searching) {
            m_searchSoon.start();
            emit changed();
            return;
        }
        m_filters[key] = QString();
        ++m_searchAsked;
        m_searchSoon.stop();
        m_searched = false;
        m_found.clear();
    }
    rebuild();
}

void Backend::clearFilters() {
    ++m_searchAsked;
    m_searchSoon.stop();
    m_searching = m_searched = false;
    m_found.clear();
    m_filters.clear();
    rebuild();
}

void Backend::search() {
    const int asked = ++m_searchAsked;
    // The -- keeps a search for “-x” from being read as an option.
    m_engine->call({"search", "--", m_filters.value("text").toString()},
                   [this, asked](const QJsonValue &answer, const QString &error) {
        if (asked != m_searchAsked)
            return;
        m_searching = false;
        m_searched = true;
        setError(error);
        m_found.clear();
        for (const QVariant &found : answer.toVariant().toList())
            m_found.insert(found.toMap().value("id").toString(), found.toMap().value("line").toString());
        rebuild();
    });
}

void Backend::setGrouping(const QString &grouping) {
    if (m_grouping == grouping)
        return;
    m_grouping = grouping;
    rebuild();
}

QVariantMap Backend::schedule(const QString &id) const {
    for (const QVariant &schedule : m_schedules)
        if (schedule.toMap().value("id").toString() == id)
            return schedule.toMap();
    return {};
}

// ---- One run

void Backend::select(const QString &run) {
    if (m_selected == run)
        return;
    m_selected = run;
    m_thread.clear();
    emit selectedChanged();
    updateRun();
    if (m_selected.isEmpty())
        emit threadChanged();
}

void Backend::updateRun() {
    QVariantMap now;
    for (const QVariant &run : std::as_const(m_runs))
        if (run.toMap().value("id").toString() == m_selected)
            now = run.toMap();
    if (now == m_run)
        return;
    m_run = now;
    emit runChanged();
    // It got further, or it's another run: either way there's more to read.
    if (!m_selected.isEmpty())
        readThread();
}

void Backend::readThread() {
    if (m_selected.isEmpty())
        return;
    const int asked = ++m_threadAsked;
    m_threadLoading = m_thread.isEmpty();
    emit threadChanged();
    m_engine->call({"thread", m_selected}, [this, asked](const QJsonValue &answer, const QString &error) {
        if (asked != m_threadAsked)
            return;
        m_threadLoading = false;
        if (error.isEmpty())
            m_thread = folded(answer.toVariant().toList());
        emit threadChanged();
    });
}

void Backend::showMarkdown(QQuickTextDocument *document, const QString &text, const QColor &behindCode) const {
    if (!document)
        return;
    // Read into a page nobody sees: the visible one loads an image as soon as
    // it has one.
    QTextDocument read;
    read.setMarkdown(
        text, QTextDocument::MarkdownFeatures(QTextDocument::MarkdownDialectGitHub) | QTextDocument::MarkdownNoHTML);
    imagesToLinks(&read);
    QTextDocument *page = document->textDocument();
    page->clear();
    QTextCursor(page).insertFragment(QTextDocumentFragment(&read));

    // Qt sets Markdown without any room between paragraphs, and code like the
    // rest of the text when all of it is monospaced.
    QTextCursor cursor(page);
    cursor.beginEditBlock();
    for (QTextBlock block = page->begin(); block.isValid(); block = block.next()) {
        QTextBlockFormat format = block.blockFormat();
        const bool code = format.hasProperty(QTextFormat::BlockCodeFence)
            || format.hasProperty(QTextFormat::BlockCodeLanguage);
        const QTextBlockFormat above = block.previous().blockFormat();
        const bool wasCode = above.hasProperty(QTextFormat::BlockCodeFence)
            || above.hasProperty(QTextFormat::BlockCodeLanguage);
        cursor.setPosition(block.position());
        const bool together = (code && wasCode) || (block.textList() && block.previous().textList());
        format.setTopMargin(block == page->begin() ? 0 : format.headingLevel() > 0 ? 16 : together ? 0 : 9);
        format.setBottomMargin(block.textList() ? 3 : 0);
        cursor.setBlockFormat(format);
        // Changing a part ends the walk over them, so they are listed first.
        QList<QTextFragment> parts;
        for (auto part = block.begin(); !part.atEnd(); ++part)
            parts << part.fragment();
        for (const QTextFragment &part : std::as_const(parts)) {
            QTextCharFormat letters = part.charFormat();
            if (format.headingLevel() > 0)
                letters.setProperty(QTextFormat::FontSizeAdjustment, format.headingLevel() == 1 ? 1 : 0);
            else if (code || letters.fontFixedPitch())
                letters.setBackground(behindCode);
            else
                continue;
            cursor.setPosition(part.position());
            cursor.setPosition(part.position() + part.length(), QTextCursor::KeepAnchor);
            cursor.setCharFormat(letters);
        }
    }
    cursor.endEditBlock();
}

// ---- The week

void Backend::showWeek(int offset) {
    const QDate start = offset == 0 ? weekOf(QDate::currentDate()) : m_weekStart.addDays(7 * offset);
    if (start == m_weekStart)
        return;
    m_weekStart = start;
    m_upcoming.clear();
    rebuildWeek();
    loadWeek();
}

void Backend::loadWeek() {
    const int asked = ++m_weekAsked;
    m_engine->call({"upcoming", "--start", m_weekStart.toString(Qt::ISODate), "--days", "7"},
                   [this, asked](const QJsonValue &answer, const QString &error) {
        if (asked != m_weekAsked || !error.isEmpty())
            return;
        m_upcoming = answer.toVariant().toList();
        rebuildWeek();
    });
}

void Backend::rebuildWeek() {
    const QString folder = m_filters.value("folder").toString();
    QList<QVariantList> days(7);
    auto place = [&](QVariantMap entry, const QDateTime &at) {
        const qint64 day = m_weekStart.daysTo(at.date());
        if (day < 0 || day > 6)
            return;
        entry["at"] = at;
        days[day] << entry;
    };
    for (const QVariant &item : std::as_const(m_runs)) {
        const QVariantMap run = item.toMap();
        if (folder.isEmpty() || run.value("folder").toString() == folder)
            place({{"run", run.value("id")}, {"schedule", run.value("schedule")}, {"name", run.value("name")},
                   {"status", run.value("status")}, {"more", 0}}, moment(run.value("started")));
    }
    for (const QVariant &item : std::as_const(m_upcoming)) {
        const QVariantMap coming = item.toMap();
        if (!folder.isEmpty() && schedule(coming.value("schedule").toString()).value("folder").toString() != folder)
            continue;
        const QVariantList times = coming.value("times").toList();
        for (qsizetype i = 0; i < times.size(); ++i) {
            // The last one listed stands for the rest of a busy day too.
            const int more = i + 1 == times.size() ? coming.value("count").toInt() - int(times.size()) : 0;
            place({{"run", ""}, {"schedule", coming.value("schedule")}, {"name", coming.value("name")},
                   {"status", "coming"}, {"more", more}}, moment(times[i]));
        }
    }
    QVariantList week;
    for (int i = 0; i < 7; ++i) {
        std::stable_sort(days[i].begin(), days[i].end(), [](const QVariant &a, const QVariant &b) {
            return a.toMap().value("at").toDateTime() < b.toMap().value("at").toDateTime();
        });
        week << QVariantMap{{"day", m_weekStart.addDays(i).toString(Qt::ISODate)}, {"entries", days[i]}};
    }
    // Drawing the same week again could take away what is being clicked.
    if (week == m_week)
        return;
    m_week = week;
    emit weekChanged();
}

// ---- Doing things

void Backend::act(const QString &verb, const QStringList &ids) {
    setError({});
    for (const QString &id : ids)
        m_engine->call({verb, id}, [this](const QJsonValue &answer, const QString &error) {
            if (!error.isEmpty())
                setError(error);
            approveIfNeeded(answer);
        });
}

void Backend::approve(const QString &id) {
    setError({});
    askFor(id);
}

void Backend::askFor(const QString &id) {
    if (m_toApprove.contains(id))
        return;
    m_toApprove << id;
    if (m_toApprove.size() == 1)
        approveNext();
}

void Backend::approveNext() {
    m_engine->call({"approve", m_toApprove.first()}, [this](const QJsonValue &, const QString &error) {
        if (!error.isEmpty())
            setError(error);
        m_toApprove.removeFirst();
        if (!m_toApprove.isEmpty())
            approveNext();
    });
}

void Backend::approveIfNeeded(const QJsonValue &schedule) {
    if (schedule["needs_approval"].toBool())
        askFor(schedule["id"].toString());
}

void Backend::open(const QString &run, bool desktop) {
    setError({});
    QStringList arguments{"open", run};
    if (desktop)
        arguments << "--desktop";
    m_engine->call(arguments, [this](const QJsonValue &, const QString &error) { setError(error); });
}

void Backend::fix(const QString &what, const QString &folder, const QString &agent) {
    setError({});
    m_engine->call({"fix", what, folder, "--agent", agent},
                   [this](const QJsonValue &, const QString &error) { setError(error); });
}

void Backend::setLoggedOut(bool on) {
    setError({});
    m_engine->call({"logged-out", on ? "on" : "off"}, [this](const QJsonValue &, const QString &error) {
        setError(error);
        // Shows what it is now, also when it was refused.
        readSummary();
    });
}

void Backend::check(const QVariantMap &draft) {
    const int asked = ++m_previewAsked;
    m_engine->call({"preview"}, [this, asked](const QJsonValue &answer, const QString &error) {
        if (asked != m_previewAsked || !error.isEmpty())
            return;
        m_preview = answer.toObject().toVariantMap();
        emit previewChanged();
    }, QJsonDocument(QJsonObject::fromVariantMap(draft)).toJson(QJsonDocument::Compact));
}

int Backend::save(const QVariantMap &draft) {
    setError({});
    const int asked = ++m_saveAsked;
    m_engine->call({"save"}, [this, asked](const QJsonValue &answer, const QString &error) {
        setError(error);
        if (error.isEmpty())
            emit saved(asked, answer.toObject().value("id").toString());
        else
            emit notSaved(asked);
        approveIfNeeded(answer);
    }, QJsonDocument(QJsonObject::fromVariantMap(draft)).toJson(QJsonDocument::Compact));
    return asked;
}

void Backend::pick(bool folder, const QString &start) {
    QStringList arguments{"pick", "--start=" + start};
    if (folder)
        arguments << "--folder";
    m_engine->call(arguments, [this, folder](const QJsonValue &answer, const QString &error) {
        setError(error);
        QStringList paths;
        for (const QVariant &path : answer.toVariant().toList())
            paths << path.toString();
        if (!paths.isEmpty())
            emit picked(folder, paths);
    });
}
