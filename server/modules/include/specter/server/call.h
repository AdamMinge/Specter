#ifndef SPECTER_SERVER_CALL_H
#define SPECTER_SERVER_CALL_H

/* ----------------------------------- GRPC --------------------------------- */
#include <grpcpp/grpcpp.h>
/* ------------------------------------ Qt ---------------------------------- */
#include <QElapsedTimer>
/* --------------------------------- Standard ------------------------------- */
#include <atomic>
#include <chrono>
#include <deque>
#include <exception>
#include <functional>
#include <memory>
#include <optional>
#include <string>
#include <thread>
#include <utility>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/log/log.h"
#include "specter/log/rpc.h"
#include "specter/server/gui.h"
#include "specter/server/loop.h"
/* -------------------------------------------------------------------------- */

// The calls of the protocol, as they run between two threads.
//
// gRPC's thread (CallLoop) owns the call objects: UnaryCall and StreamCall below. Only that thread touches them, starts
// their operations and deletes them, when gRPC has given back every operation and has said that the call is over.
// The GUI thread does the work. It holds handles, Reply and Stream, which are good in every thread and at every time: what
// is said to a call that is over is dropped. So neither side ever waits for the other, and either may end first.
namespace specter
{

    /* ----------------------------------- Answer ------------------------------- */

    // The result of a call: a message, or a status that says why there is none.
    template <typename MESSAGE>
    struct Answer
    {
        grpc::Status status;
        MESSAGE message;

        Answer(MESSAGE m) : message(std::move(m)) {}
        Answer(grpc::Status s) : status(std::move(s)) {}
    };

    // Runs `handler`; an exception becomes an error, so that the caller is never left without an answer.
    template <typename MESSAGE, typename HANDLER, typename REQUEST>
    Answer<MESSAGE> answerOf(const HANDLER &handler, const REQUEST &request)
    {
        try
        {
            return handler(request);
        }
        catch (const std::exception &e)
        {
            return grpc::Status(
                grpc::StatusCode::INTERNAL,
                std::string("The application threw an exception: ") + e.what());
        }
        catch (...)
        {
            return grpc::Status(
                grpc::StatusCode::INTERNAL, "The application threw an exception.");
        }
    }

    /* ------------------------------------ Call -------------------------------- */

    // One call: it waits until a client makes it, and is over when gRPC says so.
    class LIB_SPECTER_API Call
    {
    public:
        Call(CallLoop &loop, std::string name);
        virtual ~Call();
        Call(const Call &) = delete;
        Call &operator=(const Call &) = delete;

        // The application ends: tell the client, if there is one.
        virtual void endNow(const grpc::Status &status) = 0;

    protected:
        // OK, or why this client gets no answer: the application has a token and the call does not carry it as the metadata
        // "specter-token".
        [[nodiscard]] grpc::Status permission() const;
        void onDone(bool ok);
        virtual void clientGone() = 0;
        // Operations that gRPC has not given back yet, without the notice that the call is over.
        [[nodiscard]] virtual bool isBusy() const = 0;
        void deleteWhenOver();

    protected:
        CallLoop &m_loop;
        const std::string m_name;
        grpc::ServerContext m_context;
        MemberTag<Call> m_done{this, &Call::onDone};
        QElapsedTimer m_timer;
        bool m_over = false;
    };

    /* ------------------------------------ Reply ------------------------------- */

    // The way back of a call with one answer. Any thread, any time; the first answer counts. When the last copy goes
    // without an answer, the client is told so.
    template <typename RESPONSE>
    class Reply
    {
    public:
        // Between the two threads. `send` belongs to gRPC's thread and is gone with the call.
        struct Link
        {
            std::function<void(const Answer<RESPONSE> &)> send;
            std::atomic<bool> waited{true};
        };

        Reply(std::shared_ptr<Mailbox> mailbox, std::shared_ptr<Link> link)
            : m_promise(std::make_shared<Promise>(std::move(mailbox), std::move(link))) {}

        // False when there was an answer before.
        bool operator()(Answer<RESPONSE> answer) const { return m_promise->keep(std::move(answer)); }

        // Whether the client still waits. What it has given up must not happen later.
        [[nodiscard]] bool isWaited() const { return m_promise->link->waited; }

