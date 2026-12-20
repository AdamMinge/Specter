#ifndef SPECTER_RECORD_RAW_H
#define SPECTER_RECORD_RAW_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QElapsedTimer>
#include <QHash>
#include <QEvent>
#include <QKeyEvent>
#include <QPoint>
#include <QPointer>
#include <QSet>
#include <QString>
#include <QVariantMap>
#include <QWidget>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/record/event.h"
#include "specter/record/replay.h"
/* --------------------------------- Standard ------------------------------- */
#include <functional>
/* -------------------------------------------------------------------------- */

namespace specter
{

    // Receives a raw event: the object it happened on, the action and its arguments.
    using RawSink = std::function<void(QWidget *, const QString &, const QVariantMap &)>;

    // Records raw mouse/key input on widgets no translator produced an action for,
    // and replays it.
    class LIB_SPECTER_API RawFallback
    {
    public:
        RawFallback();

        void setSampleMs(int ms);
        void reset();
        // `claimed`: a translator produced an action for the gesture this event belongs to.
        void process(QWidget *owner, QEvent *event, bool claimed, const RawSink &sink);
        // A key whose press was not (or is no longer) recorded as raw input: its release
        // is not either.
        void forgetKey(int key);

        // Qt re-delivers an ignored input or context menu event to each ancestor (and runs
        // app event filters each time). Returns true for such a re-delivery of an event
        // already seen. Must be called once per input/ContextMenu event (injected ones too,
        // so copies of a replayed event are recognised), before process(); the caller skips
        // propagated copies.
        [[nodiscard]] bool isPropagatedCopy(QWidget *receiver, QEvent *event);

        [[nodiscard]] static ReplayOutcome replay(
            QWidget *w, const QString &action, const QVariantMap &args);

        // Keys never recorded on their own (Shift, Ctrl, lock keys, ...): they are
        // carried by the `modifiers` of the next recorded key or mouse event.
        [[nodiscard]] static bool isModifierKey(int key);
        // The arguments of a recorded keyPress/keyRelease: key, modifiers, text.
        [[nodiscard]] static QVariantMap keyArgs(const QKeyEvent *event);

    private:
        int m_sampleMs = 30;
        QPointer<QWidget> m_active;
        QPoint m_origin; // of `m_active` on the screen, when the mouse was pressed in it
        QSet<int> m_pressed;
        QElapsedTimer m_lastMove;
        bool m_haveMove = false;
        // Qt re-delivers an ignored input event to each ancestor; only the first is recorded.
        // Kept per event loop level: a slot run by the event may enter a nested loop
        // (modal dialog) whose events must not hide the outer event's later re-delivery.
        struct Seen
        {
            QPointer<QWidget> receiver;
            QEvent::Type type = QEvent::None;
            quint64 timestamp = 0;
            // Qt's QContextMenuEvent copies carry no timestamp; matched by global position.
            QPoint globalPos;
        };
        QHash<int, Seen> m_seen;
    };

} // namespace specter

#endif // SPECTER_RECORD_RAW_H
