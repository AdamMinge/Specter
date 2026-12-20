#ifndef SPECTER_SERVICE_OBJECT_H
#define SPECTER_SERVICE_OBJECT_H

/* ----------------------------------- Proto -------------------------------- */
#include <specter_proto/specter.grpc.pb.h>
/* ----------------------------------- Local -------------------------------- */
#include "specter/server/service.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* ----------------------------- ObjectService ------------------------------ */

    // Looking at objects, their properties, methods and items, and changing them.
    class ObjectService
        : public ServiceWrapper<specter_proto::ObjectService::AsyncService>
    {
    public:
        void start(Calls &calls) override;
    };

} // namespace specter

#endif // SPECTER_SERVICE_OBJECT_H
