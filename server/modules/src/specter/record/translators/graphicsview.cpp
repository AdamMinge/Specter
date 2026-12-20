/* ----------------------------------- Local -------------------------------- */
#include "specter/record/translator.h"

#include "specter/record/graphics_item.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QGraphicsItem>
#include <QGraphicsScene>
#include <QGraphicsView>
#include <QMouseEvent>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // A press that moves less than this (view pixels) is a click, not a drag.
        constexpr int kClickSlop = 3;

        QString buttonName(Qt::MouseButton b)
        {
            return b == Qt::RightButton ? "right" : b == Qt::MiddleButton ? "middle" : "left";
        }

        QString modifiersName(Qt::KeyboardModifiers m)
        {
            QStringList parts;
            if (m & Qt::ControlModifier)
                parts << "ctrl";
            if (m & Qt::ShiftModifier)
                parts << "shift";
            if (m & Qt::AltModifier)
                parts << "alt";
            if (m & Qt::MetaModifier)
                parts << "meta";
            return parts.join('+');
        }

        // Clicks and drags of scene items. The item is found from the position of the press,
        // before the application can move or delete it; positions are recorded relative to
        // the item (and the drag as a scene displacement), so a replay does not depend on
        // scrolling, zoom or where the item is by then. Presses on the background are left
        // to the raw fallback (rubber band selection, panning).
        class GraphicsViewTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *) override
            {
                auto *view = qobject_cast<QGraphicsView *>(g.owner);
                if (!view || g.kind != Gesture::Kind::Mouse || g.receiver != view->viewport()
                    || !view->scene())
                    return Outcome::proceed();
                if (auto *item = view->itemAt(g.receiverPos))
                {
                    g.pre["gitem"] = describeGraphicsItem(item);
                    g.pre["local"] = item->mapFromScene(view->mapToScene(g.receiverPos));
                    g.pre["origin"] = g.receiverPos;
                }
                return Outcome::proceed();
            }

            Outcome end(Gesture &g, QEvent *closing) override
            {
                auto *view = qobject_cast<QGraphicsView *>(g.owner);
                if (!view || g.kind != Gesture::Kind::Mouse || !g.pre.contains("gitem"))
                    return Outcome::unhandled();

                QVariantMap args = g.pre.value("gitem").toMap();
                const QPointF local = g.pre.value("local").toPointF();
                args["x"] = local.x();
                args["y"] = local.y();
                args["button"] = buttonName(g.button);
                args["modifiers"] = modifiersName(g.modifiers);

                const QPoint origin = g.pre.value("origin").toPoint();
                QPoint released = origin;
                if (closing && closing->type() == QEvent::MouseButtonRelease)
                    released = view->viewport()->mapFromGlobal(
                        static_cast<QMouseEvent *>(closing)->globalPosition().toPoint());

                if ((released - origin).manhattanLength() > kClickSlop)
                {
                    const QPointF delta = view->mapToScene(released) - view->mapToScene(origin);
                    args["dx"] = delta.x();
                    args["dy"] = delta.y();
                    return Outcome::ready({makeAction(actions::DragGraphicsItem, args)});
                }
                return Outcome::ready({makeAction(
                    g.doubleClick ? actions::DoubleClickGraphicsItem : actions::ClickGraphicsItem,
                    args)});
            }
        };
    } // namespace

    void registerGraphicsViewTranslators(TranslatorRegistry &registry)
    {
        registry.add("QGraphicsView", std::make_unique<GraphicsViewTranslator>());
    }

} // namespace specter
