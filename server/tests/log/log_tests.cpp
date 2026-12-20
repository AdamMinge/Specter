/* ----------------------------------- Local -------------------------------- */
#include "specter/log/log.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QTemporaryDir>
#include <QThread>
#include <QtTest>
/* --------------------------------- Standard ------------------------------- */
#include <thread>
#ifdef Q_OS_WIN
#include <windows.h>
#endif
/* -------------------------------------------------------------------------- */

using namespace specter::log;

namespace
{

    QByteArray readAll(const QString &path)
    {
        QFile file(path);
        if (!file.open(QIODevice::ReadOnly))
            return {};
        return file.readAll();
    }

    // Counts messages that reach a handler installed *before* specter's, i.e.
    // what the host application would see.
    struct Captured
    {
        int info = 0;
        int warning = 0;
    } g_captured;

    void resetCaptured() { g_captured = Captured{}; }

    void capturingHandler(QtMsgType type, const QMessageLogContext &, const QString &)
    {
        if (type == QtInfoMsg)
            ++g_captured.info;
        else if (type == QtWarningMsg)
            ++g_captured.warning;
    }

    // What an application installs after us. Some hand on what they get, some do not.
    QtMessageHandler g_before_later = nullptr;
    int g_later = 0;
    QThread *g_later_thread = nullptr;

    void silentHandler(QtMsgType, const QMessageLogContext &, const QString &)
    {
        ++g_later;
        g_later_thread = QThread::currentThread();
    }

    void chainingHandler(QtMsgType type, const QMessageLogContext &context, const QString &message)
    {
        ++g_later;
        g_before_later(type, context, message);
    }

    // Specter's log for one test, with the handler of an application before it.
    class Started
    {
    public:
        Started()
        {
            resetCaptured();
            g_later = 0;
            m_previous = qInstallMessageHandler(capturingHandler);
            Config config;
            config.file_path = m_dir.filePath("t.log");
            m_ok = specter::log::init(config);
        }
        ~Started()
        {
            specter::log::shutdown();
            qInstallMessageHandler(m_previous);
        }
        [[nodiscard]] bool isOk() const { return m_ok; }

    private:
        QTemporaryDir m_dir;
        QtMessageHandler m_previous = nullptr;
        bool m_ok = false;
    };

} // namespace

class LogTests : public QObject
{
    Q_OBJECT

private slots:
    /* ------------------------------ parseLevel ------------------------------ */
    void parseLevel_data()
    {
        QTest::addColumn<QString>("text");
        QTest::addColumn<int>("expected");
        QTest::addColumn<bool>("ok");

        QTest::newRow("error") << "error" << int(Level::Error) << true;
        QTest::newRow("warn") << "WARN" << int(Level::Warn) << true;
        QTest::newRow("warning") << "warning" << int(Level::Warn) << true;
        QTest::newRow("info") << "Info" << int(Level::Info) << true;
        QTest::newRow("debug spaces") << " debug " << int(Level::Debug) << true;
        QTest::newRow("trace") << "trace" << int(Level::Trace) << true;
        QTest::newRow("empty") << "" << int(Level::Info) << false;
        QTest::newRow("unknown") << "verbose" << int(Level::Info) << false;
    }

    void parseLevel()
    {
        QFETCH(QString, text);
        QFETCH(int, expected);
        QFETCH(bool, ok);

        bool parsed_ok = !ok;
        const auto level = specter::log::parseLevel(text, Level::Info, &parsed_ok);
        QCOMPARE(int(level), expected);
        QCOMPARE(parsed_ok, ok);
    }

    /* ----------------------------- resolveConfig ---------------------------- */
    void resolveConfig_defaults()
    {
        QStringList warnings;
        const auto config = resolveConfig("", "", "", 42, "/tmp", &warnings);

        QCOMPARE(int(config.level), int(Level::Info));
        QCOMPARE(config.file_path, QDir("/tmp").filePath("specter-42.log"));
        QCOMPARE(config.max_bytes, qint64(5 * 1024 * 1024));
        QVERIFY(warnings.isEmpty());
    }

