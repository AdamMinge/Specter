/* ----------------------------------- Local -------------------------------- */
#include "specter/record/replayer.h"

#include "specter/input/window.h"
#include "specter/log/log.h"
#include "specter/record/raw.h"
#include "specter/record/replay_tools.h"
#include "specter/search/searcher.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractItemView>
#include <QAction>
#include <QCoreApplication>
#include <QElapsedTimer>
#include <QMenu>
#include <QMenuBar>
#include <QPointer>
#include <QTimer>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <exception>
#include <memory>
/* -------------------------------------------------------------------------- */

namespace specter
{

    Replayer::Replayer(QObject *parent)
        : QObject(parent), m_registry(ReplayRegistry::createDefault())
    {
        // Deferred replays are queued to this object, so it must live on the GUI thread.
        if (auto *app = QCoreApplication::instance(); app && !parent && thread() != app->thread())
            moveToThread(app->thread());
    }

    Replayer::~Replayer() = default;

    ReplayOutcome Replayer::perform(
        QObject *object, const QString &action, const QVariantMap &args) const
    {
        replay::countPerformed();
        if (auto *entry = qobject_cast<QAction *>(object))
        {
            if (action != actions::Trigger)
                return ReplayOutcome::fail(QStringLiteral("QAction only supports 'trigger'"));
            const bool is_done = args.contains("checked") && entry->isCheckable()
                                 && entry->isChecked() == args.value("checked").toBool();
            return is_done ? ReplayOutcome::ok() : replay::trigger(entry);
        }

        auto *widget = qobject_cast<QWidget *>(object);
        if (!widget)
            return ReplayOutcome::fail(QStringLiteral("object is not a widget"));
        // The entries of a menu can be used while it is closed, or shown by the desktop instead of the window.
        const bool closedMenu = action == actions::SelectItem && !widget->isVisible()
                                && (qobject_cast<QMenu *>(widget) || qobject_cast<QMenuBar *>(widget));
        if (const QString why = closedMenu ? QString() : input::obstacle(widget); !why.isEmpty())
            return ReplayOutcome::fail(why);
        QPointer<QWidget> guard(widget);
        replay::closeOtherPopups(widget);
        if (!guard)
            return ReplayOutcome::fail(QStringLiteral("the widget went away with its popup"));

        if (action == actions::DragDrop)
            return dragDrop(widget, args);
        for (auto *handler : m_registry->handlersFor(widget))
            if (auto outcome = handler->replay(widget, action, args); outcome.handled)
                return outcome;
        if (auto outcome = RawFallback::replay(widget, action, args); outcome.handled)
            return outcome;
        return ReplayOutcome::fail(QStringLiteral("action '%1' is not supported by %2")
                                       .arg(action, QString::fromLatin1(widget->metaObject()->className())));
    }

    ReplayOutcome Replayer::dragDrop(QWidget *source, const QVariantMap &args) const
    {
        const QString id = args.value("target").toString();
        if (id.isEmpty())
            return ReplayOutcome::fail(QStringLiteral("dragDrop needs a target: the id of the object to drop on"));
        auto *object = m_find ? m_find(id) : nullptr;
        if (!object)
            return ReplayOutcome::fail(QStringLiteral("target not found"));
        auto *target = qobject_cast<QWidget *>(object);
        if (!target)
            return ReplayOutcome::fail(QStringLiteral("target is not a widget"));
        if (const QString why = input::obstacle(target); !why.isEmpty())
            return ReplayOutcome::fail(QStringLiteral("target: %1").arg(why));
        return replay::dragDrop(source, target, args);
    }

    namespace
    {
        // The reply of one dispatchReplay() call: whichever of "the action returned" and
        // "the watchdog fired" comes first sends it, the other finds it already sent.
        struct PendingReply
        {
            ReplayCallback done;

            bool send(const ReplayOutcome &outcome)
            {
                if (!done)
                    return false;
                const auto callback = std::move(done);
                done = nullptr;
                callback(outcome);
                return true;
            }
        };

