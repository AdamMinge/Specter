/* ----------------------------------- Local -------------------------------- */
#include "specter/input/window.h"

#include "specter/input/injected.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractItemView>
#include <QApplication>
#include <QComboBox>
#include <QCursor>
#include <QGraphicsProxyWidget>
#include <QGraphicsScene>
#include <QGraphicsView>
#include <QKeyEvent>
#include <QLineEdit>
#include <QMouseEvent>
#include <QPlainTextEdit>
#include <QScrollArea>
#include <QTextEdit>
#include <QTimer>
#include <QWheelEvent>
#include <QWindow>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
#include <deque>
#include <memory>
/* -------------------------------------------------------------------------- */

#ifdef SPECTER_WINDOW_INPUT
// What QtTest puts its own input through. QtGui exports the two for it; they are declared in QtTest's public headers
// (qtestmouse.h, qtestkeyboard.h), which would pull in the test library. The same from Qt 6.5 to 6.11; CMake tries them
// and leaves SPECTER_WINDOW_INPUT out when a Qt has them no longer. Both work at once (SynchronousDelivery).
// Its third one, qt_handleWheelEvent, does not: it queues the event, so turnWheel() goes another way.
QT_BEGIN_NAMESPACE
Q_GUI_EXPORT void qt_handleMouseEvent(
    QWindow *window, const QPointF &local, const QPointF &global, Qt::MouseButtons state, Qt::MouseButton button,
    QEvent::Type type, Qt::KeyboardModifiers mods, int timestamp);
Q_GUI_EXPORT void qt_handleKeyEvent(
    QWindow *window, QEvent::Type t, int k, Qt::KeyboardModifiers mods, const QString &text, bool autorep,
    ushort count);
QT_END_NAMESPACE
#endif

// Qt hands a wheel event on from a label to the area that scrolls only when the window system sent it. QEvent lets the class
// of this name say so; QtTest has the same one, and QtWebEngine as well.
class QSpontaneKeyEvent
{
public:
    static void setSpontaneous(QEvent *event) { event->setSpontaneous(); }
};

namespace specter::input
{

    namespace
    {
        // Further apart than any double click interval.
        constexpr int kApartMs = 10000;

        struct Mouse
        {
            Qt::MouseButtons down;
            QPointer<QWindow> pressWindow; // where the press went: its release has to go there too
            QPointer<QWidget> pressWidget; // the same without a window
            QPoint pressedAt;
            QPointer<QWidget> over; // where the last move went
            QPoint at;
            bool second = false; // it was the second press of a double click
            // The last input, if it was a click.
            bool clicked = false;
            QPoint clickedAt;
            Qt::MouseButton clickedButton = Qt::NoButton;
        };

        Mouse &mouse()
        {
            static Mouse instance;
            return instance;
        }

        // The window on the screen: for a widget in a graphics scene that of the view.
        QWidget *shownWindowOf(const QWidget *widget)
        {
            auto *window = widget->window();
            while (const auto *proxy = window->graphicsProxyWidget())
            {
                const auto views = proxy->scene() ? proxy->scene()->views() : QList<QGraphicsView *>();
                if (views.isEmpty())
                    break;
                window = views.first()->window();
            }
            return window;
        }

        // Null for a widget in a graphics scene: it has a window, but one that is never shown.
        QWindow *windowOf(const QWidget *widget)
        {
#ifdef SPECTER_WINDOW_INPUT
            return widget && !widget->window()->graphicsProxyWidget() ? widget->window()->windowHandle() : nullptr;
#else
            Q_UNUSED(widget);
            return nullptr;
#endif
        }

        bool isOverlay(const QWidget *widget)
        {
            return QByteArray(widget->metaObject()->className()).startsWith("specter::");
        }

        bool isPopup(const QWidget *window)
        {
            return window->windowType() == Qt::Popup || window->windowType() == Qt::ToolTip;
        }

        void focusBy(QWidget *widget, Qt::FocusPolicy policy)
        {
            // As QApplicationPrivate::giveFocusAccordingToFocusPolicy() does.
            for (QWidget *w = widget; w; w = w->parentWidget())
            {
                if (w->isEnabled() && (w->focusPolicy() & policy) == policy)
                {
                    w->setFocus(Qt::MouseFocusReason);
                    return;
                }
                const QWidget *holder = w->focusProxy() ? w->focusProxy() : w;
                if (w->isWindow() || holder->hasFocus())
                    return;
            }
        }

