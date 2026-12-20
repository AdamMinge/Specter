/* ----------------------------------- Local -------------------------------- */
#include "specter/search/searcher.h"

#include "specter/log/log.h"
#include "specter/search/utils.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QSet>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
#include <queue>
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* --------------------------------- Searcher ------------------------------- */

    Searcher::Searcher() = default;

    Searcher::~Searcher() = default;

    QObject *Searcher::getObject(const ObjectQuery &query) const
    {
        const auto objects = findObjects(query, 1);
        return objects.empty() ? nullptr : objects.first();
    }

    QObject *Searcher::getObject(const ObjectId &id) const { return m_register.objectOf(id); }

    ObjectId Searcher::getId(const QObject *object) const { return m_register.idOf(object); }

    ObjectId Searcher::findId(const QObject *object) const { return m_register.find(object); }

    QList<QObject *> Searcher::getObjects(const ObjectQuery &query) const
    {
        const auto objects = findObjects(query);
        return objects;
    }

    ObjectQuery Searcher::getQuery(const QObject *object) const
    {
        return getQueryFiltered(object, {});
    }

    ObjectQuery Searcher::getQuery(const QObject *object, const ObjectPlace &place) const
    {
        auto query = QVariantMap{};
        for (const auto &search_strategy : m_strategies)
            query.insert(search_strategy->createObjectQuery(object, place));
        return ObjectQuery(query);
    }

    ObjectQuery Searcher::getQueryUsingKinds(
        const QObject *object, const QSet<SearchStrategy::Kind> &kinds) const
    {
        if (!object)
            return ObjectQuery{};

        auto query = QVariantMap{};
        for (const auto &search_strategy : m_strategies)
        {
            if (kinds.contains(search_strategy->kind()))
            {
                const auto sub_query = search_strategy->createObjectQuery(object);
                query.insert(sub_query);
            }
        }

        return ObjectQuery(query);
    }

    ObjectQuery Searcher::getQueryFiltered(
        const QObject *object, const QSet<SearchStrategy::Kind> &excludeKinds) const
    {

        QSet<SearchStrategy::Kind> kinds;
        for (const auto &search_strategy : m_strategies)
        {
            if (!excludeKinds.contains(search_strategy->kind()))
            {
                kinds.insert(search_strategy->kind());
            }
        }

        return getQueryUsingKinds(object, kinds);
    }

    void Searcher::addStrategy(std::unique_ptr<SearchStrategy> &&strategy)
    {
        m_strategies.emplace_back(std::move(strategy));
    }

    namespace
    {
        // Which of the objects that match is meant, from 1; 0 stands for all of them, -1 for what cannot be one.
        qsizetype occurrenceIn(const QVariantMap &query)
        {
            const auto value = query.constFind(QLatin1String(Searcher::occurrence_query));
            if (value == query.constEnd())
                return 0;
            return isWholeNumber(*value, 1) ? qsizetype(value->toDouble()) : -1;
        }
    } // namespace

    QString Searcher::problemOf(const ObjectQuery &query) const
    {
        QStringList keys;
        for (const auto &strategy : m_strategies)
        {
            const auto key = strategy->key();
            keys.append(key);
            if (const auto value = query.m_data.constFind(key); value != query.m_data.constEnd())
            {
                if (const auto problem = strategy->problemOf(*value); !problem.isEmpty())
                    return problem;
            }
        }
        if (occurrenceIn(query.m_data) < 0)
            return QStringLiteral("'%1' has to be a whole number from 1.").arg(QLatin1String(occurrence_query));

        keys.append(QLatin1String(occurrence_query));
        for (auto it = query.m_data.cbegin(); it != query.m_data.cend(); ++it)
        {
            if (!keys.contains(it.key()))
            {
                keys.sort(); // the strategies stand in the order in which they are quick
                return QStringLiteral("The query has a key that is unknown: '%1'. There are: %2.")
                    .arg(it.key(), keys.join(QStringLiteral(", ")));
            }
        }
        return {};
    }

    QList<QObject *>
    Searcher::findObjects(const ObjectQuery &query, qsizetype limit) const
    {
        const auto occurrence = occurrenceIn(query.m_data);
        const auto says_something = std::any_of(
            m_strategies.begin(), m_strategies.end(),
            [&query](const auto &strategy) { return query.m_data.contains(strategy->key()); });
        if (!says_something || occurrence < 0)
            return {};
        const auto wanted = occurrence > 0 ? occurrence : limit;

        auto objects = std::queue<QObject *>{};
        for (auto *window : getTopLevelObjects())
            objects.push(window);

        auto found_objects = QList<QObject *>{};
        while (!objects.empty() && found_objects.size() < wanted)
        {
            auto object = objects.front();
            objects.pop();

            const auto matches_query = std::all_of(
                m_strategies.begin(), m_strategies.end(),
                [object, &query](const auto &search_strategy)
                {
                    return search_strategy->matchesObjectQuery(object, query.m_data);
                });

            if (matches_query)
                found_objects.push_back(object);

            for (const auto &child : object->children())
                objects.push(child);
        }

        if (occurrence > 0)
            found_objects = found_objects.size() == occurrence
                                ? QList<QObject *>{found_objects.last()}
                                : QList<QObject *>{};

        qCDebug(
            log::lcSearch, "findObjects: %lld match(es), limit %lld",
            static_cast<long long>(found_objects.size()),
            static_cast<long long>(limit));
        return found_objects;
    }

} // namespace specter
