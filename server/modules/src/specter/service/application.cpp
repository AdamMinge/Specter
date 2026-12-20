/* ----------------------------------- Local -------------------------------- */
#include "specter/service/application.h"

#include "specter/config.h"
#include "specter/input/window.h"
#include "specter/log/log.h"
#include "specter/server/call.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QCoreApplication>
/* --------------------------------- Standard ------------------------------- */
#include <atomic>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        using google::protobuf::Empty;

        // What a client can ask for that the first servers did not have, one word each. Whoever adds something that a
        // client has to know of adds its line here, with the code that does it.
        constexpr const char *kCapabilities[] = {
            "items",          // GetItems, FindItem
            "method-results", // CallMethod answers with the result
            "grab",           // Grab
            "object-at",      // ObjectAt
            "bounds",         // GetBounds
            "get-property",   // GetProperty
            "occurrence",     // the key of a query
            "quit",           // Quit
            "messages",       // ListenMessages
            "item-text",      // RecorderService.Perform takes `item`, `mode` and the header's text as `column`
            "drag-drop",      // dragDrop
        };

        void quit(const Empty &, const Reply<Empty> &reply)
        {
            reply(Empty{});
            // At the next turn: the answer is on its way before the server goes. Qt first closes the windows, and an
            // application may ask whether to save, or refuse.
            QMetaObject::invokeMethod(
                QCoreApplication::instance(), [] { QCoreApplication::quit(); }, Qt::QueuedConnection);
        }

        specter_proto::AppMessage messageOf(const log::HostMessage &message)
        {
            specter_proto::AppMessage out;
            out.set_level(
                message.type == QtFatalMsg      ? specter_proto::AppMessage::FATAL
                : message.type == QtCriticalMsg ? specter_proto::AppMessage::CRITICAL
                                                : specter_proto::AppMessage::WARNING);
            out.set_text(message.text.toStdString());
            out.set_category(message.category.toStdString());
            out.set_t_ms(message.t_ms);
            return out;
        }

        class Messages final : public StreamSource
        {
        public:
            explicit Messages(Stream<specter_proto::AppMessage> stream)
                : m_listener(log::listenToHost(
                      [stream = std::move(stream), left_out = std::make_shared<std::atomic<int>>(0)](
                          const log::HostMessage &message)
                      {
                          // An application that writes the same thing over and over must not fill the memory. Once it
                          // was too fast, half of what waits has to be gone first: else every second message would
                          // say that one is missing.
                          const int most = *left_out > 0 ? kMostWaiting / 2 : kMostWaiting;
                          if (stream.waiting() >= most && message.type != QtFatalMsg)
                          {
                              ++*left_out;
                              return;
                          }
                          if (const int count = left_out->exchange(0))
                              stream.write(messageOf(
                                  {QtWarningMsg,
                                   QStringLiteral("%1 messages came too fast and were left out.").arg(count),
                                   QStringLiteral("specter"), message.t_ms}));
                          stream.write(messageOf(message));
                          // Qt ends the application when this returns.
                          if (message.type == QtFatalMsg)
                              stream.waitUntilSent(kLastWordsMs);
                      })) {}

            ~Messages() override { log::stopListeningToHost(m_listener); }

        private:
            static constexpr int kMostWaiting = 1000;
            static constexpr int kLastWordsMs = 300;

            quint64 m_listener;
        };
    } // namespace

    /* ----------------------------- ApplicationService ------------------------- */

    ApplicationService::ApplicationService()
    {
        m_info.set_version(SPECTER_VERSION_STR);
        m_info.set_qt_version(qVersion());
        m_info.set_application(QCoreApplication::applicationName().toStdString());
        m_info.set_pid(QCoreApplication::applicationPid());
#if defined(SPECTER_DEBUG)
        m_info.set_debug(true);
#endif
        for (const auto *capability : kCapabilities)
            m_info.add_capabilities(capability);
        if (input::atWindow())
            m_info.add_capabilities("real-input"); // mouse and keys go through the window, see input/window.h
    }

    void ApplicationService::start(Calls &calls)
    {
        calls.direct(
            "ApplicationService.GetInfo", this, &Async::RequestGetInfo,
            [info = m_info](const Empty &) { return Answer<specter_proto::ServerInfo>(info); });
        calls.later("ApplicationService.Quit", this, &Async::RequestQuit, quit);
        calls.stream(
            "ApplicationService.ListenMessages", this, &Async::RequestListenMessages,
            [](const Empty &, Stream<specter_proto::AppMessage> stream) -> std::unique_ptr<StreamSource>
            { return std::make_unique<Messages>(std::move(stream)); });
    }

} // namespace specter
