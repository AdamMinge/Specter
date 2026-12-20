/* ----------------------------------- Local -------------------------------- */
#include "specter/server/gui.h"

#include "specter/log/log.h"
/* --------------------------------- Standard ------------------------------- */
#include <exception>
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter
{

    StreamSource::~StreamSource() = default;

    /* ---------------------------------- GuiSide ------------------------------- */

    GuiSide::GuiSide() = default;

    GuiSide::~GuiSide() = default;

    void GuiSide::run(std::function<void()> task)
    {
        QMetaObject::invokeMethod(
            this,
            [this, task = std::move(task)]
            {
                if (m_closed)
                    return;
                // An exception must not reach Qt's event loop.
                try
                {
                    task();
                }
                catch (const std::exception &e)
                {
                    qCCritical(log::lcServer, "unhandled exception: %s", e.what());
                }
                catch (...)
                {
                    qCCritical(log::lcServer, "unhandled exception");
                }
            },
            Qt::QueuedConnection);
    }

    void GuiSide::keep(quint64 stream, std::unique_ptr<StreamSource> source)
    {
        m_sources[stream] = std::move(source);
    }

    void GuiSide::close()
    {
        m_closed = true;
        const auto sources = std::exchange(m_sources, {});
    }

    void GuiSide::drop(quint64 stream)
    {
        run(
            [this, stream]
            {
                // Out of the map first: what its destructor does may come back here.
                if (const auto it = m_sources.find(stream); it != m_sources.end())
                {
                    const auto source = std::move(it->second);
                    m_sources.erase(it);
                }
            });
    }

    void GuiSide::resume(quint64 stream)
    {
        run(
            [this, stream]
            {
                if (const auto it = m_sources.find(stream); it != m_sources.end() && it->second)
                    it->second->resume();
            });
    }

    /* --------------------------------- Watchdog ------------------------------- */

    Watchdog::Watchdog(std::function<void()> overdue, int ms)
    {
        m_timer.setSingleShot(true);
        QObject::connect(&m_timer, &QTimer::timeout, &m_timer, std::move(overdue));
        m_timer.start(ms);
    }

} // namespace specter
