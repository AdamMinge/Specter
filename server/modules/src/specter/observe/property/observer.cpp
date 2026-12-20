/* ----------------------------------- Local -------------------------------- */
#include "specter/observe/property/observer.h"

#include "specter/log/log.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QElapsedTimer>
#include <QEvent>
#include <QIcon>
#include <QMetaProperty>
#include <QPixmap>
#include <QTextDocument>
#include <QTextEdit>
/* --------------------------------- Standard ------------------------------- */
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        constexpr int kSoonMs = 100;
        constexpr int kEveryMs = 500;
        constexpr int kShare = 9; // at most a tenth of the application's time goes into looking

        // From this many characters on the text of a QTextEdit is not written down as HTML and Markdown any more. Both take the
        // application's thread about a third of a second for two million of them, and say nothing that the plain text does not.
        constexpr int kLargeDocument = 100'000;

        bool isLargeDocument(const QObject *object)
        {
            const auto *edit = qobject_cast<const QTextEdit *>(object);
            return edit && edit->document()->characterCount() > kLargeDocument;
        }

        bool isNotANumber(const QVariant &value)
        {
            return (value.typeId() == QMetaType::Double || value.typeId() == QMetaType::Float) && qIsNaN(value.toDouble());
        }

        bool isSame(const QVariant &a, const QVariant &b)
        {
            if (a.metaType() != b.metaType())
                return false;
            // These two cannot be compared, and would count as changed every time.
            if (a.typeId() == QMetaType::QIcon)
                return a.value<QIcon>().cacheKey() == b.value<QIcon>().cacheKey();
            if (a.typeId() == QMetaType::QPixmap)
                return a.value<QPixmap>().cacheKey() == b.value<QPixmap>().cacheKey();
            // So are values of types without ==; a change in them is not seen.
            if (a.isValid() && !a.metaType().isEqualityComparable())
                return true;
            return a == b || (isNotANumber(a) && isNotANumber(b));
        }
    } // namespace

    std::set<QByteArray> propertiesToLookAt(const QObject *object)
    {
        std::set<QByteArray> names;
        const auto *type = object->metaObject();
        for (int i = 0; i < type->propertyCount(); ++i)
            names.insert(type->property(i).name());
        if (isLargeDocument(object))
        {
            names.erase("html");
            names.erase("markdown");
        }
        return names;
    }

    /* ------------------------------ PropertyObserver -------------------------- */

    PropertyObserver::PropertyObserver(QObject *object) : m_object(object)
    {
        m_look_timer.setSingleShot(true);
        connect(&m_look_timer, &QTimer::timeout, this, &PropertyObserver::look);
    }

    PropertyObserver::~PropertyObserver() { stop(); }

    void PropertyObserver::start()
    {
        if (m_observing || !m_object)
            return;
        m_observing = true;
        qCDebug(log::lcObserve, "property observer started");
        m_properties = read();
        m_object->installEventFilter(this);
        m_look_timer.start(pauseOf(kEveryMs));
    }

    void PropertyObserver::stop()
    {
        if (!std::exchange(m_observing, false))
            return;
        qCDebug(log::lcObserve, "property observer stopped");
        if (m_object)
            m_object->removeEventFilter(this);
        m_look_timer.stop();
        m_properties.clear();
    }

    void PropertyObserver::pause() { m_look_timer.stop(); }

    void PropertyObserver::resume()
    {
        if (m_observing)
            m_look_timer.start(pauseOf(kSoonMs));
    }

    int PropertyObserver::pauseOf(int ms) const { return int(qBound(qint64(ms), kShare * m_took_ms, qint64(60000))); }

    bool PropertyObserver::eventFilter(QObject *object, QEvent *event)
    {
        Q_UNUSED(object);
        Q_UNUSED(event);
        // Not for what reading the properties causes itself.
        if (const int soon = pauseOf(kSoonMs); !m_looking && m_look_timer.remainingTime() > soon)
            m_look_timer.start(soon);
        return false;
    }

    void PropertyObserver::look()
    {
        if (!m_object)
            return;
        m_looking = true;
        auto now = read();
        const auto before = std::exchange(m_properties, now);
        m_looking = false;
        m_look_timer.start(pauseOf(kEveryMs));

        for (const auto &[name, value] : before)
            if (!now.contains(name))
                Q_EMIT actionReported(
                    PropertyObservedAction::PropertyRemoved{QString::fromUtf8(name)});

        for (const auto &[name, value] : now)
        {
            const auto old = before.find(name);
            if (old == before.end())
            {
                const auto *type = m_object ? m_object->metaObject() : nullptr;
                const auto index = type ? type->indexOfProperty(name.constData()) : -1;
                Q_EMIT actionReported(PropertyObservedAction::PropertyAdded{
                    QString::fromUtf8(name), value, index >= 0 && !type->property(index).isWritable()});
            }
            else if (!isSame(old->second, value))
            {
                Q_EMIT actionReported(PropertyObservedAction::PropertyUpdated{
                    QString::fromUtf8(name), old->second, value});
            }
        }
    }

    PropertyObserver::Properties PropertyObserver::read()
    {
        QElapsedTimer timer;
        timer.start();
        Properties properties;
        for (const auto &name : propertiesToLookAt(m_object))
            properties.emplace(name, m_object->property(name.constData()));
        m_took_ms = timer.elapsed();
        return properties;
    }

} // namespace specter
