#ifndef SPECTER_INPUT_WINDOW_H
#define SPECTER_INPUT_WINDOW_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QPoint>
#include <QPointer>
#include <QString>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <functional>
#include <vector>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

// Input where the window system hands it in: at the window, as QtTest does. Qt then finds the widget itself, moves the
// focus, closes popups, makes double clicks, asks for context menus, runs shortcuts and stops at windows that a dialog
// blocks. Everything here belongs on the GUI thread and works at once: when a function returns, the application has
// handled the input, or runs a nested event loop because of it.
//
// Positions are in logical pixels: `screen` is a point of the screen, `pos` one inside the widget.
namespace specter::input
{

    // Whether this build reaches Qt's windows (capability "real-input"). If not, or if a widget has no window of its
    // own (it is embedded in a graphics scene), the event is sent to the widget directly, which leaves out all of the
    // above except the focus.
    LIB_SPECTER_API bool atWindow();

    // The dialog that keeps a person from using `widget` now, or null.
    LIB_SPECTER_API QWidget *blockingDialog(const QWidget *widget);
    // "'Title'", or what else names a window.
    LIB_SPECTER_API QString windowName(const QWidget *window);
    // Why a person could not use `widget` now: "widget is disabled", "widget is hidden", "widget is blocked by the
    // dialog 'Save'". Empty when nothing is in the way.
    LIB_SPECTER_API QString obstacle(const QWidget *widget);

    // The widget of this application at a point of the screen: in a popup first, then in the active window, then in
    // any other one. Null when no window of it is there.
    LIB_SPECTER_API QWidget *widgetAt(const QPoint &screen);
    // Whether a click at `pos` reaches `widget` or something inside it, and not a widget on top of it.
    LIB_SPECTER_API bool isReachable(const QWidget *widget, const QPoint &pos);
    // Scrolls the areas `widget` lies in until `pos` can be seen.
    LIB_SPECTER_API void scrollIntoView(QWidget *widget, const QPoint &pos);

    // Gives the focus as a click on `widget` does.
    LIB_SPECTER_API void focus(QWidget *widget);
    // Asks for the window of `widget` to become the active one. True when it is already.
    LIB_SPECTER_API bool activate(QWidget *widget);
    // For when the window system does not let it (Windows, while the person works in another program): Qt is told that
    // it is active, so that focus and shortcuts work.
    LIB_SPECTER_API void pretendActive(QWidget *widget);

    // Runs steps one after the other, at once. A step that enters a nested event loop (a button opens a dialog on the
    // press, a menu) does not hold up the rest: it goes on inside that loop, as the release of a person does.
    LIB_SPECTER_API void runSteps(std::vector<std::function<void()>> steps);

    /* ---------------------------------- mouse ------------------------------- */

    // The one mouse: which buttons are down and where the last click was is kept from call to call. `widget` says which
    // window gets the event.
    LIB_SPECTER_API void moveMouse(
        QWidget *widget, const QPoint &screen, Qt::KeyboardModifiers modifiers = Qt::NoModifier);
    LIB_SPECTER_API void pressMouse(
        QWidget *widget, const QPoint &screen, Qt::MouseButton button,
        Qt::KeyboardModifiers modifiers = Qt::NoModifier);
    LIB_SPECTER_API void releaseMouse(
        QWidget *widget, const QPoint &screen, Qt::MouseButton button,
        Qt::KeyboardModifiers modifiers = Qt::NoModifier);
    LIB_SPECTER_API void clickMouse(
        QWidget *widget, const QPoint &screen, Qt::MouseButton button,
        Qt::KeyboardModifiers modifiers = Qt::NoModifier);
    // Whether this mouse holds it down.
    LIB_SPECTER_API bool isMouseDown(Qt::MouseButton button);
    // Both clicks. With `afterClick` only the second one, if the last input was a click with this button at this point:
    // what a person does in one go is recorded as two actions, the click and the double click.
    LIB_SPECTER_API void doubleClickMouse(
        QWidget *widget, const QPoint &screen, Qt::MouseButton button,
        Qt::KeyboardModifiers modifiers = Qt::NoModifier, bool afterClick = false);
    // The second press of a double click, without its release; the click before it is done if there was none here.
    LIB_SPECTER_API void pressMouseAgain(
        QWidget *widget, const QPoint &screen, Qt::MouseButton button,
        Qt::KeyboardModifiers modifiers = Qt::NoModifier);
    // `angleDelta` as in QWheelEvent: 120 is one notch, up and left are positive.
    LIB_SPECTER_API void turnWheel(
        QWidget *widget, const QPoint &screen, const QPoint &angleDelta,
        Qt::KeyboardModifiers modifiers = Qt::NoModifier);
    // Puts the cursor there, for applications that ask where it is (QCursor::pos()).
    LIB_SPECTER_API void placeCursor(const QPoint &screen);

    /* --------------------------------- keyboard ----------------------------- */

    // Keys go to what has the focus in the window of `widget` (a popup before it), after the shortcuts had their turn.
    // An empty `text` stands for what the key types: keyText().
    LIB_SPECTER_API void pressKey(
        QWidget *widget, int key, Qt::KeyboardModifiers modifiers = Qt::NoModifier, const QString &text = {});
    LIB_SPECTER_API void releaseKey(
        QWidget *widget, int key, Qt::KeyboardModifiers modifiers = Qt::NoModifier, const QString &text = {});
    // With the modifier keys pressed before and released after it.
    LIB_SPECTER_API void tapKey(
        QWidget *widget, int key, Qt::KeyboardModifiers modifiers = Qt::NoModifier, const QString &text = {});
    // Every character as a key; a line break is Return.
    LIB_SPECTER_API void typeText(QWidget *widget, const QString &text);
    // What a key types with these modifiers: "a", "A", "\r"; nothing for a function key.
    LIB_SPECTER_API QString keyText(int key, Qt::KeyboardModifiers modifiers);

    // Line edits, text edits and editable combo boxes.
    LIB_SPECTER_API bool isTextField(const QWidget *widget);
    // Replaces the whole text of a text field as a person does who selects all and pastes: one undo step, validators and
    // the maximum length count, textEdited() is emitted. Returns why it was not done, or nothing.
    LIB_SPECTER_API QString replaceText(QWidget *widget, const QString &text);

} // namespace specter::input

#endif // SPECTER_INPUT_WINDOW_H