        void sendMouse(
            QWindow *window, QWidget *widget, QEvent::Type type, const QPoint &screen, Qt::MouseButton button,
            Qt::KeyboardModifiers modifiers, int stamp)
        {
            injected::Scope scope;
#ifdef SPECTER_WINDOW_INPUT
            if (window)
            {
                if (type == QEvent::MouseButtonDblClick)
                    type = QEvent::MouseButtonPress; // Qt finds out itself that it is the second one
                qt_handleMouseEvent(window, window->mapFromGlobal(QPointF(screen)), QPointF(screen), mouse().down,
                                    button, type, modifiers, stamp);
                return;
            }
#else
            Q_UNUSED(window);
#endif
            if (!widget)
                return;
            QMouseEvent event(type, QPointF(widget->mapFromGlobal(screen)), QPointF(screen), button, mouse().down,
                              modifiers);
            QCoreApplication::sendEvent(widget, injected::mark(&event));
            Q_UNUSED(stamp);
        }

        // A move alone does not tell Qt that the mouse came into the first window: the window system says so. Later, as the
        // cursor is moved just before, or never, where a program may not move it (a locked Windows session).
        void enterWindow(QWindow *window, const QPoint &screen)
        {
            const auto windows = QApplication::topLevelWidgets();
            if (!window || std::any_of(windows.begin(), windows.end(), [](const QWidget *w) { return w->underMouse(); }))
                return;
            const QPointF pos = window->mapFromGlobal(QPointF(screen));
            QEnterEvent event(pos, pos, QPointF(screen));
            injected::Scope scope;
            QCoreApplication::sendEvent(window, &event);
        }

        void press(QWidget *widget, const QPoint &screen, Qt::MouseButton button, Qt::KeyboardModifiers modifiers,
                   bool second)
        {
            auto &m = mouse();
            m.clicked = false;
            m.down |= button;
            m.pressWindow = windowOf(widget);
            m.pressWidget = widget;
            m.pressedAt = screen;
            m.second = second;
            if (!m.pressWindow && widget)
            {
                QPointer<QWidget> guard(widget);
                focusBy(widget, Qt::ClickFocus);
                if (!guard)
                    return;
            }
            sendMouse(m.pressWindow, widget, second ? QEvent::MouseButtonDblClick : QEvent::MouseButtonPress, screen,
                      button, modifiers, injected::nextStamp(second ? 1 : kApartMs));
        }

        void sendKey(QWidget *widget, QEvent::Type type, int key, Qt::KeyboardModifiers modifiers,
                     const QString &text)
        {
            mouse().clicked = false;
            QWidget *popup = QApplication::activePopupWidget();
            QWidget *target = popup ? popup : widget;
            if (!target)
                return;
            injected::Scope scope;
#ifdef SPECTER_WINDOW_INPUT
            if (QWindow *window = windowOf(target))
            {
                qt_handleKeyEvent(window, type, key, modifiers, text, false, 1);
                return;
            }
#endif
            if (QWidget *focused = target->window()->focusWidget())
                target = focused;
            QKeyEvent event(type, key, modifiers, text);
            QCoreApplication::sendEvent(target, injected::mark(&event));
        }

        struct Steps
        {
            std::deque<std::function<void()>> waiting;
        };

        void run(const std::shared_ptr<Steps> &steps)
        {
            while (!steps->waiting.empty())
            {
                auto step = std::move(steps->waiting.front());
                steps->waiting.pop_front();
                // Comes only while the step runs a nested event loop; otherwise there is nothing left by then.
                if (!steps->waiting.empty())
                    QTimer::singleShot(0, QCoreApplication::instance(), [steps] { run(steps); });
                step();
            }
        }
    } // namespace

    bool atWindow()
    {
#ifdef SPECTER_WINDOW_INPUT
        return true;
#else
        return false;
#endif
    }

    /* ------------------------------ what is in the way ---------------------- */

