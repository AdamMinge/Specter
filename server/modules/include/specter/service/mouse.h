#ifndef SPECTER_SERVICE_MOUSE_H
#define SPECTER_SERVICE_MOUSE_H

/* ----------------------------------- Proto -------------------------------- */
#include <specter_proto/specter.grpc.pb.h>
/* ----------------------------------- Local -------------------------------- */
#include "specter/server/service.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* ------------------------------ MouseService ------------------------------ */

    class MouseService
        : public ServiceWrapper<specter_proto::MouseService::AsyncService>
    {
    public:
        void start(Calls &calls) override;
    };

} // namespace specter

#endif // SPECTER_SERVICE_MOUSE_H
