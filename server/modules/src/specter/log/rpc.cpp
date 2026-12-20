/* ----------------------------------- Local -------------------------------- */
#include "specter/log/rpc.h"

#include "specter/log/log.h"
/* -------------------------------------------------------------------------- */

namespace specter::log
{

    std::string describeStatus(const grpc::Status &status)
    {
        if (status.ok())
            return "ok";

        return "error code=" +
               std::to_string(static_cast<int>(status.error_code())) + ": " +
               status.error_message();
    }

    void rpcFinished(
        const grpc::ServerContext &context, const std::string &name,
        const grpc::Status &status, qint64 elapsed_ms)
    {
        const auto peer = context.peer();
        const auto duration = static_cast<long long>(elapsed_ms);

        if (status.ok())
        {
            qCInfo(
                lcRpc, "%s ok %lldms peer=%s", name.c_str(), duration, peer.c_str());
        }
        else
        {
            const auto description = describeStatus(status);
            qCWarning(
                lcRpc, "%s failed (%s) %lldms peer=%s", name.c_str(),
                description.c_str(), duration, peer.c_str());
        }
    }

    void rpcAbandoned(
        const grpc::ServerContext &context, const std::string &name, qint64 elapsed_ms)
    {
        qCInfo(
            lcRpc, "%s given up by the client after %lldms peer=%s", name.c_str(),
            static_cast<long long>(elapsed_ms), context.peer().c_str());
    }

    void rpcPayload(
        const std::string &name, quint64 request_bytes, quint64 response_bytes)
    {
        qCDebug(
            lcTrace, "%s request=%lluB response=%lluB", name.c_str(),
            static_cast<unsigned long long>(request_bytes),
            static_cast<unsigned long long>(response_bytes));
    }

    void streamOpened(const grpc::ServerContext &context, const std::string &name)
    {
        const auto peer = context.peer();
        qCInfo(lcRpc, "%s stream opened peer=%s", name.c_str(), peer.c_str());
    }

    void streamClosed(
        const grpc::ServerContext &context, const std::string &name,
        const std::string &reason, bool is_error, quint64 messages,
        qint64 elapsed_ms)
    {
        const auto peer = context.peer();
        const auto count = static_cast<unsigned long long>(messages);
        const auto duration = static_cast<long long>(elapsed_ms);

        if (is_error)
        {
            qCWarning(
                lcRpc, "%s stream closed: %s messages=%llu %lldms peer=%s",
                name.c_str(), reason.c_str(), count, duration, peer.c_str());
        }
        else
        {
            qCInfo(
                lcRpc, "%s stream closed: %s messages=%llu %lldms peer=%s",
                name.c_str(), reason.c_str(), count, duration, peer.c_str());
        }
    }

} // namespace specter::log
