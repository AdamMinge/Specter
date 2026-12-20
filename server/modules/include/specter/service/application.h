#ifndef SPECTER_SERVICE_APPLICATION_H
#define SPECTER_SERVICE_APPLICATION_H

/* ----------------------------------- Proto -------------------------------- */
#include <specter_proto/specter.grpc.pb.h>
/* ----------------------------------- Local -------------------------------- */
#include "specter/server/service.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* --------------------------- ApplicationService --------------------------- */

    // The application as a whole.
    class ApplicationService
        : public ServiceWrapper<specter_proto::ApplicationService::AsyncService>
    {
    public:
        // In the GUI thread: GetInfo answers on another one, also while the application hangs.
        explicit ApplicationService();

        void start(Calls &calls) override;

    private:
        specter_proto::ServerInfo m_info;
    };

} // namespace specter

#endif // SPECTER_SERVICE_APPLICATION_H
