/* ----------------------------------- Local -------------------------------- */
#include "specter/service/value.h"

#include "specter/module.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QBrush>
#include <QColor>
#include <QDateTime>
#include <QFont>
#include <QKeySequence>
#include <QLine>
#include <QLocale>
#include <QMargins>
#include <QMetaEnum>
#include <QMetaObject>
#include <QMetaProperty>
#include <QPalette>
#include <QRect>
#include <QRegularExpression>
#include <QSequentialIterable>
#include <QSizePolicy>
#include <QUrl>
#include <QUuid>
/* --------------------------------- Standard ------------------------------- */
#include <cmath>
#include <cstring>
#include <limits>
#include <type_traits>
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        using google::protobuf::Value;
        using Fields = google::protobuf::Map<std::string, Value>;

        constexpr int kDeepest = 12; // a gadget or a map may contain itself

        Value toValue(const QVariant &variant, int depth);

        /* ------------------------------- Building a struct ------------------------ */

        class Struct
        {
        public:
            explicit Struct(const char *type) { set("type", QLatin1String(type)); }

            Struct &set(const char *name, double number)
            {
                field(name).set_number_value(number);
                return *this;
            }
            Struct &set(const char *name, int number) { return set(name, double(number)); }
            Struct &set(const char *name, bool truth)
            {
                field(name).set_bool_value(truth);
                return *this;
            }
            Struct &set(const char *name, const QString &text)
            {
                field(name).set_string_value(text.toStdString());
                return *this;
            }
            Struct &set(const char *name, Value value)
            {
                field(name) = std::move(value);
                return *this;
            }
            operator Value() const { return m_value; }

        private:
            Value &field(const char *name)
            {
                return (*m_value.mutable_struct_value()->mutable_fields())[name];
            }

            Value m_value;
        };

        Value textValue(const QString &text)
        {
            Value value;
            value.set_string_value(text.toStdString());
            return value;
        }

        Value numberValue(double number)
        {
            Value value;
            value.set_number_value(number);
            return value;
        }

        // The protocol's numbers are doubles, which hold every whole number only up to 2^53. One that would not arrive as it
        // is becomes a text: the last digits of an id count. The way back takes such a text for a number.
        template <typename NUMBER>
        Value longValue(NUMBER number)
        {
            const auto sent = double(number);
            const bool arrives = sent < std::ldexp(1.0, std::numeric_limits<NUMBER>::digits) && NUMBER(sent) == number;
            return arrives ? numberValue(sent) : textValue(QString::number(number));
        }

        /* --------------------------------- Enums ---------------------------------- */

        // The keys of an enum or of flags, when Qt knows them: "Qt::Alignment", "QFlags<Qt::AlignmentFlag>".
        QMetaEnum enumOf(QMetaType type)
        {
            const auto *scope = type.metaObject();
            if (!scope)
                return {};
            QByteArray name = type.name();
            if (name.startsWith("QFlags<") && name.endsWith('>'))
                name = name.sliced(7, name.size() - 8);
            const auto colons = name.lastIndexOf("::");
            if (colons >= 0)
                name = name.sliced(colons + 2);
            return scope->enumerator(scope->indexOfEnumerator(name.constData()));
        }

        QByteArray nameOf(QMetaType type, const QMetaEnum &keys)
        {
            return keys.isValid() && qstrlen(keys.scope()) > 0
                       ? QByteArray(keys.scope()) + "::" + keys.name()
                       : QByteArray(type.name());
        }

        qint64 numberOfEnum(const QVariant &variant)
        {
            const auto type = variant.metaType();
            const auto is_unsigned = type.flags().testFlag(QMetaType::IsUnsignedEnumeration);
            const void *data = variant.constData();
            switch (type.sizeOf())
            {
            case 1:
                return is_unsigned ? qint64(*static_cast<const quint8 *>(data))
                                   : qint64(*static_cast<const qint8 *>(data));
            case 2:
                return is_unsigned ? qint64(*static_cast<const quint16 *>(data))
                                   : qint64(*static_cast<const qint16 *>(data));
            case 4:
                return is_unsigned ? qint64(*static_cast<const quint32 *>(data))
                                   : qint64(*static_cast<const qint32 *>(data));
            case 8:
                return *static_cast<const qint64 *>(data);
            default:
                return 0;
            }
        }

        QVariant enumFromNumber(QMetaType type, qint64 number)
        {
            // Keys with the highest bit set are negative for Qt, whatever the enum's own type says.
            const auto bits = int(type.sizeOf()) * 8;
            if (bits < 64 && (number < -(qint64(1) << (bits - 1)) || number >= (qint64(1) << bits)))
                return {};

            QVariant variant(type);
            void *data = variant.data();
            switch (type.sizeOf())
            {
            case 1:
                *static_cast<qint8 *>(data) = qint8(number);
                return variant;
            case 2:
                *static_cast<qint16 *>(data) = qint16(number);
                return variant;
            case 4:
                *static_cast<qint32 *>(data) = qint32(number);
                return variant;
            case 8:
                *static_cast<qint64 *>(data) = number;
                return variant;
            default:
                return {};
            }
        }

        // Several keys may have one number, AlignRight and AlignTrailing. Qt takes the last one; the first is the usual
        // word.
        QByteArray keysOf(const QMetaEnum &keys, int number)
        {
            if (!keys.isValid())
                return {};
            if (!keys.isFlag())
                return keys.valueToKey(number);
            QByteArrayList names;
            for (const auto &name : keys.valueToKeys(number).split('|'))
                names << (name.isEmpty() ? name : QByteArray(keys.valueToKey(keys.keyToValue(name.constData()))));
            return names.join('|');
        }

        Value enumValue(const QVariant &variant)
        {
            const auto type = variant.metaType();
            const auto keys = enumOf(type);
            const auto number = numberOfEnum(variant);
            return Struct(nameOf(type, keys).constData())
                .set("keys", QString::fromLatin1(keysOf(keys, int(number))))
                .set("value", double(number));
        }

        /* ---------------------------------- To ------------------------------------ */

        Value objectValue(const QObject *object)
        {
            if (!object)
                return {};
            // An object of another thread may be gone at any moment: it gets no id, and nothing of it is read.
            const auto id = searcher().getId(object);
            if (id.isNull())
                return Struct("QObject");
            return Struct(object->metaObject()->className())
                .set("name", object->objectName())
                .set("id", id.toString());
        }

        bool hasFields(QMetaType type)
        {
            return type.flags().testFlag(QMetaType::IsGadget) && type.metaObject() && type.metaObject()->propertyCount() > 0;
        }

        Value gadgetValue(const QVariant &variant, int depth)
        {
            const auto *type = variant.metaType().metaObject();
            auto gadget = Struct(type->className());
            for (int i = 0; i < type->propertyCount(); ++i)
            {
                const auto property = type->property(i);
                if (property.isReadable())
                    gadget.set(
                        property.name(), toValue(property.readOnGadget(variant.constData()), depth + 1));
            }
            return gadget;
        }

        // Empty for a color that was never set. Its name would be the one of black.
        QString nameOf(const QColor &color) { return color.isValid() ? color.name(QColor::HexArgb) : QString(); }

        Value fontValue(const QFont &font)
        {
            auto value = Struct("QFont");
            value.set("family", font.family())
                .set("bold", font.bold())
                .set("italic", font.italic())
                .set("underline", font.underline())
                .set("strike_out", font.strikeOut())
                .set("weight", int(font.weight()));
            // One of the two is set, the other one is -1.
            if (font.pointSizeF() > 0)
                value.set("size", font.pointSizeF());
            else
                value.set("pixel_size", font.pixelSize());
            return value;
        }

        // "Expanding", as the enum calls it.
        QString nameOf(QSizePolicy::Policy policy)
        {
            return QString::fromLatin1(QMetaEnum::fromType<QSizePolicy::Policy>().valueToKey(policy));
        }

        Value sizePolicyValue(const QSizePolicy &policy)
        {
            return Struct("QSizePolicy")
                .set("horizontal", nameOf(policy.horizontalPolicy()))
                .set("vertical", nameOf(policy.verticalPolicy()))
                .set("horizontal_stretch", policy.horizontalStretch())
                .set("vertical_stretch", policy.verticalStretch());
        }

        constexpr std::pair<const char *, QPalette::ColorGroup> kColorGroups[] = {
            {"active", QPalette::Active}, {"inactive", QPalette::Inactive}, {"disabled", QPalette::Disabled}};

        Value paletteValue(const QPalette &palette)
        {
            const auto roles = QMetaEnum::fromType<QPalette::ColorRole>();
            auto value = Struct("QPalette");
            for (const auto &[name, group] : kColorGroups)
            {
                Value colors;
                auto *fields = colors.mutable_struct_value()->mutable_fields();
                for (int i = 0; i < QPalette::NColorRoles; ++i)
                {
                    if (const auto role = QPalette::ColorRole(i); role != QPalette::NoRole)
                        (*fields)[roles.valueToKey(i)] = textValue(nameOf(palette.color(group, role)));
                }
                value.set(name, std::move(colors));
            }
            return value;
        }

        template <typename TIME>
        QString isoOf(const TIME &time, bool has_ms)
        {
            return time.toString(has_ms ? Qt::ISODateWithMs : Qt::ISODate);
        }

        Value toValue(const QVariant &variant, int depth)
        {
            if (!variant.isValid() || depth > kDeepest)
                return {};

            const auto type = variant.metaType();
            switch (type.id())
            {
            case QMetaType::QString:
                return textValue(variant.toString());
            case QMetaType::QByteArray:
                return textValue(QString::fromUtf8(variant.toByteArray()));
            case QMetaType::QChar:
                return textValue(QString(variant.toChar()));

            case QMetaType::Bool:
            {
                Value value;
                value.set_bool_value(variant.toBool());
                return value;
            }
            case QMetaType::Long:
            case QMetaType::LongLong:
                return longValue(variant.toLongLong());
            case QMetaType::ULong:
            case QMetaType::ULongLong:
                return longValue(variant.toULongLong());
            case QMetaType::Int:
            case QMetaType::UInt:
            case QMetaType::Short:
            case QMetaType::UShort:
            case QMetaType::Char:
            case QMetaType::SChar:
            case QMetaType::UChar:
            case QMetaType::Float:
            case QMetaType::Double:
                return numberValue(variant.toDouble());

            case QMetaType::QRect:
            {
                const auto r = variant.toRect();
                return Struct("QRect").set("x", r.x()).set("y", r.y()).set("width", r.width()).set("height", r.height());
            }
            case QMetaType::QRectF:
            {
                const auto r = variant.toRectF();
                return Struct("QRectF").set("x", r.x()).set("y", r.y()).set("width", r.width()).set("height", r.height());
            }
            case QMetaType::QPoint:
            {
                const auto p = variant.toPoint();
                return Struct("QPoint").set("x", p.x()).set("y", p.y());
            }
            case QMetaType::QPointF:
            {
                const auto p = variant.toPointF();
                return Struct("QPointF").set("x", p.x()).set("y", p.y());
            }
            case QMetaType::QSize:
            {
                const auto s = variant.toSize();
                return Struct("QSize").set("width", s.width()).set("height", s.height());
            }
            case QMetaType::QSizeF:
            {
                const auto s = variant.toSizeF();
                return Struct("QSizeF").set("width", s.width()).set("height", s.height());
            }
            case QMetaType::QLine:
            {
                const auto l = variant.toLine();
                return Struct("QLine").set("x1", l.x1()).set("y1", l.y1()).set("x2", l.x2()).set("y2", l.y2());
            }
            case QMetaType::QLineF:
            {
                const auto l = variant.toLineF();
                return Struct("QLineF").set("x1", l.x1()).set("y1", l.y1()).set("x2", l.x2()).set("y2", l.y2());
            }

            case QMetaType::QDateTime:
            {
                const auto t = variant.toDateTime();
                return Struct("QDateTime").set("iso", isoOf(t, t.time().msec() != 0));
            }
            case QMetaType::QDate:
                return Struct("QDate").set("iso", variant.toDate().toString(Qt::ISODate));
            case QMetaType::QTime:
            {
                const auto t = variant.toTime();
                return Struct("QTime").set("iso", isoOf(t, t.msec() != 0));
            }

            case QMetaType::QColor:
                return Struct("QColor").set("rgba", nameOf(variant.value<QColor>()));
            case QMetaType::QBrush:
                return Struct("QBrush")
                    .set("rgba", nameOf(variant.value<QBrush>().color()))
                    .set("style", int(variant.value<QBrush>().style()));
            case QMetaType::QFont:
                return fontValue(variant.value<QFont>());
            case QMetaType::QPalette:
                return paletteValue(variant.value<QPalette>());
            case QMetaType::QSizePolicy:
                return sizePolicyValue(variant.value<QSizePolicy>());
            case QMetaType::QKeySequence:
                return Struct("QKeySequence")
                    .set("text", variant.value<QKeySequence>().toString(QKeySequence::PortableText));
            case QMetaType::QUrl:
                return Struct("QUrl").set("text", variant.toUrl().toString());
            case QMetaType::QUuid:
                return Struct("QUuid").set("text", variant.toUuid().toString());
            case QMetaType::QLocale:
                return Struct("QLocale").set("text", variant.toLocale().name());
            case QMetaType::QRegularExpression:
                return Struct("QRegularExpression")
                    .set("text", variant.toRegularExpression().pattern())
                    .set("options", int(variant.toRegularExpression().patternOptions()));

            case QMetaType::QStringList:
            {
                Value value;
                auto *list = value.mutable_list_value();
                for (const auto &text : variant.toStringList())
                    *list->add_values() = textValue(text);
                return value;
            }
            case QMetaType::QVariantMap:
            case QMetaType::QVariantHash:
            {
                Value value;
                auto *fields = value.mutable_struct_value()->mutable_fields();
                const auto map = variant.toMap();
                for (auto it = map.cbegin(); it != map.cend(); ++it)
                    (*fields)[it.key().toStdString()] = toValue(it.value(), depth + 1);
                return value;
            }
            default:
                break;
            }

            if (type.flags().testFlag(QMetaType::IsEnumeration))
                return enumValue(variant);
            if (type.flags().testFlag(QMetaType::PointerToQObject))
                return objectValue(variant.value<QObject *>());
            if (type == QMetaType::fromType<QMargins>())
            {
                const auto m = variant.value<QMargins>();
                return Struct("QMargins").set("left", m.left()).set("top", m.top()).set("right", m.right()).set("bottom", m.bottom());
            }
            if (type == QMetaType::fromType<QMarginsF>())
            {
                const auto m = variant.value<QMarginsF>();
                return Struct("QMarginsF").set("left", m.left()).set("top", m.top()).set("right", m.right()).set("bottom", m.bottom());
            }
            // Lists of any type, the sizes of a splitter for example.
            if (variant.canConvert<QSequentialIterable>())
            {
                Value value;
                auto *list = value.mutable_list_value();
                for (const auto &item : variant.value<QSequentialIterable>())
                    *list->add_values() = toValue(item, depth + 1);
                return value;
            }
            // One without properties has nothing to show, and would come back as one with nothing in it.
            if (hasFields(type))
                return gadgetValue(variant, depth);
            // A type of the application that has told Qt its text.
            if (type.id() >= QMetaType::User && variant.canConvert<QString>())
                return Struct(type.name()).set("text", variant.toString());
            return {};
        }

        /* ------------------------------ Numbers that fit -------------------------- */

        // The number if NUMBER can hold it, else an invalid value: cut off or turned around it would be another number, and
        // nobody would know.
        template <typename NUMBER>
        QVariant wholeFrom(double number)
        {
            const double end = std::ldexp(1.0, std::numeric_limits<NUMBER>::digits);
            const double first = std::is_signed_v<NUMBER> ? -end : 0;
            if (!(number >= first && number < end) || number != std::floor(number)) // NaN compares as false
                return {};
            return QVariant::fromValue(NUMBER(number));
        }

        template <typename NUMBER>
        QVariant wholeFrom(const QVariant &given)
        {
            using Widest = std::conditional_t<std::is_signed_v<NUMBER>, qint64, quint64>;
            switch (given.typeId())
            {
            case QMetaType::Bool:
                return QVariant::fromValue(NUMBER(given.toBool()));
            case QMetaType::Double:
            case QMetaType::LongLong: // an enum, see structFrom
                return wholeFrom<NUMBER>(given.toDouble());
            case QMetaType::QString:
            {
                bool ok = false;
                Widest number;
                if constexpr (std::is_signed_v<NUMBER>)
                    number = given.toString().toLongLong(&ok);
                else
                    number = given.toString().toULongLong(&ok);
                return ok && Widest(NUMBER(number)) == number ? QVariant::fromValue(NUMBER(number)) : QVariant();
            }
            default:
                return {};
            }
        }

        // Tables of test data have their truth values as texts.
        QVariant truthFrom(const QVariant &given)
        {
            switch (given.typeId())
            {
            case QMetaType::Double:
            case QMetaType::LongLong:
                return given.toDouble() == 1 ? QVariant(true) : given.toDouble() == 0 ? QVariant(false) : QVariant();
            case QMetaType::QString:
            {
                const auto word = given.toString().trimmed().toLower();
                if (word == "true" || word == "yes" || word == "1")
                    return true;
                if (word == "false" || word == "no" || word == "0")
                    return false;
                return {};
            }
            default:
                return {};
            }
        }

        /* ---------------------------------- From ---------------------------------- */

        class Reader
        {
        public:
            explicit Reader(const Fields &fields) : m_fields(fields) {}

            [[nodiscard]] bool has(const char *name) const { return m_fields.contains(name); }
            [[nodiscard]] double number(const char *name) const { return field(name).number_value(); }
            // A number such as 3.0 that has to be whole. Half a pixel is rounded: who computes the middle of something gets one.
            [[nodiscard]] int whole(const char *name) const
            {
                const auto number = wholeFrom<int>(std::round(this->number(name)));
                m_fits &= number.isValid();
                return number.toInt();
            }
            // False when a number was none, or far too large.
            [[nodiscard]] bool fits() const { return m_fits; }
            [[nodiscard]] bool truth(const char *name) const { return field(name).bool_value(); }
            [[nodiscard]] QString text(const char *name) const
            {
                return QString::fromStdString(field(name).string_value());
            }

        private:
            [[nodiscard]] const Value &field(const char *name) const
            {
                static const Value nothing;
                const auto it = m_fields.find(name);
                return it == m_fields.end() ? nothing : it->second;
            }

            const Fields &m_fields;
            mutable bool m_fits = true;
        };

        // What differs from `before` is what is meant: `bold` and `weight` say the same thing twice.
        QFont fontFrom(const Reader &fields, const QFont &before)
        {
            auto font = before;
            if (fields.has("family"))
                font.setFamily(fields.text("family"));
            if (fields.number("size") > 0)
                font.setPointSizeF(fields.number("size"));
            else if (fields.whole("pixel_size") > 0)
                font.setPixelSize(fields.whole("pixel_size"));
            if (const auto weight = fields.whole("weight"); weight > 0 && weight != int(before.weight()))
                font.setWeight(QFont::Weight(qBound(1, weight, 1000)));
            if (fields.has("bold") && fields.truth("bold") != before.bold())
                font.setBold(fields.truth("bold"));
            if (fields.has("italic"))
                font.setItalic(fields.truth("italic"));
            if (fields.has("underline"))
                font.setUnderline(fields.truth("underline"));
            if (fields.has("strike_out"))
                font.setStrikeOut(fields.truth("strike_out"));
            return font;
        }

        bool saysNothing(const Value &value)
        {
            return value.kind_case() == Value::KIND_NOT_SET || value.kind_case() == Value::kNullValue;
        }

        // What the fields do not say stays as it is in `before`.
        QVariant gadgetFrom(QMetaType type, const Fields &fields, const QVariant &before)
        {
            auto gadget = before.metaType() == type ? before : QVariant(type);
            if (!gadget.isValid()) // there is none without a value
                return {};
            const auto *description = type.metaObject();
            for (int i = 0; i < description->propertyCount(); ++i)
            {
                const auto property = description->property(i);
                const auto field = fields.find(property.name());
                if (field == fields.end() || !property.isWritable())
                    continue;
                const auto value =
                    convertIntoVariant(field->second, property.metaType(), property.readOnGadget(gadget.constData()));
                if (value.isValid())
                    property.writeOnGadget(gadget.data(), value);
                else if (!saysNothing(field->second)) // as a field without a form is read
                    return {};
            }
            return gadget;
        }

        QVariant sizePolicyFrom(const Fields &all, QSizePolicy policy)
        {
            const Reader fields(all);
            const auto type = QMetaType::fromType<QSizePolicy::Policy>();
            const auto horizontal = fields.has("horizontal") ? convertIntoVariant(all.at("horizontal"), type)
                                                             : QVariant::fromValue(policy.horizontalPolicy());
            const auto vertical = fields.has("vertical") ? convertIntoVariant(all.at("vertical"), type)
                                                         : QVariant::fromValue(policy.verticalPolicy());
            if (!horizontal.isValid() || !vertical.isValid())
                return {};
            policy.setHorizontalPolicy(horizontal.value<QSizePolicy::Policy>());
            policy.setVerticalPolicy(vertical.value<QSizePolicy::Policy>());
            if (fields.has("horizontal_stretch"))
                policy.setHorizontalStretch(fields.whole("horizontal_stretch"));
            if (fields.has("vertical_stretch"))
                policy.setVerticalStretch(fields.whole("vertical_stretch"));
            return fields.fits() ? QVariant(policy) : QVariant();
        }

        // Only the colors that differ are set: the others go on following the colors of the application.
        QVariant paletteFrom(const Fields &fields, QPalette palette)
        {
            const auto roles = QMetaEnum::fromType<QPalette::ColorRole>();
            for (const auto &[name, group] : kColorGroups)
            {
                const auto colors = fields.find(name);
                if (colors == fields.end())
                    continue;
                for (const auto &[key, value] : colors->second.struct_value().fields())
                {
                    bool ok = false;
                    const auto role = QPalette::ColorRole(roles.keyToValue(key.c_str(), &ok));
                    if (!ok || role == QPalette::NoRole || role >= QPalette::NColorRoles)
                        return {};
                    const auto name = QString::fromStdString(value.string_value());
                    if (name == nameOf(palette.color(group, role)))
                        continue; // also the empty name: what the desktop has no color for is not set
                    const QColor color(name);
                    if (!color.isValid())
                        return {};
                    if (color.rgba() != palette.color(group, role).rgba())
                        palette.setColor(group, role, color);
                }
            }
            return palette;
        }

        QVariantMap mapFrom(const Fields &fields)
        {
            QVariantMap map;
            for (const auto &[name, value] : fields)
                map.insert(QString::fromStdString(name), convertIntoVariant(value));
            return map;
        }

        // The object that a struct stands for, when it has just what objectValue() writes and the object says the same. An
        // application's own data may look like that, too.
        QObject *objectMeantBy(const Fields &all)
        {
            const Reader fields(all);
            if (all.size() != 3 || !fields.has("type") || !fields.has("name") || !fields.has("id"))
                return nullptr;
            auto *object = searcher().getObject(ObjectId::fromString(fields.text("id")));
            return object && fields.text("type") == QLatin1String(object->metaObject()->className()) ? object : nullptr;
        }

        // What was written must be what it says it is, or nothing.
        template <typename THING>
        QVariant unlessWrong(const QString &text, const THING &thing)
        {
            return text.isEmpty() || thing.isValid() ? QVariant(thing) : QVariant();
        }

        QVariant structFrom(const Reader &fields, const Fields &all)
        {
            const auto type = fields.text("type");

            if (type == "QRect")
                return QRect(fields.whole("x"), fields.whole("y"), fields.whole("width"), fields.whole("height"));
            if (type == "QRectF")
                return QRectF(fields.number("x"), fields.number("y"), fields.number("width"), fields.number("height"));
            if (type == "QPoint")
                return QPoint(fields.whole("x"), fields.whole("y"));
            if (type == "QPointF")
                return QPointF(fields.number("x"), fields.number("y"));
            if (type == "QSize")
                return QSize(fields.whole("width"), fields.whole("height"));
            if (type == "QSizeF")
                return QSizeF(fields.number("width"), fields.number("height"));
            if (type == "QLine")
                return QLine(fields.whole("x1"), fields.whole("y1"), fields.whole("x2"), fields.whole("y2"));
            if (type == "QLineF")
                return QLineF(fields.number("x1"), fields.number("y1"), fields.number("x2"), fields.number("y2"));
            if (type == "QMargins")
                return QVariant::fromValue(QMargins(
                    fields.whole("left"), fields.whole("top"), fields.whole("right"), fields.whole("bottom")));
            if (type == "QMarginsF")
                return QVariant::fromValue(QMarginsF(
                    fields.number("left"), fields.number("top"), fields.number("right"), fields.number("bottom")));
            if (type == "QDateTime")
                return unlessWrong(fields.text("iso"), QDateTime::fromString(fields.text("iso"), Qt::ISODateWithMs));
            if (type == "QDate")
                return unlessWrong(fields.text("iso"), QDate::fromString(fields.text("iso"), Qt::ISODate));
            if (type == "QTime")
                return unlessWrong(fields.text("iso"), QTime::fromString(fields.text("iso"), Qt::ISODateWithMs));
            if (type == "QColor")
                return unlessWrong(fields.text("rgba"), QColor(fields.text("rgba")));
            if (type == "QBrush")
                return QBrush(
                    QColor(fields.text("rgba")),
                    fields.has("style") ? Qt::BrushStyle(fields.whole("style")) : Qt::SolidPattern);
            if (type == "QFont")
                return fontFrom(fields, QFont());
            if (type == "QPalette")
                return paletteFrom(all, QPalette());
            if (type == "QSizePolicy")
                return sizePolicyFrom(all, QSizePolicy());
            if (type == "QKeySequence")
                return QKeySequence::fromString(fields.text("text"), QKeySequence::PortableText);
            if (type == "QUrl")
                return QUrl(fields.text("text"));
            if (type == "QUuid")
                return QUuid::fromString(fields.text("text"));
            if (type == "QLocale")
                return QLocale(fields.text("text"));
            if (type == "QRegularExpression")
                return QRegularExpression(
                    fields.text("text"),
                    fields.has("options") ? QRegularExpression::PatternOptions(fields.whole("options"))
                                          : QRegularExpression::NoPatternOption);
            if (all.size() == 3 && !type.isEmpty() && fields.has("keys") && fields.has("value"))
                return wholeFrom<qint64>(fields.number("value")); // an enum whose type nobody asks for here
            if (auto *object = objectMeantBy(all))
                return QVariant::fromValue(object);
            if (const auto gadget = QMetaType::fromName(type.toUtf8()); hasFields(gadget))
                return gadgetFrom(gadget, all, {});
            return mapFrom(all);
        }

        QVariant structFrom(const Fields &all)
        {
            const Reader fields(all);
            const auto variant = structFrom(fields, all);
            return fields.fits() ? variant : QVariant();
        }

        // From a number, from keys ("AlignLeft|AlignTop", "Qt::AlignLeft"), or from the struct that stands for it.
        QVariant enumFrom(const Value &value, QMetaType target)
        {
            switch (value.kind_case())
            {
            case Value::kNumberValue:
            {
                const auto number = wholeFrom<qint64>(value.number_value());
                return number.isValid() ? enumFromNumber(target, number.toLongLong()) : QVariant();
            }
            case Value::kStringValue:
            {
                const auto keys = enumOf(target);
                bool ok = false;
                const auto number = keys.isValid() ? keys.keysToValue(value.string_value().c_str(), &ok) : -1;
                return ok ? enumFromNumber(target, number) : QVariant();
            }
            case Value::kStructValue:
            {
                const auto &fields = value.struct_value().fields();
                // Who changes a value that was read changes one of the two, most likely the one that can be read.
                const auto keys = fields.find("keys");
                const auto number = fields.find("value");
                const auto from_keys = keys != fields.end() && !keys->second.string_value().empty()
                                           ? enumFrom(keys->second, target)
                                           : QVariant();
                if (from_keys.isValid() || number == fields.end())
                    return from_keys;
                return number->second.kind_case() == Value::kNumberValue ? enumFrom(number->second, target)
                                                                         : QVariant();
            }
            default:
                return {};
            }
        }

        // A list whose items have a type of their own, QList<int>.
        QVariant listFrom(const google::protobuf::ListValue &values, QMetaType target)
        {
            QVariant list(target);
            if (!list.canView<QSequentialIterable>())
                return {};
            auto items = list.view<QSequentialIterable>();
            const auto type = items.metaContainer().valueMetaType();
            for (const auto &value : values.values())
            {
                const auto item = convertIntoVariant(value, type);
                if (!item.isValid() && type.id() != QMetaType::QVariant)
                    return {};
                items.addValue(item);
            }
            return list;
        }

        QVariant objectFrom(const Value &value, QMetaType target)
        {
            QObject *object = nullptr;
            if (value.kind_case() == Value::kStructValue)
            {
                const Reader fields(value.struct_value().fields());
                object = searcher().getObject(ObjectId::fromString(fields.text("id")));
                if (!object)
                    return {};
                // The type that is wanted may be one that Qt knows nothing more of.
                if (const auto *wanted = target.metaObject(); wanted && !object->metaObject()->inherits(wanted))
                    return {};
            }
            else if (!saysNothing(value))
            {
                return {};
            }
            // A class with Q_OBJECT has QObject as its first base, so the address is the same.
            return QVariant(target, &object);
        }
    } // namespace

    google::protobuf::Value convertIntoValue(const QVariant &variant) { return toValue(variant, 0); }

    QVariant convertIntoVariant(const google::protobuf::Value &value)
    {
        switch (value.kind_case())
        {
        case Value::kStringValue:
            return QString::fromStdString(value.string_value());
        case Value::kNumberValue:
            return value.number_value();
        case Value::kBoolValue:
            return value.bool_value();
        case Value::kListValue:
        {
            QVariantList list;
            for (const auto &item : value.list_value().values())
                list.append(convertIntoVariant(item));
            return list;
        }
        case Value::kStructValue:
            return structFrom(value.struct_value().fields());
        default:
            return {};
        }
    }

    QVariant convertIntoVariant(
        const google::protobuf::Value &value, QMetaType target, const QVariant &current)
    {
        if (!target.isValid() || target.id() == QMetaType::QVariant)
            return convertIntoVariant(value);
        if (target.flags().testFlag(QMetaType::IsEnumeration))
            return enumFrom(value, target);
        if (target.flags().testFlag(QMetaType::PointerToQObject))
            return objectFrom(value, target);
        if (value.kind_case() == Value::kStructValue)
        {
            const auto &fields = value.struct_value().fields();
            switch (target.id())
            {
            case QMetaType::QFont:
                return fontFrom(Reader(fields), current.value<QFont>());
            case QMetaType::QPalette:
                return paletteFrom(fields, current.value<QPalette>());
            case QMetaType::QSizePolicy:
                return sizePolicyFrom(fields, current.value<QSizePolicy>());
            case QMetaType::QVariantMap: // whatever its fields say, also "type"
                return mapFrom(fields);
            case QMetaType::QVariantHash:
                return QVariant(mapFrom(fields)).toHash();
            default:
                break;
            }
            if (hasFields(target))
                return gadgetFrom(target, fields, current);
        }

        auto variant = convertIntoVariant(value);
        if (variant.metaType() == target)
            return variant;
        switch (target.id())
        {
        case QMetaType::Bool:
            return truthFrom(variant);
        case QMetaType::Int:
            return wholeFrom<int>(variant);
        case QMetaType::UInt:
            return wholeFrom<uint>(variant);
        case QMetaType::Long:
            return wholeFrom<long>(variant);
        case QMetaType::ULong:
            return wholeFrom<ulong>(variant);
        case QMetaType::LongLong:
            return wholeFrom<qlonglong>(variant);
        case QMetaType::ULongLong:
            return wholeFrom<qulonglong>(variant);
        case QMetaType::Short:
            return wholeFrom<short>(variant);
        case QMetaType::UShort:
            return wholeFrom<ushort>(variant);
        case QMetaType::Char:
            return wholeFrom<char>(variant);
        case QMetaType::SChar:
            return wholeFrom<signed char>(variant);
        case QMetaType::UChar:
            return wholeFrom<uchar>(variant);
        case QMetaType::QChar:
            return variant.typeId() == QMetaType::QString && variant.toString().size() == 1
                       ? QVariant(variant.toString().at(0))
                       : QVariant();
        default:
            break;
        }
        if (variant.convert(target)) // what could not be converted is empty afterwards
            return variant;
        return value.kind_case() == Value::kListValue ? listFrom(value.list_value(), target) : QVariant();
    }

} // namespace specter
