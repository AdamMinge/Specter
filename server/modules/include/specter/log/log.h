#ifndef SPECTER_LOG_LOG_H
#define SPECTER_LOG_LOG_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QByteArray>
#include <QDateTime>
#include <QFile>
#include <QLoggingCategory>
#include <QMutex>
#include <QString>
#include <QStringList>
#include <QtGlobal>
/* --------------------------------- Standard ------------------------------- */
#include <functional>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter::log
{

    /* ----------------------------------- Level -------------------------------- */

    enum class Level
    {
        Error = 0,
        Warn,
        Info,
        Debug,
        Trace
    };

    /// Parses a level name (case-insensitive, surrounding spaces ignored).
    /// Returns `fallback` and sets `*ok` to false when the text is not a level.
    LIB_SPECTER_API Level
    parseLevel(const QString &text, Level fallback, bool *ok = nullptr);

    /// Five-character, space-padded level tag used in log lines.
    LIB_SPECTER_API const char *levelName(Level level);

    /// Level of a Qt message; debug messages in `specter.trace` are Trace.
    LIB_SPECTER_API Level levelOf(QtMsgType type, const char *category);

    /// True for "specter" and any "specter.*" category.
    LIB_SPECTER_API bool isSpecterCategory(const char *category);

    /// Enables/disables the message types of `category` for `level`.
    LIB_SPECTER_API void applyLevel(QLoggingCategory *category, Level level);

    /* ---------------------------------- Config -------------------------------- */

    struct LIB_SPECTER_API Config
    {
        Level level = Level::Info;
        QString file_path;
        qint64 max_bytes = 5 * 1024 * 1024;
    };

    /// Pure resolution of the SPECTER_LOG_* settings. Invalid values fall back
    /// to defaults and add a message to `warnings` (if given).
    LIB_SPECTER_API Config resolveConfig(
        const QString &level_text, const QString &dir_text, const QString &file_text,
        qint64 pid, const QString &default_dir, QStringList *warnings = nullptr);

    /// Reads SPECTER_LOG_LEVEL / SPECTER_LOG_DIR / SPECTER_LOG_FILE.
    LIB_SPECTER_API Config configFromEnvironment(QStringList *warnings = nullptr);

    /* --------------------------------- Formatting ----------------------------- */

    /// `yyyy-MM-dd HH:mm:ss.zzz [LEVEL] [category] [thread] message`, newlines
    /// in `message` escaped so a record is always a single line.
    LIB_SPECTER_API QString formatLine(
        const QDateTime &time, Level level, const QString &category,
        quintptr thread_id, const QString &message);

    /* -------------------------------- FileLogSink ----------------------------- */

    /// Thread-safe line sink with one-backup rotation at `max_bytes`.
    class LIB_SPECTER_API FileLogSink
    {
    public:
        explicit FileLogSink(const QString &path, qint64 max_bytes);
        ~FileLogSink();

        [[nodiscard]] bool isOpen() const;
        [[nodiscard]] QString path() const;

        /// Appends `line` and a newline. No-op if the file is not open.
        void write(const QByteArray &line);

    private:
        void rotate();

        mutable QMutex m_mutex;
        QFile m_file;
        QString m_path;
        qint64 m_max_bytes;
    };

    /* ------------------------------ Global lifecycle -------------------------- */

    /// Installs the level filter and message handler writing to `config`'s file.
    /// Idempotent. Returns false if the file cannot be opened; the filter and
    /// handler are still installed so specter stays quiet on the host console
    /// (warnings and errors are still forwarded).
    LIB_SPECTER_API bool init(const Config &config);

    /// init(configFromEnvironment()); config warnings go to the log file and a
    /// failure to open the file is reported on the previous handler (stderr).
    LIB_SPECTER_API bool init();

    /// Restores the previous message handler and category filter and closes the
    /// file. Safe to call without init().
    LIB_SPECTER_API void shutdown();

    /// Path of the active log file, empty when logging to file is not active.
    LIB_SPECTER_API QString filePath();

    /* ------------------------ Messages of the application --------------------- */

    /// One of the application's own qWarning, qCritical and qFatal, or of Qt's.
    struct LIB_SPECTER_API HostMessage
    {
        QtMsgType type = QtWarningMsg;
        QString text;
        QString category;
        qint64 t_ms = 0; // since 1970
    };

    /// Calls `listener` for every one of them, in the thread it comes from, until stopListening(). The handler that the
    /// application has installed keeps getting them, also when it was installed after init(). A fatal message ends the
    /// application as soon as the listener returns. Call both in the GUI thread, after init().
    LIB_SPECTER_API quint64 listenToHost(std::function<void(const HostMessage &)> listener);
    /// The listener may still be running in another thread when this returns.
    LIB_SPECTER_API void stopListeningToHost(quint64 listener);

    /* --------------------------------- Categories ----------------------------- */

    LIB_SPECTER_API const QLoggingCategory &lcServer();
    LIB_SPECTER_API const QLoggingCategory &lcRpc();
    LIB_SPECTER_API const QLoggingCategory &lcSearch();
    LIB_SPECTER_API const QLoggingCategory &lcInput();
    LIB_SPECTER_API const QLoggingCategory &lcRecord();
    LIB_SPECTER_API const QLoggingCategory &lcMark();
    LIB_SPECTER_API const QLoggingCategory &lcObserve();
    /// Very verbose messages; enabled only at level `trace`. Use `qCDebug`.
    LIB_SPECTER_API const QLoggingCategory &lcTrace();

} // namespace specter::log

#endif // SPECTER_LOG_LOG_H
