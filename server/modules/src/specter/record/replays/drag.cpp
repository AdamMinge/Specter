/* ----------------------------------- Local -------------------------------- */
#include "specter/input/injected.h"
#include "specter/input/window.h"
#include "specter/record/replay_tools.h"
#include "specter/search/items.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractItemView>
#include <QApplication>
#include <QCoreApplication>
#include <QDrag>
#include <QEventLoop>
#include <QPersistentModelIndex>
#include <QPointer>
#include <QTimer>
/* --------------------------------- Standard ------------------------------- */
#include <chrono>
#include <condition_variable>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <thread>
#include <vector>
/* -------------------------------------------------------------------------- */

#ifdef Q_OS_WIN
// Defines macros like "far" and "small".
#include <qt_windows.h>
#endif

// A drag is moved by the window system: once the source has called QDrag::exec(), it is the window system that follows
// the mouse, in a loop of its own, and tells the widgets below it. Linux (X11) and macOS read the mouse events that Qt
// hands them, so they follow the mouse of input/window.h. Windows looks at the real mouse, its button and the real keys.
namespace specter::replay
{

    namespace
    {
        // Between two steps: the window system and the widgets below have to keep up.
        constexpr int kStepMs = 15;
        constexpr int kMovesToTarget = 8;

        bool g_dragging = false;

#ifdef Q_OS_WIN
        constexpr bool kRealMouse = true;

        void turnButton(bool down)
        {
            // The system swaps the buttons of a left-handed mouse after this point.
            const bool swapped = GetSystemMetrics(SM_SWAPBUTTON) != 0;
            INPUT input = {};
            input.type = INPUT_MOUSE;
            input.mi.dwFlags = down ? (swapped ? MOUSEEVENTF_RIGHTDOWN : MOUSEEVENTF_LEFTDOWN)
                                    : (swapped ? MOUSEEVENTF_RIGHTUP : MOUSEEVENTF_LEFTUP);
            SendInput(1, &input, sizeof(INPUT));
        }

        // Ctrl copies, Shift moves: held down for as long as this lives.
        class HeldKeys
        {
        public:
            explicit HeldKeys(Qt::KeyboardModifiers modifiers)
            {
                for (const auto &[modifier, key] : {std::pair{Qt::ControlModifier, VK_CONTROL},
                                                    std::pair{Qt::ShiftModifier, VK_SHIFT},
                                                    std::pair{Qt::AltModifier, VK_MENU}})
                    if (modifiers & modifier)
                        m_keys.push_back(WORD(key));
                for (const WORD key : m_keys)
                    turn(key, 0);
            }

            ~HeldKeys()
            {
                for (const WORD key : m_keys)
                    turn(key, KEYEVENTF_KEYUP);
            }

            HeldKeys(const HeldKeys &) = delete;
            HeldKeys &operator=(const HeldKeys &) = delete;

        private:
            static void turn(WORD key, DWORD change)
            {
                INPUT input = {};
                input.type = INPUT_KEYBOARD;
                input.ki.wVk = key;
                input.ki.wScan = WORD(MapVirtualKeyW(key, MAPVK_VK_TO_VSC));
                input.ki.dwFlags = change;
                SendInput(1, &input, sizeof(INPUT));
            }

            std::vector<WORD> m_keys;
        };

        // The real mouse presses whatever lies there, also another program.
        bool isOurs(const QPoint &screen)
        {
            input::placeCursor(screen);
            POINT at;
            DWORD process = 0;
            if (!GetCursorPos(&at))
                return false;
            GetWindowThreadProcessId(WindowFromPoint(at), &process);
            return process == GetCurrentProcessId();
        }

        // On Windows a drag waits for the mouse twice, and no timer runs there, so no step either: Qt begins it only
        // with the next move, and one that is cancelled ends only with the next move. A person's hand is never quite
        // still. This one trembles by a pixel when the steps do not go on.
        class Hand
        {
        public:
            Hand() : m_thread([this] { run(); }) {}

            ~Hand()
            {
                {
                    const std::lock_guard lock(m_mutex);
                    m_end = true;
                }
                m_wake.notify_all();
                m_thread.join();
            }

            // A step is made now, and the next one is due soon.
            void moves() { expect(kTrembles); }

            // Nothing more is waited for.
            void rests() { expect(0); }

        private:
            static constexpr int kTrembles = 200;
            static constexpr std::chrono::milliseconds kPause{4 * kStepMs};

            void expect(int trembles)
            {
                const std::lock_guard lock(m_mutex);
                m_left = trembles;
                m_last = std::chrono::steady_clock::now();
            }