    void resolveConfig_levelIsTrimmedAndCaseInsensitive()
    {
        const auto config = resolveConfig(" DEBUG ", "", "", 1, "/tmp");
        QCOMPARE(int(config.level), int(Level::Debug));
    }

    void resolveConfig_invalidLevelWarnsAndFallsBack()
    {
        QStringList warnings;
        const auto config = resolveConfig("loud", "", "", 1, "/tmp", &warnings);

        QCOMPARE(int(config.level), int(Level::Info));
        QCOMPARE(warnings.size(), 1);
        QVERIFY(warnings.first().contains("SPECTER_LOG_LEVEL"));
    }

    void resolveConfig_dirOverridesDefaultDir()
    {
        const auto config = resolveConfig("", "/logs", "", 7, "/tmp");
        QCOMPARE(config.file_path, QDir("/logs").filePath("specter-7.log"));
    }

    void resolveConfig_fileOverridesDirAndName()
    {
        const auto config = resolveConfig("", "/logs", "/x/custom.log", 7, "/tmp");
        QCOMPARE(config.file_path, QString("/x/custom.log"));
    }

    /* --------------------------- categories and levels ---------------------- */
    void isSpecterCategory()
    {
        QVERIFY(specter::log::isSpecterCategory("specter"));
        QVERIFY(specter::log::isSpecterCategory("specter.rpc"));
        QVERIFY(!specter::log::isSpecterCategory("specterfoo"));
        QVERIFY(!specter::log::isSpecterCategory("default"));
        QVERIFY(!specter::log::isSpecterCategory(nullptr));
    }

    void levelOf_mapsQtTypes()
    {
        QCOMPARE(int(levelOf(QtDebugMsg, "specter.search")), int(Level::Debug));
        QCOMPARE(int(levelOf(QtDebugMsg, "specter.trace")), int(Level::Trace));
        QCOMPARE(int(levelOf(QtInfoMsg, "specter.rpc")), int(Level::Info));
        QCOMPARE(int(levelOf(QtWarningMsg, "specter.rpc")), int(Level::Warn));
        QCOMPARE(int(levelOf(QtCriticalMsg, "specter.rpc")), int(Level::Error));
        QCOMPARE(int(levelOf(QtFatalMsg, "specter.rpc")), int(Level::Error));
    }

    void applyLevel_info()
    {
        QLoggingCategory category("specter.test.info");
        specter::log::applyLevel(&category, Level::Info);

        QVERIFY(category.isCriticalEnabled());
        QVERIFY(category.isWarningEnabled());
        QVERIFY(category.isInfoEnabled());
        QVERIFY(!category.isDebugEnabled());
    }

    void applyLevel_error()
    {
        QLoggingCategory category("specter.test.error");
        specter::log::applyLevel(&category, Level::Error);

        QVERIFY(category.isCriticalEnabled());
        QVERIFY(!category.isWarningEnabled());
        QVERIFY(!category.isInfoEnabled());
        QVERIFY(!category.isDebugEnabled());
    }

    void applyLevel_traceOnlyEnablesTraceCategoryAtTrace()
    {
        QLoggingCategory trace_category("specter.trace");
        QLoggingCategory debug_category("specter.test.debug");

        specter::log::applyLevel(&trace_category, Level::Debug);
        specter::log::applyLevel(&debug_category, Level::Debug);
        QVERIFY(!trace_category.isDebugEnabled());
        QVERIFY(debug_category.isDebugEnabled());

        specter::log::applyLevel(&trace_category, Level::Trace);
        QVERIFY(trace_category.isDebugEnabled());
    }

    /* -------------------------------- formatLine ---------------------------- */
    void formatLine()
    {
        const QDateTime time(QDate(2026, 11, 7), QTime(13, 5, 9, 42));
        const auto line =
            specter::log::formatLine(time, Level::Warn, "specter.rpc", 26, "hi");

        QCOMPARE(
            line, QString("2026-11-07 13:05:09.042 [WARN ] [specter.rpc] [26] hi"));
    }

