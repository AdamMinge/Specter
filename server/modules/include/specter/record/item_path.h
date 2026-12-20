#ifndef SPECTER_RECORD_ITEM_PATH_H
#define SPECTER_RECORD_ITEM_PATH_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractItemModel>
#include <QModelIndex>
#include <QString>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // Ancestors of `index` only, root first: "r:c/r:c" ("" for a top-level item).
    LIB_SPECTER_API QString itemPath(const QModelIndex &index);
    // Inverse of itemPath(): invalid if any segment is malformed or out of range.
    LIB_SPECTER_API QModelIndex indexFromPath(
        const QAbstractItemModel *model, const QString &parent, int row, int column);

} // namespace specter

#endif // SPECTER_RECORD_ITEM_PATH_H
