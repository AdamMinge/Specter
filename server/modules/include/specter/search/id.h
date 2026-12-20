#ifndef SPECTER_SEARCH_ID_H
#define SPECTER_SEARCH_ID_H

/* ------------------------------------- Qt --------------------------------- */
#include <QString>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* ----------------------------------- ObjectId ----------------------------- */

    // The number of an object, as ObjectRegister gives it. 0 is no object.
    class LIB_SPECTER_API ObjectId
    {
    public:
        // Text that is no number gives no object.
        [[nodiscard]] static ObjectId fromString(const QString &id);

    public:
        ObjectId() = default;
        explicit ObjectId(qulonglong number) : m_number(number) {}

        [[nodiscard]] QString toString() const;
        [[nodiscard]] qulonglong number() const { return m_number; }
        [[nodiscard]] bool isNull() const { return m_number == 0; }

        [[nodiscard]] bool operator==(const ObjectId &other) const = default;

    private:
        qulonglong m_number = 0;
    };

} // namespace specter

#endif // SPECTER_SEARCH_ID_H