            void run()
            {
                std::unique_lock lock(m_mutex);
                int way = 1;
                while (!m_wake.wait_for(lock, std::chrono::milliseconds(kStepMs), [this] { return m_end; }))
                {
                    POINT at;
                    if (m_left == 0 || std::chrono::steady_clock::now() - m_last < kPause || !GetCursorPos(&at))
                        continue;
                    SetCursorPos(at.x + way, at.y);
                    way = -way;
                    --m_left;
                }
            }

            std::mutex m_mutex;
            std::condition_variable m_wake;
            std::chrono::steady_clock::time_point m_last;
            int m_left = 0;
            bool m_end = false;
            std::thread m_thread; // the last one: it uses the others
        };
#else
        constexpr bool kRealMouse = false;

        void turnButton(bool) {}
        bool isOurs(const QPoint &) { return true; }

        struct Hand
        {
            void moves() {}
            void rests() {}
        };

        struct HeldKeys
        {
            explicit HeldKeys(Qt::KeyboardModifiers) {}
            ~HeldKeys() {} // not trivial: holding them is all it is for
        };
#endif

        void move(QWidget *widget, const QPoint &screen, Qt::KeyboardModifiers modifiers)
        {
            input::placeCursor(screen);
            if (!kRealMouse)
                input::moveMouse(widget, screen, modifiers);
        }

        void press(QWidget *widget, const QPoint &screen, Qt::KeyboardModifiers modifiers)
        {
            if (kRealMouse)
                turnButton(true);
            else
                input::pressMouse(widget, screen, Qt::LeftButton, modifiers);
        }

        void release(QWidget *widget, const QPoint &screen, Qt::KeyboardModifiers modifiers)
        {
            if (kRealMouse)
                turnButton(false);
            else
                input::releaseMouse(widget, screen, Qt::LeftButton, modifiers);
        }

        // What the window system reports of the drag.
        class Watch : public QObject
        {
        public:
            Watch() { QCoreApplication::instance()->installEventFilter(this); }

            bool started = false;
            bool dropped = false;

            bool eventFilter(QObject *object, QEvent *event) override
            {
                started = started || event->type() == QEvent::DragEnter;
                // Every widget below the point is asked, from the inside out, until one takes it.
                dropped = dropped || (event->type() == QEvent::Drop && object->isWidgetType());
                return false;
            }
        };

        // One end of the drag: an item, a point of the widget, or its middle.
        struct End
        {
            QPointer<QWidget> widget;
            QPersistentModelIndex index;
            QPoint pos;
            bool isItem = false;

            static End of(QWidget *widget, const QVariantMap &args, const QString &item, const QString &x,
                          const QString &y, QString &why)
            {
                End end;
                end.widget = widget;
                end.pos = {args.value(x, widget->rect().center().x()).toInt(),
                           args.value(y, widget->rect().center().y()).toInt()};
                const QString path = args.value(item).toString();
                if (path.isEmpty())
                    return end;
                const auto found = items::find(widget, path);
                if (!found)
                    why = found.message;
                else if (!qobject_cast<QAbstractItemView *>(widget))
                    why = QStringLiteral("only the items of lists, tables and trees can be named in a drag: use %1 and %2")
                              .arg(x, y);
                end.index = found.index;
                end.isItem = true;
                return end;
            }

            // The point on the screen, scrolled into view; nothing when a person cannot reach it.
            std::optional<QPoint> locate() const
            {
                if (!widget)
                    return std::nullopt;
                QWidget *place = widget;
                QPoint at = pos;
                if (isItem)
                {
                    auto *view = static_cast<QAbstractItemView *>(widget.data());
                    if (!index.isValid())
                        return std::nullopt;
                    view->scrollTo(index);
                    const auto point = pointOf(view, index);
                    if (!point)
                        return std::nullopt;
                    place = view->viewport();
                    at = *point;
                }
                input::scrollIntoView(place, at);
                if (!input::isReachable(place, at))
                    return std::nullopt;
                return place->mapToGlobal(at);
            }
        };

        // Where the mouse goes first to show that this is a drag: to the side with more room.
        QPoint firstMove(const QWidget *widget, const QPoint &screen)
        {
            return widget->mapFromGlobal(screen).x() < widget->width() / 2 ? QPoint(1, 0) : QPoint(-1, 0);
        }

        class Drag : public QObject
        {
        public:
            Drag(End source, End target, Qt::KeyboardModifiers modifiers)
                : m_source(std::move(source)), m_target(std::move(target)), m_modifiers(modifiers)
            {
            }