    void formatLine_escapesNewlines()
    {
        const QDateTime time(QDate(2026, 11, 7), QTime(0, 0, 0, 0));
        const auto line = specter::log::formatLine(
            time, Level::Info, "specter.server", 1, "a\nb\r\nc");

        QVERIFY(!line.contains('\n'));
        QVERIFY(!line.contains('\r'));
        QVERIFY(line.endsWith("a\\nb\\nc"));
    }

    void formatLine_keepsNonAsciiAndPercentSigns()
    {
        const QDateTime time(QDate(2026, 11, 7), QTime(0, 0, 0, 0));
        const auto line = specter::log::formatLine(
            time, Level::Info, "specter.server", 1, QString::fromUtf8("é %1 %s"));

        QVERIFY(line.endsWith(QString::fromUtf8("é %1 %s")));
    }

    /* --------------------------------- FileLogSink -------------------------- */
    void sink_writesLines()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const auto path = dir.filePath("a.log");

        {
            FileLogSink sink(path, 1024);
            QVERIFY(sink.isOpen());
            QCOMPARE(sink.path(), path);
            sink.write("one");
            sink.write("two");
        }

        QCOMPARE(readAll(path), QByteArray("one\ntwo\n"));
    }

    void sink_createsMissingDirectory()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const auto path = dir.filePath("nested/deeper/a.log");

        FileLogSink sink(path, 1024);
        QVERIFY(sink.isOpen());
        sink.write("x");
        QVERIFY(QFile::exists(path));
    }

    void sink_appendsToExistingFile()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const auto path = dir.filePath("a.log");

        {
            FileLogSink sink(path, 1024);
            sink.write("first");
        }
        {
            FileLogSink sink(path, 1024);
            sink.write("second");
        }

        QCOMPARE(readAll(path), QByteArray("first\nsecond\n"));
    }

    void sink_rotatesAtCapAndKeepsOneBackup()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const auto path = dir.filePath("a.log");
        const auto backup = path + ".1";

        const QByteArray first(59, 'a');  // 60 bytes with newline
        const QByteArray second(59, 'b');
        const QByteArray third(59, 'c');

        FileLogSink sink(path, 100);
        sink.write(first);
        QVERIFY(!QFile::exists(backup));

        sink.write(second); // 60 + 60 > 100 -> rotate
        QCOMPARE(readAll(backup), first + "\n");
        QCOMPARE(readAll(path), second + "\n");

        sink.write(third); // rotate again, backup replaced
        QCOMPARE(readAll(backup), second + "\n");
        QCOMPARE(readAll(path), third + "\n");
    }

    void sink_oversizedLineDoesNotLoop()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const auto path = dir.filePath("a.log");

        FileLogSink sink(path, 10);
        const QByteArray big(50, 'z');
        sink.write(big);
        sink.write(big);

        QCOMPARE(readAll(path), big + "\n");
        QCOMPARE(readAll(path + ".1"), big + "\n");
    }

#ifdef Q_OS_WIN
    void sink_rotationHonoursCapWhenFileIsHeldOpenByAnotherProcess()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const auto path = dir.filePath("a.log");

        const QByteArray first(59, 'a');
        const QByteArray second(59, 'b');

        FileLogSink sink(path, 100);
        sink.write(first);

        // A reader that shares read/write but not delete (e.g. a Python
        // open()): renaming the log away is refused while it is attached.
        const HANDLE holder = CreateFileW(
            reinterpret_cast<LPCWSTR>(QDir::toNativeSeparators(path).utf16()),
            GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr,
            OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
        QVERIFY(holder != INVALID_HANDLE_VALUE);

        sink.write(second); // 60 + 60 > 100 -> rotate; rename must fail
        CloseHandle(holder);

        // The cap is still honoured: the file holds only the newest line
        // instead of growing past the limit.
        QCOMPARE(readAll(path), second + "\n");
    }
