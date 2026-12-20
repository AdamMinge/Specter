/* ----------------------------------- Local -------------------------------- */
#include "specter/input/keyboard.h"

#include "specter/input/window.h"
#include "specter/log/log.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QCoreApplication>
#include <QPointer>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        QString noTarget() { return QStringLiteral("no widget to type into"); }

        template <typename Function>
        void later(QWidget *target, Function function)
        {
            QMetaObject::invokeMethod(
                QCoreApplication::instance(),
                [widget = QPointer<QWidget>(target), function = std::move(function)] {
                    if (widget)
                        function(widget.data());
                },
                Qt::QueuedConnection);
        }

        void logKey(const char *what, const QWidget *target, Qt::KeyboardModifiers mods)
        {
            qCDebug(log::lcInput, "key %s target=%s modifiers=%d", what, target->metaObject()->className(),
                    static_cast<int>(mods.toInt()));
        }
    } // namespace

    KeyboardController::KeyboardController() = default;

    KeyboardController::~KeyboardController() = default;

    QString KeyboardController::pressKey(QWidget *target, Qt::Key key, Qt::KeyboardModifiers mods)
    {
        if (!target)
            return noTarget();
        if (const QString why = input::obstacle(target); !why.isEmpty())
            return why;
        logKey("press", target, mods);
        later(target, [=](QWidget *widget) { input::pressKey(widget, key, mods); });
        return {};
    }

    QString KeyboardController::releaseKey(QWidget *target, Qt::Key key, Qt::KeyboardModifiers mods)
    {
        if (!target)
            return noTarget();
        logKey("release", target, mods);
        later(target, [=](QWidget *widget) { input::releaseKey(widget, key, mods); });
        return {};
    }

    QString KeyboardController::tapKey(QWidget *target, Qt::Key key, Qt::KeyboardModifiers mods)
    {
        if (!target)
            return noTarget();
        if (const QString why = input::obstacle(target); !why.isEmpty())
            return why;
        logKey("tap", target, mods);
        later(target, [=](QWidget *widget) { input::tapKey(widget, key, mods); });
        return {};
    }

    QString KeyboardController::enterText(QWidget *target, const QString &text)
    {
        if (!target)
            return noTarget();
        if (const QString why = input::obstacle(target); !why.isEmpty())
            return why;
        // Length only: entered text may be sensitive and is never logged.
        qCDebug(log::lcInput, "enterText target=%s length=%d", target->metaObject()->className(),
                static_cast<int>(text.size()));

        QPointer<QWidget> guard(target);
        input::focus(target);
        if (!guard)
            return QStringLiteral("widget went away when it got the focus");
        if (input::isTextField(target))
            return input::replaceText(target, text);
        later(target, [=](QWidget *widget) { input::typeText(widget, text); });
        return {};
    }

} // namespace specter