    private:
        struct Promise
        {
            std::shared_ptr<Mailbox> mailbox;
            std::shared_ptr<Link> link;
            std::atomic<bool> kept{false};

            Promise(std::shared_ptr<Mailbox> m, std::shared_ptr<Link> l)
                : mailbox(std::move(m)), link(std::move(l)) {}

            ~Promise()
            {
                keep(grpc::Status(
                    grpc::StatusCode::INTERNAL, "The application gave no answer."));
            }

            bool keep(Answer<RESPONSE> answer)
            {
                if (kept.exchange(true))
                    return false;
                mailbox->post(
                    [to = link, answer = std::move(answer)]
                    {
                        if (to->send)
                            to->send(answer);
                    });
                return true;
            }
        };

        std::shared_ptr<Promise> m_promise;
    };

    /* ---------------------------------- UnaryCall ----------------------------- */

    template <typename SERVICE, typename REQUEST, typename RESPONSE>
    class UnaryCall final : public Call
    {
    public:
        using RequestMethod = void (SERVICE::*)(
            grpc::ServerContext *, REQUEST *, grpc::ServerAsyncResponseWriter<RESPONSE> *,
            grpc::CompletionQueue *, grpc::ServerCompletionQueue *, void *);
        // On gRPC's thread; it hands the work on and returns.
        using Handler =
            std::function<void(std::shared_ptr<const REQUEST>, Reply<RESPONSE>)>;

        struct Kind
        {
            std::string name;
            SERVICE *service;
            RequestMethod method;
            Handler handler;
        };

        static void waitForNext(CallLoop &loop, const std::shared_ptr<const Kind> &kind)
        {
            if (!loop.isClosed())
                (new UnaryCall(loop, kind))->begin();
        }

        void endNow(const grpc::Status &status) override
        {
            if (m_arrived)
                send(status);
        }

    private:
        UnaryCall(CallLoop &loop, std::shared_ptr<const Kind> kind)
            : Call(loop, kind->name), m_kind(std::move(kind)), m_responder(&m_context) {}

        ~UnaryCall() override { forget(); }

        void begin()
        {
            m_context.AsyncNotifyWhenDone(m_done.asTag());
            (m_kind->service->*m_kind->method)(
                &m_context, m_request.get(), &m_responder, m_loop.queue(), m_loop.queue(),
                m_arrival.asTag());
        }

        void onArrival(bool ok)
        {
            if (!ok)
            {
                delete this; // nobody has called and the server ends; such a call gets no notice
                return;
            }
            m_arrived = true;
            m_timer.start();
            waitForNext(m_loop, m_kind);
            if (const auto allowed = permission(); !allowed.ok())
            {
                send(allowed);
                return;
            }

            m_link->send = [this](const Answer<RESPONSE> &answer) { send(answer); };
            m_kind->handler(m_request, Reply<RESPONSE>(m_loop.mailbox(), m_link));
        }

        void send(const Answer<RESPONSE> &answer)
        {
            if (m_sent || m_over || m_loop.isClosed())
                return;
            m_sent = m_sending = true;
            log::rpcFinished(m_context, m_name, answer.status, m_timer.elapsed());
            if (log::lcTrace().isDebugEnabled())
                log::rpcPayload(
                    m_name, m_request->ByteSizeLong(), answer.message.ByteSizeLong());
            if (answer.status.ok())
                m_responder.Finish(answer.message, answer.status, m_finish.asTag());
            else
                m_responder.FinishWithError(answer.status, m_finish.asTag());
        }

        void onFinish(bool ok)
        {
            Q_UNUSED(ok);
            m_sending = false;
            deleteWhenOver();
        }

        void clientGone() override
        {
            if (!m_sent)
                log::rpcAbandoned(m_context, m_name, m_timer.elapsed());
            forget();
        }

        void forget()
        {
            m_link->waited = false;
            m_link->send = nullptr;
        }

        [[nodiscard]] bool isBusy() const override { return m_sending; }