    QWidget *blockingDialog(const QWidget *widget)
    {
        const QWidget *window = shownWindowOf(widget);
        if (isPopup(window))
            return nullptr;

        // The rules of QGuiApplicationPrivate::isWindowBlocked(), which is private. The newest dialog counts first.
        QWidgetList dialogs;
        if (QWidget *active = QApplication::activeModalWidget())
            dialogs << active;
        for (QWidget *w : QApplication::topLevelWidgets())
            if (w->isVisible() && w->isModal() && !dialogs.contains(w))
                dialogs << w;

        const auto belongsTo = [](const QWidget *inner, const QWidget *outer) {
            for (const QWidget *w = inner; w; w = w->parentWidget())
                if (w->window() == outer)
                    return true;
            return false;
        };
        for (QWidget *dialog : std::as_const(dialogs))
        {
            if (belongsTo(window, dialog))
                return nullptr;
            if (dialog->windowModality() == Qt::ApplicationModal)
                return dialog;
            // A window modal dialog blocks the windows it was opened from, and those of them.
            if (dialog->parentWidget() && belongsTo(dialog->parentWidget(), window))
                return dialog;
        }
        return nullptr;
    }

    QString windowName(const QWidget *window)
    {
        const QString name = !window->windowTitle().isEmpty() ? window->windowTitle()
                             : !window->objectName().isEmpty()
                                 ? window->objectName()
                                 : QString::fromLatin1(window->metaObject()->className());
        return QStringLiteral("'%1'").arg(name);
    }

    QString obstacle(const QWidget *widget)
    {
        if (!widget->isVisible())
            return QStringLiteral("widget is hidden");
        if (!widget->isEnabled())
            return QStringLiteral("widget is disabled");
        if (const QWidget *dialog = blockingDialog(widget))
            return QStringLiteral("widget is blocked by the dialog %1").arg(windowName(dialog));
        return {};
    }

    /* ------------------------------------ places ---------------------------- */

    QWidget *widgetAt(const QPoint &screen)
    {
        const auto inside = [&screen](QWidget *window) -> QWidget * {
            if (!window || !window->isVisible() || window->isMinimized() || isOverlay(window))
                return nullptr;
            const QPoint pos = window->mapFromGlobal(screen);
            if (!window->rect().contains(pos))
                return nullptr;
            QWidget *child = window->childAt(pos);
            return child ? child : window;
        };

        if (QWidget *found = inside(QApplication::activePopupWidget()))
            return found;
        // The window system knows what lies on top, but tells nothing where another program's window covers ours.
        if (QWidget *found = QApplication::widgetAt(screen); found && !isOverlay(found->window()))
            return found;
        if (QWidget *found = inside(QApplication::activeWindow()))
            return found;
        for (QWidget *window : QApplication::topLevelWidgets())
            if (QWidget *found = inside(window))
                return found;
        return nullptr;
    }

    bool isReachable(const QWidget *widget, const QPoint &pos)
    {
        const QWidget *window = widget->window();
        const QPoint at = widget->mapTo(window, pos);
        if (!widget->isVisible() || !widget->rect().contains(pos) || !window->rect().contains(at))
            return false;
        const QWidget *hit = window->childAt(at);
        if (!hit)
            hit = window;
        return hit == widget || widget->isAncestorOf(hit);
    }

    void scrollIntoView(QWidget *widget, const QPoint &pos)
    {
        constexpr int kMargin = 10;
        for (QWidget *w = widget->parentWidget(); w; w = w->parentWidget())
        {
            if (auto *area = qobject_cast<QScrollArea *>(w); area && area->widget()
                                                             && (area->widget() == widget
                                                                 || area->widget()->isAncestorOf(widget)))
            {
                const QPoint at = widget->mapTo(area->widget(), pos);
                area->ensureVisible(at.x(), at.y(), kMargin, kMargin);
            }
            else if (auto *view = qobject_cast<QAbstractItemView *>(w);
                     view && view->viewport()->isAncestorOf(widget))
            {
                const QModelIndex cell = view->indexAt(widget->mapTo(view->viewport(), pos));
                if (cell.isValid())
                    view->scrollTo(cell);
            }
            if (w->isWindow())
                break;
        }
    }

    void focus(QWidget *widget) { focusBy(widget, Qt::ClickFocus); }

    bool activate(QWidget *widget)
    {
        QWidget *window = shownWindowOf(widget);
        if (window->isActiveWindow() || isPopup(window) || !window->isVisible()
            || window->testAttribute(Qt::WA_DontShowOnScreen) || !window->windowHandle()
            || (window->windowFlags() & Qt::WindowDoesNotAcceptFocus))
            return true;
        window->activateWindow();
        return window->isActiveWindow();
    }

