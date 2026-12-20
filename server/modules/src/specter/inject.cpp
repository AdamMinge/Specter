/* ----------------------------------- Local -------------------------------- */
#include "specter/config.h"
#include "specter/log/log.h"
#include "specter/module.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QApplication>
#include <QHostAddress>
#include <QMutex>
#include <QPointer>
#include <QThread>
#include <QTimer>
#include <QtGlobal>
/* --------------------------------- Standard ------------------------------- */
#include <cstdlib>
#include <optional>
#include <utility>
/* -------------------------------------------------------------------------- */

// How the server gets into the application. The library may be loaded at any time: before main() (LD_PRELOAD), or into an
// application that has been running for hours, then in some other thread. So nothing is done here but to leave a message
// for the GUI thread, and where there is no QApplication yet, Qt calls us when there is one.
//
// Environment: SPECTER_SERVER_HOST (127.0.0.1), SPECTER_SERVER_PORT (5010), SPECTER_SERVER_TOKEN (none). Port 0: load the
// library, start nothing.
//
// Whatever keeps the server from starting is an error in the log: the client shows it to the user, who has no other way to
// find out. So it says what to do about it.
namespace
{

    void start();
    void startAgainLater();

    void end() { specter::SpecterModule::deleteInstance(); }

    // Below a dialog the server was only stopped, see AfterTheEventLoop.
    void startAgain()
    {
        if (QThread::currentThread()->loopLevel() <= 1)
            end();
        if (specter::SpecterModule::hasInstance())
            startAgainLater();
        else
            start();
    }

    // Some applications run their event loop a second time: to change the language, or when the login had one of its own. A
    // timer waits for that. It is not heard when the application has ended, and a moment is enough for the loops that are
    // ending now.
    void startAgainLater()
    {
        if (auto *app = QCoreApplication::instance())
            QTimer::singleShot(50, app, startAgain);
    }

    // QCoreApplication::exit() says aboutToQuit at once: in the middle of the click on "Quit" that a client has sent, which
    // still needs its objects and its answer. What is deleted later goes when the event loop has ended, and nothing of ours
    // is on the stack any more. Only where dialogs were open it may come a little too early; then the end of the
    // QApplication does the rest.
    class AfterTheEventLoop : public QObject
    {
    public:
        ~AfterTheEventLoop() override
        {
            if (QThread::currentThread()->loopLevel() == 0)
                end();
            else if (specter::SpecterModule::hasInstance())
                specter::SpecterModule::getInstance().stop();
            startAgainLater();
        }
    };

    // Nothing, after an error in the log, when the environment does not say where to listen.
    struct Place
    {
        QHostAddress host;
        quint16 port;
    };

    std::optional<Place> placeFromEnvironment()
    {
        using specter::log::lcServer;

        const auto host_text = qEnvironmentVariable("SPECTER_SERVER_HOST", "127.0.0.1").trimmed();
        const bool is_this_computer = host_text.compare(QLatin1String("localhost"), Qt::CaseInsensitive) == 0;
        const QHostAddress host = is_this_computer ? QHostAddress(QHostAddress::LocalHost) : QHostAddress(host_text);
        if (host.isNull())
        {
            qCCritical(
                lcServer,
                "SPECTER_SERVER_HOST is '%s', so the server is not started. It has to be an address: 127.0.0.1 for this "
                "computer only, 0.0.0.0 for all.",
                qUtf8Printable(host_text));
            return std::nullopt;
        }

        const auto port_text = qEnvironmentVariable("SPECTER_SERVER_PORT", "5010");
        bool is_number = false;
        const auto port = port_text.toUInt(&is_number);
        if (!is_number || port == 0 || port > 65535)
        {
            qCCritical(
                lcServer, "SPECTER_SERVER_PORT is '%s', so the server is not started. It has to be a number from 1 to 65535.",
                qUtf8Printable(port_text));
            return std::nullopt;
        }
        return Place{host, quint16(port)};
    }

