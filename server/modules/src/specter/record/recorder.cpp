/* ----------------------------------- Local -------------------------------- */
#include "specter/record/recorder.h"

#include "specter/input/injected.h"
#include "specter/input/window.h"
#include "specter/log/log.h"
#include "specter/record/loop.h"
#include "specter/record/replay_tools.h"
#include "specter/search/items.h"
#include "specter/search/searcher.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractButton>
#include <QAbstractItemView>
#include <QAbstractScrollArea>
#include <QAbstractSpinBox>
#include <QAction>
#include <QApplication>
#include <QCalendarWidget>
#include <QButtonGroup>
#include <QCheckBox>
#include <QComboBox>
#include <QContextMenuEvent>
#include <QCoreApplication>
#include <QDropEvent>
#include <QGraphicsProxyWidget>
#include <QGraphicsScene>
#include <QGraphicsView>
#include <QGroupBox>
#include <QKeyEvent>
#include <QMenu>
#include <QMenuBar>
#include <QMouseEvent>
#include <QPushButton>
#include <QShortcut>
#include <QShortcutEvent>
#include <QSplitter>
#include <QTabBar>
#include <QThread>
#include <QToolBox>
#include <QToolButton>
#include <QWheelEvent>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
#include <exception>
#include <typeinfo>
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // How long typed text is held back, waiting for more of it, before it is queued
        // anyway (it is also queued when the focus moves or anything else is recorded).
        constexpr int kHoldMs = 700;
        // How often a gesture that finished inside a nested event loop is looked at again.
        constexpr int kRetryMs = 20;

        QPoint globalPoint(const QMouseEvent *e) { return e->globalPosition().toPoint(); }

        // Shows something and leaves the mouse to what lies below it.
        bool onlyShows(const QWidget *widget)
        {
            const QByteArray name = widget->metaObject()->className();
            return name == "QLabel" || name == "QProgressBar" || name == "QWidget" || name == "QFrame";
        }

        // Whether `widget` lies in the scene that `view` shows (QGraphicsProxyWidget).
        bool isInScene(const QWidget *widget, const QWidget *view)
        {
            const auto *proxy = widget->window()->graphicsProxyWidget();
            const auto *shown = qobject_cast<const QGraphicsView *>(view);
            return proxy && shown && proxy->scene() && proxy->scene() == shown->scene();
        }

        // Keys come to the view. This is the widget in its scene that they go on to, or null.
        QWidget *focusedInScene(const QWidget *view)
        {
            const auto *shown = qobject_cast<const QGraphicsView *>(view);
            auto *item = shown && shown->scene() ? shown->scene()->focusItem() : nullptr;
            const auto *proxy = qgraphicsitem_cast<QGraphicsProxyWidget *>(item);
            return proxy && proxy->widget() ? proxy->widget()->focusWidget() : nullptr;
        }

        // The view whose item the input in `widget` is about: it belongs to a cell's editor, or to something in a cell
        // that only shows. A button or a check box in a cell is a widget of its own.
        QWidget *viewOfCell(QWidget *widget)
        {
            bool shows = true;
            for (QWidget *cell = widget; cell && !cell->isWindow(); cell = cell->parentWidget())
            {
                shows = shows && onlyShows(cell);
                auto *viewport = cell->parentWidget();
                auto *view = viewport ? qobject_cast<QAbstractItemView *>(viewport->parentWidget()) : nullptr;
                if (view && view->viewport() == viewport)
                    return shows || isCellEditor(view, cell) ? view : nullptr;
            }
            return nullptr;
        }

        // Who gets the mouse on a widget that is disabled: Qt passes it on to what lies around, but a button keeps it.
        QWidget *takerOf(QWidget *disabled)
        {
            for (QWidget *widget = disabled; widget; widget = widget->isWindow() ? nullptr : widget->parentWidget())
            {
                if (widget->isEnabled())
                    return widget;
                if (qobject_cast<QAbstractButton *>(widget))
                    return nullptr;
            }
            return nullptr;
        }

        // Whether the application may have written this class itself, and with it what a press on the widget does.
        bool isOfTheApplication(const QWidget *widget)
        {
            const QByteArray name = widget->metaObject()->className();
            return !name.startsWith('Q') || !QByteArray(typeid(*widget).name()).endsWith(name);
        }

        // The field that a popup belongs to: completions and calendars change its text and its date.
        QWidget *fieldOfPopup(const QWidget *widget)
        {
            const QWidget *popup = widget->window();
            if (popup->windowType() != Qt::Popup || qobject_cast<const QMenu *>(popup))
                return nullptr;
            if (auto *field = popup->focusProxy(); field && field->window() != popup)
                return field;
            return popup->inherits("QCalendarPopup") ? popup->parentWidget() : nullptr;
        }
    } // namespace

    EventRecorder::EventRecorder(const Searcher &searcher, QObject *parent)
        : QObject(parent), m_resolver(searcher),
          m_translators(TranslatorRegistry::createDefault()),
          m_raw(std::make_unique<RawFallback>()), m_holdTimer(new QTimer(this))
    {
        m_holdTimer->setSingleShot(true);
        m_holdTimer->setInterval(kHoldMs);
        connect(m_holdTimer, &QTimer::timeout, this, &EventRecorder::releaseHeld);
        // The timer is parented so moveToThread() takes it along.
        if (auto *app = QCoreApplication::instance(); app && thread() != app->thread())
            moveToThread(app->thread());
    }

    EventRecorder::~EventRecorder() { stop(); }

    void EventRecorder::setOptions(const Options &options)
    {
        m_options = options;
        m_raw->setSampleMs(options.mouseMoveSampleMs);
        m_bus.setLimit(qMax(1, options.maxQueuedEvents));
    }

    bool EventRecorder::isRecording() const { return m_recording; }

    EventBus &EventRecorder::bus() { return m_bus; }

    quint64 EventRecorder::sessionId() const { return m_session; }

    quint64 EventRecorder::claimConsumer()
    {
        const quint64 consumer = ++m_consumer;
        Q_EMIT consumerShouldLook();
        return consumer;
    }

    quint64 EventRecorder::consumerId() const { return m_consumer; }

    void EventRecorder::start()
    {
        if (m_recording)
            return; // idempotent: no double filter / events
        m_bus.restart();
        m_raw->reset();
        m_hidden.start();
        for (auto *t : m_translators->all())
            t->reset();
        m_slots.clear();
        m_mouse.reset();
        m_key.reset();
        m_override.reset();
        m_held.reset();
        m_provisional.clear();
        m_revealed.clear();
        m_opened.clear();
        m_overflowStopRequested = false;
        ++m_session;
        m_recording = true;
        QCoreApplication::instance()->installEventFilter(this);
        Q_EMIT consumerShouldLook(); // one of the last session
        if (auto *app = qobject_cast<QApplication *>(QCoreApplication::instance()))
            m_connections << connect(app, &QApplication::focusChanged, this, [this](QWidget *old) {
                if (!m_recording)
                    return;
                // What was typed into a field is read before the application tidies it up (editingFinished). Any
                // other gesture may be in the middle of its work: a tool box hides the page with the focus before it
                // turns to the new one.
                if (QWidget *field = old ? ownerOf(old) : nullptr;
                    input::isTextField(field) || qobject_cast<QAbstractSpinBox *>(field))
                    for (const auto &slot : QList<SlotPtr>(m_slots))
                        if (slot->state == Slot::State::Deferred && slot->gesture.kind != Gesture::Kind::Mouse
                            && slot->gesture.owner == field)
                            resolveSlot(slot);
                pump();
                if (m_slots.isEmpty())
                    releaseHeld();
            });

        // A client that crashed between Start and ListenEvents would otherwise leave the
        // recording (and its queue) running forever.
        if (m_options.listenGraceMs > 0)
        {
            QTimer::singleShot(
                m_options.listenGraceMs, this,
                [this, session = quint64(m_session), consumer = quint64(m_consumer),
                 graceMs = m_options.listenGraceMs] {
                    if (!m_recording || m_session != session || m_consumer != consumer)
                        return;
                    qCWarning(log::lcRecord,
                              "no event listener attached within %d ms of start; "
                              "stopping the recording",
                              graceMs);
                    stop();
                });
        }
    }

    void EventRecorder::stop()
    {
        if (!m_recording)
            return;
        flush();
        m_recording = false;
        if (auto *app = QCoreApplication::instance())
            app->removeEventFilter(this);
        for (const auto &c : std::as_const(m_connections))
            QObject::disconnect(c);
        m_connections.clear();
        for (auto *t : m_translators->all())
            t->reset();
        m_slots.clear();
        m_mouse.reset();
        m_key.reset();
        m_override.reset();
        m_raw->reset();
        Q_EMIT consumerShouldLook();
    }

    void EventRecorder::requestStart(const Options &options)
    {
        QMetaObject::invokeMethod(
            this,
            [this, options] {
                if (m_recording)
                    return; // keep the running session's options
                setOptions(options);
                start();
            },
            QThread::currentThread() == thread() ? Qt::DirectConnection
                                                 : Qt::BlockingQueuedConnection);
    }

    void EventRecorder::requestStop()
    {
        QMetaObject::invokeMethod(
            this, &EventRecorder::stop,
            QThread::currentThread() == thread() ? Qt::DirectConnection
                                                 : Qt::BlockingQueuedConnection);
    }

    void EventRecorder::requestStopAsync()
    {
        QMetaObject::invokeMethod(this, &EventRecorder::stop, Qt::QueuedConnection);
    }

    void EventRecorder::requestStopAsync(quint64 session)
    {
        QMetaObject::invokeMethod(
            this,
            [this, session] {
                if (m_session == session)
                    stop();
            },
            Qt::QueuedConnection);
    }

    void EventRecorder::flush()
    {
        if (!m_recording)
            return;
        try
        {
            for (const auto &slot : QList<SlotPtr>(m_slots))
                if (slot->state == Slot::State::Open)
                    finishSlot(slot, nullptr, false);
            m_mouse.reset();
            m_key.reset();
            for (const auto &slot : QList<SlotPtr>(m_slots))
                if (slot->state == Slot::State::Deferred)
                    resolveSlot(slot);
            pump();
            releaseHeld();
            // Where the cursor is at the end is of use to nobody. A click may have done something.
            if (!m_provisional.isEmpty() && m_provisional.first().event.raw)
                releaseProvisional();
            m_provisional.clear();
        }
        catch (const std::exception &e)
        {
            pushError(QString::fromUtf8(e.what()));
        }
    }

    /* --------------------------------- events ------------------------------- */

    bool EventRecorder::eventFilter(QObject *object, QEvent *event)
    {
        if (!m_recording)
            return false;
        try
        {
            handle(object, event);
            pump();
        }
        catch (const std::exception &e)
        {
            pushError(QString::fromUtf8(e.what()));
        }
        catch (...)
        {
            pushError(QStringLiteral("unknown error in recorder"));
        }
        return false; // never consume
    }

    QWidget *EventRecorder::ownerOf(QWidget *widget)
    {
        QWidget *w = widget;
        for (;;)
        {
            if (auto *field = fieldOfPopup(w))
            {
                w = field;
                continue;
            }
            if (auto *view = viewOfCell(w))
            {
                w = view;
                continue;
            }
            QWidget *parent = w->parentWidget();
            if (!parent)
                return w;
            const QByteArray cls = w->metaObject()->className();
            const QByteArray pcls = parent->metaObject()->className();

            if (auto *area = qobject_cast<QAbstractScrollArea *>(parent);
                area && area->viewport() == w)
            {
                w = parent;
                continue;
            }
            if (qobject_cast<QAbstractSpinBox *>(parent) || qobject_cast<QComboBox *>(parent)
                || qobject_cast<QTabBar *>(parent) || pcls == "QComboBoxPrivateContainer"
                || (qobject_cast<QCalendarWidget *>(parent) && qobject_cast<QAbstractItemView *>(w)))
            {
                w = parent;
                continue;
            }
            if ((cls == "QToolBoxButton" && qobject_cast<QToolBox *>(parent))
                || (cls == "QSplitterHandle" && qobject_cast<QSplitter *>(parent)))
            {
                w = parent;
                continue;
            }
            return w;
        }
    }

    void EventRecorder::handle(QObject *object, QEvent *event)
    {
        const auto type = event->type();
        // The shortcut system sends QEvent::Shortcut itself (not spontaneously), but only
        // for a key the user pressed.
        if (type == QEvent::Shortcut)
        {
            handleShortcut(object, event);
            return;
        }
        if (!object->isWidgetType())
            return;

        switch (type)
        {
        case QEvent::Show:
            m_hidden.shown(static_cast<QWidget *>(object));
            noteShown(static_cast<QWidget *>(object));
            return;
        case QEvent::Hide:
            if (object == m_opened)
                m_opened.clear();
            return;
        case QEvent::Enter:
            noteMouseOver(static_cast<QWidget *>(object),
                          static_cast<QEnterEvent *>(event)->globalPosition().toPoint());
            return;
        case QEvent::MouseButtonPress:
        case QEvent::MouseButtonRelease:
        case QEvent::MouseButtonDblClick:
        case QEvent::MouseMove:
        case QEvent::Wheel:
        case QEvent::KeyPress:
        case QEvent::KeyRelease:
        case QEvent::InputMethod:
        case QEvent::ContextMenu:
        case QEvent::Close:
        case QEvent::WindowStateChange:
        case QEvent::Drop:
            break;
        case QEvent::ShortcutOverride:
        {
            // The open list of a combo box closes on this event already, before the key press comes.
            const int key = static_cast<QKeyEvent *>(event)->key();
            if (key != Qt::Key_Return && key != Qt::Key_Enter && key != Qt::Key_F4)
                return;
            break;
        }
        default:
            return;
        }

        auto *receiver = static_cast<QWidget *>(object);
        if (QByteArray(receiver->metaObject()->className()).startsWith("specter::"))
            return;
        // Qt re-delivers an ignored input event to each ancestor, running this filter
        // again: only the first delivery is the user's gesture. Checked before the
        // injected test so untagged Qt copies of an injected event are recognised too.
        if (m_raw->isPropagatedCopy(receiver, event) || injected::isInjected(event))
            return;
        // What the application sends itself (sendEvent, postEvent) is not the user.
        if (!event->spontaneous() && type != QEvent::Drop)
            return;

        QWidget *owner = ownerOf(receiver);
        if (type == QEvent::KeyPress || type == QEvent::KeyRelease || type == QEvent::InputMethod)
            if (auto *focused = focusedInScene(owner))
            {
                receiver = focused;
                owner = ownerOf(focused);
            }
        if (type == QEvent::ShortcutOverride
            && (!qobject_cast<QComboBox *>(owner) || receiver->window() == owner->window()))
            return;
        const bool presses = type == QEvent::MouseButtonPress || type == QEvent::MouseButtonDblClick;
        if ((presses || type == QEvent::Wheel) && !owner->isEnabled())
        {
            QWidget *taker = takerOf(receiver);
            // A press on what only holds other widgets does nothing.
            if (!taker || (presses && (taker->isWindow() || !isOfTheApplication(taker))))
                return;
            owner = ownerOf(taker);
        }
        if (type == QEvent::MouseMove && static_cast<QMouseEvent *>(event)->buttons() == Qt::NoButton)
            noteMouseOver(receiver, globalPoint(static_cast<QMouseEvent *>(event)));
        else
            m_under_mouse.clear(); // what comes up now does so because of this, as the editor of a cell
        if (presses || type == QEvent::Wheel || type == QEvent::KeyPress)
            recordTheWayTo(receiver);
        switch (type)
        {
        case QEvent::MouseButtonPress:
        case QEvent::MouseButtonRelease:
        case QEvent::MouseButtonDblClick:
        case QEvent::MouseMove:
            handleMouse(owner, receiver, event);
            break;
        case QEvent::ShortcutOverride:
        case QEvent::KeyPress:
        case QEvent::KeyRelease:
            handleKey(owner, receiver, event);
            break;
        case QEvent::Drop:
            handleDrop(owner, receiver, event);
            break;
        case QEvent::Wheel:
            handleWheel(owner, receiver, event);
            break;
        case QEvent::InputMethod:
            handleInputMethod(owner, receiver, event);
            break;
        case QEvent::ContextMenu:
            handleContextMenu(owner, event);
            break;
        default:
            handleWindow(owner, receiver, event);
            break;
        }
    }

    namespace
    {
        // What Alt and its letter do to a button.
        QList<Action> shortcutOf(QAbstractButton *button)
        {
            if (!button->isEnabled())
                return {};
            if (const auto *tool = qobject_cast<QToolButton *>(button))
            {
                if (tool->menu() && tool->popupMode() == QToolButton::InstantPopup)
                    return {}; // the item chosen there is the action
                if (auto *action = tool->defaultAction())
                    return action->menu() ? QList<Action>{} : QList<Action>{triggerAction(action)};
            }
            if (const auto *push = qobject_cast<QPushButton *>(button); push && push->menu())
                return {};
            const auto *box = qobject_cast<QCheckBox *>(button);
            if (!button->isCheckable() || (box && box->isTristate()))
                return {makeAction(actions::Click, {}, button)};
            const bool stays =
                button->isChecked() && (button->autoExclusive() || (button->group() && button->group()->exclusive()));
            return {makeAction(actions::SetChecked, {{"checked", stays || !button->isChecked()}}, button)};
        }

        int tabOfShortcut(const QTabBar *bar, const QKeySequence &keys)
        {
            for (int i = 0; i < bar->count(); ++i)
                if (QKeySequence::mnemonic(bar->tabText(i)) == keys && bar->isTabEnabled(i))
                    return i;
            return -1;
        }
    } // namespace

    // Qt sends this event itself, after it found out to whom the keys belong; the key press goes nowhere then. Read
    // before the object acts on it.
    void EventRecorder::handleShortcut(QObject *object, QEvent *event)
    {
        if (injected::isInjected(event) || static_cast<QShortcutEvent *>(event)->isAmbiguous())
            return;
        resolveDeferred(); // the shortcut may change what was typed before it
        const auto keys = static_cast<QShortcutEvent *>(event)->key();
        QList<Action> recorded;
        if (auto *action = qobject_cast<QAction *>(object))
        {
            // Menus are not recorded: the item chosen in them is.
            if (action->isEnabled() && !action->menu() && !action->isSeparator())
                recorded << triggerAction(action);
        }
        else if (auto *button = qobject_cast<QAbstractButton *>(object))
            recorded = shortcutOf(button);
        else if (auto *box = qobject_cast<QGroupBox *>(object))
        {
            if (box->isCheckable())
                recorded << makeAction(actions::SetChecked, {{"checked", !box->isChecked()}}, box);
        }
        else if (auto *bar = qobject_cast<QTabBar *>(object))
        {
            if (const int tab = tabOfShortcut(bar, keys); tab >= 0 && tab != bar->currentIndex())
                recorded << chooseAction(tab, entryText(bar, tab), bar);
        }
        else if (auto *menus = qobject_cast<QMenuBar *>(object))
        {
            for (auto *entry : menus->actions())
                if (QKeySequence::mnemonic(entry->text()) == keys && entry->isEnabled() && !entry->menu())
                    recorded << triggerAction(entry);
        }
        else if (qobject_cast<QShortcut *>(object))
        {
            recordKeySequence(object, event);
            return;
        }
        if (!recorded.isEmpty())
            queueInstant(nullptr, recorded);
    }

    // A QShortcut has no name a person knows: its keys are recorded.
    void EventRecorder::recordKeySequence(QObject *shortcut, QEvent *event)
    {
        auto *widget = qobject_cast<QWidget *>(shortcut->parent());
        if (auto *focused = QApplication::focusWidget();
            focused && (!widget || focused->window() == widget->window()))
            widget = focused;
        if (!widget || !m_options.recordRaw)
            return;
        auto *owner = ownerOf(widget);
        const auto keys = static_cast<QShortcutEvent *>(event)->key();
        for (int i = 0; i < keys.count(); ++i)
            for (const auto &name : {actions::KeyPress, actions::KeyRelease})
            {
                const int key = keys[uint(i)].key();
                const auto modifiers = keys[uint(i)].keyboardModifiers();
                const QKeyEvent typed(QEvent::KeyPress, key, modifiers, input::keyText(key, modifiers));
                RecordedEvent recorded;
                recorded.action = name;
                recorded.args = RawFallback::keyArgs(&typed);
                recorded.raw = true;
                recorded.object = m_resolver.resolve(owner);
                queueRaw(std::move(recorded));
            }
    }

    void EventRecorder::handleMouse(QWidget *owner, QWidget *receiver, QEvent *event)
    {
        auto *e = static_cast<QMouseEvent *>(event);
        auto fill = [&](const SlotPtr &slot) {
            auto &g = slot->gesture;
            g.button = e->button();
            g.modifiers = e->modifiers();
            g.pos = owner->mapFromGlobal(globalPoint(e));
            g.receiverPos = e->position().toPoint();
            g.doubleClick = event->type() == QEvent::MouseButtonDblClick;
        };

        switch (event->type())
        {
        case QEvent::MouseButtonPress:
        case QEvent::MouseButtonDblClick:
        {
            // The view has the press first, then the widget in its scene: one gesture.
            SlotPtr view;
            if (m_mouse && m_mouse->state == Slot::State::Open && isInScene(owner, m_mouse->gesture.owner))
                view = std::exchange(m_mouse, nullptr);
            // A press the previous gesture's release never reached ends that gesture.
            if (m_mouse)
                finishSlot(std::exchange(m_mouse, nullptr), nullptr, false);
            auto slot = beginGesture(Gesture::Kind::Mouse, owner, receiver);
            slot->view = view;
            fill(slot);
            m_mouse = slot;
            translateBegin(slot, event);
            if (slot->state == Slot::State::Open)
                rawProcess(slot, owner, event);
            break;
        }
        case QEvent::MouseMove:
            if (m_mouse && m_mouse->state == Slot::State::Open)
                rawProcess(m_mouse, owner, event);
            break;
        default: // MouseButtonRelease
        {
            if (!m_mouse)
                break;
            auto slot = std::exchange(m_mouse, nullptr);
            // The press opened a nested event loop (a menu popup, a dialog) and the
            // release is delivered to a widget inside it: that widget's gesture, which
            // ends the press's one.
            if (slot->gesture.owner != owner && currentLoopLevel() > slot->gesture.level)
            {
                finishSlot(slot, nullptr, false);
                auto lone = beginGesture(Gesture::Kind::Mouse, owner, receiver);
                fill(lone);
                translateBegin(lone, event);
                finishSlot(lone, event, true);
                break;
            }
            if (slot->state == Slot::State::Open)
            {
                rawProcess(slot, owner, event);
                finishSlot(slot, event, true);
            }
            break;
        }
        }
    }

    void EventRecorder::handleKey(QWidget *owner, QWidget *receiver, QEvent *event)
    {
        auto *e = static_cast<QKeyEvent *>(event);
        // Bare modifiers are carried by the modifiers of the next key or mouse event.
        if (RawFallback::isModifierKey(e->key()))
            return;
        if (e->isAutoRepeat())
        {
            if (m_key && m_key->gesture.key == e->key() && event->type() == QEvent::KeyPress)
                ++m_key->gesture.repeats;
            return;
        }

        // The press of a key that began as a ShortcutOverride, which Qt also offers to one parent after the other.
        if (event->type() != QEvent::KeyRelease && m_override == e->timestamp() && m_key
            && m_key->gesture.key == e->key())
            return;
        m_override.reset();
        if (event->type() == QEvent::ShortcutOverride)
            m_override = e->timestamp();

        if (event->type() != QEvent::KeyRelease)
        {
            if (m_key)
                finishSlot(std::exchange(m_key, nullptr), nullptr, false);
            auto slot = beginGesture(Gesture::Kind::Key, owner, receiver);
            auto &g = slot->gesture;
            g.key = e->key();
            g.text = e->text();
            g.modifiers = e->modifiers();
            m_key = slot;
            translateBegin(slot, event);
            if (slot->state == Slot::State::Open && event->type() == QEvent::KeyPress)
                rawProcess(slot, owner, event);
            return;
        }

        if (m_key && m_key->gesture.key == e->key())
        {
            auto slot = std::exchange(m_key, nullptr);
            if (slot->state == Slot::State::Open)
            {
                // Tab: the release comes to the next widget, and still belongs to this key.
                QWidget *pressed = slot->gesture.owner;
                rawProcess(slot, pressed ? pressed : owner, event);
                finishSlot(slot, event, true);
            }
            return;
        }
        // The release of a key whose gesture ended earlier (raw input only).
        rawProcess(nullptr, owner, event);
    }

    void EventRecorder::handleWheel(QWidget *owner, QWidget *receiver, QEvent *event)
    {
        auto *e = static_cast<QWheelEvent *>(event);
        auto slot = beginGesture(Gesture::Kind::Wheel, owner, receiver);
        slot->gesture.modifiers = e->modifiers();
        slot->gesture.pos = owner->mapFromGlobal(e->globalPosition().toPoint());
        translateBegin(slot, event);
        if (slot->state != Slot::State::Open)
            return;
        rawProcess(slot, owner, event);
        finishSlot(slot, nullptr, true);
    }

    void EventRecorder::handleInputMethod(QWidget *owner, QWidget *receiver, QEvent *event)
    {
        if (!m_translators->translatorFor(owner))
        {
            // As the keys for such a widget are, and the event that only shows what is being chosen is nothing yet.
            if (const QString text = static_cast<QInputMethodEvent *>(event)->commitString(); !text.isEmpty())
                recordWritten(owner, receiver, text);
            return;
        }
        auto slot = beginGesture(Gesture::Kind::InputMethod, owner, receiver);
        translateBegin(slot, event);
        finishSlot(slot, nullptr, true);
    }

    void EventRecorder::recordWritten(QWidget *owner, QWidget *receiver, const QString &text)
    {
        auto slot = beginGesture(Gesture::Kind::InputMethod, owner, receiver);
        const bool secret = slot->gesture.secret;
        slot->state = Slot::State::Done;
        if (!secret && !m_options.recordRaw)
            return;
        slot->out = toOut(slot, {makeAction(actions::TypeText, textArgs(text, secret), nullptr, secret)});
        for (auto &out : slot->out)
            out.event.raw = !secret;
    }

    void EventRecorder::handleContextMenu(QWidget *owner, QEvent *event)
    {
        // The right click that asked for the menu is explained by it: not raw input.
        for (auto it = m_slots.rbegin(); it != m_slots.rend(); ++it)
        {
            const auto &slot = *it;
            const auto &g = slot->gesture;
            const bool undecided = slot->state == Slot::State::Open
                                   || (slot->state == Slot::State::Deferred && slot->rawPending);
            const bool here = g.owner == owner || (g.owner && isInScene(g.owner, owner));
            if (g.kind != Gesture::Kind::Mouse || g.button != Qt::RightButton || !here || !undecided)
                continue;
            slot->claimed = true;
            slot->raws.clear();
            if (slot->state == Slot::State::Deferred)
                resolveSlot(slot);
            break;
        }

        // pos() is receiver-relative (e.g. a scroll area's viewport): record owner-relative.
        auto *cm = static_cast<QContextMenuEvent *>(event);
        QPoint pos = owner->mapFromGlobal(cm->globalPos());
        if (cm->reason() == QContextMenuEvent::Keyboard)
        {
            // The menu key means what is selected, not where the mouse is.
            pos = owner->rect().center();
            if (auto *view = qobject_cast<QAbstractItemView *>(owner))
                if (const QRect item = view->visualRect(view->currentIndex()) & view->viewport()->rect();
                    !item.isEmpty())
                    pos = view->viewport()->mapTo(view, item.center());
        }
        queueInstant(owner, {makeAction(actions::OpenContextMenu, {{"x", pos.x()}, {"y", pos.y()}})});
    }

    // The system takes the mouse release during a drag, so the press is still open here: together they are the action.
    void EventRecorder::handleDrop(QWidget *owner, QWidget *receiver, QEvent *event)
    {
        const auto *e = static_cast<QDropEvent *>(event);
        auto *source = qobject_cast<QWidget *>(e->source()); // null: from another program
        if (!m_mouse || !source || m_mouse->state != Slot::State::Open
            || m_mouse->gesture.owner != ownerOf(source))
            return;
        auto slot = std::exchange(m_mouse, nullptr);
        auto &g = slot->gesture;

        QVariantMap args{{"x", g.pos.x()}, {"y", g.pos.y()}, {"target", m_resolver.resolve(owner).query}};
        if (const QString item = g.pre.value("args").toMap().value("item").toString(); !item.isEmpty())
            args["item"] = item;
        const QPoint at = e->position().toPoint();
        const QPoint pos = owner->mapFromGlobal(receiver->mapToGlobal(at));
        args["target_x"] = pos.x();
        args["target_y"] = pos.y();
        if (const auto *view = qobject_cast<QAbstractItemView *>(owner))
        {
            struct Access : QAbstractItemView
            {
                static bool isOnItem(const QAbstractItemView *view)
                {
                    return (view->*(&Access::dropIndicatorPosition))() == OnItem;
                }
            };
            // Between two items only the point tells where.
            if (Access::isOnItem(view))
                if (const auto path = items::uniquePath(owner, view->indexAt(at)))
                    args["target_item"] = *path;
        }
        slot->out = toOut(slot, {makeAction(actions::DragDrop, std::move(args))});
        slot->raws.clear();
        claim(slot);
        slot->state = Slot::State::Done;
    }

    void EventRecorder::handleWindow(QWidget *owner, QWidget *receiver, QEvent *event)
    {
        // Window-level events of an inner popup/child (e.g. a combo popup closing while
        // the combo is being destroyed) are not the owner's window events.
        if (owner != receiver || !receiver->isWindow())
            return;
        resolveDeferred(); // the window may go away with what was typed before
        if (event->type() == QEvent::Close)
        {
            // Only a close requested through the window system (title bar, Alt+F4): a
            // programmatic close (QDialog::accept, close()) is a side effect of an
            // action that is recorded itself.
            queueInstant(owner, {makeAction(actions::CloseWindow)});
            return;
        }
        const auto s = owner->windowState();
        const QString state = s & Qt::WindowMinimized    ? QStringLiteral("minimized")
                              : s & Qt::WindowMaximized  ? QStringLiteral("maximized")
                              : s & Qt::WindowFullScreen ? QStringLiteral("fullscreen")
                                                         : QStringLiteral("normal");
        queueInstant(owner, {makeAction(actions::SetWindowState, {{"state", state}})});
    }

    /* ---------------------- what is there only for a while ------------------ */

    void EventRecorder::noteMouseOver(QWidget *widget, const QPoint &at)
    {
        m_under_mouse = widget;
        m_mouse_at = at;
        if (std::exchange(m_forgets_mouse, true))
            return;
        // What comes up later has another reason.
        QTimer::singleShot(0, this, [this] {
            m_under_mouse.clear();
            m_forgets_mouse = false;
        });
    }

    void EventRecorder::noteShown(QWidget *widget)
    {
        if (!m_under_mouse || widget->isWindow() || widget->window() != m_under_mouse->window())
            return;
        m_revealed.removeIf([widget](const Revealed &one) { return !one.widget || one.widget == widget; });
        m_revealed.append({widget, m_under_mouse, m_under_mouse->mapFromGlobal(m_mouse_at)});
    }

    // A person moves the mouse to a row, and a button comes up there; or opens a menu that has a box for the zoom. Neither
    // is a step in itself, but without it there is nothing to use.
    void EventRecorder::recordTheWayTo(QWidget *widget)
    {
        if (auto *menu = qobject_cast<QMenu *>(widget->window()); menu && menu != widget && menu != m_opened)
        {
            m_opened = menu;
            if (const auto opening = openingOf(menu); !opening.isEmpty())
                queueInstant(nullptr, opening);
        }
        const auto holds = [widget](const Revealed &one) {
            return one.widget && (one.widget == widget || one.widget->isAncestorOf(widget));
        };
        const auto found = std::find_if(m_revealed.begin(), m_revealed.end(), holds);
        if (found == m_revealed.end())
            return;
        if (QWidget *row = found->by; row && m_options.recordRaw)
        {
            RecordedEvent move;
            move.action = actions::MouseMove;
            move.args = {{"x", found->at.x()}, {"y", found->at.y()}, {"button", replay::buttonName(Qt::NoButton)},
                         {"modifiers", QString()}};
            move.raw = true;
            move.object = m_resolver.resolve(row);
            queueRaw(std::move(move));
        }
        m_revealed.removeIf(holds); // the mouse is there now
    }

    /* -------------------------------- gestures ------------------------------ */

    EventRecorder::SlotPtr EventRecorder::beginGesture(
        Gesture::Kind kind, QWidget *owner, QWidget *receiver)
    {
        const int level = currentLoopLevel();
        closeStale(level);
        resolveDeferred();

        // Work a translator still has open (an item editor that this gesture's focus
        // change commits) is recorded before the gesture.
        for (auto *t : m_translators->all())
        {
            auto work = t->settle(owner);
            if (!work)
                continue;
            auto pending = std::make_shared<Slot>();
            pending->gesture.ordinal = m_next_ordinal++;
            pending->gesture.level = level;
            pending->state = Slot::State::Deferred;
            pending->work = std::move(work);
            m_slots << pending;
            scheduleResolve(0);
        }

        auto slot = std::make_shared<Slot>();
        auto &g = slot->gesture;
        g.kind = kind;
        g.ordinal = m_next_ordinal++;
        g.level = level;
        g.owner = owner;
        g.receiver = receiver;
        g.inPopup = receiver->window() != owner->window();
        g.secret = m_hidden.contains(receiver) || m_hidden.contains(owner);
        // Resolved now, before the application handles the event and may rename or hide it.
        g.ref = m_resolver.resolve(owner);
        slot->translator = m_translators->translatorFor(owner);
        m_slots << slot;
        return slot;
    }

    void EventRecorder::translateBegin(const SlotPtr &slot, QEvent *event)
    {
        if (!slot->translator)
            return;
        auto outcome = slot->translator->begin(slot->gesture, event);
        if (outcome.kind == Outcome::Kind::Continue || outcome.kind == Outcome::Kind::Unhandled)
            return;
        apply(slot, std::move(outcome), true);
    }

    void EventRecorder::finishSlot(const SlotPtr &slot, QEvent *closing, bool mayDefer)
    {
        if (!slot || slot->state != Slot::State::Open)
            return;
        finishView(slot, closing);
        auto outcome = slot->translator ? slot->translator->end(slot->gesture, closing)
                                        : Outcome::unhandled();
        apply(slot, std::move(outcome), mayDefer);
    }

    // When the widget in the scene makes nothing of it, the gesture was about the item, as when it is moved by a label on
    // it: the step of the view takes the place of the widget's raw input.
    void EventRecorder::finishView(const SlotPtr &slot, QEvent *closing)
    {
        const auto view = std::exchange(slot->view, nullptr);
        if (!view)
            return;
        finishSlot(view, closing, false);
        slot->raws.clear();
        for (auto &out : std::exchange(view->out, {}))
            slot->raws.append(std::move(out.event));
    }

    void EventRecorder::apply(const SlotPtr &slot, Outcome outcome, bool mayDefer)
    {
        switch (outcome.kind)
        {
        case Outcome::Kind::Ready:
            slot->out = toOut(slot, outcome.actions);
            slot->raws.clear();
            claim(slot);
            slot->state = Slot::State::Done;
            break;
        case Outcome::Kind::Deferred:
            slot->state = Slot::State::Deferred;
            if (mayDefer)
                scheduleResolve(0);
            else
                resolveSlot(slot);
            break;
        default:
            settleRaw(slot, mayDefer);
            break;
        }
    }

    void EventRecorder::settleRaw(const SlotPtr &slot, bool mayDefer)
    {
        // A right click may turn out to ask for a context menu, which arrives with (or
        // right after) the release: decide once the event is processed.
        if (mayDefer && slot->gesture.kind == Gesture::Kind::Mouse
            && slot->gesture.button == Qt::RightButton)
        {
            slot->rawPending = true;
            slot->state = Slot::State::Deferred;
            scheduleResolve(0);
            return;
        }
        releaseRaws(slot);
        slot->state = Slot::State::Done;
    }

    // A click into a field says where the typing goes. That is told by what is typed, too.
    bool EventRecorder::isFocusClick(const SlotPtr &slot)
    {
        const auto &g = slot->gesture;
        const auto &raws = slot->raws;
        if (g.kind != Gesture::Kind::Mouse || g.button != Qt::LeftButton || g.modifiers || g.doubleClick || raws.size() < 2
            || !(input::isTextField(g.owner) || qobject_cast<QAbstractSpinBox *>(g.owner)))
            return false;
        // Drawn over the text it selects some of it.
        const auto &first = raws.first().args;
        return std::all_of(raws.begin(), raws.end(), [&first](const RecordedEvent &raw) {
            return raw.raw && qAbs(raw.args.value("x").toInt() - first.value("x").toInt()) <= 3
                   && qAbs(raw.args.value("y").toInt() - first.value("y").toInt()) <= 3;
        });
    }

    void EventRecorder::releaseRaws(const SlotPtr &slot)
    {
        const auto &g = slot->gesture;
        if (!slot->claimed)
        {
            const bool gives_focus = isFocusClick(slot);
            for (auto &raw : slot->raws)
            {
                if (g.repeats > 0 && raw.action == actions::KeyPress)
                    raw.args["times"] = qMin(g.repeats + 1, replay::kMostTimes);
                slot->out.append({std::move(raw), g.owner.data(), false, gives_focus});
            }
            // That something was typed, but not what.
            if (g.secret && isPrintableKey(g))
                slot->out = toOut(slot, {makeAction(actions::TypeText, textArgs({}, true), nullptr, true)});
        }
        slot->raws.clear();
    }

    void EventRecorder::resolveSlot(const SlotPtr &slot)
    {
        if (slot->state != Slot::State::Deferred)
            return;
        try
        {
            if (slot->work)
            {
                slot->out = toOut(slot, slot->work());
            }
            else if (slot->rawPending)
            {
                releaseRaws(slot);
            }
            else
            {
                std::optional<QList<Action>> actions;
                if (slot->translator)
                    actions = slot->translator->resolve(slot->gesture);
                if (actions)
                {
                    slot->out = toOut(slot, *actions);
                    slot->raws.clear();
                    claim(slot);
                }
                else
                {
                    releaseRaws(slot);
                }
            }
        }
        catch (const std::exception &e)
        {
            Out error;
            error.event.action = actions::Error;
            error.event.args.insert("message", QString::fromUtf8(e.what()));
            slot->out = {error};
        }
        slot->state = Slot::State::Done;
    }

    void EventRecorder::resolveDeferred()
    {
        // The state now is the state after every gesture that ended before this one
        // starts, even when the input events arrive faster than the event loop turns.
        for (const auto &slot : QList<SlotPtr>(m_slots))
            if (slot->state == Slot::State::Deferred)
                resolveSlot(slot);
    }

    // A press or key whose release will not come (it was taken by a nested loop such as
    // a drag) must not hold back everything recorded after it.
    void EventRecorder::closeStale(int level)
    {
        for (auto *gesture : {&m_mouse, &m_key})
        {
            if (*gesture && (*gesture)->gesture.level < level
                && (*gesture)->state == Slot::State::Open)
                finishSlot(std::exchange(*gesture, nullptr), nullptr, false);
        }
    }

    void EventRecorder::claim(const SlotPtr &slot)
    {
        // The release of a key explained by an action is not raw input either.
        if (slot->gesture.kind == Gesture::Kind::Key)
            m_raw->forgetKey(slot->gesture.key);
        // Nor is the same press in the view around it.
        if (const auto view = std::exchange(slot->view, nullptr))
        {
            view->raws.clear();
            view->state = Slot::State::Done;
        }
    }

    void EventRecorder::rawProcess(const SlotPtr &slot, QWidget *owner, QEvent *event)
    {
        if (!m_options.recordRaw)
            return;
        if (slot && slot->gesture.secret && isPrintableKey(slot->gesture))
            return;
        m_raw->process(owner, event, false,
                       [this, slot](QWidget *w, const QString &action, const QVariantMap &args) {
                           RecordedEvent ev;
                           ev.action = action;
                           ev.args = args;
                           ev.raw = true;
                           ev.object = slot && w == slot->gesture.owner.data()
                                           ? slot->gesture.ref
                                           : m_resolver.resolve(w);
                           if (slot && slot->gesture.inPopup)
                               return; // a place in a popup says nothing about the field it belongs to
                           if (slot && slot->state == Slot::State::Open)
                               slot->raws.append(std::move(ev));
                           else
                               queueRaw(std::move(ev));
                       });
    }

    void EventRecorder::queueInstant(QWidget *owner, const QList<Action> &actions)
    {
        auto slot = std::make_shared<Slot>();
        auto &g = slot->gesture;
        g.ordinal = m_next_ordinal++;
        g.level = currentLoopLevel();
        g.owner = owner;
        if (owner)
            g.ref = m_resolver.resolve(owner);
        slot->out = toOut(slot, actions);
        slot->state = Slot::State::Done;
        m_slots << slot;
    }

    void EventRecorder::queueRaw(RecordedEvent event)
    {
        auto slot = std::make_shared<Slot>();
        slot->gesture.ordinal = m_next_ordinal++;
        slot->gesture.level = currentLoopLevel();
        slot->out.append({std::move(event), nullptr, false});
        slot->state = Slot::State::Done;
        m_slots << slot;
    }

    QList<EventRecorder::Out> EventRecorder::toOut(
        const SlotPtr &slot, const QList<Action> &actions) const
    {
        const auto &g = slot->gesture;
        QList<Out> out;
        for (const auto &a : actions)
        {
            QObject *target = a.target ? a.target.data() : g.owner.data();
            if (!target)
                continue;
            Out o;
            o.event.action = a.name;
            o.event.args = a.args;
            // The widget the gesture started on was resolved before the application ran.
            o.event.object = target == g.owner.data() ? g.ref : m_resolver.resolve(target);
            o.target = target;
            o.coalesce = a.coalesce;
            o.provisional = a.provisional;
            out << std::move(o);
        }
        return out;
    }

    /* ---------------------------------- output ------------------------------ */

    void EventRecorder::scheduleResolve(int delayMs)
    {
        bool &scheduled = delayMs == 0 ? m_resolveScheduled : m_retryScheduled;
        if (scheduled)
            return;
        scheduled = true;
        QTimer::singleShot(delayMs, this, [this, delayMs] {
            (delayMs == 0 ? m_resolveScheduled : m_retryScheduled) = false;
            if (m_recording)
                resolvePending();
        });
    }

    // Reads the state a deferred gesture awaits once the loop level it started at is
    // current again, i.e. its event and everything the event started (a modal dialog)
    // is done.
    void EventRecorder::resolvePending()
    {
        const int level = currentLoopLevel();
        bool waiting = false;
        bool again = false;
        for (const auto &slot : QList<SlotPtr>(m_slots))
        {
            if (slot->state != Slot::State::Deferred)
                continue;
            if (level > slot->gesture.level)
                waiting = true;
            else if (!slot->aged)
                // One more loop turn first: what the event queued (a delegate
                // committing an editor) is not done yet when the first one comes.
                slot->aged = again = true;
            else
                resolveSlot(slot);
        }
        pump();
        if (again)
            scheduleResolve(0);
        if (waiting)
            scheduleResolve(kRetryMs);
    }

    void EventRecorder::pump()
    {
        while (!m_slots.isEmpty() && m_slots.first()->state == Slot::State::Done)
        {
            auto slot = m_slots.takeFirst();
            for (auto &out : slot->out)
                emitOut(std::move(out));
        }
    }

    namespace
    {
        // Puts the focus into its field, and the cursor to a place of its own.
        bool entersItsField(const QString &action)
        {
            return action == actions::SetText || action == actions::SetValue || action == actions::SetDateTime
                   || action == actions::PressReturn || action == actions::SetSelection;
        }
    } // namespace

    // Whether the provisional step is worth nothing before this one.
    bool EventRecorder::makesNeedless(const Out &next) const
    {
        const auto &step = m_provisional.first();
        const bool enters = entersItsField(next.event.action) || (next.event.raw && next.event.action == actions::MousePress);
        if (next.target == step.target)
            return enters;
        // What is selected here may be what a field elsewhere changes. The cursor alone may not.
        return enters && input::isTextField(qobject_cast<QWidget *>(next.target.data()))
               && step.event.args.value("length", 1).toInt() == 0;
    }

    void EventRecorder::releaseProvisional()
    {
        releaseHeld();
        for (auto &out : std::exchange(m_provisional, {}))
            pushToBus(std::move(out.event));
    }

    void EventRecorder::emitOut(Out out)
    {
        // The rest of a click belongs to its press.
        const bool goes_on = out.provisional && out.event.raw && out.event.action != actions::MousePress;
        if (!m_provisional.isEmpty() && !goes_on)
        {
            if (makesNeedless(out))
                m_provisional.clear();
            else
                releaseProvisional();
        }
        if (out.provisional)
        {
            m_provisional.append(std::move(out));
            return;
        }
        if (m_held
            && !(out.coalesce && out.target == m_held->target
                 && out.event.action == m_held->event.action))
            releaseHeld();
        if (out.coalesce)
        {
            m_held = std::move(out);
            m_holdTimer->start();
            return;
        }
        pushToBus(std::move(out.event));
    }

    void EventRecorder::releaseHeld()
    {
        m_holdTimer->stop();
        if (!m_held)
            return;
        auto held = std::move(*m_held);
        m_held.reset();
        pushToBus(std::move(held.event));
    }

    void EventRecorder::pushError(const QString &message)
    {
        RecordedEvent ev;
        ev.action = actions::Error;
        ev.args.insert("message", message);
        queueRaw(std::move(ev));
        pump();
    }

    void EventRecorder::pushToBus(RecordedEvent event)
    {
        const bool queued = m_bus.push(std::move(event));
        Q_EMIT consumerShouldLook();
        if (queued || m_overflowStopRequested)
            return;
        // The bus overflowed (it queued an `error` event): nobody is reading. Stop once
        // the current input event is handled; later events are rejected until then.
        m_overflowStopRequested = true;
        qCWarning(log::lcRecord, "recorder event buffer overflow; stopping the recording");
        requestStopAsync(m_session);
    }

} // namespace specter
