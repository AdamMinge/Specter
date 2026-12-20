/* ----------------------------------- Local -------------------------------- */
#include "specter/record/consumer.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    RecordingConsumer::RecordingConsumer() = default;

    RecordingConsumer::~RecordingConsumer() = default;

    bool RecordingConsumer::attach(Recorder &recorder)
    {
        if (!recorder.isRecording())
            return false;

        m_recorder = &recorder;
        m_session = recorder.sessionId();
        m_consumer = recorder.claimConsumer();
        return true;
    }

    RecordingConsumer::Next RecordingConsumer::next()
    {
        if (!isCurrent())
        {
            detach();
            return {std::nullopt, true};
        }

        // tryPop() (not size()) also delivers a pending `dropped` marker.
        if (auto event = m_recorder->bus().tryPop())
            return {std::move(event), false};

        if (!m_recorder->isRecording())
        {
            // Drained after Stop.
            detach();
            return {std::nullopt, true};
        }

        return {};
    }

    void RecordingConsumer::abandon()
    {
        if (isCurrent() && m_recorder->isRecording())
            m_recorder->requestStopAsync(m_session);
        detach();
    }

    bool RecordingConsumer::isAttached() const { return !m_recorder.isNull(); }

    bool RecordingConsumer::isCurrent() const
    {
        return m_recorder && m_recorder->sessionId() == m_session &&
               m_recorder->consumerId() == m_consumer;
    }

    void RecordingConsumer::detach()
    {
        m_recorder = nullptr;
        m_session = 0;
        m_consumer = 0;
    }

} // namespace specter
