#ifndef SPECTER_SEARCH_STRATEGY_H
#define SPECTER_SEARCH_STRATEGY_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QLatin1String>
#include <QObject>
#include <QSet>
#include <QString>
#include <QVariantMap>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // Where an object is in the tree.
    struct ObjectPlace
    {
        QString path;
        uint order_index = 0;
    };

    /* ------------------------------ SearchStrategy ---------------------------- */

    class LIB_SPECTER_API SearchStrategy
    {
    public:
        enum class Kind
        {
            Type,
            Properties,
            Path,
            OrderIndex
        };

    public:
        explicit SearchStrategy(Kind kind);
        virtual ~SearchStrategy();

        [[nodiscard]] Kind kind() const;
        // The key of a query that this one understands.
        [[nodiscard]] virtual QString key() const = 0;
        // Why nothing can ever match this value of the key, as a sentence for the user. Empty when the value is fine.
        [[nodiscard]] virtual QString problemOf(const QVariant &value) const = 0;

        [[nodiscard]] virtual bool
        matchesObjectQuery(const QObject *object, const QVariantMap &query) const = 0;
        [[nodiscard]] virtual QVariantMap
        createObjectQuery(const QObject *object) const = 0;
        // For an object whose place is known already.
        [[nodiscard]] virtual QVariantMap
        createObjectQuery(const QObject *object, const ObjectPlace &place) const;

    private:
        Kind m_kind;
    };

    /* -------------------------------- TypeSearch ------------------------------ */

    class LIB_SPECTER_API TypeSearch : public SearchStrategy
    {
    public:
        static constexpr auto type_query = "type";

    public:
        explicit TypeSearch();
        ~TypeSearch() override;

        using SearchStrategy::createObjectQuery;
        [[nodiscard]] QString key() const override { return QLatin1String(type_query); }
        [[nodiscard]] QString problemOf(const QVariant &value) const override;
        [[nodiscard]] bool matchesObjectQuery(
            const QObject *object, const QVariantMap &query) const override;
        [[nodiscard]] QVariantMap
        createObjectQuery(const QObject *object) const override;
    };

    /* ----------------------------- PropertiesSearch --------------------------- */

    class LIB_SPECTER_API PropertiesSearch : public SearchStrategy
    {
    public:
        static constexpr auto properties_query = "properties";

    public:
        explicit PropertiesSearch();
        ~PropertiesSearch() override;

        using SearchStrategy::createObjectQuery;
        [[nodiscard]] QString key() const override { return QLatin1String(properties_query); }
        [[nodiscard]] QString problemOf(const QVariant &value) const override;
        [[nodiscard]] bool matchesObjectQuery(
            const QObject *object, const QVariantMap &query) const override;
        [[nodiscard]] QVariantMap
        createObjectQuery(const QObject *object) const override;

        // The properties that a query of `object` names.
        [[nodiscard]] static const QSet<QString> &getUsedProperties(const QObject *object);

    };

    /* -------------------------------- PathSearch ------------------------------ */

    class LIB_SPECTER_API PathSearch : public SearchStrategy
    {
    public:
        static constexpr auto path_query = "path";

    public:
        explicit PathSearch();
        ~PathSearch() override;

        using SearchStrategy::createObjectQuery;
        [[nodiscard]] QString key() const override { return QLatin1String(path_query); }
        [[nodiscard]] QString problemOf(const QVariant &value) const override;
        [[nodiscard]] bool matchesObjectQuery(
            const QObject *object, const QVariantMap &query) const override;
        [[nodiscard]] QVariantMap
        createObjectQuery(const QObject *object) const override;
        [[nodiscard]] QVariantMap createObjectQuery(
            const QObject *object, const ObjectPlace &place) const override;

        // The last part of an object's path: its name, or its type when it has none.
        [[nodiscard]] static QString nameInPath(const QObject *object);
        [[nodiscard]] static QString getPath(const QObject *object);
    };

    /* ----------------------------- OrderIndexSearch --------------------------- */

    class LIB_SPECTER_API OrderIndexSearch : public SearchStrategy
    {
    public:
        static constexpr auto order_index_query = "order_index";

    public:
        explicit OrderIndexSearch();
        ~OrderIndexSearch() override;

        using SearchStrategy::createObjectQuery;
        [[nodiscard]] QString key() const override { return QLatin1String(order_index_query); }
        [[nodiscard]] QString problemOf(const QVariant &value) const override;
        [[nodiscard]] bool matchesObjectQuery(
            const QObject *object, const QVariantMap &query) const override;
        [[nodiscard]] QVariantMap
        createObjectQuery(const QObject *object) const override;
        [[nodiscard]] QVariantMap createObjectQuery(
            const QObject *object, const ObjectPlace &place) const override;

        [[nodiscard]] static uint getOrderIndex(const QObject *object);
    };

} // namespace specter

#endif // SPECTER_SEARCH_STRATEGY_H
