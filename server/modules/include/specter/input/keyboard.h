#ifndef SPECTER_INPUT_KEYBOARD_H
#define SPECTER_INPUT_KEYBOARD_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QObject>
#include <QString>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // The keyboard for KeyboardService. `target` is the widget with the focus (getTargetWidget()): the keys go through
    // its window, so shortcuts work, and to a popup if one is open. Every function looks first whether a person could
    // do it and returns why not, or nothing. The keys follow at the next turn of the event loop, in the order of the
    // calls; a key types what it stands for ("a", with Shift "A", "\r").
    class LIB_SPECTER_API KeyboardController : public QObject
    {
        Q_OBJECT

    public:
        explicit KeyboardController();
        ~KeyboardController() override;

        QString pressKey(QWidget *target, Qt::Key key, Qt::KeyboardModifiers mods = Qt::NoModifier);
        QString releaseKey(QWidget *target, Qt::Key key, Qt::KeyboardModifiers mods = Qt::NoModifier);
        QString tapKey(QWidget *target, Qt::Key key, Qt::KeyboardModifiers mods = Qt::NoModifier);

        // Gives `target` the focus. Replaces the text of a line edit, a text edit or an editable combo box, at once;
        // into any other widget the text is typed.
        QString enterText(QWidget *target, const QString &text);
    };

} // namespace specter

#endif // SPECTER_INPUT_KEYBOARD_H
