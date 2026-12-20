/* ------------------------------------ Qt ---------------------------------- */
#include <QApplication>
#include <QCheckBox>
#include <QCommandLinkButton>
#include <QDialog>
#include <QEventLoop>
#include <QFile>
#include <QLabel>
#include <QLibrary>
#include <QPushButton>
#include <QRadioButton>
#include <QTimer>
#include <QToolButton>
/* --------------------------------- Standard ------------------------------- */
#include <cstdio>
#include <cstdlib>
#include <thread>
/* -------------------------------------------------------------------------- */

// An application that knows nothing of Specter and loads its library as an injector does.
//
//   specter_start_app <library> <when it is loaded> <how the application ends>
//
// It ends on a line at its standard input, so that the test says when.
namespace
{

    bool load(const QString &library)
    {
        QLibrary file(library);
        // As dlopen() does it by default; the library stays, whatever happens to `file`.
        const bool ok = file.load();
        if (!ok)
            std::fprintf(stderr, "cannot load: %s\n", qPrintable(file.errorString()));
        return ok;
    }

    // Reads the line in a thread of its own and does `then` in the GUI thread.
    void whenTold(QObject *context, std::function<void()> then)
    {
        std::thread(
            [context, then = std::move(then)]
            {
                // Not with getchar(): while it waits it keeps stdin locked, and exit() would wait for that.
                QFile input;
                if (input.open(0, QIODevice::ReadOnly | QIODevice::Unbuffered))
                    input.read(1);
                QMetaObject::invokeMethod(context, then, Qt::QueuedConnection);
            })
            .detach();
    }

} // namespace

int main(int argc, char *argv[])
{
    if (argc < 4)
        return 2;
    const QString library = argv[1];
    const QByteArray when = argv[2];
    const QByteArray how = argv[3];

    if (when == "before" && !load(library))
        return 3;
    if (when == "core-first")
    {
        // A part of the program that needs Qt without windows, a check of a licence for example.
        QCoreApplication first(argc, argv);
        if (!load(library))
            return 3;
        QTimer::singleShot(50, &first, &QCoreApplication::quit);
        QCoreApplication::exec();
    }
    if (when == "others-first")
    {
        // A splash screen or a login with a QApplication of its own, and without exec(): so no aboutToQuit.
        if (!load(library))
            return 3;
        for (int i = 0; i < 2; ++i)
        {
            QApplication other(argc, argv);
            QEventLoop loop;
            QTimer::singleShot(300, &loop, &QEventLoop::quit);
            loop.exec();
        }
    }
    if (when == "no-windows")
    {
        QCoreApplication only(argc, argv);
        if (!load(library))
            return 3;
        whenTold(&only, &QCoreApplication::quit);
        return QCoreApplication::exec();
    }

    auto *app = new QApplication(argc, argv);
    auto *label = new QLabel("hello");
    label->setObjectName("label");
    label->show();
    QPushButton quit("quit");
    QObject::connect(&quit, &QPushButton::clicked, app, &QCoreApplication::quit);
    quit.show();
    constexpr int kAgain = 7;
    QToolButton again;
    QObject::connect(&again, &QToolButton::clicked, app, [] { QCoreApplication::exit(kAgain); });
    again.show();
    QCheckBox ask("ask"); // a dialog inside of a call
    QObject::connect(
        &ask, &QCheckBox::clicked, app,
        []
        {
            QDialog dialog;
            QRadioButton quit("quit", &dialog);
            QObject::connect(&quit, &QRadioButton::clicked, qApp, &QCoreApplication::quit);
            QCommandLinkButton again("again", &dialog);
            QObject::connect(&again, &QCommandLinkButton::clicked, qApp, [] { QCoreApplication::exit(kAgain); });
            dialog.exec();
        });
    ask.show();
    if (when == "running")
        QTimer::singleShot(50, app, [&] { std::thread([&] { load(library); }).detach(); });
    if (when == "never-mind")
        load(library);

    if (how == "quit")
    {
        whenTold(app, &QCoreApplication::quit);
        const int code = QCoreApplication::exec();
        std::printf("dialogs of %s\n", QCoreApplication::testAttribute(Qt::AA_DontUseNativeDialogs) ? "Qt" : "the system");
        delete label;
        delete app;
        return code;
    }
    if (how == "again")
    {
        // As some applications take another language, or leave the login behind: the event loop runs a second time.
        whenTold(app, &QCoreApplication::quit);
        int code = QCoreApplication::exec();
        while (code == kAgain)
        {
            std::fprintf(stderr, "again\n");
            code = QCoreApplication::exec();
        }
        delete label;
        delete app;
        return code;
    }
    if (how == "exit")
    {
        whenTold(app, [] { std::exit(0); }); // below exec(), with all windows there
        return QCoreApplication::exec();
    }
    if (how == "no-exec")
    {
        // No exec(), so no aboutToQuit.
        QEventLoop loop;
        whenTold(&loop, [&] { loop.quit(); });
        loop.exec();
        delete label;
        delete app;
        return 0;
    }
    if (how == "leave")
    {
        // Neither the application nor its windows are ever deleted.
        whenTold(app, &QCoreApplication::quit);
        return QCoreApplication::exec();
    }
    return 2;
}
