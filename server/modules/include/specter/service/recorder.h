#ifndef SPECTER_SERVICE_RECORDER_H
#define SPECTER_SERVICE_RECORDER_H

/* ----------------------------------- Proto -------------------------------- */
#include <specter_proto/specter.grpc.pb.h>
/* ----------------------------------- Local -------------------------------- */
#include "specter/record/event.h"
#include "specter/server/service.h"
#include "specter/service/recorder_wire.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // Wire conversions (tested through their JSON forms in recorder_wire.h).
    specter_proto::RecordedEvent mapEvent(const RecordedEvent &event);
    PerformRequest toPerformRequest(const specter_proto::RecorderPerformRequest &request);

    /* ---------------------------- RecorderService ----------------------------- */

    class RecorderService
        : public ServiceWrapper<specter_proto::RecorderService::AsyncService>
    {
    public:
        void start(Calls &calls) override;
    };

} // namespace specter

#endif // SPECTER_SERVICE_RECORDER_H
