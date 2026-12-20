/* ----------------------------------- Local -------------------------------- */
#include "specter/record/bus.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    EventBus::EventBus(qsizetype capacity, qsizetype limit)
        : m_capacity(capacity), m_limit(limit)
    {
        m_clock.start();
    }

    void EventBus::restart()
    {
        QMutexLocker lock(&m_mutex);
        m_queue.clear();
        m_next_seq = 1;
        m_dropped = 0;
        m_overflowed = false;
        m_clock.restart();
    }

    void EventBus::setLimit(qsizetype limit)
    {
        QMutexLocker lock(&m_mutex);
        m_limit = limit;
    }

    bool EventBus::push(RecordedEvent event)
    {
        QMutexLocker lock(&m_mutex);
        if (m_overflowed)
            return false;
        if (m_queue.size() >= m_capacity || m_queue.size() >= m_limit)
            makeRoom();
        if (m_queue.size() >= m_limit)
        {
            // Only semantic events are left (nobody is reading): replace this event by
            // an error and accept nothing more, rather than growing without bound.
            m_overflowed = true;
            RecordedEvent error;
            error.seq = m_next_seq++;
            error.tMs = m_clock.elapsed();
            error.action = actions::Error;
            error.args.insert(
                "message",
                QStringLiteral("event buffer overflow: %1 events queued and not read; "
                               "recording stopped")
                    .arg(m_queue.size()));
            m_queue.enqueue(std::move(error));
            return false;
        }
        event.seq = m_next_seq++;
        event.tMs = m_clock.elapsed();
        m_queue.enqueue(std::move(event));
        return true;
    }

    bool EventBus::hasOverflowed() const
    {
        QMutexLocker lock(&m_mutex);
        return m_overflowed;
    }

    // Caller holds the lock. Raw moves go first, then other raw events;
    // semantic events are never dropped (the queue may exceed capacity, up to the limit).
    void EventBus::makeRoom()
    {
        for (qsizetype i = 0; i < m_queue.size(); ++i)
        {
            if (m_queue[i].raw && m_queue[i].action == actions::MouseMove)
            {
                m_queue.removeAt(i);
                ++m_dropped;
                return;
            }
        }
        for (qsizetype i = 0; i < m_queue.size(); ++i)
        {
            if (m_queue[i].raw)
            {
                m_queue.removeAt(i);
                ++m_dropped;
                return;
            }
        }
    }

    // The `dropped` marker is out-of-band: it is returned before already-queued
    // events, so its (fresh, unique) seq is greater than theirs. Delivery order,
    // not seq, defines event order.
    std::optional<RecordedEvent> EventBus::tryPop()
    {
        QMutexLocker lock(&m_mutex);
        if (m_dropped > 0)
        {
            RecordedEvent marker;
            marker.seq = m_next_seq++;
            marker.tMs = m_clock.elapsed();
            marker.action = actions::Dropped;
            marker.args.insert("count", static_cast<int>(m_dropped));
            m_dropped = 0;
            return marker;
        }
        if (m_queue.isEmpty())
            return std::nullopt;
        return m_queue.dequeue();
    }

    qsizetype EventBus::size() const
    {
        QMutexLocker lock(&m_mutex);
        return m_queue.size();
    }

} // namespace specter
