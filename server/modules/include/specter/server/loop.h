#ifndef SPECTER_SERVER_LOOP_H
#define SPECTER_SERVER_LOOP_H

/* ----------------------------------- GRPC --------------------------------- */
#include <grpcpp/alarm.h>
#include <grpcpp/completion_queue.h>
#include <grpcpp/support/status.h>
/* ------------------------------------ Qt ---------------------------------- */
#include <QThread>
/* --------------------------------- Standard ------------------------------- */
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <unordered_set>
#include <utility>
#include <vector>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    class Call;

    /* ---------------------------------- QueueTag ------------------------------ */

    // What gRPC's queue gives back when an operation is over.
    class LIB_SPECTER_API QueueTag
    {
    public:
        virtual ~QueueTag();
        virtual void complete(bool ok) = 0;

        [[nodiscard]] void *asTag() { return static_cast<void *>(this); }
    };

    template <typename OWNER>
    class MemberTag final : public QueueTag
    {
    public:
        MemberTag(OWNER *owner, void (OWNER::*function)(bool))
            : m_owner(owner), m_function(function) {}

        void complete(bool ok) override { (m_owner->*m_function)(ok); }

    private:
        OWNER *m_owner;
        void (OWNER::*m_function)(bool);
    };

    /* ---------------------------------- Mailbox ------------------------------- */

    // Work for gRPC's thread, from any thread. It outlives the thread: what comes later is dropped.
    class LIB_SPECTER_API Mailbox final : public QueueTag
    {
    public:
        explicit Mailbox(grpc::CompletionQueue *queue);

        // False when the thread takes nothing any more.
        bool post(std::function<void()> task);

        // Only on gRPC's thread.
        void complete(bool ok) override;
        void close();

    private:
        std::mutex m_mutex;
        std::vector<std::function<void()>> m_tasks;
        grpc::CompletionQueue *m_queue;
        grpc::Alarm m_alarm; // it wakes the thread, which waits for its queue and nothing else
        bool m_armed = false;
        bool m_closed = false;
    };

    /* ---------------------------------- CallLoop ------------------------------ */

    // gRPC's thread. It waits in Next(), and it alone starts operations of gRPC and owns the calls: so no call needs a
    // lock, and none can start something on a queue that is closed. It never waits for the GUI thread.
    class LIB_SPECTER_API CallLoop : public QThread
    {
    public:
        explicit CallLoop(std::unique_ptr<grpc::ServerCompletionQueue> queue);
        ~CallLoop() override;

        [[nodiscard]] const std::shared_ptr<Mailbox> &mailbox() const { return m_mailbox; }

        // What every call has to carry; empty: nothing. Before start().
        void setToken(std::string token) { m_token = std::move(token); }

        // Ends every call: from any other thread, before the gRPC server is shut down.
        void endCalls(const grpc::Status &status);
        // Ends the thread: from any other thread, after the gRPC server was shut down.
        void finish();

        /* ------------------------- Only on this thread ------------------------ */

        [[nodiscard]] grpc::ServerCompletionQueue *queue() const { return m_queue.get(); }
        // No operation may be started any more.
        [[nodiscard]] bool isClosed() const { return m_closed; }
        [[nodiscard]] const std::string &token() const { return m_token; }
        void add(Call *call) { m_calls.insert(call); }
        void remove(Call *call) { m_calls.erase(call); }

    protected:
        void run() override;

    private:
        std::unique_ptr<grpc::ServerCompletionQueue> m_queue;
        std::shared_ptr<Mailbox> m_mailbox;
        std::unordered_set<Call *> m_calls;
        std::string m_token;
        bool m_closed = false;
    };

} // namespace specter

#endif // SPECTER_SERVER_LOOP_H
