#ifndef SPECTER_RECORD_RESOLVER_H
#define SPECTER_RECORD_RESOLVER_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QElapsedTimer>
#include <QObject>
#include <QPointer>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/record/event.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    class Searcher;

    class LIB_SPECTER_API ObjectRefResolver
    {
    public:
        explicit ObjectRefResolver(const Searcher &searcher);

        // A query that finds exactly this object now. Where others are the same in everything, `occurrence` says which
        // one of them it is, from 1 in the order of the tree.
        [[nodiscard]] ObjectRef resolve(QObject *object) const;

    private:
        struct Last
        {
            QPointer<QObject> object;
            QString query;
            QString unambiguous;
            QElapsedTimer age;
        };

        const Searcher &m_searcher;
        mutable Last m_last;
    };

} // namespace specter

#endif // SPECTER_RECORD_RESOLVER_H
