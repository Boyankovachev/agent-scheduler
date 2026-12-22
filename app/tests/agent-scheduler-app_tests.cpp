#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalServer>
#include <QLocalSocket>
#include <QQmlApplicationEngine>
#include <QQmlComponent>
#include <QQmlContext>
#include <QQuickItem>
#include <QQuickStyle>
#include <QQuickTextDocument>
#include <QQuickWindow>
#include <QRegularExpression>
#include <QSignalSpy>
#include <QTcpServer>
#include <QTemporaryDir>
#include <QTextBlock>
#include <QTextDocument>
#include <QTextList>
#include <QtTest>

#include "backend.h"
#include "engine.h"
#include "theme.h"
#include "translator.h"

namespace {

bool write(const QString &path, const QByteArray &contents) {
    QFile file(path);
    return file.open(QIODevice::WriteOnly) && file.write(contents) == contents.size();
}

int lines(const QString &path) {
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll().count('\n') : 0;
}

// The window's item with this objectName. What a Repeater, ListView or Loader
// makes isn't a QObject child of the window, so findChild never finds it; walk
// the items instead. Popups aren't items: find those with findChild.
QQuickItem *item(QQuickItem *from, const QString &name) {
    for (auto *child : from->childItems()) {
        if (child->objectName() == name)
            return child;
        if (auto *found = item(child, name))
            return found;
    }
    return nullptr;
}

// A hyprctl that answers with response.json beside it and counts its calls.
QString fakeHyprctl(const QString &directory) {
    const QString command = directory + "/hyprctl";
    write(command, "#!/bin/bash\necho >> '" + directory.toUtf8() + "/calls'\ncat '" + directory.toUtf8()
                       + "/response.json'\n");
    QFile::setPermissions(command, QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
    return command;
}

QJsonObject readCatalog(const QString &path) {
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? QJsonDocument::fromJson(file.readAll()).object() : QJsonObject();
}

// The placeholders in a text, sorted: %1 to %99, and the count (%n, %Ln).
QStringList placeholders(const QString &text) {
    static const QRegularExpression placeholder("%L?(?:[1-9][0-9]?|n)");
    QStringList found;
    for (auto it = placeholder.globalMatch(text); it.hasNext();)
        found << it.next().captured();
    found.sort();
    return found;
}

// Every text the sources hand to qsTr() or tr(), and whether a call passes it
// a count. It walks the code a token at a time, so a string never hides a
// comment or the other way round, C++'s adjacent literals join, and QML's
// single quotes count. A text that isn't a literal can't be in a catalog.
QMap<QString, bool> translatables(const QString &folder, QStringList *problems) {
    QMap<QString, bool> found;
    for (const QFileInfo &info : QDir(folder).entryInfoList({"*.qml", "*.js", "*.cpp", "*.h"}, QDir::Files)) {
        QFile file(info.filePath());
        if (!file.open(QIODevice::ReadOnly))
            continue;
        const QString code = QString::fromUtf8(file.readAll());
        qsizetype i = 0;
        auto literal = [&](QString *text) {
            const QChar quote = code[i++];
            for (; i < code.size() && code[i] != quote; ++i) {
                if (code[i] == '\\' && i + 1 < code.size()) {
                    const QChar escaped = code[++i];
                    const int digits = escaped == 'u' ? 4 : escaped == 'x' ? 2 : 0;
                    bool hex = false;
                    const ushort unit = code.mid(i + 1, digits).toUShort(&hex, 16);
                    if (digits && hex) {
                        *text += QChar(unit);
                        i += digits;
                    } else {
                        *text += escaped == 'n' ? QChar('\n') : escaped == 't' ? QChar('\t') : escaped;
                    }
                } else {
                    *text += code[i];
                }
            }
            ++i;
        };
        auto skipSpace = [&] {
            while (i < code.size() && code[i].isSpace())
                ++i;
        };
        while (i < code.size()) {
            const QChar c = code[i];
            if (code.mid(i, 2) == "//") {
                i = code.indexOf('\n', i);
                if (i < 0)
                    break;
            } else if (code.mid(i, 2) == "/*") {
                i = code.indexOf("*/", i + 2);
                if (i < 0)
                    break;
                i += 2;
            } else if (c == '"' || c == '\'') {
                QString skipped;
                literal(&skipped);
            } else if (c.isLetter() || c == '_') {
                const qsizetype start = i;
                while (i < code.size() && (code[i].isLetterOrNumber() || code[i] == '_'))
                    ++i;
                const QString word = code.mid(start, i - start);
                skipSpace();
                if ((word != "qsTr" && word != "tr") || i >= code.size() || code[i] != '(')
                    continue;
                ++i;
                skipSpace();
                if (i >= code.size() || (code[i] != '"' && code[i] != '\'')) {
                    *problems << info.fileName() + ": not a literal: " + code.mid(start, 40);
                    continue;
                }
                QString text;
                do {
                    literal(&text);
                    skipSpace();
                } while (i < code.size() && code[i] == '"');
                // The arguments after the text, to the call's closing parenthesis.
                int depth = 0, commas = 0;
                while (i < code.size()) {
                    const QChar d = code[i];
                    if (d == '"' || d == '\'') {
                        QString skipped;
                        literal(&skipped);
                        continue;
                    }
                    if (d == '(' || d == '[' || d == '{')
                        ++depth;
                    else if ((d == ')' || d == ']' || d == '}') && depth-- == 0)
                        break;
                    else if (d == ',' && depth == 0)
                        ++commas;
                    ++i;
                }
                found[text] = found.value(text) || commas >= 2;
            } else {
                ++i;
            }
        }
    }
    return found;
}

// The stand-in engine, writing down its calls in a folder of its own.
struct Fake {
    QTemporaryDir dir;
    Engine engine{QFINDTESTDATA("fake-engine")};
    Fake() { qputenv("FAKE_ENGINE", dir.path().toUtf8()); }
    ~Fake() { qunsetenv("FAKE_ENGINE"); }

    QList<QStringList> calls(const QString &command) const {
        QList<QStringList> found;
        QFile log(dir.filePath("calls.log"));
        if (log.open(QIODevice::ReadOnly))
            while (!log.atEnd()) {
                const QStringList call = QJsonDocument::fromJson(log.readLine()).toVariant().toStringList();
                if (!call.isEmpty() && call.first() == command)
                    found << call.mid(1);
            }
        return found;
    }
};

QStringList values(const QVariantList &maps, const char *key) {
    QStringList found;
    for (const QVariant &map : maps)
        found << map.toMap().value(key).toString();
    return found;
}

// The real window on the stand-in engine, failing on any QML warning.
struct Window {
    QTemporaryDir dir;
    Fake fake;
    Translator translator{dir.path() + "/language"};
    Theme theme{dir.path()};
    Backend backend{&fake.engine, dir.path() + "/summary.json"};
    QQmlApplicationEngine engine;
    QStringList warnings;
    QQuickWindow *window = nullptr;

    Window() {
        QCoreApplication::installTranslator(&translator);
        QObject::connect(&engine, &QQmlEngine::warnings, &engine, [this](const QList<QQmlError> &errors) {
            for (const auto &error : errors)
                warnings << error.toString();
        });
        engine.rootContext()->setContextProperty("translator", &translator);
        engine.rootContext()->setContextProperty("theme", &theme);
        engine.rootContext()->setContextProperty("backend", &backend);
        engine.load(QUrl("qrc:/Main.qml"));
        if (!engine.rootObjects().isEmpty())
            window = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    }
    ~Window() { QCoreApplication::removeTranslator(&translator); }

    bool ready() {
        if (!window || !QTest::qWaitForWindowExposed(window))
            return false;
        window->requestActivate();
        return QTest::qWaitForWindowActive(window)
            && QTest::qWaitFor([this] { return backend.runs().size() == 7 && !backend.thread().isEmpty()
                                            && !backend.options().isEmpty(); }, 10000);
    }
    QQuickItem *find(const QString &name) const { return item(window->contentItem(), name); }
    QString view() const { return window->property("view").toString(); }
    void key(int key, Qt::KeyboardModifiers with = Qt::NoModifier) { QTest::keyClick(window, Qt::Key(key), with); }
    void type(const QString &text) {
        for (const QChar letter : text)
            QTest::keyClick(window, letter.toLatin1());
    }
    void click(QQuickItem *on) {
        QTest::mouseClick(window, Qt::LeftButton, {}, on->mapToScene(QPointF(on->width() / 2, on->height() / 2)).toPoint());
    }
    bool shows(const char *popup) const { return window->findChild<QObject *>(popup)->property("opened").toBool(); }
};

} // namespace

class AgentSchedulerTests : public QObject {
    Q_OBJECT

private slots:
    void initTestCase() { QQuickStyle::setStyle("Basic"); }

