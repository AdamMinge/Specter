#ifndef SPECTER_SEARCH_SEARCHER_H
#define SPECTER_SEARCH_SEARCHER_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QObject>
/* --------------------------------- Standard ------------------------------- */
#include <limits>
#include <list>
#include <memory>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/search/id.h"
#include "specter/search/query.h"
#include "specter/search/register.h"
#include "specter/search/strategy.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* ----------------------------------- Searcher ----------------------------- */

    // Finds objects by queries and by ids. Only for the GUI thread.
    //
    // A query names keys (type, properties, path, order_index), and an object has to match all of them. One more key,
    // `occurrence`, picks one of those that match: 1 is the first in the order in which getObjects() gives them, window by
    // window and parents before children. A query without any key that is known finds nothing.
    class LIB_SPECTER_API Searcher : public QObject
    {
        Q_OBJECT

    public:
        static constexpr auto occurrence_query = "occurrence";

    public:
        explicit Searcher();
        ~Searcher() override;

        [[nodiscard]] QObject *getObject(const ObjectQuery &query) const;
        [[nodiscard]] QList<QObject *> getObjects(const ObjectQuery &query) const;
        // Why this query can never find anything, as a sentence for the user: a pattern that is no regular expression, a key
        // that is misspelled. Empty when it can, and for a query that says nothing.
        [[nodiscard]] QString problemOf(const ObjectQuery &query) const;

        // The object with this id, nullptr when it is gone. It need not be in the tree.
        [[nodiscard]] QObject *getObject(const ObjectId &id) const;
        [[nodiscard]] ObjectId getId(const QObject *object) const;
        // No id for an object that nobody has asked for; also for objects that are being built or deleted.
        [[nodiscard]] ObjectId findId(const QObject *object) const;

        [[nodiscard]] ObjectQuery getQuery(const QObject *object) const;
        // The same for one whose place is known: it saves looking for it, which takes long among many siblings.
        [[nodiscard]] ObjectQuery getQuery(const QObject *object, const ObjectPlace &place) const;
        [[nodiscard]] ObjectQuery getQueryUsingKinds(
            const QObject *object, const QSet<SearchStrategy::Kind> &kinds) const;
        [[nodiscard]] ObjectQuery getQueryFiltered(
            const QObject *object,
            const QSet<SearchStrategy::Kind> &excludeKinds) const;

        void addStrategy(std::unique_ptr<SearchStrategy> &&strategy);

    private:
        [[nodiscard]] QList<QObject *> findObjects(
            const ObjectQuery &query,
            qsizetype limit = std::numeric_limits<qsizetype>::max()) const;

    private:
        std::list<std::unique_ptr<SearchStrategy>> m_strategies;
        mutable ObjectRegister m_register;
    };

} // namespace specter

#endif // SPECTER_SEARCH_SEARCHER_H