            ReplayOutcome run()
            {
                const auto from = m_source.locate();
                if (!from)
                    return ReplayOutcome::fail(QStringLiteral("the place to drag from cannot be seen"));
                if (!isOurs(*from))
                    return ReplayOutcome::fail(
                        QStringLiteral("another program's window covers the place to drag from"));
                m_from = *from;

                const int distance = QApplication::startDragDistance();
                const QPoint aside = firstMove(m_source.widget, m_from);
                m_steps = {[this] { move(m_source.widget, m_from, m_modifiers); },
                           [this]
                           {
                               m_pressed = true;
                               press(m_source.widget, m_from, m_modifiers);
                           },
                           [this] { m_keys.emplace(m_modifiers); }};
                for (const int way : {distance / 2, distance + 2, distance * 2})
                    m_steps.push_back([this, to = m_from + aside * way] { go(to); });
                // Only now: a view with both ends scrolls while the drag goes on.
                m_steps.push_back([this] { findTarget(); });
                for (int i = 1; i <= kMovesToTarget; ++i)
                    m_steps.push_back([this, i] { go(m_at + (m_to - m_at) / (kMovesToTarget - i + 1)); });
                // Some take the drop only where they have been asked twice.
                m_steps.push_back([this] { go(m_to + QPoint(1, 0)); });
                m_steps.push_back([this] { go(m_to); });
                m_steps.push_back([this] { drop(); });
                m_steps.push_back([this] { finish(); });

                {
                    // On Windows the events of the drag have the system's stamps, not ours.
                    std::optional<injected::Scope> scope;
                    if (kRealMouse)
                        scope.emplace(injected::Scope::Reach::NestedLoops);
                    g_dragging = true;
                    QTimer::singleShot(0, this, [this] { step(); });
                    m_loop.exec();
                    g_dragging = false;
                    if (kRealMouse && m_pressed) // the application quits: the whole desktop would have it pressed
                        turnButton(false);
                }

                if (!m_why.isEmpty())
                    return ReplayOutcome::fail(m_why);
                if (!m_watch.started)
                    return ReplayOutcome::fail(
                        QStringLiteral("no drag and drop began there: is this something that can be dragged?"));
                if (!m_watch.dropped)
                    return ReplayOutcome::fail(QStringLiteral("the target did not take the drop"));
                return ReplayOutcome::ok();
            }

        private:
            // The next step is asked for before this one is done: one of them starts the drag, and the rest comes in the
            // loop of the drag.
            void step()
            {
                if (m_next >= m_steps.size())
                    return;
                m_hand.moves();
                const auto &now = m_steps[m_next++];
                if (m_next < m_steps.size())
                    QTimer::singleShot(kStepMs, this, [this] { step(); });
                now();
            }

            void go(const QPoint &screen)
            {
                m_at = screen;
                if (m_why.isEmpty() && m_source.widget)
                    move(m_source.widget, screen, m_modifiers);
            }

            void findTarget()
            {
                m_to = m_from; // goes back when there is no way
                auto to = m_target.locate();
                if (!to && m_target.widget)
                    m_why = QStringLiteral("the place to drop on cannot be seen");
                else if (!to)
                    m_why = QStringLiteral("the target went away during the drag");
                else if (!isOurs(*to))
                    m_why = QStringLiteral("another program's window covers the place to drop on");
                else
                    m_to = *to;
                if (!m_why.isEmpty())
                    QDrag::cancel();
            }

            void drop()
            {
                // What the drop opens (a menu "Move here", a dialog) is the next action's business.
                g_dragging = false;
                m_pressed = false;
                m_hand.rests();
                const injected::Scope scope;
                release(m_source.widget ? m_source.widget.data() : m_target.widget.data(), m_to, m_modifiers);
            }

            void finish()
            {
                m_keys.reset();
                if (m_watch.dropped)
                    m_hand.rests();
                else
                    QDrag::cancel(); // one that has missed the release would go on for ever
                m_loop.quit();
            }

        private:
            End m_source;
            End m_target;
            Qt::KeyboardModifiers m_modifiers;
            QPoint m_from;
            QPoint m_to;
            QPoint m_at;
            QString m_why;
            bool m_pressed = false;
            Watch m_watch;
            Hand m_hand;
            std::optional<HeldKeys> m_keys;
            QEventLoop m_loop;
            std::vector<std::function<void()>> m_steps;
            size_t m_next = 0;
        };
    } // namespace

    bool isDragging() { return g_dragging; }

    ReplayOutcome dragDrop(QWidget *source, QWidget *target, const QVariantMap &args)
    {
        if (g_dragging)
            return ReplayOutcome::fail(QStringLiteral("another drag is still going on"));
        QString why;
        auto from = End::of(source, args, "item", "x", "y", why);
        if (!why.isEmpty())
            return ReplayOutcome::fail(why);
        auto to = End::of(target, args, "target_item", "target_x", "target_y", why);
        if (!why.isEmpty())
            return ReplayOutcome::fail(QStringLiteral("target: %1").arg(why));
        return Drag(std::move(from), std::move(to), modifiersFrom(args.value("modifiers").toString())).run();
    }

} // namespace specter::replay