#endif

    void sink_unopenablePathIsInert()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());

        // A directory cannot be opened as a file.
        FileLogSink sink(dir.path(), 100);
        QVERIFY(!sink.isOpen());
        sink.write("ignored"); // must not crash
    }

    /* ---------------------------- init / shutdown --------------------------- */
    void init_returnsFalseWhenFileCannotBeOpened()
    {
        const bool before = lcSearch().isDebugEnabled(); // some systems turn it off for all of Qt
        QTemporaryDir dir;
        QVERIFY(dir.isValid());

        Config config;
        config.file_path = dir.path(); // a directory
        QVERIFY(!specter::log::init(config));
        QVERIFY(filePath().isEmpty());

        // Degraded mode: no file, but the level is still honoured so debug and
        // trace output cannot flood the host application's console.
        QVERIFY(!lcSearch().isDebugEnabled());
        QVERIFY(!lcTrace().isDebugEnabled());

        specter::log::shutdown(); // still safe, restores the filter
        QCOMPARE(lcSearch().isDebugEnabled(), before);
    }

    void init_filtersByLevelAndCategory()
    {
        const bool before = lcSearch().isDebugEnabled(); // some systems turn it off for all of Qt
        QTemporaryDir dir;
        QVERIFY(dir.isValid());

        Config config;
        config.level = Level::Info;
        config.file_path = dir.filePath("t.log");
        QVERIFY(specter::log::init(config));
        QCOMPARE(filePath(), config.file_path);

        qCInfo(lcServer, "info-line");
        qCDebug(lcSearch, "debug-line");
        qCDebug(lcTrace, "trace-line");
        qCWarning(lcRpc, "warn-line");
        qWarning("host-line"); // default category: forwarded, not in file

        QVERIFY(!lcSearch().isDebugEnabled());

        specter::log::shutdown();
        QCOMPARE(lcSearch().isDebugEnabled(), before); // filter restored

        qCInfo(lcServer, "after-shutdown-line");

        const auto text = QString::fromUtf8(readAll(config.file_path));
        QVERIFY(text.contains("[INFO ] [specter.server]"));
        QVERIFY(text.contains("info-line"));
        QVERIFY(text.contains("[WARN ] [specter.rpc]"));
        QVERIFY(text.contains("warn-line"));
        QVERIFY(!text.contains("debug-line"));
        QVERIFY(!text.contains("trace-line"));
        QVERIFY(!text.contains("host-line"));
        QVERIFY(!text.contains("after-shutdown-line"));
    }

    void init_traceLevelWritesEverything()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());

        Config config;
        config.level = Level::Trace;
        config.file_path = dir.filePath("t.log");
        QVERIFY(specter::log::init(config));

        qCDebug(lcSearch, "debug-line");
        qCDebug(lcTrace, "trace-line");
        specter::log::shutdown();

        const auto text = QString::fromUtf8(readAll(config.file_path));
        QVERIFY(text.contains("[DEBUG] [specter.search]"));
        QVERIFY(text.contains("[TRACE] [specter.trace]"));
    }

    void init_isIdempotent()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());

        Config config;
        config.file_path = dir.filePath("t.log");
        QVERIFY(specter::log::init(config));
        QVERIFY(specter::log::init(config)); // second call is a no-op

        qCInfo(lcServer, "only-once");
        specter::log::shutdown();

        const auto text = QString::fromUtf8(readAll(config.file_path));
        QCOMPARE(text.count("only-once"), 1);
    }

    void shutdown_withoutInitIsSafe() { specter::log::shutdown(); }

    /* ------------------------- forwarding to host handler ------------------- */
    void init_degradedModeKeepsHostConsoleQuiet()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());

        Config config;
        config.file_path = dir.path(); // a directory: cannot be opened

        resetCaptured();
        const auto previous = qInstallMessageHandler(capturingHandler);
        QVERIFY(!specter::log::init(config));
        qCInfo(lcServer, "quiet-info");
        qCWarning(lcServer, "loud-warning");
        specter::log::shutdown();
        qInstallMessageHandler(previous);

        // Without a file, specter info lines must not spill onto the host's
        // console; warnings still do.
        QCOMPARE(g_captured.info, 0);
        QCOMPARE(g_captured.warning, 1);
    }

    void init_forwardingPolicy()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());

        Config config;
        config.file_path = dir.filePath("t.log");

        resetCaptured();
        const auto previous = qInstallMessageHandler(capturingHandler);
        QVERIFY(specter::log::init(config));
        qCInfo(lcServer, "specter-info");   // file only
        qCWarning(lcServer, "specter-warn"); // file + host
        qInfo("host-info");                  // host only (not a specter category)
        specter::log::shutdown();
        qInstallMessageHandler(previous);

        QCOMPARE(g_captured.info, 1);    // only host-info
        QCOMPARE(g_captured.warning, 1); // only specter-warn
    }

    /* ------------------------------ listenToHost ---------------------------- */

    void listenToHost_hearsWarningsOfTheApplication()
    {
        const Started log;
        QVERIFY(log.isOk());
        QStringList heard;
        const auto listener = listenToHost([&](const HostMessage &message)
                                           { heard << message.category + ":" + message.text; });
        qWarning("one");
        qInfo("no warning");
        qCWarning(lcServer, "ours");
        stopListeningToHost(listener);
        qWarning("two");
        QCOMPARE(heard, QStringList{"default:one"});
        QCOMPARE(g_captured.warning, 3); // its own handler has got all of them
    }

    void listenToHost_afterTheApplicationInstalledItsHandler_data()
    {
        QTest::addColumn<bool>("chains");
        QTest::newRow("hands on") << true;
        QTest::newRow("keeps all") << false;
    }

    void listenToHost_afterTheApplicationInstalledItsHandler()
    {
        QFETCH(bool, chains);
        int heard = 0;
        {
            const Started log;
            g_before_later = qInstallMessageHandler(chains ? chainingHandler : silentHandler);
            qWarning("nobody listens");
            QCOMPARE(g_later, 1);
            const auto listener = listenToHost([&](const HostMessage &) { ++heard; });
            qWarning("one");
            QCOMPARE(heard, 1);
            QCOMPARE(g_later, 2);
            QCOMPARE(g_captured.warning, chains ? 2 : 0);
            stopListeningToHost(listener);
            // A second one must not put us into the chain twice.
            stopListeningToHost(listenToHost([](const HostMessage &) {}));
            qWarning("two");
            QCOMPARE(heard, 1);
            QCOMPARE(g_later, 3);
            specter::log::shutdown();
            // The application keeps the handler it has chosen.
            const auto now = qInstallMessageHandler(nullptr);
            QVERIFY(now == (chains ? chainingHandler : silentHandler));
        }
    }

    void shutdown_leavesTheHandlerOfTheApplication()
    {
        const Started log;
        g_before_later = qInstallMessageHandler(chainingHandler);
        specter::log::shutdown();
        qWarning("after the end"); // through a handler of ours that is out of work
        QCOMPARE(g_later, 1);
        QCOMPARE(g_captured.warning, 1);
        QVERIFY(qInstallMessageHandler(nullptr) == chainingHandler);
    }

    // The handler of an application often writes into a window; from gRPC's thread that would be the end of it.
    void ownWarningsComeInTheGuiThread()
    {
        const Started log;
        qInstallMessageHandler(silentHandler);
        stopListeningToHost(listenToHost([](const HostMessage &) {})); // in front of it
        std::thread([] { qCWarning(lcServer, "from another thread"); }).join();
        QCOMPARE(g_later, 0);
        QTRY_COMPARE(g_later, 1);
        QCOMPARE(g_later_thread, QThread::currentThread());
        // Its own threads are its own business.
        std::thread([] { qWarning("theirs"); }).join();
        QCOMPARE(g_later, 2);
    }
};

QTEST_GUILESS_MAIN(LogTests)
#include "log_tests.moc"
