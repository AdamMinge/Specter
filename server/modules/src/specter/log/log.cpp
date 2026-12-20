/* ----------------------------------- Local -------------------------------- */
#include "specter/log/log.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QCoreApplication>
#include <QDir>
#include <QDirIterator>
#include <QFileInfo>
#include <QMutexLocker>
#include <QRegularExpression>
#include <QThread>
/* --------------------------------- Standard ------------------------------- */
#include <atomic>
#include <cstdio>
#include <cstring>
#include <map>
#include <memory>
#include <utility>
#include <vector>
/* -------------------------------------------------------------------------- */

namespace specter::log
{

    /* --------------------------------- Categories ----------------------------- */

    Q_LOGGING_CATEGORY(lcServer, "specter.server")
    Q_LOGGING_CATEGORY(lcRpc, "specter.rpc")
    Q_LOGGING_CATEGORY(lcSearch, "specter.search")
    Q_LOGGING_CATEGORY(lcInput, "specter.input")
    Q_LOGGING_CATEGORY(lcRecord, "specter.record")
    Q_LOGGING_CATEGORY(lcMark, "specter.mark")
    Q_LOGGING_CATEGORY(lcObserve, "specter.observe")
    Q_LOGGING_CATEGORY(lcTrace, "specter.trace")

    /* ----------------------------------- Level -------------------------------- */

    Level parseLevel(const QString &text, Level fallback, bool *ok)
    {
        struct Entry
        {
            const char *name;
            Level level;
        };
        static const Entry entries[] = {
            {"error", Level::Error}, {"warn", Level::Warn},
            {"warning", Level::Warn}, {"info", Level::Info},
            {"debug", Level::Debug}, {"trace", Level::Trace}};

        const auto value = text.trimmed().toLower();
        for (const auto &entry : entries)
        {
            if (value == QLatin1String(entry.name))
            {
                if (ok)
                    *ok = true;
                return entry.level;
            }
        }

        if (ok)
            *ok = false;
        return fallback;
    }

    const char *levelName(Level level)
    {
        switch (level)
        {
        case Level::Error:
            return "ERROR";
        case Level::Warn:
            return "WARN ";
        case Level::Info:
            return "INFO ";
        case Level::Debug:
            return "DEBUG";
        case Level::Trace:
            return "TRACE";
        }
        return "?????";
    }

    Level levelOf(QtMsgType type, const char *category)
    {
        switch (type)
        {
        case QtDebugMsg:
            return (category && std::strcmp(category, "specter.trace") == 0)
                       ? Level::Trace
                       : Level::Debug;
        case QtInfoMsg:
            return Level::Info;
        case QtWarningMsg:
            return Level::Warn;
        case QtCriticalMsg:
        case QtFatalMsg:
            return Level::Error;
        }
        return Level::Info;
    }

    bool isSpecterCategory(const char *category)
    {
        if (!category)
            return false;
        if (std::strcmp(category, "specter") == 0)
            return true;
        return std::strncmp(category, "specter.", 8) == 0;
    }

    void applyLevel(QLoggingCategory *category, Level level)
    {
        const bool is_trace_category =
            std::strcmp(category->categoryName(), "specter.trace") == 0;

        category->setEnabled(QtCriticalMsg, true);
        category->setEnabled(QtWarningMsg, level >= Level::Warn);
        category->setEnabled(QtInfoMsg, level >= Level::Info);
        category->setEnabled(
            QtDebugMsg, is_trace_category ? level >= Level::Trace
                                          : level >= Level::Debug);
    }

    /* ---------------------------------- Config -------------------------------- */

    Config resolveConfig(
        const QString &level_text, const QString &dir_text, const QString &file_text,
        qint64 pid, const QString &default_dir, QStringList *warnings)
    {
        Config config;

        if (!level_text.trimmed().isEmpty())
        {
            bool ok = false;
            config.level = parseLevel(level_text, Level::Info, &ok);
            if (!ok && warnings)
            {
                warnings->append(
                    QStringLiteral(
                        "invalid SPECTER_LOG_LEVEL '%1', using 'info'")
                        .arg(level_text));
            }
        }

        if (!file_text.isEmpty())
        {
            config.file_path = file_text;
        }
        else
        {
            const auto dir = dir_text.isEmpty() ? default_dir : dir_text;
            config.file_path =
                QDir(dir).filePath(QStringLiteral("specter-%1.log").arg(pid));
        }

        return config;
    }

    namespace
    {
        constexpr int kDaysToKeep = 7;

        // Every application that was tested leaves a log in the folder for temporary files, and not every system tidies up
        // there. A folder that the user has named is the user's own affair.
        void removeOldLogs(const QString &dir)
        {
            static const QRegularExpression ours(QStringLiteral("^specter-\\d+\\.log(\\.1)?$"));
            const auto oldest = QDateTime::currentDateTime().addDays(-kDaysToKeep);
            QDirIterator files(dir, {QStringLiteral("specter-*")}, QDir::Files | QDir::NoSymLinks);
            while (files.hasNext())
            {
                files.next();
                if (ours.match(files.fileName()).hasMatch() && files.fileInfo().lastModified() < oldest)
                    QFile::remove(files.filePath()); // another user's stays
            }
        }
    } // namespace

