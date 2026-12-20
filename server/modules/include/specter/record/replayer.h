#ifndef SPECTER_RECORD_REPLAYER_H
#define SPECTER_RECORD_REPLAYER_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QObject>
#include <QVariantMap>
/* --------------------------------- Standard ------------------------------- */
#include <functional>
#include <memory>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/record/replay.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // A QObject so a scheduled replay can be bound to its lifetime (see dispatchReplay).
    class LIB_SPECTER_API Replayer : public QObject
    {
        Q_OBJECT

    public:
        explicit Replayer(QObject *parent = nullptr);
        ~Replayer() override;

        // Virtual so tests can substitute a failing replay (see dispatchReplay).
        [[nodiscard]] virtual ReplayOutcome perform(
            QObject *object, const QString &action, const QVariantMap &args) const;

        // Who knows the objects by their ids: dragDrop names its target that way.
        using FindObject = std::function<QObject *(const QString &id)>;
        void setFindObject(FindObject find) { m_find = std::move(find); }

    private:
        [[nodiscard]] ReplayOutcome dragDrop(QWidget *source, const QVariantMap &args) const;

        std::unique_ptr<ReplayRegistry> m_registry;
        FindObject m_find;
    };

    using ReplayCallback = std::function<void(const ReplayOutcome &)>;

    // How long a replay may run inside a nested event loop before it is acknowledged
    // as started (see dispatchReplay).
    inline constexpr int kReplayAckWatchdogMs = 300;

    // Replays an action requested over RPC and reports the result through `done`, at
    // most once. Call on the GUI thread; `done` is also called there.
    //
    // A null `object` fails at once with "object not found". Otherwise the replay is
    // scheduled for the next event-loop turn (so the caller, e.g. the gRPC poll timer,
    // has returned) and `done` receives its real outcome when it returns. If the action
    // enters a nested event loop instead (a modal dialog, QMenu::exec) and is still
    // running after `watchdogMs`, `done` receives ok ("started") from inside that loop,
    // so the caller can go on, for example to close the dialog; a failure reported
    // after that point is only logged. A drag runs in such a loop, too: there the time counts from the drop.
    //
    // An exception thrown by the replay is caught and reported as a failure.
    //
    // If the object is destroyed before the replay runs, `done` receives a failure. If
    // the replayer is destroyed first (module teardown), the replay is dropped and
    // `done` is never called.
    LIB_SPECTER_API void dispatchReplay(
        const Replayer &replayer, QObject *object, const QString &action,
        const QVariantMap &args, ReplayCallback done,
        int watchdogMs = kReplayAckWatchdogMs);

} // namespace specter

#endif // SPECTER_RECORD_REPLAYER_H
