/* ----------------------------------- Local -------------------------------- */
#include "specter/service/previewer.h"

#include "specter/observe/preview/observer.h"
#include "specter/server/call.h"
#include "specter/service/utils.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        class Preview final : public StreamSource
        {
        public:
            Preview(QObject *object, Stream<specter_proto::PreviewImage> stream, QThreadPool &packers)
                : m_observer(object)
            {
                QObject::connect(
                    &m_observer, &PreviewObserver::previewReported,
                    [stream, &packers](const QImage &image)
                    {
                        packers.start(
                            [stream, image]
                            {
                                if (!stream.isOpen())
                                    return;
                                const auto data = packAsPng(image);
                                specter_proto::PreviewImage message;
                                message.set_image(data.constData(), size_t(data.size()));
                                stream.write(std::move(message));
                                stream.tellWhenWaiting(0);
                            });
                    });
                m_observer.start();
            }

            void resume() override { m_observer.next(); }

        private:
            PreviewObserver m_observer;
        };

        void grab(
            const specter_proto::GrabRequest &request, const Reply<specter_proto::Picture> &reply,
            QThreadPool &packers)
        {
            const auto [status, widget] = tryGetSingleWidget(request.object_id());
            if (!status.ok())
            {
                reply(status);
                return;
            }
            const QRect part(
                request.part().x(), request.part().y(), request.part().width(), request.part().height());
            const auto image = pictureOf(widget, request.has_part() ? &part : nullptr);
            packers.start(
                [reply, image, scale = image.isNull() ? widget->devicePixelRatioF() : image.devicePixelRatio()]
                {
                    const auto data = packAsPng(image);
                    specter_proto::Picture picture;
                    picture.set_image(data.constData(), size_t(data.size()));
                    picture.set_scale(scale);
                    reply(picture);
                });
        }
    } // namespace

    /* ------------------------------ PreviewerService -------------------------- */

    PreviewerService::PreviewerService()
    {
        m_packers.setObjectName(QStringLiteral("specter-packer"));
        m_packers.setMaxThreadCount(1);
    }

    void PreviewerService::start(Calls &calls)
    {
        calls.later(
            "PreviewerService.Grab", this, &Async::RequestGrab,
            [this](const specter_proto::GrabRequest &request, const Reply<specter_proto::Picture> &reply)
            { grab(request, reply, m_packers); });
        calls.stream(
            "PreviewerService.ListenPreview", this, &Async::RequestListenPreview,
            [this](const specter_proto::ObjectId &id, Stream<specter_proto::PreviewImage> stream)
                -> std::unique_ptr<StreamSource>
            {
                const auto [status, object] = tryGetSingleObject(id);
                if (!status.ok())
                {
                    stream.end(status);
                    return nullptr;
                }
                return std::make_unique<Preview>(object, std::move(stream), m_packers);
            });
    }

} // namespace specter