    void saysWhatIsMissing() {
        Engine none("/nowhere/agent-scheduler");
        Backend backend(&none, "/nowhere/summary.json");
        backend.refresh();
        QCOMPARE(backend.problem(), QString("missing"));

        // A version without the commands this app needs.
        Fake fake;
        QVERIFY(write(fake.dir.filePath("upcoming.error"), "invalid choice"));
        Backend old(&fake.engine, fake.dir.filePath("summary.json"));
        old.refresh();
        QTRY_COMPARE(old.problem(), QString("old"));
        QVERIFY(fake.calls("state").isEmpty());
        // Updated in the meantime.
        QVERIFY(QFile::remove(fake.dir.filePath("upcoming.error")));
        old.refresh();
        QTRY_VERIFY(old.ready());
        QCOMPARE(old.problem(), QString());
    }

    void passesOnWhatTheEngineSays() {
        Fake fake;
        Backend backend(&fake.engine, fake.dir.filePath("summary.json"));
        QVERIFY(write(fake.dir.filePath("open.error"), "This thread is still working."));
        backend.open("some-run", true);
        QTRY_COMPARE(backend.error(), QString("This thread is still working."));
        QCOMPARE(fake.calls("open").value(0), QStringList({"some-run", "--desktop"}));
        backend.dismissError();
        QCOMPARE(backend.error(), QString());
        // Something that isn't JSON at all.
        QVERIFY(write(fake.dir.filePath("open.json"), "Traceback"));
        QVERIFY(QFile::remove(fake.dir.filePath("open.error")));
        backend.open("some-run", false);
        QTRY_VERIFY(backend.error().contains("couldn't say why"));
    }

    void filtersAndGroups() {
        Fake fake;
        Backend backend(&fake.engine, fake.dir.filePath("summary.json"));
        backend.refresh();
        QTRY_COMPARE(backend.runs().size(), 7);
        QCOMPARE(backend.waitingRuns(), 1);
        QCOMPARE(backend.waitingSchedules(), 1);
        QCOMPARE(backend.models(), QStringList({"opus", "sonnet"}));
        QCOMPARE(backend.folders().size(), 2);
        // Four days, and only the first run of each carries the heading.
        QCOMPARE(values(backend.runs(), "first").count("true"), 4);

        backend.setGrouping("folder");
        QCOMPARE(values(backend.runs(), "first").count("true"), 2);
        QCOMPARE(backend.runs().last().toMap().value("name").toString(), QString("Weekly notes"));

        const QString webshop = QDir::homePath() + "/Projects/webshop";
        backend.filter("folder", webshop);
        QCOMPARE(backend.runs().size(), 6);
        QCOMPARE(backend.schedules().size(), 3);
        QCOMPARE(backend.allSchedules().size(), 4);
        backend.filter("status", "done");
        QCOMPARE(backend.runs().size(), 4);
        backend.filter("model", "sonnet");
        QVERIFY(backend.runs().isEmpty());
        QCOMPARE(backend.selected(), QString());
        backend.clearFilters();
        QCOMPARE(backend.runs().size(), 7);
        QVERIFY(!backend.selected().isEmpty());
    }