    private:
        const std::shared_ptr<const Kind> m_kind;
        // Shared, because the GUI thread may still read it when the client has gone.
        const std::shared_ptr<REQUEST> m_request = std::make_shared<REQUEST>();
        const std::shared_ptr<typename Reply<RESPONSE>::Link> m_link =
            std::make_shared<typename Reply<RESPONSE>::Link>();
        grpc::ServerAsyncResponseWriter<RESPONSE> m_responder;
        MemberTag<UnaryCall> m_arrival{this, &UnaryCall::onArrival};
        MemberTag<UnaryCall> m_finish{this, &UnaryCall::onFinish};
        bool m_arrived = false;
        bool m_sent = false;
        bool m_sending = false;
    };

    /* ----------------------------------- Stream ------------------------------- */

    // The way to the client of a stream. Any thread, any time; a stream that is over takes nothing more.
    template <typename MESSAGE>
    class Stream
    {
    public:
        // Between the two threads. The functions belong to gRPC's thread and are gone with the call.
        struct Link
        {
            std::function<void(MESSAGE &&)> write;
            std::function<void(const grpc::Status &)> end;
            std::function<void()> look;
            std::atomic<bool> open{true};
            std::atomic<int> waiting{0};
            std::atomic<int> tell_at{-1};
        };

        Stream(std::shared_ptr<Mailbox> mailbox, std::shared_ptr<Link> link)
            : m_mailbox(std::move(mailbox)), m_link(std::move(link)) {}

        // False when the stream is over.
        bool write(MESSAGE message) const
        {
            if (!m_link->open)
                return false;
            ++m_link->waiting;
            return m_mailbox->post(
                [link = m_link, message = std::move(message)]() mutable
                {
                    if (link->write)
                        link->write(std::move(message));
                });
        }

        // After all that was written.
        void end(const grpc::Status &status) const
        {
            m_mailbox->post(
                [link = m_link, status]
                {
                    if (link->end)
                        link->end(status);
                });
        }

        [[nodiscard]] bool isOpen() const { return m_link->open; }

        // Messages that were written here and that gRPC has not taken yet: it takes them as fast as the client reads.
        [[nodiscard]] int waiting() const { return m_link->waiting; }

        // Calls StreamSource::resume once, as soon as no more than `count` messages wait.
        void tellWhenWaiting(int count) const
        {
            m_link->tell_at = count;
            m_mailbox->post(
                [link = m_link]
                {
                    if (link->look)
                        link->look();
                });
        }

        // For the last words of an application that dies. Not on gRPC's thread.
        void waitUntilSent(int ms) const
        {
            QElapsedTimer timer;
            timer.start();
            while (isOpen() && waiting() > 0 && !timer.hasExpired(ms))
                std::this_thread::sleep_for(std::chrono::milliseconds(2));
        }

    private:
        std::shared_ptr<Mailbox> m_mailbox;
        std::shared_ptr<Link> m_link;
    };

    /* --------------------------------- StreamCall ----------------------------- */

    // One number for every stream of the process.
    LIB_SPECTER_API quint64 nextStreamId();

    template <typename SERVICE, typename REQUEST, typename MESSAGE>
    class StreamCall final : public Call
    {
    public:
        using RequestMethod = void (SERVICE::*)(
            grpc::ServerContext *, REQUEST *, grpc::ServerAsyncWriter<MESSAGE> *,
            grpc::CompletionQueue *, grpc::ServerCompletionQueue *, void *);
        // In the GUI thread. Without a source the stream is over: `open` has ended it and said why.
        using Opener =
            std::function<std::unique_ptr<StreamSource>(const REQUEST &, Stream<MESSAGE>)>;

        struct Kind
        {
            std::string name;
            SERVICE *service;
            RequestMethod method;
            Opener open;
            std::shared_ptr<GuiSide> gui;
        };

        static void waitForNext(CallLoop &loop, const std::shared_ptr<const Kind> &kind)
        {
            if (!loop.isClosed())
                (new StreamCall(loop, kind))->begin();
        }

        void endNow(const grpc::Status &status) override
        {
            if (m_arrived)
                end(status);
        }

    private:
        StreamCall(CallLoop &loop, std::shared_ptr<const Kind> kind)
            : Call(loop, kind->name), m_kind(std::move(kind)), m_writer(&m_context) {}

        ~StreamCall() override { forget(); }

