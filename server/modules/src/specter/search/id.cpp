/* ----------------------------------- Local -------------------------------- */
#include "specter/search/id.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* ----------------------------------- ObjectId ----------------------------- */

    ObjectId ObjectId::fromString(const QString &id) { return ObjectId(id.toULongLong()); }

    QString ObjectId::toString() const { return QString::number(m_number); }

} // namespace specter
