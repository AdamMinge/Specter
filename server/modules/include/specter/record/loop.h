#ifndef SPECTER_RECORD_LOOP_H
#define SPECTER_RECORD_LOOP_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QThread>
/* -------------------------------------------------------------------------- */

namespace specter
{

    // Nesting depth of event loops running on this thread: 1 for the application's
    // exec(), more inside a modal dialog or QMenu::exec.
    inline int currentLoopLevel() { return QThread::currentThread()->loopLevel(); }

} // namespace specter

#endif // SPECTER_RECORD_LOOP_H
