#ifndef SPECTER_RECORD_BUS_H
#define SPECTER_RECORD_BUS_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QElapsedTimer>
#include <QMutex>
#include <QQueue>
/* --------------------------------- Standard ------------------------------- */
#include <optional>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/record/event.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    class LIB_SPECTER_API EventBus
    {
    public:
        // `capacity`: beyond it raw events are dropped (semantic events are kept).
        // `limit`: hard bound on queued events. When it is reached with no raw event
        // left to drop, the bus overflows: it queues one `error` event ("event buffer
        // overflow") and rejects every later event until restart().
        explicit EventBus(qsizetype capacity = 20000, qsizetype limit = 100000);

        void restart();
        void setLimit(qsizetype limit);
        // False if the event was not queued because the bus has overflowed.
        bool push(RecordedEvent event);
        [[nodiscard]] bool hasOverflowed() const;
        // The `dropped` marker is out-of-band: it is delivered before any queued
        // event, so delivery order (not seq) defines event order. Its seq is just
        // a fresh unique id.
        [[nodiscard]] std::optional<RecordedEvent> tryPop();
        [[nodiscard]] qsizetype size() const;

    private:
        void makeRoom();

    private:
        mutable QMutex m_mutex;
        QQueue<RecordedEvent> m_queue;
        qsizetype m_capacity;
        qsizetype m_limit;
        bool m_overflowed = false;
        quint64 m_next_seq = 1;
        qsizetype m_dropped = 0;
        QElapsedTimer m_clock;
    };

} // namespace specter

#endif // SPECTER_RECORD_BUS_H