    void pretendActive(QWidget *widget)
    {
#if QT_VERSION < QT_VERSION_CHECK(7, 0, 0)
        // Deprecated since 6.5, because it does not ask the window system. That is what is wanted here.
        QT_WARNING_PUSH
        QT_WARNING_DISABLE_DEPRECATED
        QApplication::setActiveWindow(shownWindowOf(widget));
        QT_WARNING_POP
#else
        Q_UNUSED(widget);
#endif
    }

    void runSteps(std::vector<std::function<void()>> steps)
    {
        auto shared = std::make_shared<Steps>();
        for (auto &step : steps)
            shared->waiting.push_back(std::move(step));
        run(shared);
    }

    /* ------------------------------------ mouse ----------------------------- */

    void moveMouse(QWidget *widget, const QPoint &screen, Qt::KeyboardModifiers modifiers)
    {
        auto &m = mouse();
        if (screen != m.clickedAt)
            m.clicked = false;
        const bool held = m.down != Qt::NoButton && (m.pressWindow || m.pressWidget);
        if (!held && screen == m.at && m.over != widget)
        {
            // Qt drops a move to where the mouse is already, and then does not see what is new at this point: a window
            // that came up there. So it comes from next door.
            const int step = widget->rect().contains(widget->mapFromGlobal(screen - QPoint(1, 0))) ? -1 : 1;
            QPointer<QWidget> guard(widget);
            sendMouse(windowOf(widget), widget, QEvent::MouseMove, screen + QPoint(step, 0), Qt::NoButton, modifiers,
                      injected::nextStamp(1));
            if (!guard)
                return;
        }
        if (!held)
        {
            QPointer<QWidget> guard(widget);
            enterWindow(windowOf(widget), screen);
            if (!guard)
                return;
        }
        m.over = widget;
        m.at = screen;
        sendMouse(held ? m.pressWindow.data() : windowOf(widget), held ? m.pressWidget.data() : widget,
                  QEvent::MouseMove, screen, Qt::NoButton, modifiers, injected::nextStamp(1));
    }

    void pressMouse(QWidget *widget, const QPoint &screen, Qt::MouseButton button, Qt::KeyboardModifiers modifiers)
    {
        press(widget, screen, button, modifiers, false);
    }

    void releaseMouse(QWidget *widget, const QPoint &screen, Qt::MouseButton button, Qt::KeyboardModifiers modifiers)
    {
        auto &m = mouse();
        QPointer<QWindow> window = m.pressWindow;
        QPointer<QWidget> target = m.pressWidget;
        const bool pressed = m.down.testFlag(button);
        m.down.setFlag(button, false);
        if (m.down == Qt::NoButton)
        {
            m.pressWindow.clear();
            m.pressWidget.clear();
        }
        m.clicked = pressed && !m.second && screen == m.pressedAt;
        m.clickedAt = screen;
        m.clickedButton = button;
        if (!pressed || (!window && !target))
        {
            // Pressed by somebody else, or the press closed its window.
            target = widget;
            window = windowOf(widget);
        }
        if (!window && !target)
        {
            // Some window has to hear of it: Qt would think that the button is still down.
            target = QApplication::activeWindow();
            window = windowOf(target);
        }
        sendMouse(window, target, QEvent::MouseButtonRelease, screen, button, modifiers, injected::nextStamp(1));
    }

    void clickMouse(QWidget *widget, const QPoint &screen, Qt::MouseButton button, Qt::KeyboardModifiers modifiers)
    {
        QPointer<QWidget> guard(widget);
        runSteps({[=] { press(guard, screen, button, modifiers, false); },
                  [=] { releaseMouse(guard, screen, button, modifiers); }});
    }

    bool isMouseDown(Qt::MouseButton button) { return mouse().down.testFlag(button); }

    void doubleClickMouse(QWidget *widget, const QPoint &screen, Qt::MouseButton button,
                          Qt::KeyboardModifiers modifiers, bool afterClick)
    {
        const auto &m = mouse();
        const bool half = afterClick && m.clicked && m.clickedAt == screen && m.clickedButton == button;
        QPointer<QWidget> guard(widget);
        std::vector<std::function<void()>> steps;
        if (!half)
        {
            steps.emplace_back([=] { press(guard, screen, button, modifiers, false); });
            steps.emplace_back([=] { releaseMouse(guard, screen, button, modifiers); });
        }
        steps.emplace_back([=] { press(guard, screen, button, modifiers, true); });
        steps.emplace_back([=] { releaseMouse(guard, screen, button, modifiers); });
        runSteps(std::move(steps));
    }

