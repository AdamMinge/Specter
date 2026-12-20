/* ----------------------------------- Local -------------------------------- */
#include "specter/server/loop.h"

#include "specter/log/log.h"
#include "specter/server/call.h"
/* --------------------------------- Standard ------------------------------- */
#include <chrono>
#include <exception>
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Nothing may leave the thread: an exception there ends the application.
        template <typename FUNCTION>
        void guarded(FUNCTION &&function)
        {
            try
            {
                function();
            }
            catch (const std::exception &e)
            {
                qCCritical(log::lcServer, "unhandled exception in a call: %s", e.what());
            }
            catch (...)
            {
                qCCritical(log::lcServer, "unhandled exception in a call");
            }
        }
    } // namespace

    QueueTag::~QueueTag() = default;

    /* ---------------------------------- Mailbox ------------------------------- */

    Mailbox::Mailbox(grpc::CompletionQueue *queue) : m_queue(queue) {}

    bool Mailbox::post(std::function<void()> task)
    {
        const std::lock_guard lock(m_mutex);
        if (m_closed)
            return false;
        m_tasks.push_back(std::move(task));
        if (!std::exchange(m_armed, true))
            m_alarm.Set(m_queue, std::chrono::system_clock::now(), asTag());
        return true;
    }

    void Mailbox::complete(bool ok)
    {
        Q_UNUSED(ok);
        std::vector<std::function<void()>> tasks;
        {
            const std::lock_guard lock(m_mutex);
            m_armed = false;
            tasks.swap(m_tasks);
        }
        for (auto &task : tasks)
        {
            guarded(task);
            task = nullptr; // what it holds may post again
        }
    }

    void Mailbox::close()
    {
        const std::lock_guard lock(m_mutex);
        m_closed = true;
    }

    /* ---------------------------------- CallLoop ------------------------------ */

    CallLoop::CallLoop(std::unique_ptr<grpc::ServerCompletionQueue> queue)
        : m_queue(std::move(queue)), m_mailbox(std::make_shared<Mailbox>(m_queue.get()))
    {
        setObjectName(QStringLiteral("specter-grpc"));
    }

    CallLoop::~CallLoop()
    {
        // Every call comes back through the queue before the thread ends; what is left never began.
        for (auto *call : std::exchange(m_calls, {}))
            delete call;
    }

    void CallLoop::endCalls(const grpc::Status &status)
    {
        m_mailbox->post(
            [this, status]
            {
                const auto calls = m_calls; // a call may remove itself
                for (auto *call : calls)
                    call->endNow(status);
            });
    }

    void CallLoop::finish()
    {
        m_mailbox->post(
            [this]
            {
                m_closed = true;
                m_mailbox->close();
                m_queue->Shutdown();
            });
        wait();
    }

    void CallLoop::run()
    {
        void *tag = nullptr;
        bool ok = false;
        while (m_queue->Next(&tag, &ok))
            guarded([tag, ok] { static_cast<QueueTag *>(tag)->complete(ok); });
    }

} // namespace specter
