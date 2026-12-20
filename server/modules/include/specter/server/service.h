#ifndef SPECTER_SERVER_SERVICE_H
#define SPECTER_SERVER_SERVICE_H

/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    class Calls;

    /* ----------------------------------- Service ------------------------------ */

    class LIB_SPECTER_API Service
    {
    public:
        explicit Service() = default;
        virtual ~Service() = default;

        // Names its calls, on gRPC's thread.
        virtual void start(Calls &calls) = 0;
    };

    /* ------------------------------- ServiceWrapper --------------------------- */

    template <typename GRPC_SERVICE>
    class ServiceWrapper : public GRPC_SERVICE, public Service
    {
    public:
        using Async = GRPC_SERVICE;

        explicit ServiceWrapper() = default;
        ~ServiceWrapper() override = default;
    };

} // namespace specter

#endif // SPECTER_SERVER_SERVICE_H
