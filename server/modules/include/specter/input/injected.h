#ifndef SPECTER_INPUT_INJECTED_H
#define SPECTER_INPUT_INJECTED_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QInputEvent>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

// Tells Specter's own input from a person's: the recorder must not record what a replay does.
namespace specter::injected
{

    // For an event that is sent to a widget directly.
    LIB_SPECTER_API QInputEvent *mark(QInputEvent *event);
    LIB_SPECTER_API bool isInjected(const QEvent *event);

    // The time stamp of the next mouse event handed to Qt at a window, `laterMs` after the last one. The stamps are
    // in a range no window system reaches, and go up, because Qt makes a double click of two presses that are close.
    LIB_SPECTER_API int nextStamp(int laterMs);

    // While one exists, the events that carry no stamp of ours (keys, shortcuts, context menus, drops) are Specter's
    // too, if they come at the event loop level it was made at: what comes in through a nested loop is a person's.
    class LIB_SPECTER_API Scope
    {
    public:
        enum class Reach
        {
            ThisLoop,
            NestedLoops // for a drag, which the window system runs in a loop of its own
        };

        explicit Scope(Reach reach = Reach::ThisLoop);
        ~Scope();
        Scope(const Scope &) = delete;
        Scope &operator=(const Scope &) = delete;

        [[nodiscard]] static bool isActive();

    private:
        friend LIB_SPECTER_API bool isInjected(const QEvent *event);

        static Scope *s_current;

        Scope *m_outer;
        Reach m_reach;
        int m_level;
        // Of the key event that was handed over: Qt gives it one stamp for all the events it becomes.
        quint64 m_key_stamp = 0;
        bool m_has_key_stamp = false;
    };

} // namespace specter::injected

#endif // SPECTER_INPUT_INJECTED_H
