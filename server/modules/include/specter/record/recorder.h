#ifndef SPECTER_RECORD_RECORDER_H
#define SPECTER_RECORD_RECORDER_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QList>
#include <QObject>
#include <QPointer>
#include <QTimer>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <atomic>
#include <functional>
#include <memory>
#include <optional>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/record/bus.h"
#include "specter/record/hidden_fields.h"
#include "specter/record/raw.h"
#include "specter/record/resolver.h"
#include "specter/record/translator.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    class Searcher;

    // Records what the user does to the GUI, the way Squish does: the source is the
    // spontaneous input event (mouse, key, wheel, input method, window-system close
    // and state change) seen by an application-wide event filter, never a widget
    // signal. Events sent by the application (sendEvent/postEvent) and replayed ones
    // are dropped. An input gesture becomes at most one semantic action, derived by an
    // ActionTranslator from the widget state before and after it, or raw input.
    class LIB_SPECTER_API EventRecorder : public QObject
    {
        Q_OBJECT

    public:
        struct Options
        {
            bool recordRaw = true;
            int mouseMoveSampleMs = 30;
            // Stop the recording if no event consumer (ListenEvents) attaches within
            // this many ms of start(), e.g. the client crashed. 0 disables it.
            int listenGraceMs = 15000;
            // Hard bound on queued events (see EventBus): reaching it stops the
            // recording with an `error` event.
            int maxQueuedEvents = 100000;
        };

    public:
        explicit EventRecorder(const Searcher &searcher, QObject *parent = nullptr);
        ~EventRecorder() override;

        void setOptions(const Options &options);
        [[nodiscard]] bool isRecording() const;
        [[nodiscard]] EventBus &bus();

        // Bumped by every start() that begins a recording; 0 until the first one.
        [[nodiscard]] quint64 sessionId() const;
        // Event consumers (ListenEvents streams): claiming makes the caller the only
        // current consumer and supersedes the previous one.
        [[nodiscard]] quint64 claimConsumer();
        [[nodiscard]] quint64 consumerId() const;

        // Thread-safe wrappers; run start()/stop() on the recorder's (GUI) thread.
        // requestStart() while already recording keeps the running session and its
        // options unchanged.
        void requestStart(const Options &options);
        void requestStop();
        void requestStopAsync();
        // Stops only if recording session `session` is still the current one.
        void requestStopAsync(quint64 session);

        bool eventFilter(QObject *object, QEvent *event) override;

        // Closes the gestures in progress, reads the state they await and queues every
        // action recorded so far (also done by stop()).
        void flush();

    public Q_SLOTS:
        void start();
        void stop();

    Q_SIGNALS:
        // A consumer should look again (RecordingConsumer::next): an event was queued, the recording started or stopped,
        // or another consumer came. So nobody has to ask every now and then.
        void consumerShouldLook();

    private:
        // An action or raw event on its way to the bus.
        struct Out
        {
            RecordedEvent event;
            QPointer<QObject> target;
            bool coalesce = false;
            bool provisional = false;
        };

        // One gesture (or one instantaneous event) in recording order. Events leave the
        // queue in ordinal order, once every earlier slot is done.
        struct Slot
        {
            enum class State
            {
                Open,     // the gesture is still going on
                Deferred, // its after-state is read once the input event is processed
                Done
            };

            Gesture gesture;
            State state = State::Open;
            ActionTranslator *translator = nullptr;
            QList<RecordedEvent> raws;                 // raw input of the open gesture
            QList<Out> out;                            // what to queue once Done
            std::function<QList<Action>()> work;       // translator work after the gesture
            std::shared_ptr<Slot> view;                // the same press in the view whose scene the widget lies in
            bool rawPending = false;                   // raw input decided after processing
            bool claimed = false;                      // explained by another event
            bool aged = false;                         // waited one event loop turn
        };
        using SlotPtr = std::shared_ptr<Slot>;

        [[nodiscard]] static QWidget *ownerOf(QWidget *widget);
        void handle(QObject *object, QEvent *event);
        void handleShortcut(QObject *object, QEvent *event);
        void handleMouse(QWidget *owner, QWidget *receiver, QEvent *event);
        void handleKey(QWidget *owner, QWidget *receiver, QEvent *event);
        void handleWheel(QWidget *owner, QWidget *receiver, QEvent *event);
        void handleInputMethod(QWidget *owner, QWidget *receiver, QEvent *event);
        void handleContextMenu(QWidget *owner, QEvent *event);
        void handleDrop(QWidget *owner, QWidget *receiver, QEvent *event);
        void recordKeySequence(QObject *shortcut, QEvent *event);
        void handleWindow(QWidget *owner, QWidget *receiver, QEvent *event);

        void recordWritten(QWidget *owner, QWidget *receiver, const QString &text);
        void noteMouseOver(QWidget *widget, const QPoint &at);
        void noteShown(QWidget *widget);
        void recordTheWayTo(QWidget *widget);

        SlotPtr beginGesture(Gesture::Kind kind, QWidget *owner, QWidget *receiver);
        void translateBegin(const SlotPtr &slot, QEvent *event);
        void finishSlot(const SlotPtr &slot, QEvent *closing, bool mayDefer);
        void finishView(const SlotPtr &slot, QEvent *closing);
        void apply(const SlotPtr &slot, Outcome outcome, bool mayDefer);
        void settleRaw(const SlotPtr &slot, bool mayDefer);
        void releaseRaws(const SlotPtr &slot);
        [[nodiscard]] static bool isFocusClick(const SlotPtr &slot);
        void resolveSlot(const SlotPtr &slot);
        void resolveDeferred();
        void closeStale(int level);
        void claim(const SlotPtr &slot);
        void rawProcess(const SlotPtr &slot, QWidget *owner, QEvent *event);
        void queueInstant(QWidget *owner, const QList<Action> &actions);
        void queueRaw(RecordedEvent event);
        [[nodiscard]] QList<Out> toOut(const SlotPtr &slot, const QList<Action> &actions) const;

        void scheduleResolve(int delayMs);
        void resolvePending();
        void pump();
        void emitOut(Out out);
        void releaseHeld();
        [[nodiscard]] bool makesNeedless(const Out &next) const;
        void releaseProvisional();
        void pushError(const QString &message);
        void pushToBus(RecordedEvent event);

    private:
        ObjectRefResolver m_resolver;
        EventBus m_bus;
        std::unique_ptr<TranslatorRegistry> m_translators;
        std::unique_ptr<RawFallback> m_raw;
        HiddenFields m_hidden;
        Options m_options;
        std::atomic<bool> m_recording{false};
        std::atomic<quint64> m_session{0};
        std::atomic<quint64> m_consumer{0};
        bool m_overflowStopRequested = false;

        QList<SlotPtr> m_slots;
        SlotPtr m_mouse; // the mouse gesture between press and release
        SlotPtr m_key;   // the key gesture between press and release
        std::optional<quint64> m_override; // the key that began as QEvent::ShortcutOverride
        quint64 m_next_ordinal = 1;
        bool m_resolveScheduled = false;
        bool m_retryScheduled = false;

        // The mouse was moved over this widget in this turn of the event loop, with no button down.
        QPointer<QWidget> m_under_mouse;
        QPoint m_mouse_at; // on the screen
        bool m_forgets_mouse = false;
        // Widgets that came up because of that, and where the mouse was.
        struct Revealed
        {
            QPointer<QWidget> widget;
            QPointer<QWidget> by;
            QPoint at; // in `by`
        };
        QList<Revealed> m_revealed;
        QPointer<QWidget> m_opened; // the menu whose opening was recorded, as a widget inside it is used

        // The last coalescible action, held back until something else is recorded.
        std::optional<Out> m_held;
        // Steps that are only worth something when the next one depends on them, until that is there.
        QList<Out> m_provisional;
        QTimer *m_holdTimer = nullptr;
        QList<QMetaObject::Connection> m_connections;
    };

    using Recorder = EventRecorder;

} // namespace specter

#endif // SPECTER_RECORD_RECORDER_H
