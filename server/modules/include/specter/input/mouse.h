#ifndef SPECTER_INPUT_MOUSE_H
#define SPECTER_INPUT_MOUSE_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QObject>
#include <QPoint>
#include <QString>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // The mouse for MouseService. Every function looks first whether a person could do it and returns why not
    // ("widget is disabled", "no window of the application at 5, 9"), or nothing. The input itself follows at the next
    // turn of the event loop, in the order of the calls, so the caller is not held up by a dialog it opens.
    class LIB_SPECTER_API MouseController : public QObject
    {
        Q_OBJECT

    public:
        explicit MouseController();
        ~MouseController() override;

        /* --------------- at a point of the screen, in logical pixels ---------- */

        // `doubleClick`: the press that makes it a double click; the first click is done if there was none here.
        QString pressAt(
            const QPoint &screen, Qt::MouseButton button, bool doubleClick = false,
            Qt::KeyboardModifiers modifiers = Qt::NoModifier);
        // Goes to the window the press went to, wherever the point is.
        QString releaseAt(
            const QPoint &screen, Qt::MouseButton button, Qt::KeyboardModifiers modifiers = Qt::NoModifier);
        QString clickAt(
            const QPoint &screen, Qt::MouseButton button, bool doubleClick = false,
            Qt::KeyboardModifiers modifiers = Qt::NoModifier);
        // Also moves the cursor one can see.
        QString moveTo(const QPoint &screen, Qt::KeyboardModifiers modifiers = Qt::NoModifier);
        // Where the mouse is, or else in the widget with the focus. 120 is one notch.
        QString scroll(const QPoint &angleDelta, Qt::KeyboardModifiers modifiers = Qt::NoModifier);

        /* ------------------------- at a point inside `target` ----------------- */

        // `target` is scrolled into view first.
        QString clickOn(
            QWidget *target, const QPoint &pos, Qt::MouseButton button, bool doubleClick = false,
            Qt::KeyboardModifiers modifiers = Qt::NoModifier);
        QString hoverOver(QWidget *target, const QPoint &pos);

        /* --- the same under their first names, also with a point inside `target` --- */

        QString pressButton(QWidget *target, const QPoint &pos, Qt::MouseButton button, bool doubleClick);
        QString releaseButton(QWidget *target, const QPoint &pos, Qt::MouseButton button);
        QString clickButton(QWidget *target, const QPoint &pos, Qt::MouseButton button, bool doubleClick);
        QString moveCursor(const QPoint &screen);
        QString scrollWheel(QWidget *target, const QPoint &angleDelta);
        QString hover(QWidget *target, const QPoint &pos);
    };

} // namespace specter

#endif // SPECTER_INPUT_MOUSE_H