    void searchesWhatWasSaid() {
        Fake fake;
        Backend backend(&fake.engine, fake.dir.filePath("summary.json"));
        backend.refresh();
        QTRY_COMPARE(backend.runs().size(), 7);
        backend.filter("text", "r");
        backend.filter("text", "--rounds");
        QVERIFY(backend.searching());
        QCOMPARE(backend.runs().size(), 7);  // nothing flickers away meanwhile
        QTRY_VERIFY(!backend.searching());
        // Only the last text was asked for, and not as an option.
        QCOMPARE(fake.calls("search"), QList<QStringList>({{"--", "--rounds"}}));
        backend.filter("text", "rounds");
        QTRY_COMPARE(backend.runs().size(), 4);
        QVERIFY(backend.runs().first().toMap().value("line").toString().contains("rounds each line"));
        backend.filter("text", "");
        QCOMPARE(backend.runs().size(), 7);
        QCOMPARE(backend.runs().first().toMap().value("line").toString(), QString());
    }

    void readsTheConversation() {
        Fake fake;
        Backend backend(&fake.engine, fake.dir.filePath("summary.json"));
        backend.refresh();
        QTRY_COMPARE(values(backend.thread(), "role"), QStringList({"you", "agent", "tool", "agent"}));
        QCOMPARE(backend.thread().at(2).toMap().value("steps").toStringList().size(), 3);
        const QString other = backend.runs().at(1).toMap().value("id").toString();
        backend.select(other);
        QVERIFY(backend.thread().isEmpty());
        QTRY_COMPARE(backend.thread().size(), 1);
        QCOMPARE(backend.run().value("status").toString(), QString("needs_you"));
    }

    void followsTheEnginesFile() {
        Fake fake;
        const QString summary = fake.dir.filePath("summary.json");
        QVERIFY(write(summary, "{}"));
        Backend backend(&fake.engine, summary);
        backend.refresh();
        QTRY_COMPARE(backend.allSchedules().size(), 4);
        // Replaced whole, twice, the way the engine does it.
        for (const char *name : {"One", "Two"}) {
            QVERIFY(write(summary + ".new", QByteArray("{\"schedules\": [{\"id\": \"a\", \"name\": \"") + name + "\"}]}"));
            QVERIFY(QFile::remove(summary) && QFile::rename(summary + ".new", summary));
            QTRY_COMPARE(values(backend.allSchedules(), "name"), QStringList({name}));
        }
        QVERIFY(!backend.loggedOut());
    }

    void laysOutTheWeek() {
        Fake fake;
        Backend backend(&fake.engine, fake.dir.filePath("summary.json"));
        backend.refresh();
        QTRY_COMPARE(backend.runs().size(), 7);
        const QDate today = QDate::currentDate();
        QCOMPARE(backend.week().size(), 7);
        QVERIFY(backend.weekStart() <= today && backend.weekStart().addDays(6) >= today);
        const QVariantList entries = backend.week().at(backend.weekStart().daysTo(today)).toMap().value("entries").toList();
        QVERIFY(values(entries, "status").mid(0, 2) == QStringList({"needs_you", "done"}));

        // A week ahead: only what's coming, with the rest of a busy day counted.
        const QString day = backend.weekStart().addDays(7).toString(Qt::ISODate);
        const QJsonArray busy{QJsonObject{{"schedule", "morning-review"}, {"name", "Busy"}, {"count", 24},
                                          {"times", QJsonArray{day + "T00:00:00", day + "T01:00:00"}}}};
        QVERIFY(write(fake.dir.filePath("upcoming.json"), QJsonDocument(busy).toJson()));
        backend.showWeek(1);
        QTRY_COMPARE(backend.week().first().toMap().value("entries").toList().size(), 2);
        QCOMPARE(values(backend.week().first().toMap().value("entries").toList(), "more"), QStringList({"0", "22"}));
        backend.filter("folder", QDir::homePath() + "/Projects/notes");
        QVERIFY(backend.week().first().toMap().value("entries").toList().isEmpty());
        backend.showWeek(0);
        QVERIFY(backend.weekStart() <= today);
    }

    void followsTheTextSize() {
        QTemporaryDir dir;
        QCOMPARE(Theme(dir.path()).textSize(), 12);
        QVERIFY(QDir(dir.path()).mkpath("theme"));
        QVERIFY(write(dir.path() + "/theme/shell.toml", "[font]\nbase-size = 14\n"));
        Theme theme(dir.path());
        QCOMPARE(theme.textSize(), 14);
        QVERIFY(write(dir.path() + "/shell.toml", "[bar]\nbase-size = 30\n[font]\nbase-size = 16 # mine\n"));
        QTRY_COMPARE(theme.textSize(), 16);
    }

    void themeFallsBack() {
        QTemporaryDir dir;
        Theme theme(dir.path());
        QCOMPARE(theme.accent(), QColor("#FFD60A"));
        QCOMPARE(theme.accentForeground(), QColor("black"));
        QVERIFY(!theme.light());
        QCOMPARE(theme.radius(), 0);
    }

