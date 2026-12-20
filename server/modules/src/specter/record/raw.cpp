/* ----------------------------------- Local -------------------------------- */
#include "specter/record/raw.h"

#include "specter/input/window.h"
#include "specter/record/event.h"
#include "specter/record/loop.h"
#include "specter/record/replay_tools.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QContextMenuEvent>
#include <QKeyEvent>
#include <QMouseEvent>
#include <QWheelEvent>
/* --------------------------------- Standard ------------------------------- */
#include <cmath>
#include <functional>
#include <vector>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Replay requests are untrusted (Perform RPC): bound the loops their arguments
        // drive, so a request cannot flood the GUI thread's event queue.
        constexpr int kMaxDragSteps = 1000;
        constexpr int kMaxTypeTextLength = 10000;
        constexpr qint64 kMaxWheelTurns = 1000;

        int s_released = -2; // when the mouse was released last, see replay::performed()

        QPoint pointOf(const QVariantMap &a, const char *x = "x", const char *y = "y")
        {
            return {a.value(x).toInt(), a.value(y).toInt()};
        }

        // Turn by turn, as a person does it: a map zooms once for each, and a list does not go further than a page at once.
        void turnWheel(QWidget *widget, const QPoint &screen, const QPoint &delta, Qt::KeyboardModifiers modifiers)
        {
            constexpr int kOneTurn = 120;
            const qint64 most = qMax(qAbs(qint64(delta.x())), qAbs(qint64(delta.y())));
            const qint64 turns = qBound(qint64(1), most / kOneTurn, kMaxWheelTurns);
            const auto upTo = [=](qint64 turn) { return QPoint(int(delta.x() * turn / turns), int(delta.y() * turn / turns)); };
            QPointer<QWidget> target(widget);
            std::vector<std::function<void()>> steps;
            for (qint64 turn = 1; turn <= turns; ++turn)
                steps.emplace_back([=] {
                    if (target)
                        input::turnWheel(target, screen, upTo(turn) - upTo(turn - 1), modifiers);
                });
            input::runSteps(std::move(steps));
        }

        // `origin`: where the widget was when the mouse was pressed. It may follow the mouse, and then no place in it
        // changes.
        QVariantMap mouseArgs(const QPoint &origin, const QMouseEvent *e, Qt::MouseButton b)
        {
            const QPoint p = e->globalPosition().toPoint() - origin;
            return {{"x", p.x()},
                    {"y", p.y()},
                    {"button", replay::buttonName(b)},
                    {"modifiers", replay::modifiersName(e->modifiers())}};
        }

    } // namespace

    RawFallback::RawFallback() = default;

    bool RawFallback::isModifierKey(int key)
    {
        switch (key)
        {
        case Qt::Key_Shift:
        case Qt::Key_Control:
        case Qt::Key_Alt:
        case Qt::Key_AltGr:
        case Qt::Key_Meta:
        case Qt::Key_Super_L:
        case Qt::Key_Super_R:
        case Qt::Key_Hyper_L:
        case Qt::Key_Hyper_R:
        case Qt::Key_CapsLock:
        case Qt::Key_NumLock:
        case Qt::Key_ScrollLock:
            return true;
        default:
            return false;
        }
    }

    QVariantMap RawFallback::keyArgs(const QKeyEvent *event)
    {
        return {{"key", event->key()},
                {"modifiers", replay::modifiersName(event->modifiers())},
                {"text", event->text()}};
    }

    void RawFallback::setSampleMs(int ms) { m_sampleMs = ms; }

    void RawFallback::forgetKey(int key) { m_pressed.remove(key); }

    void RawFallback::reset()
    {
        m_active.clear();
        m_pressed.clear();
        m_haveMove = false;
        m_seen.clear();
    }

    bool RawFallback::isPropagatedCopy(QWidget *receiver, QEvent *event)
    {
        switch (event->type())
        {
        case QEvent::MouseButtonPress:
        case QEvent::MouseButtonDblClick:
        case QEvent::MouseMove:
        case QEvent::MouseButtonRelease:
        case QEvent::Wheel:
        case QEvent::KeyPress:
        case QEvent::KeyRelease:
            break;
        case QEvent::ContextMenu:
        {
            // Copies get a fresh timestamp (losing the injected tag) and a receiver-relative
            // pos, but keep the global position.
            const QPoint global = static_cast<QContextMenuEvent *>(event)->globalPos();
            Seen &seen = m_seen[currentLoopLevel()];
            const bool copy = seen.receiver && seen.type == QEvent::ContextMenu
                              && seen.globalPos == global && receiver != seen.receiver
                              && receiver->isAncestorOf(seen.receiver);
            seen.receiver = receiver;
            seen.type = QEvent::ContextMenu;
            seen.globalPos = global;
            return copy;
        }
        default:
            return false;
        }
        const auto ts = static_cast<QInputEvent *>(event)->timestamp();
        Seen &seen = m_seen[currentLoopLevel()];
        const bool copy = seen.receiver && seen.type == event->type() && seen.timestamp == ts
                          && receiver != seen.receiver && receiver->isAncestorOf(seen.receiver);
        seen.receiver = receiver;
        seen.type = event->type();
        seen.timestamp = ts;
        return copy;
    }

    void RawFallback::process(QWidget *owner, QEvent *event, bool claimed, const RawSink &sink)
    {
        switch (event->type())
        {
        case QEvent::MouseButtonPress:
        case QEvent::MouseButtonDblClick:
        {
            if (claimed)
                return;
            auto *e = static_cast<QMouseEvent *>(event);
            m_active = owner;
            m_origin = e->globalPosition().toPoint() - owner->mapFromGlobal(e->globalPosition().toPoint());
            m_haveMove = false;
            sink(owner,
                 event->type() == QEvent::MouseButtonPress ? QString(actions::MousePress)
                                                           : QString(actions::MouseDoubleClick),
                 mouseArgs(m_origin, e, e->button()));
            break;
        }
        case QEvent::MouseMove:
        {
            auto *e = static_cast<QMouseEvent *>(event);
            if (!m_active || e->buttons() == Qt::NoButton)
                return;
            if (m_haveMove && m_lastMove.elapsed() < m_sampleMs)
                return;
            m_lastMove.start();
            m_haveMove = true;
            const Qt::MouseButton b = e->buttons() & Qt::LeftButton      ? Qt::LeftButton
                                      : e->buttons() & Qt::RightButton   ? Qt::RightButton
                                      : e->buttons() & Qt::MiddleButton  ? Qt::MiddleButton
                                      : e->buttons() & Qt::BackButton    ? Qt::BackButton
                                      : e->buttons() & Qt::ForwardButton ? Qt::ForwardButton
                                                                         : Qt::MiddleButton;
            QWidget *active = m_active;
            sink(active, actions::MouseMove, mouseArgs(m_origin, e, b));
            break;
        }
        case QEvent::MouseButtonRelease:
        {
            if (!m_active)
                return;
            auto *e = static_cast<QMouseEvent *>(event);
            QWidget *active = m_active;
            m_active.clear();
            sink(active, actions::MouseRelease, mouseArgs(m_origin, e, e->button()));
            break;
        }
        case QEvent::Wheel:
        {
            if (claimed)
                return;
            auto *e = static_cast<QWheelEvent *>(event);
            const QPoint p = owner->mapFromGlobal(e->globalPosition().toPoint());
            sink(owner, actions::Wheel,
                 {{"x", p.x()},
                  {"y", p.y()},
                  {"dx", e->angleDelta().x()},
                  {"dy", e->angleDelta().y()},
                  {"modifiers", replay::modifiersName(e->modifiers())}});
            break;
        }
        case QEvent::KeyPress:
        {
            auto *e = static_cast<QKeyEvent *>(event);
            // Bare modifier presses are carried by the `modifiers` of the next key/mouse
            // event; recording them would leak noise around shortcuts (whose own key press
            // is consumed by the shortcut map and never reaches the filter).
            if (claimed || e->isAutoRepeat() || isModifierKey(e->key()))
                return;
            m_pressed.insert(e->key());
            sink(owner, actions::KeyPress, keyArgs(e));
            break;
        }
        case QEvent::KeyRelease:
        {
            auto *e = static_cast<QKeyEvent *>(event);
            if (e->isAutoRepeat() || !m_pressed.remove(e->key()))
                return;
            sink(owner, actions::KeyRelease, keyArgs(e));
            break;
        }
        default:
            break;
        }
    }

    ReplayOutcome RawFallback::replay(QWidget *widget, const QString &action, const QVariantMap &args)
    {
        const auto button = replay::buttonFrom(args.value("button").toString());
        const auto modifiers = replay::modifiersFrom(args.value("modifiers").toString());

        const bool needsButton = action == actions::MousePress || action == actions::MouseRelease
                                 || action == actions::MouseClick || action == actions::MouseDoubleClick
                                 || action == actions::Drag;
        if (needsButton && button == Qt::NoButton)
            return ReplayOutcome::fail(
                QStringLiteral("'%1' needs a mouse button (left, right, middle, back or forward)").arg(action));

        QPointer<QWidget> target(widget);
        const QPoint screen = widget->mapToGlobal(pointOf(args));
        // The cursor only goes along where no button is held: the window system answers with a move of its own, which
        // comes later and tells of no button.
        if (action == actions::MouseClick || action == actions::MouseDoubleClick)
        {
            input::placeCursor(screen);
            input::moveMouse(widget, screen, modifiers);
            if (!target)
                return ReplayOutcome::ok();
            if (action == actions::MouseClick)
                input::clickMouse(widget, screen, button, modifiers);
            else
                // As recorded it follows on the press and release of the first click; from the client it is both.
                input::doubleClickMouse(widget, screen, button, modifiers, s_released == replay::performed() - 1);
        }
        else if (action == actions::MousePress)
            input::pressMouse(widget, screen, button, modifiers);
        else if (action == actions::MouseRelease)
        {
            // After the double click above it is released already.
            if (input::isMouseDown(button))
                input::releaseMouse(widget, screen, button, modifiers);
            s_released = replay::performed();
        }
        else if (action == actions::MouseMove)
        {
            if (button == Qt::NoButton)
                input::placeCursor(screen);
            input::moveMouse(widget, screen, modifiers);
        }
        else if (action == actions::Drag)
        {
            const QPoint from = pointOf(args, "x1", "y1");
            const QPoint to = pointOf(args, "x2", "y2");
            // Range-checked as a double first: converting 1e20, NaN or 2^32+1 to int
            // is undefined or wraps into the valid range.
            bool numeric = false;
            const double requested = args.value("steps", 10).toDouble(&numeric);
            if (!numeric || !std::isfinite(requested) || requested < 1 || requested > kMaxDragSteps)
                return ReplayOutcome::fail(
                    QStringLiteral("drag steps must be between 1 and %1").arg(kMaxDragSteps));
            const int count = static_cast<int>(requested);
            const QPoint start = widget->mapToGlobal(from);
            const QPoint end = widget->mapToGlobal(to);
            std::vector<std::function<void()>> steps;
            steps.emplace_back([=] { input::pressMouse(target, start, button, modifiers); });
            for (int i = 1; i <= count; ++i)
                steps.emplace_back([=] { input::moveMouse(target, start + (end - start) * i / count, modifiers); });
            steps.emplace_back([=] { input::releaseMouse(target, end, button, modifiers); });
            input::runSteps(std::move(steps));
        }
        else if (action == actions::Wheel)
            turnWheel(widget, screen, {args.value("dx").toInt(), args.value("dy").toInt()}, modifiers);
        else if (action == actions::KeyPress || action == actions::KeyRelease || action == actions::KeyClick
                 || action == actions::TypeText)
        {
            const QString text = args.value("text").toString();
            const int key = args.value("key").toInt();
            const auto times = replay::timesFrom(args);
            if (!times)
                return ReplayOutcome::fail(QStringLiteral("times must be between 1 and 1000"));
            if (action == actions::TypeText && text.size() > kMaxTypeTextLength)
                return ReplayOutcome::fail(
                    QStringLiteral("typeText text is limited to %1 characters").arg(kMaxTypeTextLength));
            if (!replay::giveFocus(widget) && target && !target->isWindow())
                return ReplayOutcome::fail(QStringLiteral("widget does not take the keyboard focus"));
            if (!target)
                return ReplayOutcome::ok();
            if (action == actions::TypeText)
                input::typeText(widget, text);
            else if (action == actions::KeyPress)
                input::pressKey(widget, key, modifiers, text);
            else if (action == actions::KeyRelease)
                input::releaseKey(widget, key, modifiers, text);
            else
                for (int i = 0; i < *times && target; ++i)
                    input::tapKey(target, key, modifiers, text);
        }
        else
            return ReplayOutcome::unsupported();
        return ReplayOutcome::ok();
    }

} // namespace specter