    Config configFromEnvironment(QStringList *warnings)
    {
        return resolveConfig(
            qEnvironmentVariable("SPECTER_LOG_LEVEL"),
            qEnvironmentVariable("SPECTER_LOG_DIR"),
            qEnvironmentVariable("SPECTER_LOG_FILE"),
            QCoreApplication::applicationPid(), QDir::tempPath(), warnings);
    }

    /* --------------------------------- Formatting ----------------------------- */

    QString formatLine(
        const QDateTime &time, Level level, const QString &category,
        quintptr thread_id, const QString &message)
    {
        auto text = message;
        text.replace(QStringLiteral("\r\n"), QStringLiteral("\\n"));
        text.replace(QLatin1Char('\n'), QStringLiteral("\\n"));
        text.replace(QLatin1Char('\r'), QStringLiteral("\\n"));

        return QStringLiteral("%1 [%2] [%3] [%4] %5")
            .arg(
                time.toString(QStringLiteral("yyyy-MM-dd HH:mm:ss.zzz")),
                QString::fromLatin1(levelName(level)), category,
                QString::number(thread_id), text);
    }

    /* -------------------------------- FileLogSink ----------------------------- */

    FileLogSink::FileLogSink(const QString &path, qint64 max_bytes)
        : m_path(path), m_max_bytes(max_bytes)
    {
        QDir().mkpath(QFileInfo(path).absolutePath());
        m_file.setFileName(path);
        (void)m_file.open(QIODevice::WriteOnly | QIODevice::Append); // isOpen() tells
    }

    FileLogSink::~FileLogSink() = default;

    bool FileLogSink::isOpen() const
    {
        QMutexLocker locker(&m_mutex);
        return m_file.isOpen();
    }

    QString FileLogSink::path() const { return m_path; }

    void FileLogSink::write(const QByteArray &line)
    {
        QMutexLocker locker(&m_mutex);
        if (!m_file.isOpen())
            return;

        const qint64 needed = line.size() + 1;
        if (m_file.size() > 0 && m_file.size() + needed > m_max_bytes)
            rotate();

        if (!m_file.isOpen())
            return;

        m_file.write(line);
        m_file.write("\n", 1);
        m_file.flush();
    }

    void FileLogSink::rotate()
    {
        m_file.close();

        const auto backup = m_path + QStringLiteral(".1");
        QFile::remove(backup);
        const bool renamed = QFile::rename(m_path, backup);

        // If the log cannot be moved aside (e.g. a reader holds it open without
        // delete-sharing on Windows), truncate it instead so the size cap is
        // still honoured and we do not retry a failing rename on every line.
        (void)m_file.open(
            QIODevice::WriteOnly |
            (renamed ? QIODevice::Append : QIODevice::Truncate));
    }

    /* ------------------------------ Global lifecycle -------------------------- */

    namespace
    {

        // What the message handler looks at. It is never destroyed: our handler may still be installed when an application calls
        // exit(), and then a warning of another library can come after the static objects of this one are gone.
        struct State
        {
            QMutex mutex;
            std::shared_ptr<FileLogSink> sink;
            bool installed = false; // level filter + message handler installed

            QMutex listeners_mutex;
            std::map<quint64, std::shared_ptr<std::function<void(const HostMessage &)>>> listeners;
            quint64 last_listener = 0;
        };

        State &state()
        {
            static State &only = *new State;
            return only;
        }

        std::atomic<int> g_level{static_cast<int>(Level::Info)};
        // Set before the handler/filter are installed and never cleared, so the
        // handler can read them without a lock.
        QtMessageHandler g_previous_handler = nullptr;
        QLoggingCategory::CategoryFilter g_previous_filter = nullptr;
        // The handler of an application that installed its own after ours, see chainAgain().
        std::atomic<QtMessageHandler> g_later_handler{nullptr};

        bool isWarnOrAbove(QtMsgType type)
        {
            return type == QtWarningMsg || type == QtCriticalMsg ||
                   type == QtFatalMsg;
        }

        void categoryFilter(QLoggingCategory *category)
        {
            if (g_previous_filter)
                g_previous_filter(category);

            if (isSpecterCategory(category->categoryName()))
                applyLevel(category, static_cast<Level>(g_level.load()));
        }

        void tellListeners(
            QtMsgType type, const QMessageLogContext &context, const QString &message)
        {
            std::vector<std::shared_ptr<std::function<void(const HostMessage &)>>> listeners;
            {
                QMutexLocker locker(&state().listeners_mutex);
                for (const auto &[id, listener] : state().listeners)
                    listeners.push_back(listener);
            }
            if (listeners.empty())
                return;
            const HostMessage told{
                type, message,
                QString::fromUtf8(context.category ? context.category : "default"),
                QDateTime::currentMSecsSinceEpoch()};
            for (const auto &listener : listeners)
                (*listener)(told);
        }