    void start()
    {
        using specter::log::lcServer;

        if (qEnvironmentVariable("SPECTER_SERVER_PORT") == "0" || specter::SpecterModule::hasInstance())
            return;

        specter::log::init();
        qCInfo(
            lcServer, "specter %s starting (pid %lld), log file: %s", SPECTER_VERSION_STR,
            static_cast<long long>(QCoreApplication::applicationPid()),
            qUtf8Printable(specter::log::filePath()));

        auto *app = qobject_cast<QApplication *>(QCoreApplication::instance());
        if (!app)
        {
            // A part of the application without a GUI; a QApplication that follows calls us again.
            qCWarning(
                lcServer,
                "The server is not started, for this application has no windows made of widgets so far (no QApplication). "
                "Is it a helper program that starts the real one, or one made with Qt Quick?");
            return;
        }

        const auto place = placeFromEnvironment();
        if (!place)
            return;

        static QPointer<QApplication> known;
        if (std::exchange(known, app) != app)
        {
            // The normal end.
            QObject::connect(
                app, &QCoreApplication::aboutToQuit, app, [] { (new AfterTheEventLoop)->deleteLater(); });
            // An application whose event loop does not end in the normal way, but that deletes its QApplication. Qt forgets
            // it with each one that ends.
            qAddPostRoutine(end);
        }
#if defined(SPECTER_OS_LINUX)
        static bool once = false;
        if (!std::exchange(once, true))
        {
            // And one that calls exit(): gRPC must not work on while the process takes its own data apart. Only the
            // server ends then, the widgets are not to be touched any more. On Windows the other threads are gone before
            // anything of ours is called, and waiting for one would take forever.
            std::atexit(
                []
                {
                    if (!specter::SpecterModule::hasInstance())
                        return;
                    specter::SpecterModule::getInstance().getServer().stop();
                    specter::log::shutdown();
                });
        }
#endif

        if (!specter::SpecterModule::getInstance().getServer().listen(
                place->host, place->port, qgetenv("SPECTER_SERVER_TOKEN")))
        {
            end();
            return;
        }
        // Nothing can be seen, recorded or used of the file dialog of the system. Qt asks each time a dialog opens.
        if (qEnvironmentVariableIntValue("SPECTER_NATIVE_DIALOGS") == 0)
            QCoreApplication::setAttribute(Qt::AA_DontUseNativeDialogs);
    }

    // Any thread; also from the constructor of QCoreApplication, when the object is not yet what it will be.
    void startSoon()
    {
        static QMutex mutex;
        static QPointer<QCoreApplication> told;

        const QMutexLocker lock(&mutex);
        auto *app = QCoreApplication::instance();
        if (!app || told == app)
            return;
        told = app;
        QMetaObject::invokeMethod(app, start, Qt::QueuedConnection);
    }

    void load()
    {
        // Qt calls it for every QCoreApplication from now on, and at once when there is one. Asking a second time closes
        // the gap for one that was made while Qt was adding it.
        qAddPreRoutine(startSoon);
        startSoon();
    }

} // namespace

#if defined(SPECTER_OS_WINDOWS)

#include <windows.h>

namespace
{

    // Two builds of Qt in one process know nothing of each other: ours would wait for a QApplication forever.
    void warnOfTheWrongBuild()
    {
        const bool has_release = GetModuleHandleW(L"Qt6Core.dll") != nullptr;
        const bool has_debug = GetModuleHandleW(L"Qt6Cored.dll") != nullptr;
        if (!has_release || !has_debug)
            return;
        specter::log::init();
        qCCritical(
            specter::log::lcServer,
            "the application and this library use different builds of Qt (debug and release), so the server cannot "
            "start. Use the specter library of the same build as the application: specter-d.dll for a debug build, "
            "specter.dll for a release build.");
    }

    DWORD WINAPI loadInThread(LPVOID)
    {
        warnOfTheWrongBuild();
        load();
        return 0;
    }

} // namespace

// Under the loader lock almost nothing is allowed: whoever waits for another thread here hangs the process. The thread
// begins when the lock is free.
BOOL WINAPI DllMain(HINSTANCE library, DWORD reason, LPVOID)
{
    if (reason == DLL_PROCESS_ATTACH)
    {
        DisableThreadLibraryCalls(library);
        if (HANDLE thread = CreateThread(nullptr, 0, loadInThread, nullptr, 0, nullptr))
            CloseHandle(thread);
    }
    return TRUE;
}

#elif defined(SPECTER_OS_LINUX)
__attribute__((constructor)) static void init() { load(); }
#else
#error This operating system does not support DLL injection
#endif
