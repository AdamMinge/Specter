#ifndef SPECTER_SERVICE_PREVIEWER_H
#define SPECTER_SERVICE_PREVIEWER_H

/* ----------------------------------- Proto -------------------------------- */
#include <specter_proto/specter.grpc.pb.h>
/* ------------------------------------ Qt ---------------------------------- */
#include <QThreadPool>
/* ----------------------------------- Local -------------------------------- */
#include "specter/server/service.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* ---------------------------- PreviewerService ---------------------------- */

    // Pictures of widgets.
    class PreviewerService
        : public ServiceWrapper<specter_proto::PreviewerService::AsyncService>
    {
    public:
        explicit PreviewerService();

        void start(Calls &calls) override;

    private:
        QThreadPool m_packers; // makes PNGs, which takes too long for the GUI thread
    };

} // namespace specter

#endif // SPECTER_SERVICE_PREVIEWER_H