        void begin()
        {
            m_context.AsyncNotifyWhenDone(m_done.asTag());
            (m_kind->service->*m_kind->method)(
                &m_context, m_request.get(), &m_writer, m_loop.queue(), m_loop.queue(),
                m_arrival.asTag());
        }

        void onArrival(bool ok)
        {
            if (!ok)
            {
                delete this; // nobody has called and the server ends; such a call gets no notice
                return;
            }
            m_arrived = true;
            m_timer.start();
            waitForNext(m_loop, m_kind);
            log::streamOpened(m_context, m_name);
            if (const auto allowed = permission(); !allowed.ok())
            {
                end(allowed);
                return;
            }

            // So the client can tell that it is listened to before the first message.
            m_starting = true;
            m_writer.SendInitialMetadata(m_start.asTag());

            m_link->write = [this](MESSAGE &&message)
            {
                if (m_end || m_over)
                {
                    --m_link->waiting;
                    return;
                }
                m_messages.push_back(std::move(message));
                next();
            };
            m_link->end = [this](const grpc::Status &status) { end(status); };
            m_link->look = [this]
            {
                tellIfThereIsRoom(); // what was waiting may be gone already when somebody asks to be told
                next();
            };

            m_kind->gui->run(
                [id = m_id, kind = m_kind, request = m_request,
                 stream = Stream<MESSAGE>(m_loop.mailbox(), m_link)]
                {
                    if (!stream.isOpen())
                        return;
                    try
                    {
                        auto source = kind->open(*request, stream);
                        // It may have ended while it was opened; then nobody drops the source any more.
                        if (source && stream.isOpen())
                            kind->gui->keep(id, std::move(source));
                    }
                    catch (const std::exception &e)
                    {
                        stream.end(grpc::Status(
                            grpc::StatusCode::INTERNAL,
                            std::string("The application threw an exception: ") + e.what()));
                    }
                    catch (...)
                    {
                        stream.end(grpc::Status(
                            grpc::StatusCode::INTERNAL, "The application threw an exception."));
                    }
                });
        }

        void end(const grpc::Status &status)
        {
            if (m_end || m_over)
                return;
            m_end = status;
            m_link->open = false;
            m_kind->gui->drop(m_id);
            next();
        }

        // Starts what comes next: at most one operation of a stream may be on its way.
        void next()
        {
            if (m_over || isBusy() || m_loop.isClosed())
                return;
            if (!m_messages.empty())
            {
                const auto message = std::move(m_messages.front());
                m_messages.pop_front();
                m_writing = true;
                ++m_count;
                // More to come: gRPC may put them into one packet.
                auto options = grpc::WriteOptions();
                if (!m_messages.empty())
                    options.set_buffer_hint();
                m_writer.Write(message, options, m_written.asTag());
                return;
            }
            if (m_end && !m_finished)
            {
                m_finished = m_finishing = true;
                log::streamClosed(
                    m_context, m_name, "ended by the server: " + log::describeStatus(*m_end),
                    !m_end->ok(), m_count, m_timer.elapsed());
                m_writer.Finish(*m_end, m_finish.asTag());
            }
        }

        void onStarted(bool ok)
        {
            Q_UNUSED(ok); // when it failed the call is over, and that is told
            m_starting = false;
            next();
            deleteWhenOver();
        }

        void onWritten(bool ok)
        {
            Q_UNUSED(ok);
            m_writing = false;
            --m_link->waiting;
            tellIfThereIsRoom();
            next();
            deleteWhenOver();
        }

        void onFinish(bool ok)
        {
            Q_UNUSED(ok);
            m_finishing = false;
            deleteWhenOver();
        }

        void tellIfThereIsRoom()
        {
            const int at = m_link->tell_at;
            if (at >= 0 && m_link->waiting <= at && m_link->open)
            {
                m_link->tell_at = -1;
                m_kind->gui->resume(m_id);
            }
        }

        void clientGone() override
        {
            if (!m_finished)
                log::streamClosed(
                    m_context, m_name, "the client has gone", false, m_count, m_timer.elapsed());
            if (!m_end)
                m_kind->gui->drop(m_id);
            forget();
        }

        void forget()
        {
            m_messages.clear();
            m_link->open = false;
            m_link->write = nullptr;
            m_link->end = nullptr;
            m_link->look = nullptr;
        }

