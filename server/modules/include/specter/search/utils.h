#ifndef SPECTER_SEARCH_UTILS_H
#define SPECTER_SEARCH_UTILS_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QObject>
#include <QVariant>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // Specter's own widgets, such as the marker's frame: they are no part of the application.
    LIB_SPECTER_API bool isOwn(const QObject *object);

    // Parentless top-level widgets without Specter's own, in a deterministic order, independent of the
    // process's hash seed: by objectName and class name, then twins (same name and
    // class) in the order a search first saw them (visible first, then by window title,
    // when first seen together). The order of living windows never changes.
    LIB_SPECTER_API QObjectList getTopLevelObjects();

    // A number such as 3 or 3.0 that is not less than `least`.
    bool isWholeNumber(const QVariant &value, double least);

    // Same objectName and class name: top-level windows a query cannot tell apart by path.
    bool isSameTopLevelKind(const QObject *a, const QObject *b);

} // namespace specter

#endif // SPECTER_SEARCH_UTILS_H
