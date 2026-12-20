#ifndef SPECTER_RECORD_TRANSLATOR_H
#define SPECTER_RECORD_TRANSLATOR_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractItemView>
#include <QByteArray>
#include <QEvent>
#include <QList>
#include <QPoint>
#include <QPointer>
#include <QString>
#include <QVariantMap>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <vector>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/record/event.h"
/* -------------------------------------------------------------------------- */

class QAction;
class QMenu;

namespace specter
{

    // A semantic action derived from a user gesture.
    struct Action
    {
        QPointer<QObject> target; // null: the widget the gesture started on
        QString name;
        QVariantMap args;
        // Consecutive actions of the same name on the same target keep only the last
        // one (typing "abc" is one setText).
        bool coalesce = false;
        // A step only when the next one depends on it: where the cursor is matters to a button that works on the
        // selection, and not to who goes on typing.
        bool provisional = false;
    };

    inline Action makeAction(
        const QString &name, QVariantMap args = {}, QObject *target = nullptr,
        bool coalesce = false)
    {
        Action action;
        action.target = target;
        action.name = name;
        action.args = std::move(args);
        action.coalesce = coalesce;
        return action;
    }

    // One user input gesture: a mouse press..release, a key press..release, a wheel
    // turn or an input-method commit. It is built from spontaneous input events only.
    struct Gesture
    {
        enum class Kind
        {
            Mouse,
            Key,
            Wheel,
            InputMethod
        };

        Kind kind = Kind::Mouse;
        quint64 ordinal = 0;
        int level = 0; // event loop level the gesture started at
        QPointer<QWidget> owner;    // widget the gesture belongs to (see ownerOf)
        QPointer<QWidget> receiver; // widget the first event was delivered to
        bool inPopup = false;       // the receiver lies in a popup of the owner: a list, a calendar, completions
        ObjectRef ref;              // `owner`, resolved before the application saw the event
        QPoint pos;                 // owner-relative position of the first mouse event
        QPoint receiverPos;         // receiver-relative position of the first mouse event
        Qt::MouseButton button = Qt::NoButton;
        Qt::KeyboardModifiers modifiers;
        int key = 0;
        QString text;
        int repeats = 0; // how often the key came once more while it was held down
        bool secret = false; // it goes into a field that hides its text: that is never recorded
        bool doubleClick = false;
        // State a translator reads before the application handles the first event.
        QVariantMap pre;
    };

    // What a translator makes of a gesture, at its beginning or at its end.
    struct Outcome
    {
        enum class Kind
        {
            Continue,  // begin(): the gesture goes on
            Unhandled, // end(): not mine / nothing happened -> raw fallback
            Ready,     // `actions` is final (empty: claimed, nothing to record)
            Deferred   // read the state again once the event is fully processed: resolve()
        };

        Kind kind = Kind::Unhandled;
        QList<Action> actions;

        static Outcome proceed() { return {Kind::Continue, {}}; }
        static Outcome unhandled() { return {Kind::Unhandled, {}}; }
        static Outcome ready(QList<Action> actions = {}) { return {Kind::Ready, std::move(actions)}; }
        static Outcome deferred() { return {Kind::Deferred, {}}; }
    };

    // Turns the gestures on one widget family into semantic actions. It may read the
    // widget before and after the gesture, never connects to its signals.
    class LIB_SPECTER_API ActionTranslator
    {
    public:
        virtual ~ActionTranslator() = default;

        // The first event of the gesture, before the application sees it. Ready
        // here records the action before the slots it triggers run (a Return that
        // clicks a button opening a dialog).
        virtual Outcome begin(Gesture &gesture, QEvent *event);
        // The closing event (mouse release, key release) before the application
        // sees it, or null if the gesture is closed by the next gesture or stop().
        virtual Outcome end(Gesture &gesture, QEvent *closing);
        // After a Deferred outcome, once the event and the slots it ran are done.
        // nullopt: nothing recognised, record the raw input instead.
        virtual std::optional<QList<Action>> resolve(Gesture &gesture);
        // Called when a gesture starts on another widget: returns work (an editor
        // committed by the focus change) to resolve after that gesture is handled,
        // recorded before it. Null: nothing pending.
        virtual std::function<QList<Action>()> settle(QWidget *nextOwner);
        // Forget everything tracked (recording stopped or restarted).
        virtual void reset();
    };