    void themeReadsThePalette() {
        QTemporaryDir dir;
        QVERIFY(QDir(dir.path()).mkpath("theme"));
        QVERIFY(write(dir.path() + "/theme/colors.toml", "mode = \"light\"\n"
                                                         "theme_type = \"dark\"\n"
                                                         "accent = \"#112233\"\n"
                                                         "bg = #fafafa # paper\n"
                                                         "foreground = '#202020'\n"
                                                         "color1 = \"#aa0000\"\n"));

        Theme theme(dir.path());
        QCOMPARE(theme.accent(), QColor("#112233"));
        QCOMPARE(theme.accentForeground(), QColor("white"));
        QCOMPARE(theme.background(), QColor("#fafafa"));
        QCOMPARE(theme.foreground(), QColor("#202020"));
        QCOMPARE(theme.colors().value("red").value<QColor>(), QColor("#aa0000"));
        QVERIFY(theme.light());
    }

    void themeAsksHyprlandAgainOnlyWhenItReloads() {
        // The fake Hyprland lives outside the theme directory, whose changes
        // the Theme also follows.
        QTemporaryDir dir, hypr;
        const QString command = fakeHyprctl(hypr.path());
        QVERIFY(write(hypr.filePath("response.json"), "{\"int\":4}"));
        QLocalServer events;
        QVERIFY(events.listen(hypr.filePath("events.sock")));

        // Once on start, and once more when the event socket connects.
        Theme theme(dir.path(), nullptr, command, events.fullServerName());
        QTRY_VERIFY(events.hasPendingConnections());
        QLocalSocket *hyprland = events.nextPendingConnection();
        QTRY_COMPARE(lines(hypr.filePath("calls")), 2);
        QTRY_COMPARE(theme.radius(), 4);

        QVERIFY(write(hypr.filePath("response.json"), "{\"int\":10}"));
        QTest::qWait(300);
        QCOMPARE(lines(hypr.filePath("calls")), 2);
        // Events arrive in pieces; only a whole configreloaded line counts.
        hyprland->write("activewindow>>kitty,~\nconfigrel");
        hyprland->flush();
        QTest::qWait(100);
        QCOMPARE(lines(hypr.filePath("calls")), 2);
        hyprland->write("oaded>>\n");
        QTRY_COMPARE(theme.radius(), 10);
        QCOMPARE(lines(hypr.filePath("calls")), 3);
    }

    void themeReachesHyprlandOnceItListens() {
        QTemporaryDir dir, hypr;
        const QString command = fakeHyprctl(hypr.path());
        QVERIFY(write(hypr.filePath("response.json"), "{\"int\":4}"));
        Theme theme(dir.path(), nullptr, command, hypr.filePath("events.sock"));
        QTRY_COMPARE(theme.radius(), 4);

        QVERIFY(write(hypr.filePath("response.json"), "{\"int\":8}"));
        QLocalServer events;
        QVERIFY(events.listen(hypr.filePath("events.sock")));
        QTRY_VERIFY_WITH_TIMEOUT(events.hasPendingConnections(), 5000);
        QTRY_COMPARE(theme.radius(), 8);
    }

    void translatorFallsBackToEnglish() {
        QTemporaryDir dir;
        Translator translator(dir.path() + "/language", dir.path());
        QCOMPARE(translator.language(), QString("en"));
        QVERIFY(translator.translate("Main", "Save").isNull());
    }

    void translatorFollowsTheLanguageFile() {
        QTemporaryDir dir;
        QVERIFY(write(dir.path() + "/language", "pt-BR\n"));
        QVERIFY(write(dir.path() + "/pt.json", R"({"Save": "Guardar", "Open": "Abrir"})"));
        QVERIFY(write(dir.path() + "/pt-BR.json", R"({"Save": "Salvar"})"));

        Translator translator(dir.path() + "/language", dir.path());
        QCOMPARE(translator.language(), QString("pt-BR"));
        QCOMPARE(translator.translate("Main", "Save"), QString("Salvar"));
        QCOMPARE(translator.translate("Main", "Open"), QString("Abrir"));
        QVERIFY(translator.translate("Main", "Quit").isNull());
    }

    void translatorSeesAFirstPick() {
        // Before the first pick there is no ~/.config/omarchy to watch.
        QTemporaryDir dir;
        QVERIFY(write(dir.path() + "/da.json", R"({"Save": "Gem"})"));
        Translator translator(dir.path() + "/omarchy/language", dir.path());
        QVERIFY(QDir(dir.path()).mkpath("omarchy"));
        QVERIFY(write(dir.path() + "/omarchy/language", "da\n"));
        QTRY_COMPARE(translator.translate("Main", "Save"), QString("Gem"));
    }

    void translatorPicksPluralForms() {
        QTemporaryDir dir;
        QVERIFY(write(dir.path() + "/language", "ru\n"));
        QVERIFY(write(dir.path() + "/en.json", R"({"%n clips": {"one": "%n clip", "other": "%n clips"},
                                                   "%n files": {"one": "%n file", "other": "%n files"}})"));
        QVERIFY(write(dir.path() + "/ru.json", R"({"%n clips": {"one": "%n клип", "few": "%n клипа", "many": "%n клипов", "other": "%n клипа"}})"));

        Translator translator(dir.path() + "/language", dir.path());
        QCOMPARE(translator.translate("Main", "%n clips", nullptr, 21), QString("%n клип"));
        QCOMPARE(translator.translate("Main", "%n clips", nullptr, 22), QString("%n клипа"));
        QCOMPARE(translator.translate("Main", "%n clips", nullptr, 25), QString("%n клипов"));
        // An untranslated counted string falls back to English, with English rules.
        QCOMPARE(translator.translate("Main", "%n files", nullptr, 21), QString("%n files"));
    }

