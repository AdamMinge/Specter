#ifndef SPECTER_SERVICE_MARKER_H
#define SPECTER_SERVICE_MARKER_H

/* ----------------------------------- Proto -------------------------------- */
#include <specter_proto/specter.grpc.pb.h>
/* ----------------------------------- Local -------------------------------- */
#include "specter/server/service.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* ----------------------------- MarkerService ------------------------------ */

    // Shows a frame around the widget below the mouse, and tells which one it is.
    class MarkerService
        : public ServiceWrapper<specter_proto::MarkerService::AsyncService>
    {
    public:
        void start(Calls &calls) override;
    };

} // namespace specter

#endif // SPECTER_SERVICE_MARKER_H