    // Translators by Qt class name, most specific class first.
    class LIB_SPECTER_API TranslatorRegistry
    {
    public:
        TranslatorRegistry();
        ~TranslatorRegistry();
        TranslatorRegistry(const TranslatorRegistry &) = delete;
        TranslatorRegistry &operator=(const TranslatorRegistry &) = delete;

        void add(const QByteArray &className, std::unique_ptr<ActionTranslator> translator);
        [[nodiscard]] ActionTranslator *translatorFor(const QObject *widget) const;
        [[nodiscard]] const std::vector<ActionTranslator *> &all() const { return m_all; }

        [[nodiscard]] static std::unique_ptr<TranslatorRegistry> createDefault();

    private:
        std::map<QByteArray, std::unique_ptr<ActionTranslator>> m_translators;
        std::vector<ActionTranslator *> m_all;
    };

    // Registration, one per translator source file.
    void registerButtonTranslators(TranslatorRegistry &registry);
    void registerCalendarTranslators(TranslatorRegistry &registry);
    void registerRangeTranslators(TranslatorRegistry &registry);
    void registerTextTranslators(TranslatorRegistry &registry);
    void registerContainerTranslators(TranslatorRegistry &registry);
    void registerMenuTranslators(TranslatorRegistry &registry);
    void registerItemViewTranslators(TranslatorRegistry &registry);
    void registerGraphicsViewTranslators(TranslatorRegistry &registry);

    // The arguments that name an item of a view: row, column and parent, and the texts that lead to it (`item`) when no
    // other item has the same.
    [[nodiscard]] QVariantMap itemArgs(const QAbstractItemView *view, const QModelIndex &index);
    // Whether the editor of a cell is open.
    [[nodiscard]] bool isEditing(const QAbstractItemView *view);
    // Whether `cell`, a child of the viewport, is the editor that opened for an item and closes again. Others stay: an
    // editor of openPersistentEditor(), a widget of setIndexWidget().
    [[nodiscard]] bool isCellEditor(const QAbstractItemView *view, const QWidget *cell);
    // Whether the gesture is Return or Enter.
    [[nodiscard]] bool isReturnKey(const Gesture &gesture);
    // The key itself as an action, for one whose effect has no better name.
    [[nodiscard]] Action keyAction(const Gesture &gesture);
    // The text that tells an entry of a combo box, a tab bar or a menu from all the others; empty when none does.
    [[nodiscard]] QString entryText(QObject *object, int index);
    // The step that chooses an entry: by that text, else by its number.
    [[nodiscard]] Action chooseAction(int index, const QString &text, QObject *target = nullptr);
    // The step that triggers `action`, read before it happens. `checked` is what becomes of one that can be checked; it is
    // not there when nothing changes, as with the chosen one of several that is chosen again.
    [[nodiscard]] Action triggerAction(QAction *action);
    // What opens `menu`, for a widget inside it; nothing for a context menu, which is a step already.
    [[nodiscard]] QList<Action> openingOf(QMenu *menu);
    // What was entered, as an argument `text`: without the text itself when nobody may see it.
    [[nodiscard]] QVariantMap textArgs(const QString &text, bool secret);

    // Cursor and page movement keys.
    [[nodiscard]] bool isNavigationKey(int key);
    // A key that edits or moves around in a text field: movement, standard editing
    // shortcuts (select all, copy, undo, ...) and printable text (AltGr characters
    // arrive as Ctrl+Alt). Such a gesture that changed nothing is not raw input.
    [[nodiscard]] bool isTypingKey(const Gesture &gesture);
    // A key that types a printable character (AltGr characters arrive as Ctrl+Alt).
    [[nodiscard]] bool isPrintableKey(const Gesture &gesture);

} // namespace specter

#endif // SPECTER_RECORD_TRANSLATOR_H
