/* ----------------------------------- Local -------------------------------- */
#include "specter/search/strategy.h"

#include "specter/search/utils.h"
#include "specter/service/value.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QCheckBox>
#include <QComboBox>
#include <QLabel>
#include <QLineEdit>
#include <QMenu>
#include <QMetaProperty>
#include <QPlainTextEdit>
#include <QProgressBar>
#include <QPushButton>
#include <QRadioButton>
#include <QScrollBar>
#include <QSlider>
#include <QTabWidget>
#include <QTableWidget>
#include <QVariantMap>
#include <QWidget>

#include <QHash>
#include <QMetaObject>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
/* -------------------------------------------------------------------------- */

namespace
{

    bool regexCompare(const QVariant &variant, const QString &subject)
    {
        if (!variant.canConvert<QString>())
            return false;

        static QHash<QString, QRegularExpression> cache;

        const auto pattern = variant.toString();
        auto it = cache.find(pattern);
        if (it == cache.end())
        {
            if (cache.size() > 256)
                cache.clear();
            it = cache.insert(pattern, QRegularExpression(pattern));
        }

        if (!it->isValid())
        {
            return false;
        }

        return it->match(subject).hasMatch();
    }

    QString problemOfPattern(const QString &key, const QVariant &value)
    {
        if (value.typeId() != QMetaType::QString)
            return QStringLiteral("'%1' has to be a text.").arg(key);
        const QRegularExpression pattern(value.toString());
        if (pattern.isValid())
            return {};
        return QStringLiteral("'%1' is not a regular expression: %2 at character %3 of %4")
            .arg(key, pattern.errorString())
            .arg(pattern.patternErrorOffset())
            .arg(pattern.pattern());
    }

    bool isPlain(QMetaType type)
    {
        const auto id = type.id();
        return id == QMetaType::QString || id == QMetaType::Bool || id == QMetaType::Int || id == QMetaType::Double;
    }

    // Protobuf's own MessageDifferencer would do it, but GCC does not compile its header together with -fsanitize=undefined.
    bool isSame(const google::protobuf::Value &a, const google::protobuf::Value &b)
    {
        using google::protobuf::Value;

        if (a.kind_case() != b.kind_case())
            return false;
        switch (a.kind_case())
        {
        case Value::kNumberValue:
            return a.number_value() == b.number_value();
        case Value::kStringValue:
            return a.string_value() == b.string_value();
        case Value::kBoolValue:
            return a.bool_value() == b.bool_value();
        case Value::kListValue:
        {
            const auto &values = a.list_value().values();
            const auto &others = b.list_value().values();
            return std::equal(values.begin(), values.end(), others.begin(), others.end(), isSame);
        }
        case Value::kStructValue:
        {
            const auto &fields = a.struct_value().fields();
            const auto &others = b.struct_value().fields();
            return fields.size() == others.size() && std::all_of(
                                                         fields.begin(), fields.end(),
                                                         [&others](const auto &field)
                                                         {
                                                             const auto other = others.find(field.first);
                                                             return other != others.end() && isSame(field.second, other->second);
                                                         });
        }
        default: // null, or nothing at all
            return true;
        }
    }

    // Whether a property has the value that a query names. A query is JSON: a date, a shortcut or an enum is in it what a
    // client reads of such a property, see service/value.h. Of a font or a gadget it may say only a part.
    bool hasValue(const QVariant &property, const QVariant &wanted)
    {
        if (property == wanted)
            return true;
        if (!property.isValid() || isPlain(property.metaType()))
            return false; // most of the many objects that a search looks at end here
        const auto converted =
            specter::convertIntoVariant(specter::convertIntoValue(wanted), property.metaType(), property);
        if (!converted.isValid())
            return false;
        return property.metaType().isEqualityComparable()
                   ? converted == property
                   : isSame(specter::convertIntoValue(converted), specter::convertIntoValue(property));
    }

} // namespace

namespace specter
{

    /* ------------------------------ SearchStrategy ---------------------------- */

    SearchStrategy::SearchStrategy(Kind kind) : m_kind(kind) {}

    SearchStrategy::~SearchStrategy() = default;

    SearchStrategy::Kind SearchStrategy::kind() const { return m_kind; }

    QVariantMap SearchStrategy::createObjectQuery(
        const QObject *object, const ObjectPlace &place) const
    {
        Q_UNUSED(place);
        return createObjectQuery(object);
    }

    /* -------------------------------- TypeSearch ------------------------------ */

    TypeSearch::TypeSearch() : SearchStrategy(Kind::Type) {}

    TypeSearch::~TypeSearch() = default;

    QString TypeSearch::problemOf(const QVariant &value) const { return problemOfPattern(key(), value); }

    bool TypeSearch::matchesObjectQuery(
        const QObject *object, const QVariantMap &query) const
    {
        if (query.contains(type_query))
        {
            return regexCompare(query[type_query], object->metaObject()->className());
        }

        return true;
    }

    QVariantMap TypeSearch::createObjectQuery(const QObject *object) const
    {
        auto query = QVariantMap{};
        query[type_query] = object->metaObject()->className();

        return query;
    }

    /* ----------------------------- PropertiesSearch --------------------------- */

    PropertiesSearch::PropertiesSearch() : SearchStrategy(Kind::Properties) {}

    PropertiesSearch::~PropertiesSearch() = default;

    QString PropertiesSearch::problemOf(const QVariant &value) const
    {
        return value.typeId() == QMetaType::QVariantMap
                   ? QString()
                   : QStringLiteral("'%1' has to be an object with names and values: {\"text\": \"OK\"}.").arg(key());
    }

