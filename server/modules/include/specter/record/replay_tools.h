#ifndef SPECTER_RECORD_REPLAY_TOOLS_H
#define SPECTER_RECORD_REPLAY_TOOLS_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QAction>
#include <QComboBox>
#include <QModelIndex>
#include <QPoint>
#include <QRect>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <functional>
#include <optional>
/* ----------------------------------- Local -------------------------------- */
#include "specter/record/replay.h"
/* -------------------------------------------------------------------------- */

class QAbstractItemView;

// What the replay handlers share. Anything here may run code of the application, which may delete any widget: callers
// hold theirs in a QPointer.
namespace specter::replay
{

    // Counts the performed actions, so that one can see whether it follows directly on another.
    int performed();
    void countPerformed();

    // Closes popups that do not belong to `object`, as a click somewhere else does. True if there was one.
    bool closeOtherPopups(const QObject *object);

    // As a click does, or as Tab does when a click gives it no focus. True when the keys for its window then come to
    // `widget` or to something inside it.
    bool giveFocus(QWidget *widget);

    // Moves the mouse to `pos` and clicks. False, with nothing done, when a person could not reach this point.
    bool click(QWidget *widget, const QPoint &pos, Qt::MouseButton button = Qt::LeftButton,
               Qt::KeyboardModifiers modifiers = Qt::NoModifier);

    // The same twice; only once more when the step before was the first click, on this very point.
    bool doubleClick(QWidget *widget, const QPoint &pos, Qt::KeyboardModifiers modifiers = Qt::NoModifier);

    // A right click, and where this brings no menu what the window system sends for one.
    void openContextMenu(QWidget *widget, const QPoint &pos);

    // A point of `rect` that `fits`, as near to its middle as there is one.
    std::optional<QPoint> pointIn(const QRect &rect, const std::function<bool(const QPoint &)> &fits);

    // A point of the item to click on, inside the viewport; not its check box and not a widget that lies in the cell.
    std::optional<QPoint> pointOf(const QAbstractItemView *view, const QModelIndex &index);

    // Drags from one widget and drops on another, `args` as in the action dragDrop. Returns when it is over.
    ReplayOutcome dragDrop(QWidget *source, QWidget *target, const QVariantMap &args);
    // The mouse button is down for a drag: the action has not been started only, it has to come to its end.
    bool isDragging();

    // Return, to a widget that has the focus.
    ReplayOutcome pressReturn(QWidget *widget);

    // Chooses an entry of a combo box from its list.
    ReplayOutcome chooseEntry(QComboBox *box, int index);

    // Runs an action as its menu, button or shortcut does. In an open menu it is chosen there, which closes the menu
    // and gives the action to QMenu::exec().
    ReplayOutcome trigger(QAction *action);
    // The menu entry at the end of this way: triggered, or opened when it is a menu itself.
    ReplayOutcome chooseInMenu(QWidget *menu, const QList<QAction *> &way);

    // The window that has to be active for `object`, or null.
    QWidget *windowFor(const QObject *object);

    // How often one action clicks a button or a key at most. Whoever asks is not trusted.
    inline constexpr int kMostTimes = 1000;

    // How often `args` want something done: 1 when they do not say, and nothing when it is less than 1 or too much.
    std::optional<int> timesFrom(const QVariantMap &args);

    // The row that `args` name. Without one it is -1, which nothing has: an action must not take the first one then.
    int rowFrom(const QVariantMap &args);

    QString buttonName(Qt::MouseButton button);
    Qt::MouseButton buttonFrom(const QString &name); // a missing one is the left one, "none" is none
    QString modifiersName(Qt::KeyboardModifiers modifiers);
    Qt::KeyboardModifiers modifiersFrom(const QString &names);

} // namespace specter::replay

#endif // SPECTER_RECORD_REPLAY_TOOLS_H