        // How long a window gets to become the active one. Windows does not let it while the person works in another
        // program, and without a window manager nobody makes it active.
        constexpr int kActivateMs = 300;
        constexpr int kAgainMs = 5;

        // Whether the action can be performed now. Popups in the way are closed first: what waits for one of them
        // (QMenu::exec()) goes on once the event loop has turned.
        bool isReady(QObject *object, const QElapsedTimer &since)
        {
            // What cannot be used now leaves everything as it is: the client asks again.
            if (const auto *widget = qobject_cast<const QWidget *>(object);
                widget && !input::obstacle(widget).isEmpty())
                return true;
            QPointer<QObject> guard(object);
            if (replay::closeOtherPopups(object))
                return false;
            auto *window = guard ? replay::windowFor(object) : nullptr;
            if (!window || !window->isVisible() || !input::obstacle(window).isEmpty() || input::activate(window))
                return true; // perform() says what is in the way
            if (since.elapsed() < kActivateMs)
                return false;
            input::pretendActive(window);
            return true;
        }

        struct Request
        {
            const Replayer *replayer = nullptr;
            QPointer<QObject> object;
            QString action;
            QVariantMap args;
            int watchdogMs = 0;
            PendingReply reply;
            QElapsedTimer since;
        };

        void perform(const std::shared_ptr<Request> &request)
        {
            // Only fires inside a nested event loop entered by the action (modal dialog,
            // QMenu::exec): the action has started, the caller may go on.
            QTimer watchdog;
            watchdog.setSingleShot(true);
            QObject::connect(&watchdog, &QTimer::timeout, [request, &watchdog] {
                if (replay::isDragging())
                    watchdog.start();
                else
                    request->reply.send(ReplayOutcome::ok());
            });
            watchdog.start(request->watchdogMs);

            const auto outcome = request->replayer->perform(request->object, request->action, request->args);
            watchdog.stop();
            if (!request->reply.send(outcome) && !outcome.error.isEmpty())
                qCWarning(log::lcRecord, "replay of '%s' failed after it was acknowledged: %s",
                          qUtf8Printable(request->action), qUtf8Printable(outcome.error));
        }

        void attempt(const std::shared_ptr<Request> &request)
        {
            QString error;
            // Never leave the caller waiting for its deadline: a throwing handler (or a
            // std::bad_alloc) becomes a failure. Exceptions must not cross the Qt event
            // loop either, so nothing propagates out of this timer slot.
            try
            {
                if (request->object && !isReady(request->object, request->since))
                {
                    QTimer::singleShot(kAgainMs, request->replayer, [request] { attempt(request); });
                    return;
                }
                if (request->object)
                    return perform(request);
                error = QStringLiteral("object was destroyed before the replay ran");
            }
            catch (const std::exception &e)
            {
                error = QStringLiteral("replay threw an exception: %1").arg(QString::fromUtf8(e.what()));
            }
            catch (...)
            {
                error = QStringLiteral("replay threw an exception");
            }
            if (!request->reply.send(ReplayOutcome::fail(error)))
                qCWarning(log::lcRecord, "replay of '%s' failed after it was acknowledged: %s",
                          qUtf8Printable(request->action), qUtf8Printable(error));
        }
    } // namespace

    void dispatchReplay(
        const Replayer &replayer, QObject *object, const QString &action,
        const QVariantMap &args, ReplayCallback done, int watchdogMs)
    {
        if (!object)
        {
            done(ReplayOutcome::fail(QStringLiteral("object not found")));
            return;
        }

        auto request = std::make_shared<Request>();
        request->replayer = &replayer;
        request->object = object;
        request->action = action;
        request->args = args;
        request->watchdogMs = watchdogMs;
        request->reply.done = std::move(done);
        request->since.start();
        // Scheduled, so the caller returns first: a Qt timer does not fire again while its
        // own slot is still running, so a nested event loop entered from inside it would
        // stop a server that polls. Bound to the replayer (dropped without a reply if it is
        // destroyed first); the object can go away independently, hence the guard.
        QTimer::singleShot(0, &replayer, [request] { attempt(request); });
    }

} // namespace specter
