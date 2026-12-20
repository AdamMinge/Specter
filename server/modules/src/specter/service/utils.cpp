/* ----------------------------------- Local -------------------------------- */
#include "specter/service/utils.h"

#include "specter/module.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QPoint>
#include <QRect>
/* -------------------------------------------------------------------------- */

namespace specter
{

    grpc::Status badRequest(const QString &why)
    {
        return grpc::Status(grpc::StatusCode::INVALID_ARGUMENT, why.toStdString());
    }

    /* ---------------------------------- Objects ------------------------------- */

    specter_proto::ObjectId messageOf(const ObjectId &id)
    {
        specter_proto::ObjectId message;
        message.set_id(id.toString().toStdString());
        return message;
    }

    specter_proto::ObjectId messageOf(const QObject *object)
    {
        return messageOf(searcher().getId(object));
    }

    // The client knows these two texts.
    std::pair<grpc::Status, QObject *> tryGetSingleObject(const std::string &id)
    {
        auto *object = searcher().getObject(ObjectId::fromString(QString::fromStdString(id)));
        if (!object)
            return {badRequest("There is not object for passed id"), nullptr};
        return {grpc::Status::OK, object};
    }

    std::pair<grpc::Status, QObject *> tryGetSingleObject(const specter_proto::ObjectId &id)
    {
        return tryGetSingleObject(id.id());
    }

    std::pair<grpc::Status, QWidget *> tryGetSingleWidget(const specter_proto::ObjectId &id)
    {
        const auto [status, object] = tryGetSingleObject(id);
        if (!status.ok())
            return {status, nullptr};
        auto *widget = qobject_cast<QWidget *>(object);
        if (!widget)
            return {badRequest("There is not widget for passed id"), nullptr};
        return {grpc::Status::OK, widget};
    }

    /* ----------------------------------- Input -------------------------------- */

    QPoint resolvePosition(QWidget *widget, const specter_proto::Offset &offset)
    {
        Q_UNUSED(widget);
        return QPoint(offset.x(), offset.y());
    }

    QPoint resolvePosition(QWidget *widget, const specter_proto::Anchor &anchor)
    {
        const QRect r = widget->rect();
        switch (anchor)
        {
        case specter_proto::CENTER:
            return r.center();
        case specter_proto::LEFT_UP:
            return r.topLeft();
        case specter_proto::RIGHT_UP:
            return r.topRight();
        case specter_proto::LEFT_BOTTOM:
            return r.bottomLeft();
        case specter_proto::RIGHT_BOTTOM:
            return r.bottomRight();
        default:
            return QPoint{};
        }
    }

} // namespace specter
