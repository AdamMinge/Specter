/* ----------------------------------- Local -------------------------------- */
#include "specter/record/replay_tools.h"

#include "specter/input/window.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractSpinBox>
#include <QApplication>
#include <QMenu>
#include <QPointer>
#include <QStringList>
/* -------------------------------------------------------------------------- */

namespace specter::replay
{

    namespace
    {
        int g_performed = 0;

        // Whether `popup` is the list, the calendar or the completions of `widget`, or a window that holds it.
        bool belongsTo(const QWidget *popup, const QWidget *widget)
        {
            if (widget->window() == popup)
                return true;
            if (qobject_cast<const QMenu *>(popup))
                return false;
            // A completer's popup has no parent, but hands its focus to the field.
            const QWidget *owner = popup->focusProxy() ? popup->focusProxy() : popup->parentWidget();
            if (!owner)
                return false;
            // The field itself may lie inside a combo box or a spin box, or the other way round.
            return owner == widget || owner->parentWidget() == widget || widget->parentWidget() == owner;
        }

        bool holdsFocus(const QWidget *widget)
        {
            // Of its window, not of the application: the window need not be the active one.
            const QWidget *focused = widget->window()->focusWidget();
            return focused && (focused == widget || widget->isAncestorOf(focused) || focused == widget->focusProxy());
        }
    } // namespace

    int performed() { return g_performed; }

    void countPerformed() { ++g_performed; }

    bool closeOtherPopups(const QObject *object)
    {
        const auto *action = qobject_cast<const QAction *>(object);
        const auto *widget = qobject_cast<const QWidget *>(object);
        bool closed = false;
        while (QPointer<QWidget> popup = QApplication::activePopupWidget())
        {
            // trigger() finds the entry of an open menu itself.
            if ((action && qobject_cast<const QMenu *>(popup)) || (widget && belongsTo(popup, widget)))
                break;
            popup->close();
            if (popup && popup->isVisible())
                break; // it does not want to
            closed = true;
        }
        return closed;
    }

    bool giveFocus(QWidget *widget)
    {
        if (holdsFocus(widget))
            return true;
        QPointer<QWidget> guard(widget);
        input::focus(widget);
        if (guard && !holdsFocus(widget))
            widget->setFocus(Qt::OtherFocusReason);
        return guard && holdsFocus(widget);
    }

    bool click(QWidget *widget, const QPoint &pos, Qt::MouseButton button, Qt::KeyboardModifiers modifiers)
    {
        input::scrollIntoView(widget, pos);
        if (!input::isReachable(widget, pos))
            return false;
        const QPoint screen = widget->mapToGlobal(pos);
        QPointer<QWidget> guard(widget);
        input::placeCursor(screen);
        input::moveMouse(widget, screen, modifiers);
        if (guard)
            input::clickMouse(widget, screen, button, modifiers);
        return true;
    }

    bool doubleClick(QWidget *widget, const QPoint &pos, Qt::KeyboardModifiers modifiers)
    {
        if (!input::isReachable(widget, pos))
            return false;
        const QPoint screen = widget->mapToGlobal(pos);
        QPointer<QWidget> guard(widget);
        input::placeCursor(screen);
        input::moveMouse(widget, screen, modifiers);
        if (guard)
            input::doubleClickMouse(widget, screen, Qt::LeftButton, modifiers, true);
        return true;
    }

    std::optional<QPoint> pointIn(const QRect &rect, const std::function<bool(const QPoint &)> &fits)
    {
        if (rect.isEmpty())
            return std::nullopt;
        // The middle, then further and further out; in sixteenths of the half width and height.
        static constexpr int kSteps[] = {0, -4, 4, -8, 8, -12, 12, -15, 15};
        const QPoint middle = rect.center();
        for (const int dy : kSteps)
            for (const int dx : kSteps)
            {
                const QPoint point(middle.x() + dx * rect.width() / 32, middle.y() + dy * rect.height() / 32);
                if (fits(point))
                    return point;
            }
        return std::nullopt;
    }

    ReplayOutcome pressReturn(QWidget *widget)
    {
        giveFocus(widget);
        input::tapKey(widget, Qt::Key_Return);
        return ReplayOutcome::ok();
    }

    QWidget *windowFor(const QObject *object)
    {
        if (const auto *widget = qobject_cast<const QWidget *>(object))
            return widget->window();
        if (const auto *action = qobject_cast<const QAction *>(object))
        {
            for (auto *user : action->associatedObjects())
                if (const auto *widget = qobject_cast<const QWidget *>(user);
                    widget && !qobject_cast<const QMenu *>(widget) && widget->isVisible())
                    return widget->window();
        }
        for (const QObject *parent = object ? object->parent() : nullptr; parent; parent = parent->parent())
            if (const auto *widget = qobject_cast<const QWidget *>(parent); widget && widget->window()->isVisible())
                return widget->window();
        return nullptr;
    }

    int rowFrom(const QVariantMap &args) { return args.contains("row") ? args.value("row").toInt() : -1; }

    std::optional<int> timesFrom(const QVariantMap &args)
    {
        bool is_number = false;
        const double times = args.value("times", 1).toDouble(&is_number);
        if (!is_number || !(times >= 1 && times <= kMostTimes))
            return std::nullopt;
        return static_cast<int>(times);
    }

    QString buttonName(Qt::MouseButton button)
    {
        return button == Qt::LeftButton      ? QStringLiteral("left")
               : button == Qt::RightButton   ? QStringLiteral("right")
               : button == Qt::MiddleButton  ? QStringLiteral("middle")
               : button == Qt::BackButton    ? QStringLiteral("back")
               : button == Qt::ForwardButton ? QStringLiteral("forward")
                                             : QStringLiteral("none");
    }

    Qt::MouseButton buttonFrom(const QString &name)
    {
        return name == QLatin1String("none")      ? Qt::NoButton
               : name == QLatin1String("right")   ? Qt::RightButton
               : name == QLatin1String("middle")  ? Qt::MiddleButton
               : name == QLatin1String("back")    ? Qt::BackButton
               : name == QLatin1String("forward") ? Qt::ForwardButton
                                                  : Qt::LeftButton;
    }

    namespace
    {
        struct Modifier
        {
            Qt::KeyboardModifier flag;
            QLatin1String name;
        };
        constexpr Modifier kModifiers[] = {{Qt::ControlModifier, QLatin1String("ctrl")},
                                           {Qt::ShiftModifier, QLatin1String("shift")},
                                           {Qt::AltModifier, QLatin1String("alt")},
                                           {Qt::MetaModifier, QLatin1String("meta")}};
    } // namespace

    QString modifiersName(Qt::KeyboardModifiers modifiers)
    {
        QStringList names;
        for (const auto &modifier : kModifiers)
            if (modifiers & modifier.flag)
                names << modifier.name;
        return names.join('+');
    }

    Qt::KeyboardModifiers modifiersFrom(const QString &names)
    {
        Qt::KeyboardModifiers modifiers;
        for (const auto &name : names.split('+', Qt::SkipEmptyParts))
            for (const auto &modifier : kModifiers)
                if (name == modifier.name)
                    modifiers |= modifier.flag;
        return modifiers;
    }

} // namespace specter::replay
