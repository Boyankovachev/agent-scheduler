#pragma once

#include <QByteArray>
#include <QJsonValue>
#include <QObject>
#include <QString>
#include <QStringList>
#include <functional>

// The Agent Scheduler command, which the Omarchy plugin installs. Everything
// about schedules, runs and agents is decided there, so this window, the panel
// in the bar and the timers can never disagree.
class Engine : public QObject {
    Q_OBJECT

public:
    using Done = std::function<void(const QJsonValue &answer, const QString &error)>;

    // Tests pass a stand-in command.
    explicit Engine(const QString &command = {}, QObject *parent = nullptr);

    bool installed() const;
    QString command() const { return m_command; }

    // Runs one command without blocking and hands over its JSON answer, or a
    // sentence that says what went wrong. Never through a shell.
    void call(const QStringList &arguments, const Done &done = {}, const QByteArray &input = {});

    // Where the engine keeps the file it rewrites after every change.
    static QString summaryFile();

private:
    QString m_command;
};
