/* ----------------------------------- Local -------------------------------- */
#include "specter/service/recorder.h"

#include "specter/module.h"
#include "specter/record/consumer.h"
#include "specter/record/recorder.h"
#include "specter/record/replayer.h"
#include "specter/server/call.h"
#include "specter/service/value.h"
/* ---------------------------------- Protobuf ------------------------------ */
#include <google/protobuf/util/json_util.h>
/* --------------------------------- Standard ------------------------------- */
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        specter_proto::RecorderAck ack(bool ok, std::string error)
        {
            specter_proto::RecorderAck response;
            response.set_ok(ok);
            response.set_error(std::move(error));
            return response;
        }
    } // namespace

    specter_proto::RecordedEvent mapEvent(const RecordedEvent &event)
    {
        specter_proto::RecordedEvent out;
        out.set_seq(event.seq);
        out.set_t_ms(event.tMs);
        out.set_action(event.action.toStdString());
        out.set_raw(event.raw);

        auto *object = out.mutable_object();
        object->set_query(event.object.query.toStdString());
        auto &context = *object->mutable_context();
        for (auto it = event.object.context.cbegin(); it != event.object.context.cend(); ++it)
            context[it.key().toStdString()] = it.value().toString().toStdString();

        auto &args = *out.mutable_args();
        for (auto it = event.args.cbegin(); it != event.args.cend(); ++it)
            args[it.key().toStdString()] = convertIntoValue(it.value());

        return out;
    }

    PerformRequest toPerformRequest(const specter_proto::RecorderPerformRequest &request)
    {
        PerformRequest out;
        out.objectId = QString::fromStdString(request.object_id().id());
        out.action = QString::fromStdString(request.action());
        for (const auto &[key, value] : request.args())
            out.args.insert(QString::fromStdString(key), convertIntoVariant(value));
        return out;
    }

    QByteArray recordedEventToJson(const RecordedEvent &event)
    {
        google::protobuf::util::JsonPrintOptions options;
        options.preserve_proto_field_names = true;
        std::string json;
        if (!google::protobuf::util::MessageToJsonString(mapEvent(event), &json, options).ok())
            return {};
        return QByteArray::fromStdString(json);
    }

    std::optional<PerformRequest> performRequestFromJson(const QByteArray &json)
    {
        specter_proto::RecorderPerformRequest request;
        const auto status = google::protobuf::util::JsonStringToMessage(
            std::string(json.constData(), size_t(json.size())), &request);
        if (!status.ok())
            return std::nullopt;
        return toPerformRequest(request);
    }

    namespace
    {
        using google::protobuf::Empty;

        Answer<specter_proto::RecorderAck> startRecording(const specter_proto::RecorderStartRequest &request)
        {
            Recorder::Options options;
            options.recordRaw = request.record_raw();
            options.mouseMoveSampleMs = request.mouse_move_sample_ms()
                                            ? int(request.mouse_move_sample_ms())
                                            : 30;
            SpecterModule::getInstance().getRecorder().requestStart(options);
            return ack(true, {});
        }

        Answer<specter_proto::RecorderAck> stopRecording(const Empty &)
        {
            SpecterModule::getInstance().getRecorder().requestStop();
            return ack(true, {});
        }

        void perform(
            const specter_proto::RecorderPerformRequest &request,
            const Reply<specter_proto::RecorderAck> &reply)
        {
            const auto action = toPerformRequest(request);
            dispatchReplay(
                SpecterModule::getInstance().getReplayer(),
                searcher().getObject(ObjectId::fromString(action.objectId)), action.action, action.args,
                [reply](const ReplayOutcome &outcome)
                {
                    // Replay failures are application-level: OK status with ok=false.
                    reply(ack(outcome.error.isEmpty(), outcome.error.toStdString()));
                });
        }

        // A recording, on its way to the client that listens.
        class Recording final : public StreamSource
        {
        public:
            explicit Recording(Stream<specter_proto::RecordedEvent> stream) : m_stream(std::move(stream)) {}

            ~Recording() override
            {
                QObject::disconnect(m_connection);
                // A client that went away stops the recording it was reading (and only that one).
                m_consumer.abandon();
            }

            [[nodiscard]] bool open()
            {
                auto &recorder = SpecterModule::getInstance().getRecorder();
                if (!m_consumer.attach(recorder))
                    return false;
                // Queued: it comes from the middle of the recorder's work.
                m_connection = QObject::connect(
                    &recorder, &Recorder::consumerShouldLook, &m_here,
                    [this]
                    {
                        if (!std::exchange(m_will_look, true))
                            QMetaObject::invokeMethod(
                                &m_here, [this] { look(); }, Qt::QueuedConnection);
                    });
                look();
                return true;
            }

            void resume() override { look(); }

        private:
            // What the client has not read yet stays in the recorder, which knows what to drop when it is too much.
            void look()
            {
                m_will_look = false;
                while (m_stream.waiting() < kMostWaiting)
                {
                    auto next = m_consumer.next();
                    if (next.event)
                        m_stream.write(mapEvent(*next.event));
                    else if (next.finished)
                        return m_stream.end(grpc::Status::OK); // stopped, started again, or another client listens
                    else
                        return;
                }
                m_stream.tellWhenWaiting(kMostWaiting / 2);
            }

        private:
            static constexpr int kMostWaiting = 200;

            Stream<specter_proto::RecordedEvent> m_stream;
            RecordingConsumer m_consumer;
            QObject m_here; // what is queued for this stream goes with it
            QMetaObject::Connection m_connection;
            bool m_will_look = false;
        };
    } // namespace

    /* ------------------------------ RecorderService --------------------------- */

    void RecorderService::start(Calls &calls)
    {
        calls.read("RecorderService.Start", this, &Async::RequestStart, startRecording);
        calls.read("RecorderService.Stop", this, &Async::RequestStop, stopRecording);
        // dispatchReplay() has the watchdog of Calls::change in itself: its answers say more than a status.
        calls.later("RecorderService.Perform", this, &Async::RequestPerform, perform);
        calls.stream(
            "RecorderService.ListenEvents", this, &Async::RequestListenEvents,
            [](const Empty &, Stream<specter_proto::RecordedEvent> stream) -> std::unique_ptr<StreamSource>
            {
                auto recording = std::make_unique<Recording>(stream);
                if (recording->open())
                    return recording;
                stream.end(grpc::Status(grpc::FAILED_PRECONDITION, "recorder is not recording"));
                return nullptr;
            });
    }

} // namespace specter
