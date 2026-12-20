#ifndef SPECTER_SEARCH_REGISTER_H
#define SPECTER_SEARCH_REGISTER_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QHash>
#include <QObject>
#include <QPointer>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/search/id.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* -------------------------------- ObjectRegister -------------------------- */

    // Gives the application's objects numbers and finds them again by these. A number is never used twice: when its object
    // is gone, it stands for nothing, also when a new object lies at the same address. Addresses as ids could not tell.
    //
    // Only for the GUI thread and only for its objects: another thread may delete its own at any moment.
    class LIB_SPECTER_API ObjectRegister
    {
    public:
        ObjectRegister();

        // No id for nullptr and for an object of another thread.
        [[nodiscard]] ObjectId idOf(const QObject *object);
        // The same, but an object that has no number yet gets none. It looks at the address only, so it is also good for
        // an object that is being built or deleted.
        [[nodiscard]] ObjectId find(const QObject *object) const;
        // nullptr when the object is gone.
        [[nodiscard]] QObject *objectOf(ObjectId id) const;

        // Objects that have a number; it may still count some that are gone.
        [[nodiscard]] qsizetype size() const { return m_objects.size(); }

    private:
        void forgetTheGone();

    private:
        QHash<qulonglong, QPointer<QObject>> m_objects;
        QHash<const QObject *, qulonglong> m_numbers;
        qulonglong m_last;
        qsizetype m_forget_at;
    };

} // namespace specter

#endif // SPECTER_SEARCH_REGISTER_H
