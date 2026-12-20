/* ----------------------------------- Local -------------------------------- */
#include "specter/input/injected.h"
#include "specter/input/window.h"
#include "specter/record/replay_tools.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractScrollArea>
#include <QContextMenuEvent>
#include <QCoreApplication>
#include <QPointer>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Whether Qt made a context menu event while this lives.
        class MenuRequests : public QObject
        {
        public:
            MenuRequests() { QCoreApplication::instance()->installEventFilter(this); }
            [[nodiscard]] bool came() const { return m_came; }

            bool eventFilter(QObject *object, QEvent *event) override
            {
                m_came = m_came || (event->type() == QEvent::ContextMenu && object->isWidgetType());
                return false;
            }

        private:
            bool m_came = false;
        };

        // What every widget can do.
        class WidgetReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                if (action == actions::OpenContextMenu)
                {
                    if (!args.value("item").toString().isEmpty())
                        return ReplayOutcome::fail(
                            QStringLiteral("only lists, tables, trees and tab bars have a context menu for an item"));
                    replay::openContextMenu(widget, {args.value("x").toInt(), args.value("y").toInt()});
                    return ReplayOutcome::ok();
                }
                if (action == actions::CloseWindow)
                {
                    widget->window()->close();
                    return ReplayOutcome::ok();
                }
                if (action == actions::SetWindowState)
                {
                    const auto state = args.value("state").toString();
                    auto *window = widget->window();
                    if (state == QLatin1String("minimized"))
                        window->showMinimized();
                    else if (state == QLatin1String("maximized"))
                        window->showMaximized();
                    else if (state == QLatin1String("fullscreen"))
                        window->showFullScreen();
                    else
                        window->showNormal();
                    return ReplayOutcome::ok();
                }
                return ReplayOutcome::unsupported();
            }
        };
    } // namespace

    void replay::openContextMenu(QWidget *widget, const QPoint &pos)
    {
        QPointer<QWidget> guard(widget);
        {
            const MenuRequests requests;
            if (replay::click(widget, pos, Qt::RightButton) && (requests.came() || !guard))
                return;
        }
        if (!guard)
            return;
        // The point cannot be reached, or the platform asks in another way. A scroll area handles menus in its
        // viewport and ignores those for itself.
        QWidget *target = widget;
        if (auto *area = qobject_cast<QAbstractScrollArea *>(widget))
            target = area->viewport();
        const QPoint screen = widget->mapToGlobal(pos);
        input::placeCursor(screen);
        QContextMenuEvent event(QContextMenuEvent::Mouse, target->mapFromGlobal(screen), screen);
        QCoreApplication::sendEvent(target, injected::mark(&event));
    }

    void registerWidgetReplays(ReplayRegistry &registry) { registry.add("QWidget", std::make_unique<WidgetReplay>()); }

} // namespace specter
