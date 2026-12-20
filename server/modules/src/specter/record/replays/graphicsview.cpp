/* ----------------------------------- Local -------------------------------- */
#include "specter/input/window.h"
#include "specter/record/graphics_item.h"
#include "specter/record/replay_tools.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QGraphicsView>
#include <QPointer>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Clicks and drags of scene items, where the item is now: scrolling, zoom and moved items do not matter.
        class GraphicsViewReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                auto *view = qobject_cast<QGraphicsView *>(widget);
                const bool twice = action == actions::DoubleClickGraphicsItem;
                const bool drag = action == actions::DragGraphicsItem;
                if (!(action == actions::ClickGraphicsItem || twice || drag))
                    return ReplayOutcome::unsupported();

                const auto *item = findGraphicsItem(view->scene(), args);
                if (!item)
                    return ReplayOutcome::fail(QStringLiteral("graphics item not found"));
                if (!item->isVisible())
                    return ReplayOutcome::fail(QStringLiteral("graphics item is hidden"));
                if (!item->isEnabled())
                    return ReplayOutcome::fail(QStringLiteral("graphics item is disabled"));
                const auto button = replay::buttonFrom(args.value("button").toString());
                const auto modifiers = replay::modifiersFrom(args.value("modifiers").toString());

                const QPointF scene = item->mapToScene(QPointF(args.value("x").toDouble(), args.value("y").toDouble()));
                if (!view->viewport()->rect().contains(view->mapFromScene(scene)))
                    view->ensureVisible(QRectF(scene, QSizeF(1, 1)));

                QPointer<QGraphicsView> guard(view);
                QPointer<QWidget> viewport(view->viewport());
                const auto screen = [guard](const QPointF &pos) {
                    return guard ? guard->viewport()->mapToGlobal(guard->mapFromScene(pos)) : QPoint();
                };
                const QPoint start = screen(scene);
                if (!drag)
                {
                    input::placeCursor(start);
                    input::moveMouse(viewport, start, modifiers);
                    if (guard && twice)
                        // Its first click is recorded, too.
                        input::doubleClickMouse(viewport, start, button, modifiers, true);
                    else if (guard)
                        input::clickMouse(viewport, start, button, modifiers);
                    return ReplayOutcome::ok();
                }

                constexpr int kSteps = 10;
                const QPointF way(args.value("dx").toDouble(), args.value("dy").toDouble());
                std::vector<std::function<void()>> steps;
                steps.emplace_back([=] { input::pressMouse(viewport, start, button, modifiers); });
                for (int i = 1; i <= kSteps; ++i)
                    steps.emplace_back([=] {
                        if (guard)
                            input::moveMouse(viewport, screen(scene + way * i / kSteps), modifiers);
                    });
                steps.emplace_back(
                    [=] { input::releaseMouse(viewport, guard ? screen(scene + way) : start, button, modifiers); });
                input::runSteps(std::move(steps));
                return ReplayOutcome::ok();
            }
        };
    } // namespace

    void registerGraphicsViewReplays(ReplayRegistry &registry)
    {
        registry.add("QGraphicsView", std::make_unique<GraphicsViewReplay>());
    }

} // namespace specter
