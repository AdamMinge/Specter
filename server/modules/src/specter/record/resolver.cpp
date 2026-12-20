/* ----------------------------------- Local -------------------------------- */
#include "specter/record/resolver.h"

#include "specter/search/searcher.h"
#include "specter/search/strategy.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractSpinBox>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLineEdit>
#include <QMenu>
#include <QPlainTextEdit>
#include <QTextEdit>
#include <QWidget>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // For so long an object is taken to be as alone as it was.
        constexpr int kSameMs = 500;

        QString displayText(QObject *object)
        {
            // Value-bearing widgets must not leak their (changing) value into names.
            const bool valueWidget = qobject_cast<QLineEdit *>(object)
                                     || qobject_cast<QTextEdit *>(object)
                                     || qobject_cast<QPlainTextEdit *>(object)
                                     || qobject_cast<QAbstractSpinBox *>(object);
            const QList<const char *> props =
                valueWidget ? QList<const char *>{"placeholderText", "accessibleName"}
                            : QList<const char *>{"text", "title", "windowTitle", "placeholderText"};
            for (const char *p : props)
            {
                const auto v = object->property(p);
                if (v.typeId() == QMetaType::QString && !v.toString().isEmpty())
                    return v.toString().remove('&');
            }
            return {};
        }

        // Type and path are matched as regular expressions (hand-written queries may use
        // regex syntax): generated values are escaped and anchored so that they match
        // exactly their own object (no metacharacters in names, no prefix/substring hits).
        QString exactPattern(const QString &value)
        {
            static const QString meta = QStringLiteral("\\^$.|?*+()[]{}");
            QString pattern = QStringLiteral("^");
            for (const QChar c : value)
            {
                if (meta.contains(c))
                    pattern += QLatin1Char('\\');
                pattern += c;
            }
            return pattern + QLatin1Char('$');
        }

        QString recordedQuery(const Searcher &searcher, const QObject *object)
        {
            auto json = QJsonDocument::fromJson(searcher.getQuery(object).toString().toUtf8())
                            .object();
            for (const QLatin1String key : {QLatin1String(TypeSearch::type_query),
                                            QLatin1String(PathSearch::path_query)})
            {
                if (auto it = json.find(key); it != json.end() && it->isString())
                    *it = exactPattern(it->toString());
            }
            // It is open now, and in the replay it is not yet.
            if (auto it = json.find(QLatin1String(PropertiesSearch::properties_query));
                it != json.end() && qobject_cast<const QMenu *>(object))
            {
                auto properties = it->toObject();
                properties.remove(QLatin1String("visible"));
                *it = properties;
            }
            return QString::fromUtf8(QJsonDocument(json).toJson(QJsonDocument::Compact));
        }

        // Says which one is meant when others match everything in the query, too.
        QString unambiguous(const Searcher &searcher, QObject *object, const QString &query)
        {
            const auto found = searcher.getObjects(ObjectQuery::fromString(query));
            const auto place = found.indexOf(object);
            if (found.size() < 2 || place < 0)
                return query;
            auto json = QJsonDocument::fromJson(query.toUtf8()).object();
            json["occurrence"] = int(place) + 1;
            return QString::fromUtf8(QJsonDocument(json).toJson(QJsonDocument::Compact));
        }
    } // namespace

    ObjectRefResolver::ObjectRefResolver(const Searcher &searcher) : m_searcher(searcher) {}

    ObjectRef ObjectRefResolver::resolve(QObject *object) const
    {
        ObjectRef ref;
        ref.query = recordedQuery(m_searcher, object);
        // Every key of somebody typing asks for the same object: the tree is not searched each time.
        if (m_last.object != object || m_last.query != ref.query || m_last.age.elapsed() > kSameMs)
        {
            m_last.unambiguous = unambiguous(m_searcher, object, ref.query);
            m_last.query = ref.query;
            m_last.object = object;
            m_last.age.start();
        }
        ref.query = m_last.unambiguous;
        ref.context.insert("type", QString::fromLatin1(object->metaObject()->className()));
        ref.context.insert("objectName", object->objectName());
        ref.context.insert("text", displayText(object));
        if (auto *w = qobject_cast<QWidget *>(object))
            ref.context.insert("windowTitle", w->window()->windowTitle());
        return ref;
    }

} // namespace specter
