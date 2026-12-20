#ifndef SPECTER_LOG_RPC_H
#define SPECTER_LOG_RPC_H

/* ----------------------------------- GRPC --------------------------------- */
#include <grpcpp/grpcpp.h>
/* ------------------------------------ Qt ---------------------------------- */
#include <QtGlobal>
/* --------------------------------- Standard ------------------------------- */
#include <string>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter::log
{

    /// "ok" or "error code=<n>: <message>".
    LIB_SPECTER_API std::string describeStatus(const grpc::Status &status);

    /// One info line per finished unary call (warn if the status is not OK).
    LIB_SPECTER_API void rpcFinished(
        const grpc::ServerContext &context, const std::string &name,
        const grpc::Status &status, qint64 elapsed_ms);

    /// The client has gone, or its time was up, before there was an answer.
    LIB_SPECTER_API void rpcAbandoned(
        const grpc::ServerContext &context, const std::string &name, qint64 elapsed_ms);

    /// Trace line with payload sizes only, never contents.
    LIB_SPECTER_API void rpcPayload(
        const std::string &name, quint64 request_bytes, quint64 response_bytes);

    LIB_SPECTER_API void
    streamOpened(const grpc::ServerContext &context, const std::string &name);

    LIB_SPECTER_API void streamClosed(
        const grpc::ServerContext &context, const std::string &name,
        const std::string &reason, bool is_error, quint64 messages,
        qint64 elapsed_ms);

} // namespace specter::log

#endif // SPECTER_LOG_RPC_H