    void englishCatalogListsEveryString() {
        // en.json is what translators work from: every text the sources
        // translate is in it, as itself or, when counted, as its English
        // plural forms, and nothing else is.
        const QString sources = QFileInfo(QFINDTESTDATA("../src/Main.qml")).absolutePath();
        QStringList problems;
        const QMap<QString, bool> used = translatables(sources, &problems);
        const QJsonObject english = readCatalog(sources + "/i18n/en.json");
        for (auto it = used.begin(); it != used.end(); ++it) {
            const QJsonValue value = english.value(it.key());
            if (value.isUndefined())
                problems << "missing from en.json: " + it.key();
            else if (it.value() && (value.toObject().keys() != QStringList{"one", "other"}
                                    || value.toObject().value("other").toString() != it.key()))
                problems << "counted, so needs its one and other forms: " + it.key();
            else if (!it.value() && value.toString() != it.key())
                problems << "should be itself: " + it.key();
        }
        for (const QString &key : english.keys())
            if (!used.contains(key))
                problems << "in en.json but no source translates it: " + key;
        QVERIFY2(problems.isEmpty(), qPrintable(problems.join('\n')));
    }

    void catalogsMatchTheEnglishOne() {
        // A catalog may lack a string (it shows in English meanwhile), but what
        // it has translates something in en.json, with the same placeholders,
        // and a counted string has every form its language uses.
        const QString folder = QFileInfo(QFINDTESTDATA("../src/i18n/en.json")).absolutePath();
        const QJsonObject english = readCatalog(folder + "/en.json");
        QStringList problems;
        for (const QFileInfo &file : QDir(folder).entryInfoList({"*.json"}, QDir::Files)) {
            const QString code = file.completeBaseName();
            const QJsonObject catalog = readCatalog(file.filePath());
            if (catalog.isEmpty())
                problems << code + ": not a JSON object, or empty";
            // Some languages reach a form only at a million ("many" in French).
            QSet<QString> categories{"other", Translator::pluralCategory(code, 1000000)};
            for (long long n = 0; n <= 1000; ++n)
                categories << Translator::pluralCategory(code, n);
            for (auto it = catalog.begin(); it != catalog.end(); ++it) {
                const QString where = code + ": " + it.key() + ": ";
                const QJsonValue source = english.value(it.key());
                if (source.isUndefined()) {
                    problems << where + "not in en.json";
                } else if (source.isString()) {
                    if (!it.value().isString() || it.value().toString().isEmpty())
                        problems << where + "needs a translation";
                    else if (placeholders(it.value().toString()) != placeholders(it.key()))
                        problems << where + "has other placeholders than the English";
                } else {
                    const QJsonObject forms = it.value().toObject();
                    const QStringList wanted = placeholders(source.toObject().value("other").toString());
                    for (const QString &category : categories)
                        if (forms.value(category).toString().isEmpty())
                            problems << where + "needs its " + category + " form";
                    // A form other than "other" may say its number in words.
                    for (auto form = forms.begin(); form != forms.end(); ++form) {
                        const QStringList has = placeholders(form.value().toString());
                        QStringList needed = wanted;
                        if (form.key() != "other")
                            needed.removeIf([&](const QString &p) { return p.endsWith('n') && !has.contains(p); });
                        if (has != needed)
                            problems << where + form.key() + " has other placeholders than the English";
                    }
                }
            }
        }
        QVERIFY2(problems.isEmpty(), qPrintable(problems.join('\n')));
    }

    void readsAndOpensRuns() {
        Window w;
        QVERIFY(w.ready());
        QCOMPARE(w.find("runTitle")->property("text").toString(), QString("Morning review"));
        w.key(Qt::Key_Return);
        QTRY_COMPARE(w.fake.calls("open").size(), 1);
        const QString first = w.backend.selected();
        QCOMPARE(w.fake.calls("open").first(), QStringList({first}));

        // The next one waits for an answer: it opens in a terminal only.
        w.key(Qt::Key_J);
        QVERIFY(w.backend.selected() != first);
        QTRY_COMPARE(w.find("runTitle")->property("text").toString(), QString("Dependency check"));
        QVERIFY(!w.find("openDesktop")->isEnabled());
        w.key(Qt::Key_Up);
        QVERIFY(w.find("openDesktop")->isEnabled());
        w.click(w.find("openDesktop"));
        QTRY_COMPARE(w.fake.calls("open").size(), 2);
        QCOMPARE(w.fake.calls("open").last(), QStringList({first, "--desktop"}));

        // Letters typed into the search are letters, not shortcuts.
        w.key(Qt::Key_Slash);
        w.type("rounds q3n");
        QCOMPARE(w.view(), QString("runs"));
        QCOMPARE(w.find("search")->property("text").toString(), QString("rounds q3n"));
        QTRY_VERIFY(w.find("noRuns")->isVisible());
        w.key(Qt::Key_Escape);
        QCOMPARE(w.backend.runs().size(), 7);
        w.key(Qt::Key_R);
        QTRY_COMPARE(w.fake.calls("run-now").size(), 1);
        QVERIFY2(w.warnings.isEmpty(), qPrintable(w.warnings.join('\n')));
    }

