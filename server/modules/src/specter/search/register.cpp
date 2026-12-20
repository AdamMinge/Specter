/* ----------------------------------- Local -------------------------------- */
#include "specter/search/register.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QRandomGenerator>
#include <QThread>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        constexpr qsizetype kForgetAtLeast = 4096;
    }

    /* -------------------------------- ObjectRegister -------------------------- */

    // The numbers of two runs of an application lie far apart, so an id that a client kept from the last run finds nothing
    // instead of some other object. They stay below 2^53, which JSON and JavaScript can hold.
    ObjectRegister::ObjectRegister()
        : m_last(qulonglong(QRandomGenerator::global()->bounded(1, 1000000)) * 1000000000ULL),
          m_forget_at(kForgetAtLeast) {}

    ObjectId ObjectRegister::find(const QObject *object) const
    {
        const auto number = m_numbers.constFind(object);
        if (number == m_numbers.constEnd() || objectOf(ObjectId(*number)) != object)
            return {};
        return ObjectId(*number);
    }

    ObjectId ObjectRegister::idOf(const QObject *object)
    {
        if (!object)
            return {};
        if (const auto known = find(object); !known.isNull())
            return known;
        if (object->thread() != QThread::currentThread())
            return {};

        if (m_objects.size() >= m_forget_at)
            forgetTheGone();
        const auto number = ++m_last;
        // A number that was given to a deleted object at this address stays in m_objects, as gone.
        m_objects.insert(number, const_cast<QObject *>(object));
        m_numbers.insert(object, number);
        return ObjectId(number);
    }

    QObject *ObjectRegister::objectOf(ObjectId id) const { return m_objects.value(id.number()); }

    void ObjectRegister::forgetTheGone()
    {
        m_objects.removeIf(
            [](QHash<qulonglong, QPointer<QObject>>::iterator entry) { return entry->isNull(); });
        m_numbers.removeIf(
            [this](QHash<const QObject *, qulonglong>::iterator entry)
            { return !m_objects.contains(*entry); });
        m_forget_at = qMax(kForgetAtLeast, 2 * m_objects.size());
    }

} // namespace specter
