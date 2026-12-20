#ifndef SPECTER_SERVICE_KEYBOARD_H
#define SPECTER_SERVICE_KEYBOARD_H

/* ----------------------------------- Proto -------------------------------- */
#include <specter_proto/specter.grpc.pb.h>
/* ----------------------------------- Local -------------------------------- */
#include "specter/server/service.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* ---------------------------- KeyboardService ----------------------------- */

    class KeyboardService
        : public ServiceWrapper<specter_proto::KeyboardService::AsyncService>
    {
    public:
        void start(Calls &calls) override;
    };

} // namespace specter

#endif // SPECTER_SERVICE_KEYBOARD_H
