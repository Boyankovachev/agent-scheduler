#include "engine.h"

#include <QDir>
#include <QEventLoopLocker>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <memory>

namespace {

QString base(const char *variable, const QString &fallback) {
    const QString value = qEnvironmentVariable(variable);
    return value.startsWith('/') ? value : QDir::homePath() + fallback;
}

} // namespace

Engine::Engine(const QString &command, QObject *parent) : QObject(parent), m_command(command) {
    if (m_command.isEmpty())
        m_command = qEnvironmentVariable("AGENT_SCHEDULER_COMMAND");
    if (m_command.isEmpty())
        m_command = base("XDG_CONFIG_HOME", "/.config")
            + "/omarchy/plugins/boyankovachev.agent-scheduler/bin/agent-scheduler";
}

bool Engine::installed() const {
    return QFileInfo(m_command).isExecutable();
}

QString Engine::summaryFile() {
    return base("XDG_STATE_HOME", "/.local/state") + "/agent-scheduler/summary.json";
}

void Engine::call(const QStringList &arguments, const Done &done, const QByteArray &input) {
    auto *process = new QProcess(this);
    // Closing the window ends the app, and with it whatever is still running.
    // Holding this until the command is done lets a save finish first.
    auto open = std::make_shared<QEventLoopLocker>();
    auto finish = [process, done, open](const QJsonValue &answer, const QString &error) {
        process->deleteLater();
        if (done)
            done(answer, error);
    };
    connect(process, &QProcess::finished, this, [process, finish](int code, QProcess::ExitStatus status) {
        const QJsonDocument answer = QJsonDocument::fromJson(process->readAllStandardOutput());
        const QString said = answer.object().value("error").toString();
        if (status == QProcess::NormalExit && code == 0 && !answer.isNull())
            finish(answer.isArray() ? QJsonValue(answer.array()) : QJsonValue(answer.object()), {});
        else
            finish({}, said.isEmpty() ? tr("That didn't work, and Agent Scheduler couldn't say why.") : said);
    });
    connect(process, &QProcess::errorOccurred, this, [finish](QProcess::ProcessError error) {
        // Every other error is followed by finished().
        if (error == QProcess::FailedToStart)
            finish({}, tr("Agent Scheduler couldn't be started."));
    });
    process->setStandardErrorFile(QProcess::nullDevice());
    // Right after the command, since what follows a -- is no longer an option.
    QStringList all = arguments;
    all.insert(1, "--json");
    process->start(m_command, all);
    process->write(input);
    process->closeWriteChannel();
}
