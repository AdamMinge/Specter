/* ----------------------------------- Local -------------------------------- */
#include "specter/service/marker.h"

#include "specter/mark/marker.h"
#include "specter/module.h"
#include "specter/server/call.h"
#include "specter/service/utils.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QPointer>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        using google::protobuf::Empty;

        // The client knows both codes: it may ask twice.
        Answer<Empty> startMarking(const Empty &)
        {
            if (marker().isMarking())
                return badRequest("The start cannot be triggered, the marker is already working");
            marker().start();
            return Empty{};
        }

        Answer<Empty> stopMarking(const Empty &)
        {
            if (!marker().isMarking())
                return badRequest("The stop cannot be triggered, the marker is already stopped");
            marker().stop();
            return Empty{};
        }

        class Selection final : public StreamSource
        {
        public:
            explicit Selection(Stream<specter_proto::ObjectId> stream) : m_marker(&marker())
            {
                ++s_listeners;
                m_connection = QObject::connect(
                    m_marker, &Marker::currentWidgetChanged,
                    [stream](QWidget *widget) { stream.write(messageOf(widget)); });
            }

            ~Selection() override
            {
                QObject::disconnect(m_connection);
                // A client that went away without a word must not leave its frame in the application.
                if (--s_listeners == 0 && m_marker)
                    m_marker->stop();
            }

        private:
            static int s_listeners; // in the GUI thread only
            QPointer<Marker> m_marker;
            QMetaObject::Connection m_connection;
        };

        int Selection::s_listeners = 0;
    } // namespace

    /* ------------------------------- MarkerService ---------------------------- */

    void MarkerService::start(Calls &calls)
    {
        calls.read("MarkerService.Start", this, &Async::RequestStart, startMarking);
        calls.read("MarkerService.Stop", this, &Async::RequestStop, stopMarking);
        calls.stream(
            "MarkerService.ListenSelectionChanges", this, &Async::RequestListenSelectionChanges,
            [](const Empty &, Stream<specter_proto::ObjectId> stream) -> std::unique_ptr<StreamSource>
            { return std::make_unique<Selection>(std::move(stream)); });
    }

} // namespace specter