        // To the handler that was there before ours, or to the console as Qt does it.
        void forward(
            QtMessageHandler handler, QtMsgType type, const QMessageLogContext &context,
            const QString &message)
        {
            if (handler)
                handler(type, context, message);
            else
                std::fprintf(
                    stderr, "%s\n",
                    qPrintable(qFormatLogMessage(type, context, message)));
        }

        thread_local bool t_in_later_handler = false;

        void passOn(
            QtMsgType type, const QMessageLogContext &context, const QString &message)
        {
            const auto later = g_later_handler.load();
            if (!later)
            {
                forward(g_previous_handler, type, context, message);
                return;
            }
            t_in_later_handler = true;
            later(type, context, message);
            t_in_later_handler = false;
        }

        void messageHandler(
            QtMsgType type, const QMessageLogContext &context, const QString &message)
        {
            // A handler that the application installed after ours may call ours in turn: then the rest of the chain is next.
            if (t_in_later_handler)
            {
                forward(g_previous_handler, type, context, message);
                return;
            }

            const bool ours = isSpecterCategory(context.category);

            if (ours)
            {
                std::shared_ptr<FileLogSink> sink;
                {
                    QMutexLocker locker(&state().mutex);
                    sink = state().sink;
                }

                if (sink)
                {
                    const auto line = formatLine(
                        QDateTime::currentDateTime(), levelOf(type, context.category),
                        QString::fromLatin1(context.category),
                        reinterpret_cast<quintptr>(QThread::currentThreadId()),
                        message);
                    sink->write(line.toUtf8());
                }

                // Keep the host console quiet: specter's info/debug lines only go to
                // the file. Warnings and errors keep their previous behaviour.
                if (!isWarnOrAbove(type))
                    return;

                // The application's handler never saw another thread than its own because of us: it may write into a window.
                auto *app = QCoreApplication::instance();
                if (app && app->thread() != QThread::currentThread())
                {
                    QMetaObject::invokeMethod(
                        app,
                        [type, category = QByteArray(context.category), message]
                        {
                            const QMessageLogContext again(nullptr, 0, nullptr, category.constData());
                            passOn(type, again, message);
                        },
                        Qt::QueuedConnection);
                    return;
                }
            }
            else if (isWarnOrAbove(type))
            {
                tellListeners(type, context, message);
            }

            passOn(type, context, message);
        }

        // An application may install its handler after us, and then we hear nothing: get in front of it again.
        void chainAgain()
        {
            const auto current = qInstallMessageHandler(messageHandler);
            if (current != messageHandler)
                g_later_handler = current;
        }

    } // namespace

    bool init(const Config &config)
    {
        QMutexLocker locker(&state().mutex);
        if (state().installed)
            return state().sink != nullptr;

        auto sink = std::make_shared<FileLogSink>(config.file_path, config.max_bytes);

        // The level filter and handler are installed even when the file cannot
        // be opened: otherwise Qt's defaults leave every category (debug/trace
        // included) enabled and specter's info lines would flood the host
        // application's console. Without a sink the handler simply drops
        // specter info/debug output and still forwards warnings.
        g_level.store(static_cast<int>(config.level));
        g_previous_filter = QLoggingCategory::installFilter(categoryFilter);
        g_previous_handler = qInstallMessageHandler(messageHandler);
        state().installed = true;

        if (!sink->isOpen())
            return false;

        state().sink = sink;
        return true;
    }

    bool init()
    {
        QStringList warnings;
        const auto config = configFromEnvironment(&warnings);

        const bool ok = init(config);
        if (!ok)
        {
            qWarning(
                "specter: could not open log file '%s', file logging disabled",
                qUtf8Printable(config.file_path));
            return false;
        }

        for (const auto &warning : warnings)
            qCWarning(lcServer, "%s", qUtf8Printable(warning));
        if (qEnvironmentVariableIsEmpty("SPECTER_LOG_FILE") && qEnvironmentVariableIsEmpty("SPECTER_LOG_DIR"))
            removeOldLogs(QDir::tempPath());

        return true;
    }

    void shutdown()
    {
        {
            QMutexLocker locker(&state().mutex);
            if (!state().installed)
                return;
            state().installed = false;
            state().sink.reset();
        }

        // Do not take away the handler that the application has installed in the meantime.
        const auto later = g_later_handler.exchange(nullptr);
        const auto current = qInstallMessageHandler(later ? later : g_previous_handler);
        if (current != messageHandler)
            qInstallMessageHandler(current);
        QLoggingCategory::installFilter(g_previous_filter);
    }

    quint64 listenToHost(std::function<void(const HostMessage &)> listener)
    {
        {
            QMutexLocker locker(&state().mutex);
            if (state().installed)
                chainAgain();
        }
        QMutexLocker locker(&state().listeners_mutex);
        state().listeners.emplace(
            ++state().last_listener,
            std::make_shared<std::function<void(const HostMessage &)>>(std::move(listener)));
        return state().last_listener;
    }

    void stopListeningToHost(quint64 listener)
    {
        QMutexLocker locker(&state().listeners_mutex);
        state().listeners.erase(listener);
    }

    QString filePath()
    {
        QMutexLocker locker(&state().mutex);
        return state().sink ? state().sink->path() : QString();
    }

} // namespace specter::log