    void pressMouseAgain(QWidget *widget, const QPoint &screen, Qt::MouseButton button,
                         Qt::KeyboardModifiers modifiers)
    {
        const auto &m = mouse();
        QPointer<QWidget> guard(widget); // the first click may delete it
        if (!m.clicked || m.clickedAt != screen || m.clickedButton != button)
            clickMouse(widget, screen, button, modifiers);
        if (guard)
            press(guard, screen, button, modifiers, true);
    }

    void turnWheel(QWidget *widget, const QPoint &screen, const QPoint &angleDelta, Qt::KeyboardModifiers modifiers)
    {
        mouse().clicked = false;
        // Sent to Qt's window object, which looks for the widget (or the popup) as it does for a real one.
        QObject *receiver = widget;
        QPointF local = widget->mapFromGlobal(QPointF(screen));
        if (QWindow *window = windowOf(widget))
        {
            receiver = window;
            local = window->mapFromGlobal(QPointF(screen));
        }
        injected::Scope scope;
        QWheelEvent event(local, QPointF(screen), QPoint(), angleDelta, Qt::NoButton, modifiers, Qt::NoScrollPhase,
                          false);
        QSpontaneKeyEvent::setSpontaneous(&event);
        qApp->notify(receiver, injected::mark(&event));
    }

    void placeCursor(const QPoint &screen)
    {
#ifndef QT_NO_CURSOR
        if (QCursor::pos() != screen)
            QCursor::setPos(screen);
#else
        Q_UNUSED(screen);
#endif
    }

    /* ---------------------------------- keyboard ---------------------------- */

    QString keyText(int key, Qt::KeyboardModifiers modifiers)
    {
        switch (key)
        {
        case Qt::Key_Return:
        case Qt::Key_Enter:
            return QStringLiteral("\r");
        case Qt::Key_Tab:
        case Qt::Key_Backtab:
            return QStringLiteral("\t");
        case Qt::Key_Backspace:
            return QStringLiteral("\b");
        case Qt::Key_Escape:
            return QStringLiteral("\x1b");
        case Qt::Key_Delete:
            return QStringLiteral("\x7f");
        default:
            break;
        }
        if (key < Qt::Key_Space || key > 0xFFFF) // not a character
            return {};
        const QChar character(static_cast<char16_t>(key));
        if (modifiers & Qt::ControlModifier && !(modifiers & Qt::AltModifier))
            return key >= Qt::Key_A && key <= Qt::Key_Z ? QString(QChar(key & 0x1f)) : QString();
        return modifiers & Qt::ShiftModifier ? QString(character) : QString(character.toLower());
    }

    void pressKey(QWidget *widget, int key, Qt::KeyboardModifiers modifiers, const QString &text)
    {
        sendKey(widget, QEvent::KeyPress, key, modifiers, text.isEmpty() ? keyText(key, modifiers) : text);
    }

    void releaseKey(QWidget *widget, int key, Qt::KeyboardModifiers modifiers, const QString &text)
    {
        sendKey(widget, QEvent::KeyRelease, key, modifiers, text.isEmpty() ? keyText(key, modifiers) : text);
    }

    void tapKey(QWidget *widget, int key, Qt::KeyboardModifiers modifiers, const QString &text)
    {
        struct Modifier
        {
            Qt::KeyboardModifier flag;
            Qt::Key key;
        };
        static constexpr Modifier kModifiers[] = {{Qt::ShiftModifier, Qt::Key_Shift},
                                                  {Qt::ControlModifier, Qt::Key_Control},
                                                  {Qt::AltModifier, Qt::Key_Alt},
                                                  {Qt::MetaModifier, Qt::Key_Meta}};

        QPointer<QWidget> guard(widget);
        std::vector<std::function<void()>> down;
        std::vector<std::function<void()>> up;
        Qt::KeyboardModifiers held;
        for (const auto &modifier : kModifiers)
        {
            if (!(modifiers & modifier.flag) || modifier.key == key)
                continue;
            down.emplace_back([=] { sendKey(guard, QEvent::KeyPress, modifier.key, held, {}); });
            held |= modifier.flag;
            up.insert(up.begin(), [=] { sendKey(guard, QEvent::KeyRelease, modifier.key, held, {}); });
        }
        down.emplace_back([=] { pressKey(guard, key, modifiers, text); });
        down.emplace_back([=] { releaseKey(guard, key, modifiers, text); });
        down.insert(down.end(), up.begin(), up.end());
        runSteps(std::move(down));
    }

