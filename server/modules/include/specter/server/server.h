#ifndef SPECTER_SERVER_SERVER_H
#define SPECTER_SERVER_SERVER_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QHostAddress>
#include <QObject>
/* --------------------------------- Standard ------------------------------- */
#include <list>
#include <memory>
#include <mutex>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace grpc
{

    class Server;
    class Service;

} // namespace grpc

namespace specter
{

    class CallLoop;
    class GuiSide;
    class Service;

    /* ------------------------------- IsValidService --------------------------- */

    template <typename TYPE>
    concept IsValidService = std::is_base_of_v<specter::Service, TYPE> &&
                             std::is_base_of_v<grpc::Service, TYPE>;

    /* ----------------------------------- Server ------------------------------- */

    // Made, used and deleted in the GUI thread.
    class LIB_SPECTER_API Server : public QObject
    {
        Q_OBJECT

    public:
        explicit Server();
        ~Server() override;

        // False when the port is taken, also by another server on the same port. Port 0: the system chooses one. With a token
        // only those calls are answered that carry it, see Call::permission().
        bool listen(const QHostAddress &host, quint16 port, const QByteArray &token = {});
        [[nodiscard]] int port() const;

        // Ends every call with an answer, then gRPC and its thread. It takes at most about kEndMs, also when a client does
        // not read. Any thread but gRPC's; the second time it does nothing.
        void stop();
        // GUI thread, after stop(): what fed the streams goes, and calls that still wait for their turn do not get one.
        void closeStreams();

        template <IsValidService SERVICE, typename... ARGS>
        SERVICE &registerService(ARGS &&...args);

    private:
        std::mutex m_stopping;
        std::list<std::unique_ptr<Service>> m_services;
        std::list<grpc::Service *> m_grpc_services; // the same ones, as gRPC wants them
        std::shared_ptr<GuiSide> m_gui;
        std::unique_ptr<grpc::Server> m_server;
        std::unique_ptr<CallLoop> m_loop;
        int m_port = 0;
    };

    template <IsValidService SERVICE, typename... ARGS>
    SERVICE &Server::registerService(ARGS &&...args)
    {
        auto service = std::make_unique<SERVICE>(std::forward<ARGS>(args)...);
        auto &registered = *service;
        m_grpc_services.push_back(service.get());
        m_services.push_back(std::move(service));
        return registered;
    }

} // namespace specter

#endif // SPECTER_SERVER_SERVER_H