    bool PropertiesSearch::matchesObjectQuery(
        const QObject *object, const QVariantMap &query) const
    {
        if (query.contains(properties_query))
        {
            const auto properties = query[properties_query].toMap();
            for (auto it = properties.begin(); it != properties.end(); ++it)
            {
                if (!hasValue(object->property(it.key().toUtf8().data()), it.value()))
                    return false;
            }
        }

        return true;
    }

    QVariantMap PropertiesSearch::createObjectQuery(const QObject *object) const
    {
        auto query = QVariantMap{};
        auto properties = QVariantMap{};

        const auto &used_properties = getUsedProperties(object);
        for (const auto &property : used_properties)
        {

            if (auto value = object->property(property.toUtf8().data());
                value.isValid())
            {
                properties[property] = value;
            }
        }

        query[properties_query] = properties;

        return query;
    }

    namespace
    {
        template <typename WIDGET>
        void use(QHash<const QMetaObject *, QSet<QString>> &all, const QSet<QString> &own = {})
        {
            all.insert(&WIDGET::staticMetaObject, QSet<QString>{"objectName", "visible", "enabled"} + own);
        }

        // By the class itself, not by the number that Qt gives it as a type. To ask for that number enters the class into Qt's
        // list of types, with a pointer into the library that it comes from; and a search asks for every object there is. When
        // the application unloads that library, a plugin, the next look into the list crashes.
        QHash<const QMetaObject *, QSet<QString>> usedProperties()
        {
            QHash<const QMetaObject *, QSet<QString>> all;
            use<QWidget>(all);
            use<QPushButton>(all, {"text"});
            use<QLineEdit>(all, {"placeholderText"});
            use<QPlainTextEdit>(all, {"placeholderText"});
            use<QLabel>(all, {"text"});
            use<QMenu>(all, {"title"});
            use<QAction>(all, {"text"});
            use<QCheckBox>(all, {"text"});
            use<QComboBox>(all, {"editable"});
            use<QRadioButton>(all, {"text"});
            use<QAbstractSlider>(all, {"maximum", "minimum"});
            use<QProgressBar>(all, {"maximum", "minimum"});
            return all;
        }
    } // namespace

    const QSet<QString> &PropertiesSearch::getUsedProperties(const QObject *object)
    {
        static const auto all = usedProperties();
        static const QSet<QString> none;
        for (const auto *type = object->metaObject(); type; type = type->superClass())
        {
            if (const auto used = all.constFind(type); used != all.constEnd())
                return *used;
        }
        return none;
    }

    /* -------------------------------- PathSearch ------------------------------ */

    PathSearch::PathSearch() : SearchStrategy(Kind::Path) {}

    PathSearch::~PathSearch() = default;

    QString PathSearch::problemOf(const QVariant &value) const { return problemOfPattern(key(), value); }

    bool PathSearch::matchesObjectQuery(
        const QObject *object, const QVariantMap &query) const
    {
        if (query.contains(path_query))
        {
            return regexCompare(query[path_query].toString(), getPath(object));
        }

        return true;
    }

    QVariantMap PathSearch::createObjectQuery(const QObject *object) const
    {
        auto query = QVariantMap{};
        query[path_query] = getPath(object);

        return query;
    }

    QVariantMap PathSearch::createObjectQuery(
        const QObject *object, const ObjectPlace &place) const
    {
        Q_UNUSED(object);
        return {{path_query, place.path}};
    }

    QString PathSearch::nameInPath(const QObject *object)
    {
        const auto name = object->objectName();
        return name.isEmpty() ? QString::fromLatin1(object->metaObject()->className()) : name;
    }

    QString PathSearch::getPath(const QObject *object)
    {
        auto current_object = object;
        auto objects_path = QStringList{};

        while (current_object)
        {
            objects_path.prepend(nameInPath(current_object));
            current_object = current_object->parent();
        }

        return objects_path.join("/");
    }

    /* ----------------------------- OrderIndexSearch --------------------------- */

    OrderIndexSearch::OrderIndexSearch() : SearchStrategy(Kind::OrderIndex) {}

    OrderIndexSearch::~OrderIndexSearch() = default;

    QString OrderIndexSearch::problemOf(const QVariant &value) const
    {
        return isWholeNumber(value, 0) ? QString() : QStringLiteral("'%1' has to be a whole number from 0.").arg(key());
    }

    bool OrderIndexSearch::matchesObjectQuery(
        const QObject *object, const QVariantMap &query) const
    {
        const auto wanted = query.constFind(QLatin1String(order_index_query));
        if (wanted == query.constEnd())
            return true;
        // Asks who is at that place, not for the place of this one: that takes seconds among thousands of siblings.
        if (const auto *parent = object->parent())
        {
            const uint index = wanted->toUInt();
            return *wanted == QVariant(index) && parent->children().value(index) == object;
        }
        return getOrderIndex(object) == *wanted;
    }

    QVariantMap OrderIndexSearch::createObjectQuery(const QObject *object) const
    {
        auto query = QVariantMap{};
        query[order_index_query] = getOrderIndex(object);

        return query;
    }

    QVariantMap OrderIndexSearch::createObjectQuery(
        const QObject *object, const ObjectPlace &place) const
    {
        Q_UNUSED(object);
        return {{order_index_query, place.order_index}};
    }

    uint OrderIndexSearch::getOrderIndex(const QObject *object)
    {
        if (auto parent = object->parent(); parent)
        {
            return parent->children().indexOf(object);
        }

        // A top-level window is counted only among the windows its path cannot tell apart,
        // so unrelated windows opening or closing do not shift its index.
        uint index = 0;
        for (const auto *top_object : getTopLevelObjects())
        {
            if (top_object == object)
                return index;
            if (isSameTopLevelKind(top_object, object))
                ++index;
        }
        return static_cast<uint>(-1);
    }

} // namespace specter
