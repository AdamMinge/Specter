#ifndef SPECTER_SERVER_GUI_H
#define SPECTER_SERVER_GUI_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QObject>
#include <QTimer>
/* --------------------------------- Standard ------------------------------- */
#include <functional>
#include <map>
#include <memory>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* -------------------------------- StreamSource ---------------------------- */

    // What feeds a stream. It lives in the GUI thread from the moment the stream opens until it is over, whoever ended it.
    class LIB_SPECTER_API StreamSource
    {
    public:
        StreamSource() = default;
        virtual ~StreamSource();
        StreamSource(const StreamSource &) = delete;
        StreamSource &operator=(const StreamSource &) = delete;

        // The client has read so much that there is room again, see Stream::tellWhenWaiting.
        virtual void resume() {}
    };

    /* ---------------------------------- GuiSide ------------------------------- */

    // The GUI thread, as gRPC's thread sees it: every call becomes an event of its own. Events also arrive inside nested
    // event loops (a modal dialog, an open menu), which the slot of a running timer does not.
    class LIB_SPECTER_API GuiSide : public QObject
    {
        Q_OBJECT

    public:
        GuiSide();
        ~GuiSide() override;

        // Any thread.
        void run(std::function<void()> task);
        void drop(quint64 stream);
        void resume(quint64 stream);

        // Only in the GUI thread.
        void keep(quint64 stream, std::unique_ptr<StreamSource> source);
        // The server goes: nothing that still waits here may run any more, and what feeds the streams goes now.
        void close();

    private:
        std::map<quint64, std::unique_ptr<StreamSource>> m_sources;
        bool m_closed = false;
    };

    /* --------------------------------- Watchdog ------------------------------- */

    // How long something may run in the application before its caller gets an answer.
    inline constexpr int kWatchdogMs = 300;

    // An action that opens a modal dialog or a menu comes back only when that is closed, and the one who could close it
    // waits for the answer. So while an action runs a watchdog stands beside it: it calls `overdue`, once, from inside
    // the event loop that the action has opened. It does not fire when the action comes back in time, nor when it simply
    // takes long: then no event loop runs.
    class LIB_SPECTER_API Watchdog
    {
    public:
        explicit Watchdog(std::function<void()> overdue, int ms = kWatchdogMs);

    private:
        QTimer m_timer;
    };

} // namespace specter

#endif // SPECTER_SERVER_GUI_H