    void typeText(QWidget *widget, const QString &text)
    {
        QPointer<QWidget> guard(widget);
        std::vector<std::function<void()>> steps;
        for (qsizetype i = 0; i < text.size(); ++i)
        {
            QString character = text.mid(i, 1);
            if (character.at(0).isHighSurrogate() && i + 1 < text.size())
                character = text.mid(i++, 2); // one character outside the basic plane, one key
            int key = Qt::Key_unknown;
            Qt::KeyboardModifiers modifiers;
            if (character == QLatin1String("\n") || character == QLatin1String("\r"))
            {
                key = Qt::Key_Return;
                character = QStringLiteral("\r");
            }
            else if (character == QLatin1String("\t"))
                key = Qt::Key_Tab;
            else if (character.size() == 1)
            {
                key = character.at(0).toUpper().unicode();
                if (character.at(0).isUpper())
                    modifiers = Qt::ShiftModifier;
            }
            steps.emplace_back([=] { pressKey(guard, key, modifiers, character); });
            steps.emplace_back([=] { releaseKey(guard, key, modifiers, character); });
        }
        runSteps(std::move(steps));
    }

    /* ------------------------------------ text ------------------------------ */

    namespace
    {
        // Only what differs is replaced, so the rest keeps its formats.
        template <typename Edit>
        QString replaceIn(Edit *edit, const QString &text)
        {
            const QString before = edit->toPlainText();
            if (before == text)
                return {};
            qsizetype start = 0;
            const qsizetype shorter = qMin(before.size(), text.size());
            while (start < shorter && before[start] == text[start])
                ++start;
            qsizetype end = 0;
            while (end < shorter - start && before[before.size() - 1 - end] == text[text.size() - 1 - end])
                ++end;
            QTextCursor cursor = edit->textCursor();
            cursor.setPosition(int(start));
            cursor.setPosition(int(before.size() - end), QTextCursor::KeepAnchor);
            edit->setTextCursor(cursor);
            cursor.insertText(text.mid(start, text.size() - start - end));
            return {};
        }
    } // namespace

    bool isTextField(const QWidget *widget)
    {
        if (const auto *box = qobject_cast<const QComboBox *>(widget))
            return box->isEditable();
        return qobject_cast<const QLineEdit *>(widget) || qobject_cast<const QTextEdit *>(widget)
               || qobject_cast<const QPlainTextEdit *>(widget);
    }

    QString replaceText(QWidget *widget, const QString &text)
    {
        if (auto *box = qobject_cast<QComboBox *>(widget))
            return box->lineEdit() ? replaceText(box->lineEdit(), text)
                                   : QStringLiteral("combo box is not editable");
        if (auto *edit = qobject_cast<QLineEdit *>(widget))
        {
            if (edit->isReadOnly())
                return QStringLiteral("line edit is read-only");
            const QString before = edit->text();
            if (edit->inputMask().isEmpty() && text.size() > edit->maxLength())
                return QStringLiteral("line edit takes %1 characters at most, and the text has %2")
                    .arg(edit->maxLength())
                    .arg(text.size());
            QPointer<QLineEdit> guard(edit);
            edit->selectAll();
            if (text.isEmpty())
                edit->del();
            else
                edit->insert(text);
            if (guard && guard->text() == before && before != text)
                return QStringLiteral("line edit does not accept the text (its validator or input mask refuses it)");
            return {};
        }
        if (auto *edit = qobject_cast<QTextEdit *>(widget))
            return edit->isReadOnly() ? QStringLiteral("text edit is read-only") : replaceIn(edit, text);
        if (auto *edit = qobject_cast<QPlainTextEdit *>(widget))
            return edit->isReadOnly() ? QStringLiteral("plain text edit is read-only") : replaceIn(edit, text);
        return QStringLiteral("widget has no text to enter");
    }

} // namespace specter::input
