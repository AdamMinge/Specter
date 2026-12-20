/* ----------------------------------- Local -------------------------------- */
#include "specter/search/utils.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QApplication>
#include <QHash>
#include <QMutex>
#include <QPointer>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
#include <cmath>
#include <tuple>
#include <vector>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Order in which parentless top-level widgets were first seen by a search. It is
        // the tie-breaker between twins (same objectName and class), which a query cannot
        // tell apart otherwise: unlike their titles or visibility it never changes while
        // they live, so their order_index stays the same between recording and replay.
        // Kept here rather than as a property, so user objects are not modified.
        struct FirstSeen
        {
            QPointer<QObject> object; // detects a new object at a recycled address
            quint64 serial = 0;
        };

        QMutex g_first_seen_mutex;
        QHash<const QObject *, FirstSeen> g_first_seen;
        quint64 g_next_serial = 1;

        // The order twins first seen together get: visible first, then by title, so a
        // fresh process that creates the same windows gives them the same order.
        auto firstSightKey(const QObject *object)
        {
            const auto *widget = qobject_cast<const QWidget *>(object);
            return std::make_tuple(object->objectName(),
                                   QString::fromLatin1(object->metaObject()->className()),
                                   !(widget && widget->isVisible()),
                                   widget ? widget->windowTitle() : QString{});
        }

        void assignSerials(const QObjectList &objects, std::vector<quint64> &serials)
        {
            QMutexLocker lock(&g_first_seen_mutex);
            // Forget destroyed windows.
            for (auto it = g_first_seen.begin(); it != g_first_seen.end();)
                it = it->object ? std::next(it) : g_first_seen.erase(it);

            QObjectList unseen;
            for (auto *object : objects)
            {
                auto it = g_first_seen.constFind(object);
                if (it == g_first_seen.constEnd() || it->object != object)
                    unseen << object;
            }
            std::stable_sort(unseen.begin(), unseen.end(), [](const QObject *a, const QObject *b) {
                return firstSightKey(a) < firstSightKey(b);
            });
            for (auto *object : std::as_const(unseen))
                g_first_seen.insert(object, {object, g_next_serial++});

            serials.clear();
            serials.reserve(objects.size());
            for (auto *object : objects)
                serials.push_back(g_first_seen.value(object).serial);
        }
    } // namespace

    bool isOwn(const QObject *object)
    {
        return object && QByteArrayView(object->metaObject()->className()).startsWith("specter::");
    }

    QObjectList getTopLevelObjects()
    {
        auto topLevelObjects = QObjectList{};
        for (const auto object : qApp->topLevelWidgets())
        {
            if (!object->parent() && !isOwn(object))
            {
                topLevelObjects.append(object);
            }
        }
        // QApplication::topLevelWidgets() comes from a QSet, whose order depends on a
        // per-process hash seed: sort so that searches and order indexes are reproducible.
        // The key uses only properties that do not change (objectName, class name), then
        // the first-sight order for twins. Keys are computed once per call.
        std::vector<quint64> serials;
        assignSerials(topLevelObjects, serials);
        struct Keyed
        {
            QString name;
            const char *className;
            quint64 serial;
            QObject *object;
        };
        std::vector<Keyed> keyed;
        keyed.reserve(topLevelObjects.size());
        for (qsizetype i = 0; i < topLevelObjects.size(); ++i)
        {
            auto *object = topLevelObjects[i];
            keyed.push_back({object->objectName(), object->metaObject()->className(),
                             serials[size_t(i)], object});
        }
        std::sort(keyed.begin(), keyed.end(), [](const Keyed &a, const Keyed &b) {
            if (const int c = QString::compare(a.name, b.name); c != 0)
                return c < 0;
            if (const int c = qstrcmp(a.className, b.className); c != 0)
                return c < 0;
            return a.serial < b.serial;
        });
        for (size_t i = 0; i < keyed.size(); ++i)
            topLevelObjects[qsizetype(i)] = keyed[i].object;
        return topLevelObjects;
    }

    bool isWholeNumber(const QVariant &value, double least)
    {
        bool ok = false;
        const auto number = value.toDouble(&ok);
        return ok && number >= least && number == std::floor(number) && number < std::ldexp(1.0, 62);
    }

    bool isSameTopLevelKind(const QObject *a, const QObject *b)
    {
        return a->objectName() == b->objectName()
               && qstrcmp(a->metaObject()->className(), b->metaObject()->className()) == 0;
    }

} // namespace specter
