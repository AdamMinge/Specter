/* ----------------------------------- Local -------------------------------- */
#include "specter/input/injected.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QThread>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
#include <array>
#include <limits>
/* -------------------------------------------------------------------------- */

namespace specter::injected
{

    namespace
    {
        constexpr quint64 kTag = 0xFFFFFFFEull;
        // Qt takes the stamp as an int and keeps it as an unsigned long: the negative ones end up at 2^31 (Windows)
        // or just below 2^64 (Linux), far from the milliseconds since the start that window systems count.
        constexpr int kFirstStamp = std::numeric_limits<int>::min();

        int g_stamp = kFirstStamp;
        // The last ones, in a ring. Windows gets into their range when it has been running for 24.9 days, so not every
        // time up to the last stamp is ours. More than these are never on their way.
        std::array<int, 1024> g_given{};
        std::size_t g_next = 0;

        quint64 asTimestamp(int stamp) { return static_cast<quint64>(static_cast<unsigned long>(stamp)); }

        bool isStamp(quint64 timestamp)
        {
            return timestamp > asTimestamp(kFirstStamp) && timestamp <= asTimestamp(g_stamp)
                   && std::any_of(g_given.begin(), g_given.end(),
                                  [timestamp](int stamp) { return asTimestamp(stamp) == timestamp; });
        }

        int loopLevel() { return QThread::currentThread()->loopLevel(); }
    } // namespace

    Scope *Scope::s_current = nullptr;

    QInputEvent *mark(QInputEvent *event)
    {
        event->setTimestamp(kTag);
        return event;
    }

    int nextStamp(int laterMs)
    {
        if (g_stamp > -1000000) // 24 days later
            g_stamp = kFirstStamp;
        g_stamp += qBound(1, laterMs, 100000);
        g_given[g_next++ % g_given.size()] = g_stamp;
        return g_stamp;
    }

    bool isInjected(const QEvent *event)
    {
        quint64 timestamp = 0;
        if (event->isInputEvent())
        {
            timestamp = static_cast<const QInputEvent *>(event)->timestamp();
            if (timestamp == kTag || isStamp(timestamp))
                return true;
        }
        if (!Scope::isActive())
            return false;

        switch (event->type())
        {
        case QEvent::KeyPress:
        case QEvent::KeyRelease:
        case QEvent::ShortcutOverride:
        {
            // Not by the scope alone: a slot that calls processEvents() lets a person's keys in at the same level.
            auto &scope = *Scope::s_current;
            if (!scope.m_has_key_stamp)
            {
                scope.m_has_key_stamp = true;
                scope.m_key_stamp = timestamp;
            }
            return scope.m_key_stamp == timestamp;
        }
        case QEvent::Shortcut:
        case QEvent::ContextMenu:
        case QEvent::DragEnter:
        case QEvent::DragMove:
        case QEvent::DragLeave:
        case QEvent::Drop:
            return true;
        case QEvent::MouseButtonPress:
        case QEvent::MouseButtonRelease:
        case QEvent::MouseButtonDblClick:
        case QEvent::MouseMove:
            // A drag on Windows needs the real mouse: those events have the window system's stamps.
            return Scope::s_current->m_reach == Scope::Reach::NestedLoops;
        default:
            return false;
        }
    }

    Scope::Scope(Reach reach) : m_outer(s_current), m_reach(reach), m_level(loopLevel()) { s_current = this; }

    Scope::~Scope() { s_current = m_outer; }

    bool Scope::isActive()
    {
        return s_current && (s_current->m_reach == Reach::NestedLoops || s_current->m_level == loopLevel());
    }

} // namespace specter::injected
