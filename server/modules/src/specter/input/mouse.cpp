/* ----------------------------------- Local -------------------------------- */
#include "specter/input/mouse.h"

#include "specter/input/window.h"
#include "specter/log/log.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QApplication>
#include <QCursor>
#include <QPointer>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Bound to the application, not to the controller: the order of all input is the order of the calls.
        template <typename Function>
        void later(Function function)
        {
            QMetaObject::invokeMethod(QCoreApplication::instance(), std::move(function), Qt::QueuedConnection);
        }

        QString nothingAt(const QPoint &screen)
        {
            return QStringLiteral("no window of the application at %1, %2").arg(screen.x()).arg(screen.y());
        }

        void logInput(const char *what, const QWidget *target, const QPoint &screen)
        {
            qCDebug(log::lcInput, "mouse %s at (%d,%d) target=%s, %s", what, screen.x(), screen.y(),
                    target->metaObject()->className(),
                    input::atWindow() && target->window()->windowHandle() ? "at its window"
                                                                          : "sent to the widget");
        }
    } // namespace

    MouseController::MouseController() = default;

    MouseController::~MouseController() = default;

    QString MouseController::pressAt(
        const QPoint &screen, Qt::MouseButton button, bool doubleClick, Qt::KeyboardModifiers modifiers)
    {
        QWidget *target = input::widgetAt(screen);
        if (!target)
            return nothingAt(screen);
        if (const QString why = input::obstacle(target); !why.isEmpty())
            return why;
        logInput(doubleClick ? "double click press" : "press", target, screen);
        later([=, widget = QPointer<QWidget>(target)] {
            if (!widget)
                return;
            input::placeCursor(screen);
            if (doubleClick)
                input::pressMouseAgain(widget, screen, button, modifiers);
            else
                input::pressMouse(widget, screen, button, modifiers);
        });
        return {};
    }

    QString MouseController::releaseAt(
        const QPoint &screen, Qt::MouseButton button, Qt::KeyboardModifiers modifiers)
    {
        // Never refused: a button that stays down would spoil everything after it.
        later([=] { input::releaseMouse(input::widgetAt(screen), screen, button, modifiers); });
        return {};
    }

    QString MouseController::clickAt(
        const QPoint &screen, Qt::MouseButton button, bool doubleClick, Qt::KeyboardModifiers modifiers)
    {
        QWidget *target = input::widgetAt(screen);
        if (!target)
            return nothingAt(screen);
        return clickOn(target, target->mapFromGlobal(screen), button, doubleClick, modifiers);
    }

    QString MouseController::moveTo(const QPoint &screen, Qt::KeyboardModifiers modifiers)
    {
        later([=] {
            input::placeCursor(screen);
            if (QWidget *target = input::widgetAt(screen))
            {
                logInput("move", target, screen);
                input::moveMouse(target, screen, modifiers);
            }
        });
        return {};
    }

    QString MouseController::scroll(const QPoint &angleDelta, Qt::KeyboardModifiers modifiers)
    {
        QPoint screen = QCursor::pos();
        QWidget *target = input::widgetAt(screen);
        if (!target)
        {
            target = QApplication::focusWidget() ? QApplication::focusWidget() : QApplication::activeWindow();
            if (!target)
                return QStringLiteral("the mouse is over no window of the application, and none has the focus");
            screen = target->mapToGlobal(target->rect().center());
        }
        if (const QString why = input::obstacle(target); !why.isEmpty())
            return why;
        logInput("wheel", target, screen);
        later([=, widget = QPointer<QWidget>(target)] {
            if (widget)
                input::turnWheel(widget, screen, angleDelta, modifiers);
        });
        return {};
    }

    QString MouseController::clickOn(
        QWidget *target, const QPoint &pos, Qt::MouseButton button, bool doubleClick,
        Qt::KeyboardModifiers modifiers)
    {
        if (const QString why = input::obstacle(target); !why.isEmpty())
            return why;
        later([=, widget = QPointer<QWidget>(target)] {
            if (!widget)
                return;
            input::scrollIntoView(widget, pos);
            const QPoint screen = widget->mapToGlobal(pos);
            logInput(doubleClick ? "double click" : "click", widget, screen);
            input::placeCursor(screen);
            if (doubleClick)
                input::doubleClickMouse(widget, screen, button, modifiers);
            else
                input::clickMouse(widget, screen, button, modifiers);
        });
        return {};
    }

    QString MouseController::hoverOver(QWidget *target, const QPoint &pos)
    {
        if (const QString why = input::obstacle(target); !why.isEmpty())
            return why;
        later([pos, widget = QPointer<QWidget>(target)] {
            if (!widget)
                return;
            input::scrollIntoView(widget, pos);
            const QPoint screen = widget->mapToGlobal(pos);
            logInput("hover", widget, screen);
            input::placeCursor(screen);
            input::moveMouse(widget, screen);
        });
        return {};
    }

    QString MouseController::pressButton(
        QWidget *target, const QPoint &pos, Qt::MouseButton button, bool doubleClick)
    {
        if (const QString why = input::obstacle(target); !why.isEmpty())
            return why;
        later([=, widget = QPointer<QWidget>(target)] {
            if (!widget)
                return;
            const QPoint screen = widget->mapToGlobal(pos);
            logInput("press", widget, screen);
            if (doubleClick)
                input::pressMouseAgain(widget, screen, button);
            else
                input::pressMouse(widget, screen, button);
        });
        return {};
    }

    QString MouseController::releaseButton(QWidget *target, const QPoint &pos, Qt::MouseButton button)
    {
        later([=, widget = QPointer<QWidget>(target)] {
            if (widget)
                input::releaseMouse(widget, widget->mapToGlobal(pos), button);
        });
        return {};
    }

    QString MouseController::clickButton(
        QWidget *target, const QPoint &pos, Qt::MouseButton button, bool doubleClick)
    {
        return clickOn(target, pos, button, doubleClick);
    }

    QString MouseController::moveCursor(const QPoint &screen) { return moveTo(screen); }

    QString MouseController::scrollWheel(QWidget *target, const QPoint &angleDelta)
    {
        if (const QString why = input::obstacle(target); !why.isEmpty())
            return why;
        later([=, widget = QPointer<QWidget>(target)] {
            if (!widget)
                return;
            const QPoint cursor = QCursor::pos();
            const bool over = widget->rect().contains(widget->mapFromGlobal(cursor));
            const QPoint screen = over ? cursor : widget->mapToGlobal(widget->rect().center());
            logInput("wheel", widget, screen);
            input::turnWheel(widget, screen, angleDelta);
        });
        return {};
    }

    QString MouseController::hover(QWidget *target, const QPoint &pos) { return hoverOver(target, pos); }

} // namespace specter
