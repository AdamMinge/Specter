#ifndef SPECTER_SERVICE_UTILS_H
#define SPECTER_SERVICE_UTILS_H

/* ----------------------------------- Proto -------------------------------- */
#include <specter_proto/specter.grpc.pb.h>
#include <specter_proto/specter.pb.h>
/* ------------------------------------ Qt ---------------------------------- */
#include <QObject>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <type_traits>
#include <utility>
/* ----------------------------------- Local -------------------------------- */
#include "specter/search/id.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    [[nodiscard]] grpc::Status badRequest(const QString &why);

    /* ---------------------------------- Objects ------------------------------- */

    [[nodiscard]] specter_proto::ObjectId messageOf(const ObjectId &id);
    [[nodiscard]] specter_proto::ObjectId messageOf(const QObject *object);

    [[nodiscard]] std::pair<grpc::Status, QObject *> tryGetSingleObject(const std::string &id);
    [[nodiscard]] std::pair<grpc::Status, QObject *>
    tryGetSingleObject(const specter_proto::ObjectId &id);
    [[nodiscard]] std::pair<grpc::Status, QWidget *>
    tryGetSingleWidget(const specter_proto::ObjectId &id);

    /* ----------------------------------- Input -------------------------------- */

    QPoint resolvePosition(QWidget *widget, const specter_proto::Offset &offset);
    QPoint resolvePosition(QWidget *widget, const specter_proto::Anchor &anchor);

    // What an action of the mouse or the keyboard answers: some say why they could not be done, as a text.
    template <typename ACTION>
    [[nodiscard]] grpc::Status statusOf(const ACTION &action)
    {
        if constexpr (std::is_void_v<std::invoke_result_t<ACTION>>)
        {
            action();
            return grpc::Status::OK;
        }
        else
        {
            const QString why_not = action();
            return why_not.isEmpty() ? grpc::Status::OK
                                     : grpc::Status(grpc::StatusCode::FAILED_PRECONDITION, why_not.toStdString());
        }
    }

} // namespace specter

#endif // SPECTER_SERVICE_UTILS_H