    void showsMarkdownWithoutFetchingAnything() {
        Window w;
        QVERIFY(w.ready());
        QObject *edit = nullptr;
        QTRY_VERIFY((edit = w.window->findChild<QObject *>("thread")));
        QQmlComponent component(&w.engine);
        component.setData("import QtQuick\nTextEdit {}", {});
        std::unique_ptr<QObject> field(component.create());
        auto *page = field->property("textDocument").value<QQuickTextDocument *>();
        w.backend.showMarkdown(page, "# Hi\n\n![x](https://example.invalid/a.png) <img src='https://example.invalid/b.png'> **bold**\n\n    code\n",
                               QColor("red"));
        const QString html = page->textDocument()->toHtml();
        QVERIFY2(!html.contains("<img"), qPrintable(html));
        QVERIFY(html.contains("bold"));
        QVERIFY(page->textDocument()->toPlainText().startsWith("Hi"));
        QVERIFY(html.contains("href=\"https://example.invalid/a.png\""));
        QVERIFY2(w.warnings.isEmpty(), qPrintable(w.warnings.join('\n')));

        // Whatever way an image is written, a server never hears of it.
        QTcpServer server;
        QVERIFY(server.listen(QHostAddress::LocalHost));
        const QString at = "http://127.0.0.1:" + QString::number(server.serverPort()) + "/";
        field->setProperty("width", 400);
        field->setProperty("parent", QVariant::fromValue(w.window->contentItem()));
        w.backend.showMarkdown(page, QString("!![one](%1a.png?secret=1)\n\n![two][ref] and [![three](%1c.png)](%1page)\n\n"
                                             "- ![](%1d.png)![four](%1d.png)\n\n| a |\n|---|\n| !![five](%1e.png) |\n\n[ref]: %1b.png\n").arg(at),
                               QColor("red"));
        QTest::qWait(300);
        QVERIFY(!server.hasPendingConnections());
        const QString text = page->textDocument()->toPlainText();
        for (const char *alt : {"!one", "two and three", "four", "!five"})
            QVERIFY2(text.contains(alt), qPrintable(text));
        QVERIFY(page->textDocument()->toHtml().contains("href=\"" + at + "b.png\""));

        // Everything else looks the way Qt reads it.
        const QString all = "# One\n\nSome *text* and [a link](https://example.invalid).\n\n1. first\n   - inner\n2. second\n\n"
                            "- [x] done\n- [ ] open\n\n> quoted\n\n---\n\n| a | b |\n|---|--:|\n| 1 | `2` |\n\n```cpp\nint a;\n\nint b;\n```\n\nThe end.";
        QTextDocument plain;
        plain.setMarkdown(all, QTextDocument::MarkdownFeatures(QTextDocument::MarkdownDialectGitHub) | QTextDocument::MarkdownNoHTML);
        w.backend.showMarkdown(page, all, QColor("red"));
        QCOMPARE(page->textDocument()->toPlainText(), plain.toPlainText());
        QTextBlock shown = page->textDocument()->begin();
        for (QTextBlock block = plain.begin(); block.isValid(); block = block.next(), shown = shown.next()) {
            const QTextBlockFormat a = block.blockFormat(), b = shown.blockFormat();
            for (const int what : {int(QTextFormat::HeadingLevel), int(QTextFormat::BlockCodeFence), int(QTextFormat::BlockCodeLanguage),
                                   int(QTextFormat::BlockQuoteLevel), int(QTextFormat::BlockMarker),
                                   int(QTextFormat::BlockTrailingHorizontalRulerWidth), int(QTextFormat::BlockAlignment)})
                QVERIFY2(a.property(what) == b.property(what), qPrintable(block.text() + QString::number(what, 16)));
            QCOMPARE(bool(shown.textList()), bool(block.textList()));
            if (block.textList())
                QCOMPARE(shown.textList()->itemText(shown), block.textList()->itemText(block));
        }

        // And code says what the agent wrote.
        w.backend.showMarkdown(page, "Use `vec![1]`:\n\n```rust\nlet a = vec![1, 2];\n```\n", QColor("red"));
        QCOMPARE(page->textDocument()->toPlainText(), QString("Use vec![1]:\nlet a = vec![1, 2];"));
    }

    void editsASchedule() {
        Window w;
        QVERIFY(w.ready());
        w.key(Qt::Key_3);
        QCOMPARE(w.view(), QString("schedules"));
        w.key(Qt::Key_Down);
        w.key(Qt::Key_Return);
        QTRY_VERIFY(w.find("formName")->hasActiveFocus());
        QCOMPARE(w.find("formName")->property("text").toString(), QString("Morning review"));
        // Nothing changed yet, so nothing is asked.
        w.key(Qt::Key_Escape);
        QTRY_VERIFY(!w.window->property("editing").toBool());

        w.key(Qt::Key_E);
        QTRY_VERIFY(w.find("formName")->hasActiveFocus());
        w.key(Qt::Key_End);
        w.type(" 2");
        w.key(Qt::Key_Escape);
        QTRY_VERIFY(w.shows("discard"));
        w.key(Qt::Key_Escape);  // closing the question loses nothing
        QTRY_VERIFY(!w.shows("discard"));
        QVERIFY(w.window->property("editing").toBool());

        w.key(Qt::Key_S, Qt::ControlModifier);
        QTRY_VERIFY(!w.window->property("editing").toBool());
        QCOMPARE(w.fake.calls("save").size(), 1);
        const QJsonObject saved = QJsonDocument::fromJson(w.fake.calls("save").first().last().toUtf8()).object();
        QCOMPARE(saved.value("id").toString(), QString("morning-review"));
        QCOMPARE(saved.value("name").toString(), QString("Morning review 2"));
        QCOMPARE(saved.value("folder").toString(), QString("~/Projects/webshop"));
        QCOMPARE(saved.value("when").toObject().value("times").toArray(), QJsonArray({"09:00"}));
        QCOMPARE(saved.value("files").toArray().size(), 1);
        // These are the engine's to decide.
        for (const char *key : {"approved", "needs_approval", "enabled", "added_by"})
            QVERIFY2(!saved.contains(key), key);
        QVERIFY2(w.warnings.isEmpty(), qPrintable(w.warnings.join('\n')));
    }

