#ifndef SPECTER_TESTS_SERVER_FIXTURE_H
#define SPECTER_TESTS_SERVER_FIXTURE_H

/* ----------------------------------- Proto -------------------------------- */
#include <grpcpp/grpcpp.h>
#include <specter_proto/specter.grpc.pb.h>
/* ------------------------------------ Qt ---------------------------------- */
#include <QElapsedTimer>
#include <QtTest>
/* --------------------------------- Standard ------------------------------- */
#include <atomic>
#include <chrono>
#include <functional>
#include <future>
#include <mutex>
#include <thread>
#include <vector>
/* ----------------------------------- Local -------------------------------- */
#include "specter/module.h"
/* -------------------------------------------------------------------------- */

// A client beside the server: its calls run in threads of their own, while the test runs the application's event loop.
namespace server_fixture
{

    namespace proto = specter_proto;
    using google::protobuf::Empty;

    template <typename RESPONSE>
    struct Result
    {
        grpc::Status status;
        RESPONSE message;
        qint64 ms = 0;
    };

    // Waits for what another thread does and lets the application go on meanwhile.
    template <typename T>
    T resultOf(std::future<T> &future, int ms = 10000)
    {
        QElapsedTimer timer;
        timer.start();
        while (future.wait_for(std::chrono::seconds(0)) != std::future_status::ready)
        {
            if (timer.hasExpired(ms))
            {
                QTest::qFail("the call did not come back", __FILE__, __LINE__);
                return {};
            }
            QTest::qWait(1);
        }
        return future.get();
    }

    class Connection
    {
    public:
        explicit Connection(int port)
            : m_channel(grpc::CreateChannel(
                  "127.0.0.1:" + std::to_string(port), grpc::InsecureChannelCredentials())),
              application(proto::ApplicationService::NewStub(m_channel)),
              objects(proto::ObjectService::NewStub(m_channel)),
              pictures(proto::PreviewerService::NewStub(m_channel)),
              marker(proto::MarkerService::NewStub(m_channel)),
              recorder(proto::RecorderService::NewStub(m_channel)),
              mouse(proto::MouseService::NewStub(m_channel)),
              keyboard(proto::KeyboardService::NewStub(m_channel)) {}

    private:
        std::shared_ptr<grpc::Channel> m_channel;

    public:
        std::unique_ptr<proto::ApplicationService::Stub> application;
        std::unique_ptr<proto::ObjectService::Stub> objects;
        std::unique_ptr<proto::PreviewerService::Stub> pictures;
        std::unique_ptr<proto::MarkerService::Stub> marker;
        std::unique_ptr<proto::RecorderService::Stub> recorder;
        std::unique_ptr<proto::MouseService::Stub> mouse;
        std::unique_ptr<proto::KeyboardService::Stub> keyboard;
    };

    // start(*client.objects, &proto::ObjectService::Stub::GetTree, request)
    template <typename STUB, typename REQUEST, typename RESPONSE>
    std::future<Result<RESPONSE>> start(
        STUB &stub, grpc::Status (STUB::*method)(grpc::ClientContext *, const REQUEST &, RESPONSE *),
        const REQUEST &request, int deadline_ms = 8000)
    {
        return std::async(
            std::launch::async,
            [&stub, method, request, deadline_ms]
            {
                Result<RESPONSE> result;
                grpc::ClientContext context;
                context.set_wait_for_ready(true);
                context.set_deadline(
                    std::chrono::system_clock::now() + std::chrono::milliseconds(deadline_ms));
                QElapsedTimer timer;
                timer.start();
                result.status = (stub.*method)(&context, request, &result.message);
                result.ms = timer.elapsed();
                return result;
            });
    }

    template <typename STUB, typename REQUEST, typename RESPONSE>
    Result<RESPONSE> call(
        STUB &stub, grpc::Status (STUB::*method)(grpc::ClientContext *, const REQUEST &, RESPONSE *),
        const REQUEST &request, int deadline_ms = 8000)
    {
        auto future = start(stub, method, request, deadline_ms);
        return resultOf(future, deadline_ms + 2000);
    }

    // A stream, read in a thread of its own.
    template <typename MESSAGE>
    class Listener
    {
    public:
        template <typename STUB, typename REQUEST>
        Listener(
            STUB &stub,
            std::unique_ptr<grpc::ClientReader<MESSAGE>> (STUB::*method)(
                grpc::ClientContext *, const REQUEST &),
            const REQUEST &request)
            : m_thread(
                  [this, &stub, method, request]
                  {
                      m_context.set_wait_for_ready(true);
                      auto reader = (stub.*method)(&m_context, request);
                      reader->WaitForInitialMetadata();
                      m_open = true;
                      MESSAGE message;
                      while (reader->Read(&message))
                      {
                          const std::lock_guard lock(m_mutex);
                          m_messages.push_back(message);
                      }
                      m_status = reader->Finish();
                      m_over = true;
                  }) {}

        ~Listener()
        {
            cancel();
            m_thread.join();
        }

        void cancel() { m_context.TryCancel(); }
        // The server has it, though it may not listen yet: that takes a turn of the event loop.
        [[nodiscard]] bool isOpen() const { return m_open; }
        [[nodiscard]] bool isOver() const { return m_over; }
        // Only when it is over.
        [[nodiscard]] grpc::Status status() const { return m_status; }
        [[nodiscard]] std::vector<MESSAGE> messages() const
        {
            const std::lock_guard lock(m_mutex);
            return m_messages;
        }
        [[nodiscard]] size_t count() const
        {
            const std::lock_guard lock(m_mutex);
            return m_messages.size();
        }

    private:
        grpc::ClientContext m_context;
        mutable std::mutex m_mutex;
        std::vector<MESSAGE> m_messages;
        std::atomic<bool> m_open{false};
        std::atomic<bool> m_over{false};
        grpc::Status m_status;
        std::thread m_thread; // last: it uses the others
    };

    inline proto::ObjectId idOf(const QObject *object)
    {
        proto::ObjectId id;
        id.set_id(specter::searcher().getId(object).toString().toStdString());
        return id;
    }

    inline google::protobuf::Value textValue(const std::string &text)
    {
        google::protobuf::Value value;
        value.set_string_value(text);
        return value;
    }

    inline google::protobuf::Value numberValue(double number)
    {
        google::protobuf::Value value;
        value.set_number_value(number);
        return value;
    }

    // Why a status is not what a test wants, for its message.
    inline QByteArray textOf(const grpc::Status &status)
    {
        return QByteArray::number(int(status.error_code())) + " " + status.error_message().c_str();
    }

    // The server for one test, on a port of its own.
    struct Running
    {
        Running()
        {
            if (!specter::SpecterModule::getInstance().getServer().listen(QHostAddress::LocalHost, 0))
                qFatal("the server did not start");
            port = specter::server().port();
            client = std::make_unique<Connection>(port);
        }
        ~Running()
        {
            client.reset();
            specter::SpecterModule::deleteInstance();
        }

        int port = 0;
        std::unique_ptr<Connection> client;
    };

} // namespace server_fixture

#endif // SPECTER_TESTS_SERVER_FIXTURE_H
