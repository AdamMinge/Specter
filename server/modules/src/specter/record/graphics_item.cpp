/* ----------------------------------- Local -------------------------------- */
#include "specter/record/graphics_item.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        QString nameOf(const QGraphicsItem *item)
        {
            const auto *object = item->toGraphicsObject();
            return object ? object->objectName() : QString();
        }

        bool sameKind(const QGraphicsItem *item, int type, const QString &name)
        {
            return item->type() == type && nameOf(item) == name;
        }
    } // namespace

    QVariantMap describeGraphicsItem(const QGraphicsItem *item)
    {
        const int type = item->type();
        const QString name = nameOf(item);
        int index = 0;
        if (const auto *scene = item->scene())
        {
            for (const auto *other : scene->items(Qt::AscendingOrder))
            {
                if (other == item)
                    break;
                if (sameKind(other, type, name))
                    ++index;
            }
        }
        return {{"type", type}, {"name", name}, {"index", index}};
    }

    QGraphicsItem *findGraphicsItem(const QGraphicsScene *scene, const QVariantMap &description)
    {
        if (!scene)
            return nullptr;
        const int type = description.value("type").toInt();
        const QString name = description.value("name").toString();
        int remaining = description.value("index").toInt();
        for (auto *item : scene->items(Qt::AscendingOrder))
            if (sameKind(item, type, name) && remaining-- == 0)
                return item;
        return nullptr;
    }

} // namespace specter