    void aRefusedScheduleStaysOpen() {
        Window w;
        QVERIFY(w.ready());
        QVERIFY(write(w.fake.dir.filePath("save.error"), "Write a prompt."));
        w.key(Qt::Key_N);
        QTRY_VERIFY(w.find("formName")->hasActiveFocus());
        w.type("New one");
        w.click(w.find("formSave"));
        QTRY_COMPARE(w.find("error")->property("text").toString(), QString("Write a prompt."));
        QVERIFY(w.window->property("editing").toBool());
        QCOMPARE(w.find("formName")->property("text").toString(), QString("New one"));
        QTRY_VERIFY(w.find("formSave")->isEnabled());
    }

    void changesSeveralAtOnce() {
        Window w;
        QVERIFY(w.ready());
        w.key(Qt::Key_3);
        w.key(Qt::Key_X);
        w.key(Qt::Key_Down);
        w.key(Qt::Key_X);
        QTRY_VERIFY(w.find("bulkOff")->isVisible());
        w.click(w.find("bulkOff"));
        QTRY_COMPARE(w.fake.calls("pause").size(), 2);
        // Deleting asks, and the answer that loses nothing comes first.
        w.key(Qt::Key_Delete);
        QTRY_VERIFY(w.shows("remove"));
        w.key(Qt::Key_Return);
        QTRY_VERIFY(!w.shows("remove"));
        QVERIFY(w.fake.calls("remove").isEmpty());
        w.key(Qt::Key_Delete);
        QTRY_VERIFY(w.shows("remove"));
        w.key(Qt::Key_Tab);
        w.key(Qt::Key_Return);
        QTRY_COMPARE(w.fake.calls("remove").size(), 2);
    }

    void approvingShowsThePromptFirst() {
        Window w;
        QVERIFY(w.ready());
        w.key(Qt::Key_3);
        w.key(Qt::Key_Down);
        w.key(Qt::Key_Down);
        w.key(Qt::Key_Return);
        QTRY_VERIFY(w.find("approve")->isVisible());
        QCOMPARE(w.find("formPrompt")->property("text").toString(), QString("Delete every merged branch, here and on the server."));
        QVERIFY(w.fake.calls("approve").isEmpty());
        QTest::qWait(50);
        w.click(w.find("approve"));
        QTRY_COMPARE(w.fake.calls("approve"), QList<QStringList>({{"clean-up", "--seen", "seen-clean-up"}}));
    }

    void approvesOnlyWhatWasShown() {
        Window w;
        QVERIFY(w.ready());
        w.key(Qt::Key_3);
        w.key(Qt::Key_Down);
        w.key(Qt::Key_Down);
        w.key(Qt::Key_Return);
        QTRY_VERIFY(w.find("approve")->isVisible());
        // An agent changes it while the old prompt is on screen.
        QVariantList changed = w.backend.allSchedules();
        for (QVariant &schedule : changed) {
            QVariantMap now = schedule.toMap();
            if (now.value("id") == "clean-up") {
                now["prompt"] = "Something else";
                now["seen"] = "newer";
            }
            schedule = now;
        }
        QVERIFY(write(w.dir.path() + "/summary.json", QJsonDocument::fromVariant(QVariantMap{{"schedules", changed}}).toJson()));
        QTRY_COMPARE(w.backend.schedule("clean-up").value("seen").toString(), QString("newer"));
        QVERIFY(write(w.fake.dir.filePath("approve.error"), "Read it again before you approve it."));
        w.click(w.find("approve"));
        QTRY_COMPARE(w.fake.calls("approve"), QList<QStringList>({{"clean-up", "--seen", "seen-clean-up"}}));
        QTRY_COMPARE(w.find("error")->property("text").toString(), QString("Read it again before you approve it."));
        // And opening it again shows what it says now.
        w.key(Qt::Key_Return);
        QTRY_COMPARE(w.find("formPrompt")->property("text").toString(), QString("Something else"));
    }

    void deletingOthersKeepsTheForm() {
        Window w;
        QVERIFY(w.ready());
        w.key(Qt::Key_3);
        w.key(Qt::Key_X);
        w.key(Qt::Key_Down);
        w.key(Qt::Key_Return);
        QTRY_VERIFY(w.find("formName")->hasActiveFocus());
        w.type(" more");
        auto remove = [&](const QString &id) {
            QMetaObject::invokeMethod(w.window, "askDelete", Q_ARG(QVariant, QVariant(QStringList{id})));
            QVERIFY(QTest::qWaitFor([&] { return w.shows("remove"); }));
            w.key(Qt::Key_Tab);
            w.key(Qt::Key_Return);
            QVERIFY(QTest::qWaitFor([&] { return !w.shows("remove"); }));
        };
        remove("dependency-check");
        QTRY_COMPARE(w.fake.calls("remove").size(), 1);
        QVERIFY(w.window->property("editing").toBool());
        QCOMPARE(w.find("formName")->property("text").toString(), QString("Morning review more"));
        remove("morning-review");
        QTRY_VERIFY(!w.window->property("editing").toBool());
    }