        [[nodiscard]] bool isBusy() const override
        {
            return m_starting || m_writing || m_finishing;
        }

    private:
        const quint64 m_id = nextStreamId();
        const std::shared_ptr<const Kind> m_kind;
        const std::shared_ptr<REQUEST> m_request = std::make_shared<REQUEST>();
        const std::shared_ptr<typename Stream<MESSAGE>::Link> m_link =
            std::make_shared<typename Stream<MESSAGE>::Link>();
        grpc::ServerAsyncWriter<MESSAGE> m_writer;
        MemberTag<StreamCall> m_arrival{this, &StreamCall::onArrival};
        MemberTag<StreamCall> m_start{this, &StreamCall::onStarted};
        MemberTag<StreamCall> m_written{this, &StreamCall::onWritten};
        MemberTag<StreamCall> m_finish{this, &StreamCall::onFinish};
        std::deque<MESSAGE> m_messages;
        std::optional<grpc::Status> m_end;
        quint64 m_count = 0;
        bool m_arrived = false;
        bool m_starting = false;
        bool m_writing = false;
        bool m_finishing = false;
        bool m_finished = false;
    };

    /* ----------------------------------- Calls -------------------------------- */

    // How a service says what it can do: one line for each call of the protocol. Every way but `direct` runs its handler
    // in the GUI thread, as an event of its own, and turns an exception into an error.
    class LIB_SPECTER_API Calls
    {
    public:
        Calls(CallLoop &loop, std::shared_ptr<GuiSide> gui);

        // A question: `handler(request)` gives an Answer<RESPONSE>.
        template <typename SERVICE, typename BASE, typename REQUEST, typename RESPONSE, typename HANDLER>
        void read(
            const char *name, SERVICE *service,
            void (BASE::*method)(
                grpc::ServerContext *, REQUEST *, grpc::ServerAsyncResponseWriter<RESPONSE> *,
                grpc::CompletionQueue *, grpc::ServerCompletionQueue *, void *),
            HANDLER handler)
        {
            unary<BASE, REQUEST, RESPONSE>(
                name, service, method,
                [gui = m_gui, handler](std::shared_ptr<const REQUEST> request, Reply<RESPONSE> reply)
                {
                    gui->run(
                        [handler, request, reply]
                        {
                            if (reply.isWaited())
                                reply(answerOf<RESPONSE>(handler, *request));
                        });
                });
        }

        // Something that changes the application, and may open a dialog: the one dispatcher for all of these. It answers
        // when the handler returns, or with `started` from inside the dialog's event loop after kWatchdogMs.
        template <typename SERVICE, typename BASE, typename REQUEST, typename RESPONSE, typename HANDLER>
        void change(
            const char *name, SERVICE *service,
            void (BASE::*method)(
                grpc::ServerContext *, REQUEST *, grpc::ServerAsyncResponseWriter<RESPONSE> *,
                grpc::CompletionQueue *, grpc::ServerCompletionQueue *, void *),
            HANDLER handler, RESPONSE started = {})
        {
            unary<BASE, REQUEST, RESPONSE>(
                name, service, method,
                [gui = m_gui, handler, started, name](
                    std::shared_ptr<const REQUEST> request, Reply<RESPONSE> reply)
                {
                    gui->run([=] { dispatch(name, handler, *request, reply, started, reply); });
                });
        }

        // The same for mouse and keyboard, whose events may be posted: it answers when the application has handled them,
        // or has opened an event loop while it did.
        template <typename SERVICE, typename BASE, typename REQUEST, typename RESPONSE, typename HANDLER>
        void input(
            const char *name, SERVICE *service,
            void (BASE::*method)(
                grpc::ServerContext *, REQUEST *, grpc::ServerAsyncResponseWriter<RESPONSE> *,
                grpc::CompletionQueue *, grpc::ServerCompletionQueue *, void *),
            HANDLER handler)
        {
            unary<BASE, REQUEST, RESPONSE>(
                name, service, method,
                [gui = m_gui, handler, name](
                    std::shared_ptr<const REQUEST> request, Reply<RESPONSE> reply)
                {
                    gui->run(
                        [=]
                        {
                            dispatch(
                                name, handler, *request, reply, RESPONSE{},
                                [gui, reply](Answer<RESPONSE> answer)
                                {
                                    // Behind the events that the handler has posted.
                                    gui->run([reply, answer] { reply(answer); });
                                    return true;
                                });
                        });
                });
        }

