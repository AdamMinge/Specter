#ifndef SPECTER_SERVICE_RECORDER_WIRE_H
#define SPECTER_SERVICE_RECORDER_WIRE_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QByteArray>
#include <QString>
#include <QVariantMap>
/* --------------------------------- Standard ------------------------------- */
#include <optional>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/record/event.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // RecorderService wire conversions, exposed in their canonical protobuf JSON form
    // so they can be checked without the generated protobuf types (private to the
    // library; libprotobuf is shared, so a test cannot link a second copy of them).
    // The RPCs use the same conversions.

    struct PerformRequest
    {
        QString objectId;
        QString action;
        QVariantMap args;
    };

    // RecordedEvent -> specter_proto.RecordedEvent, as JSON with proto field names.
    [[nodiscard]] LIB_SPECTER_API QByteArray recordedEventToJson(const RecordedEvent &event);

    // specter_proto.RecorderPerformRequest JSON -> the request Perform replays;
    // nullopt if the JSON is not a valid request.
    [[nodiscard]] LIB_SPECTER_API std::optional<PerformRequest>
    performRequestFromJson(const QByteArray &json);

} // namespace specter

#endif // SPECTER_SERVICE_RECORDER_WIRE_H
