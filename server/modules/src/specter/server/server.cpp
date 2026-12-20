/* ----------------------------------- Local -------------------------------- */
#include "specter/server/server.h"

#include "specter/log/log.h"
#include "specter/server/call.h"
#include "specter/server/gui.h"
#include "specter/server/loop.h"
#include "specter/server/service.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QTcpServer>
/* --------------------------------- Standard ------------------------------- */
#include <chrono>
/* ----------------------------------- GRPC --------------------------------- */
#include <grpcpp/grpcpp.h>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // How long the clients have to take their last messages before they are cut off.
        constexpr int kEndMs = 300;
        // gRPC takes 4 MB, and the text of a large document is more: it could be recorded then, but not replayed.
        constexpr int kLongestMessage = 64 * 1024 * 1024;

        // gRPC only says that it did not work.
        QString whyNot(const QHostAddress &host, quint16 port)
        {
            QTcpServer probe;
            return probe.listen(host, port) ? QStringLiteral("gRPC gives no reason") : probe.errorString();
        }
    } // namespace

    /* ----------------------------------- Server ------------------------------- */

    Server::Server() : m_gui(std::make_shared<GuiSide>()) {}

    Server::~Server()
    {
        stop();
        closeStreams();
    }

    bool Server::listen(const QHostAddress &host, quint16 port, const QByteArray &token)
    {
        const auto address = (host.protocol() == QAbstractSocket::IPv6Protocol
                                  ? QStringLiteral("[%1]:%2")
                                  : QStringLiteral("%1:%2"))
                                 .arg(host.toString())
                                 .arg(port)
                                 .toStdString();

        grpc::ServerBuilder builder;
        // On Linux gRPC lets several servers share a port, and the system then picks one for every connection: the client
        // would get one application or the other. A port that is taken has to be an error.
        builder.AddChannelArgument(GRPC_ARG_ALLOW_REUSEPORT, 0);
        builder.SetMaxReceiveMessageSize(kLongestMessage);
        builder.AddListeningPort(address, grpc::InsecureServerCredentials(), &m_port);
        for (auto *service : m_grpc_services)
            builder.RegisterService(service);

        auto loop = std::make_unique<CallLoop>(builder.AddCompletionQueue());
        m_server = builder.BuildAndStart();
        if (!m_server)
        {
            m_port = 0;
            loop->start(); // a queue has to be shut down and emptied before it is deleted
            loop->finish();
            qCCritical(
                log::lcServer,
                "The server could not start on %s: %s. Choose another place with SPECTER_SERVER_PORT or SPECTER_SERVER_HOST.",
                address.c_str(), qUtf8Printable(whyNot(host, port)));
            return false;
        }

        m_loop = std::move(loop);
        m_loop->setToken(token.toStdString());
        m_loop->mailbox()->post(
            [this]
            {
                Calls calls(*m_loop, m_gui);
                for (const auto &service : m_services)
                    service->start(calls);
            });
        m_loop->start();
        qCInfo(log::lcServer, "listening on %s (port %d)", address.c_str(), m_port);
        return true;
    }

    int Server::port() const { return m_port; }

    void Server::stop()
    {
        const std::lock_guard lock(m_stopping);
        if (!m_loop)
            return;

        qCInfo(log::lcServer, "shutting down");
        // The order matters: gRPC's thread goes on until gRPC has given back every operation, and nothing may be started
        // on its queue after that. It does not wait for this thread, so this thread may wait for it.
        m_loop->endCalls(
            grpc::Status(grpc::StatusCode::UNAVAILABLE, "The application is ending."));
        m_server->Shutdown(std::chrono::system_clock::now() + std::chrono::milliseconds(kEndMs));
        m_loop->finish();
        m_server.reset();
        m_loop.reset();
    }

    void Server::closeStreams() { m_gui->close(); }

} // namespace specter