    void keepsWhatIsTypedWhileSaving() {
        Window w;
        QVERIFY(w.ready());
        QVERIFY(write(w.fake.dir.filePath("save.slow"), ""));
        QSignalSpy saved(&w.backend, &Backend::saved);
        w.key(Qt::Key_N);
        QTRY_VERIFY(w.find("formName")->hasActiveFocus());
        w.type("One");
        w.key(Qt::Key_S, Qt::ControlModifier);
        w.type(" two");
        QTRY_COMPARE(saved.size(), 1);
        QVERIFY(w.window->property("editing").toBool());
        QCOMPARE(w.find("formName")->property("text").toString(), QString("One two"));
        // The next save changes the schedule that was just made, and closes.
        w.key(Qt::Key_S, Qt::ControlModifier);
        QTRY_COMPARE(saved.size(), 2);
        QVERIFY(!w.window->property("editing").toBool());
        const QJsonObject second = QJsonDocument::fromJson(w.fake.calls("save").last().last().toUtf8()).object();
        QCOMPARE(second.value("id").toString(), QString("saved"));
        QCOMPARE(second.value("name").toString(), QString("One two"));

        // Another schedule was opened meanwhile.
        w.window->setProperty("view", "schedules");
        QMetaObject::invokeMethod(w.window, "editId", Q_ARG(QVariant, "morning-review"));
        w.key(Qt::Key_S, Qt::ControlModifier);
        QMetaObject::invokeMethod(w.window, "editId", Q_ARG(QVariant, "weekly-notes"));
        w.type(" mine");
        QTRY_COMPARE(saved.size(), 3);
        QVERIFY(w.window->property("editing").toBool());
        QCOMPARE(w.find("formName")->property("text").toString(), QString("Weekly notes mine"));
    }

    void leavingClosesTheWindowRatherThanQuitting() {
        // Qt.quit() doesn't wait for commands that are still running.
        Window w;
        QVERIFY(w.ready());
        QSignalSpy quit(&w.engine, &QQmlEngine::quit);
        w.key(Qt::Key_N);
        QTRY_VERIFY(w.find("formName")->hasActiveFocus());
        w.type("x");
        w.key(Qt::Key_Q, Qt::ControlModifier);
        QTRY_VERIFY(w.shows("discard"));
        w.key(Qt::Key_Tab);
        w.key(Qt::Key_Return);
        QTRY_VERIFY(!w.window->isVisible());
        QVERIFY(quit.isEmpty());
    }

    void quittingWaitsForAChange() {
        // The real app: turn the first schedule off, then Q at once.
        QTemporaryDir home;
        Fake fake;
        QVERIFY(write(fake.dir.filePath("pause.slow"), ""));
        QProcess app;
        QProcessEnvironment with = QProcessEnvironment::systemEnvironment();
        with.insert("HOME", home.path());
        with.insert("XDG_STATE_HOME", home.path());
        with.insert("QT_QPA_PLATFORM", "offscreen");
        with.insert("AGENT_SCHEDULER_COMMAND", fake.engine.command());
        with.insert("OMARCHY_LOOK_SCREENSHOT", home.filePath("never.png"));
        with.insert("OMARCHY_LOOK_KEYS", "3 S Q");
        with.insert("OMARCHY_LOOK_DELAY_MS", "15000");
        app.setProcessEnvironment(with);
        app.start(QCoreApplication::applicationDirPath() + "/agent-scheduler-app", {});
        QVERIFY(app.waitForFinished(12000));
        QCOMPARE(app.exitCode(), 0);
        QCOMPARE(fake.calls("pause").size(), 1);
        QVERIFY(QFile::exists(fake.dir.filePath("pause.done")));
    }

    void namesTheDays() {
        Window w;
        QVERIFY(w.ready());
        w.key(Qt::Key_2);
        const QDate first = w.backend.weekStart();
        const QLocale locale;
        QCOMPARE(w.find("weekTitle")->property("text").toString(),
                 locale.toString(first, "d MMMM") + " to " + locale.toString(first.addDays(6), "d MMMM yyyy"));
        QCOMPARE(w.find("today")->property("text").toString(), locale.toString(QDate::currentDate(), "ddd d"));
    }

    void walksTheCalendar() {
        Window w;
        QVERIFY(w.ready());
        w.key(Qt::Key_2);
        const QDate start = w.backend.weekStart();
        w.key(Qt::Key_Right);
        QCOMPARE(w.backend.weekStart(), start.addDays(7));
        QQuickItem *coming = nullptr;
        QTRY_VERIFY((coming = w.find("coming")));
        w.key(Qt::Key_T);
        QCOMPARE(w.backend.weekStart(), start);
        // A past run opens its conversation, whatever was filtered.
        w.backend.filter("status", "failed");
        // What's coming may still be on its way, and redraws the week.
        QVERIFY(QTest::qWaitFor([&] {
            if (QQuickItem *past = w.find("past"))
                w.click(past);
            return w.view() == "runs";
        }));
        QCOMPARE(w.backend.runs().size(), 7);
        QVERIFY2(w.warnings.isEmpty(), qPrintable(w.warnings.join('\n')));
    }

    void takesTurnsOnANarrowWindow() {
        Window w;
        QVERIFY(w.ready());
        w.window->resize(700, 700);
        QTRY_VERIFY(w.window->property("narrow").toBool());
        QTRY_VERIFY(!w.find("runTitle")->isVisible());
        w.key(Qt::Key_Return);
        QTRY_VERIFY(w.find("runTitle")->isVisible());
        QVERIFY(w.fake.calls("open").isEmpty());
        w.key(Qt::Key_Escape);
        QTRY_VERIFY(!w.find("runTitle")->isVisible());
        w.key(Qt::Key_Question);
        QTRY_VERIFY(w.shows("help"));
        w.key(Qt::Key_Escape);
        QTRY_VERIFY(!w.shows("help"));
        QVERIFY2(w.warnings.isEmpty(), qPrintable(w.warnings.join('\n')));
    }
};

QTEST_MAIN(AgentSchedulerTests)
#include "agent-scheduler-app_tests.moc"
