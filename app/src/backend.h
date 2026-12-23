#pragma once

#include <QColor>
#include <QDate>
#include <QFileSystemWatcher>
#include <QHash>
#include <QObject>
#include <QQuickTextDocument>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>

#include "engine.h"

// What the window shows: the schedules and runs the engine reports, narrowed
// by the filters, and the one conversation that is open.
class Backend : public QObject {
    Q_OBJECT
    // Why there is nothing to show: "", "missing" or "old".
    Q_PROPERTY(QString problem READ problem NOTIFY problemChanged)
    Q_PROPERTY(bool ready READ ready NOTIFY changed)
    Q_PROPERTY(QString error READ error NOTIFY errorChanged)
    Q_PROPERTY(QString home READ home CONSTANT)

    Q_PROPERTY(QVariantList schedules READ schedules NOTIFY changed)
    Q_PROPERTY(QVariantList allSchedules READ allSchedules NOTIFY changed)
    Q_PROPERTY(QVariantList runs READ runs NOTIFY changed)
    Q_PROPERTY(QVariantList folders READ folders NOTIFY changed)
    Q_PROPERTY(QStringList models READ models NOTIFY changed)
    Q_PROPERTY(int runCount READ runCount NOTIFY changed)
    // Runs waiting for an answer, and schedules waiting for approval.
    Q_PROPERTY(int waitingRuns READ waitingRuns NOTIFY changed)
    Q_PROPERTY(int waitingSchedules READ waitingSchedules NOTIFY changed)
    Q_PROPERTY(bool loggedOut READ loggedOut NOTIFY changed)

    // folder, status, schedule, model and text. An empty one lets all through.
    Q_PROPERTY(QVariantMap filters READ filters NOTIFY changed)
    Q_PROPERTY(bool searching READ searching NOTIFY changed)
    // time, folder or schedule.
    Q_PROPERTY(QString grouping READ grouping WRITE setGrouping NOTIFY changed)

    Q_PROPERTY(QString selected READ selected WRITE select NOTIFY selectedChanged)
    Q_PROPERTY(QVariantMap run READ run NOTIFY runChanged)
    Q_PROPERTY(QVariantList thread READ thread NOTIFY threadChanged)
    Q_PROPERTY(bool threadLoading READ threadLoading NOTIFY threadChanged)

    // Its days are text, "2026-12-22". QML would take a QDate for midnight UTC,
    // which is still the day before in the Americas.
    Q_PROPERTY(QString weekStart READ weekStartText NOTIFY weekChanged)
    Q_PROPERTY(QVariantList week READ week NOTIFY weekChanged)

    Q_PROPERTY(QVariantMap options READ options NOTIFY optionsChanged)
    Q_PROPERTY(QVariantMap preview READ preview NOTIFY previewChanged)

public:
    explicit Backend(Engine *engine, const QString &summaryFile = {}, QObject *parent = nullptr);

    QString problem() const { return m_problem; }
    bool ready() const { return m_ready; }
    QString error() const { return m_error; }
    QString home() const;
    QVariantList schedules() const { return m_shownSchedules; }
    QVariantList allSchedules() const { return m_schedules; }
    QVariantList runs() const { return m_shownRuns; }
    QVariantList folders() const { return m_folders; }
    QStringList models() const { return m_models; }
    int runCount() const { return int(m_runs.size()); }
    int waitingRuns() const { return m_waitingRuns; }
    int waitingSchedules() const { return m_waitingSchedules; }
    bool loggedOut() const { return m_loggedOut; }
    QVariantMap filters() const { return m_filters; }
    bool searching() const { return m_searching; }
    QString grouping() const { return m_grouping; }
    QString selected() const { return m_selected; }
    QVariantMap run() const { return m_run; }
    QVariantList thread() const { return m_thread; }
    bool threadLoading() const { return m_threadLoading; }
    QDate weekStart() const { return m_weekStart; }
    QString weekStartText() const { return m_weekStart.toString(Qt::ISODate); }
    QVariantList week() const { return m_week; }
    QVariantMap options() const { return m_options; }
    QVariantMap preview() const { return m_preview; }

    void setGrouping(const QString &grouping);
    void select(const QString &run);

    // Looks at the engine and loads everything. Also after the user came back
    // to the window, when they may have installed or changed something.
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void readThread();
    // Fills a TextEdit with an agent's Markdown, minus what could load something.
    Q_INVOKABLE void showMarkdown(QQuickTextDocument *document, const QString &text, const QColor &behindCode) const;
    Q_INVOKABLE void filter(const QString &key, const QString &value);
    Q_INVOKABLE void clearFilters();
    Q_INVOKABLE void showWeek(int offset);  // 0 is the week of today, otherwise move by weeks
    Q_INVOKABLE QVariantMap schedule(const QString &id) const;

    // One command on each of these ids: pause, resume, run-now, remove.
    Q_INVOKABLE void act(const QString &verb, const QStringList &ids);
    // Has the engine ask in a window of its own, one schedule after another.
    Q_INVOKABLE void approve(const QString &id);
    Q_INVOKABLE void open(const QString &run, bool desktop);
    Q_INVOKABLE void fix(const QString &what, const QString &folder, const QString &agent);
    Q_INVOKABLE void setLoggedOut(bool on);

    Q_INVOKABLE void check(const QVariantMap &draft);  // answers in `preview`
    // Returns a number that comes back with the answer, to tell saves apart.
    Q_INVOKABLE int save(const QVariantMap &draft);
    Q_INVOKABLE void pick(bool folder, const QString &start);
    Q_INVOKABLE void dismissError() { setError({}); }

signals:
    void problemChanged();
    void changed();
    void errorChanged();
    void selectedChanged();
    void runChanged();
    void threadChanged();
    void weekChanged();
    void optionsChanged();
    void previewChanged();
    void saved(int asked, const QString &id);
    void notSaved(int asked);
    void picked(bool folder, const QStringList &paths);

private:
    void setProblem(const QString &problem);
    void setError(const QString &error);
    void watch();
    void load();
    void loadRuns();
    void loadWeek();
    void readSummary();
    void apply(const QVariantMap &summary);
    void rebuild();
    void rebuildWeek();
    void updateRun();
    void search();
    void askFor(const QString &id);
    void approveNext();
    void approveIfNeeded(const QJsonValue &schedule);
    bool shows(const QVariantMap &run) const;

    Engine *m_engine;
    QString m_summaryFile;
    QFileSystemWatcher m_watcher;
    QTimer m_changedSoon;
    QTimer m_searchSoon;

    QString m_problem;
    QString m_error;
    QStringList m_toApprove;  // the first is being asked about now
    bool m_ready = false;
    bool m_loggedOut = false;
    QVariantList m_schedules, m_runs;
    QVariantList m_shownSchedules, m_shownRuns, m_folders;
    QStringList m_models;
    int m_waitingRuns = 0, m_waitingSchedules = 0;

    QVariantMap m_filters;
    QString m_grouping = "time";
    QHash<QString, QString> m_found;  // run id to the line that matched the search
    bool m_searching = false;  // an answer is on its way
    bool m_searched = false;   // m_found holds an answer
    int m_searchAsked = 0;

    QString m_selected;
    QVariantMap m_run;
    QVariantList m_thread;
    bool m_threadLoading = false;
    int m_threadAsked = 0;

    QDate m_weekStart;
    QVariantList m_week, m_upcoming;
    int m_weekAsked = 0;
    int m_saveAsked = 0;

    QVariantMap m_options, m_preview;
    int m_previewAsked = 0;
};
