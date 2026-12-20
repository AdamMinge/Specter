#ifndef SPECTER_RECORD_CONSUMER_H
#define SPECTER_RECORD_CONSUMER_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QPointer>
/* --------------------------------- Standard ------------------------------- */
#include <optional>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/record/event.h"
#include "specter/record/recorder.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // One reader of a recording session (the logic behind a ListenEvents stream).
    // It is bound to the session that was recording when it attached and to its own
    // consumer claim, so a stale reader (the session was restarted, or a newer reader
    // attached) neither pops another reader's events nor stops another session.
    class LIB_SPECTER_API RecordingConsumer
    {
    public:
        struct Next
        {
            std::optional<RecordedEvent> event;
            bool finished = false; // the stream should end now
        };

    public:
        RecordingConsumer();
        ~RecordingConsumer();

        // Binds to the recorder's current session and supersedes any previous
        // consumer. False if the recorder is not recording.
        [[nodiscard]] bool attach(Recorder &recorder);

        // Next queued event; or `finished` once the session is drained after a stop,
        // restarted, superseded or gone; or neither (poll again later).
        [[nodiscard]] Next next();

        // The reader went away without finishing: stop the recording, but only if
        // this consumer is still the current reader of the current session.
        void abandon();

        [[nodiscard]] bool isAttached() const;

    private:
        [[nodiscard]] bool isCurrent() const;
        void detach();

    private:
        QPointer<Recorder> m_recorder;
        quint64 m_session = 0;
        quint64 m_consumer = 0;
    };

} // namespace specter

#endif // SPECTER_RECORD_CONSUMER_H
