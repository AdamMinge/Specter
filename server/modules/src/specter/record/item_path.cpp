/* ----------------------------------- Local -------------------------------- */
#include "specter/record/item_path.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QStringList>
/* -------------------------------------------------------------------------- */

namespace specter
{

    QString itemPath(const QModelIndex &index)
    {
        QStringList parts;
        for (auto p = index.parent(); p.isValid(); p = p.parent())
            parts.prepend(QStringLiteral("%1:%2").arg(p.row()).arg(p.column()));
        return parts.join('/');
    }

    QModelIndex indexFromPath(
        const QAbstractItemModel *model, const QString &parent, int row, int column)
    {
        if (!model)
            return {};
        QModelIndex p;
        for (const auto &seg : parent.split('/', Qt::SkipEmptyParts))
        {
            const auto rc = seg.split(':');
            if (rc.size() != 2)
                return {};
            bool rowOk = false;
            bool colOk = false;
            const int r = rc[0].toInt(&rowOk);
            const int c = rc[1].toInt(&colOk);
            if (!rowOk || !colOk)
                return {};
            p = model->index(r, c, p);
            if (!p.isValid())
                return {};
        }
        return model->index(row, column, p); // invalid if out of range
    }

} // namespace specter