        // For work that ends elsewhere: `handler(request, reply)` runs in the GUI thread, the answer may come from anywhere.
        template <typename SERVICE, typename BASE, typename REQUEST, typename RESPONSE, typename HANDLER>
        void later(
            const char *name, SERVICE *service,
            void (BASE::*method)(
                grpc::ServerContext *, REQUEST *, grpc::ServerAsyncResponseWriter<RESPONSE> *,
                grpc::CompletionQueue *, grpc::ServerCompletionQueue *, void *),
            HANDLER handler)
        {
            unary<BASE, REQUEST, RESPONSE>(
                name, service, method,
                [gui = m_gui, handler](std::shared_ptr<const REQUEST> request, Reply<RESPONSE> reply)
                {
                    gui->run(
                        [handler, request, reply]
                        {
                            if (!reply.isWaited())
                                return;
                            const auto failed = answerOf<RESPONSE>(
                                [&](const REQUEST &r)
                                {
                                    handler(r, reply);
                                    return Answer<RESPONSE>(RESPONSE{});
                                },
                                *request);
                            if (!failed.status.ok())
                                reply(failed);
                        });
                });
        }

        // On gRPC's thread, so it answers also while the application hangs: for what needs nothing of it.
        template <typename SERVICE, typename BASE, typename REQUEST, typename RESPONSE, typename HANDLER>
        void direct(
            const char *name, SERVICE *service,
            void (BASE::*method)(
                grpc::ServerContext *, REQUEST *, grpc::ServerAsyncResponseWriter<RESPONSE> *,
                grpc::CompletionQueue *, grpc::ServerCompletionQueue *, void *),
            HANDLER handler)
        {
            unary<BASE, REQUEST, RESPONSE>(
                name, service, method,
                [handler](std::shared_ptr<const REQUEST> request, Reply<RESPONSE> reply)
                { reply(answerOf<RESPONSE>(handler, *request)); });
        }

        // `open(request, stream)` gives the StreamSource, or ends the stream with the reason and gives nothing.
        template <typename SERVICE, typename BASE, typename REQUEST, typename MESSAGE, typename OPEN>
        void stream(
            const char *name, SERVICE *service,
            void (BASE::*method)(
                grpc::ServerContext *, REQUEST *, grpc::ServerAsyncWriter<MESSAGE> *,
                grpc::CompletionQueue *, grpc::ServerCompletionQueue *, void *),
            OPEN open)
        {
            using One = StreamCall<BASE, REQUEST, MESSAGE>;
            One::waitForNext(
                m_loop, std::make_shared<typename One::Kind>(
                            typename One::Kind{name, service, method, std::move(open), m_gui}));
        }

    private:
        template <typename BASE, typename REQUEST, typename RESPONSE, typename SERVICE, typename METHOD>
        void unary(
            const char *name, SERVICE *service, METHOD method,
            typename UnaryCall<BASE, REQUEST, RESPONSE>::Handler handler)
        {
            using One = UnaryCall<BASE, REQUEST, RESPONSE>;
            One::waitForNext(
                m_loop, std::make_shared<typename One::Kind>(
                            typename One::Kind{name, service, method, std::move(handler)}));
        }

        template <typename HANDLER, typename REQUEST, typename RESPONSE, typename DONE>
        static void dispatch(
            const char *name, const HANDLER &handler, const REQUEST &request,
            const Reply<RESPONSE> &reply, const RESPONSE &started, const DONE &done)
        {
            if (!reply.isWaited()) // what the client has given up must not happen after all
                return;
            const Watchdog watchdog([reply, started] { reply(started); });
            const auto answer = answerOf<RESPONSE>(handler, request);
            if (!done(answer) && !answer.status.ok())
                qCWarning(
                    log::lcServer, "%s failed after it was answered: %s", name,
                    log::describeStatus(answer.status).c_str());
        }

    private:
        CallLoop &m_loop;
        std::shared_ptr<GuiSide> m_gui;
    };

} // namespace specter

#endif // SPECTER_SERVER_CALL_H
