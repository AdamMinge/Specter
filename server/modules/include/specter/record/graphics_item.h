#ifndef SPECTER_RECORD_GRAPHICS_ITEM_H
#define SPECTER_RECORD_GRAPHICS_ITEM_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QGraphicsItem>
#include <QGraphicsScene>
#include <QVariantMap>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // Identifies a scene item the way a script can find it again: `type` (QGraphicsItem::type()),
    // `name` (objectName of a QGraphicsObject, else "") and `index`, the position among the
    // scene items with the same type and name in stacking order (bottom first).
    LIB_SPECTER_API QVariantMap describeGraphicsItem(const QGraphicsItem *item);
    // Inverse of describeGraphicsItem(): null if the scene has no such item.
    LIB_SPECTER_API QGraphicsItem *findGraphicsItem(
        const QGraphicsScene *scene, const QVariantMap &description);

} // namespace specter

#endif // SPECTER_RECORD_GRAPHICS_ITEM_H
