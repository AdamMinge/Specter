/* ----------------------------------- Local -------------------------------- */
#include "specter/record/translator.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QKeyEvent>
#include <QKeySequence>
#include <QLineEdit>
#include <QPlainTextEdit>
#include <QScrollBar>
#include <QTextEdit>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // What a key can change in a field.
        struct FieldState
        {
            QString text;
            int anchor = 0; // the other end of the selection; where the cursor is when there is none
            int cursor = 0;
            QPoint scrolled;

            [[nodiscard]] int start() const { return qMin(anchor, cursor); }
            [[nodiscard]] int length() const { return qAbs(cursor - anchor); }
        };

        template <typename Edit>
        FieldState stateOfEdit(const Edit *edit)
        {
            const QTextCursor cursor = edit->textCursor();
            return {edit->toPlainText(),
                    cursor.anchor(),
                    cursor.position(),
                    {edit->horizontalScrollBar()->value(), edit->verticalScrollBar()->value()}};
        }

        FieldState stateOf(const QWidget *field)
        {
            if (const auto *rich = qobject_cast<const QTextEdit *>(field))
                return stateOfEdit(rich);
            if (const auto *plain = qobject_cast<const QPlainTextEdit *>(field))
                return stateOfEdit(plain);
            const auto *line = qobject_cast<const QLineEdit *>(field);
            if (!line)
                return {};
            FieldState state{line->text(), line->cursorPosition(), line->cursorPosition(), {}};
            if (line->hasSelectedText())
                state.anchor = line->selectionStart() == state.cursor ? line->selectionEnd() : line->selectionStart();
            return state;
        }

        bool copies(const Gesture &g)
        {
            const QKeyEvent event(QEvent::KeyPress, g.key, g.modifiers, g.text);
            return g.kind == Gesture::Kind::Key && (event.matches(QKeySequence::Copy) || event.matches(QKeySequence::Cut));
        }

        /* ------------------------------- what a key does by itself -------------------------- */

        // Whether a movement key gets anywhere from where the cursor is.
        bool moves(const Gesture &g, QTextCursor cursor)
        {
            const bool far = g.modifiers & Qt::ControlModifier;
            switch (g.key)
            {
            case Qt::Key_Left:
                return cursor.movePosition(QTextCursor::Left);
            case Qt::Key_Right:
                return cursor.movePosition(QTextCursor::Right);
            case Qt::Key_Home:
                return cursor.movePosition(far ? QTextCursor::Start : QTextCursor::StartOfLine);
            case Qt::Key_End:
                return cursor.movePosition(far ? QTextCursor::End : QTextCursor::EndOfLine);
            case Qt::Key_Up:
            case Qt::Key_PageUp:
                return cursor.movePosition(QTextCursor::Up);
            default:
                return cursor.movePosition(QTextCursor::Down);
            }
        }

        bool moves(const Gesture &g, const QLineEdit *line, const FieldState &state)
        {
            const auto back = state.text.isRightToLeft() ? Qt::Key_Right : Qt::Key_Left;
            const auto on = state.text.isRightToLeft() ? Qt::Key_Left : Qt::Key_Right;
            if ((g.key == Qt::Key_Home || g.key == Qt::Key_End) && (g.modifiers & Qt::ControlModifier))
                return false; // the beginning and the end of a document, which a line does not know
            if (g.key == Qt::Key_Home || g.key == back)
                return state.cursor > 0;
            if (g.key == Qt::Key_End || g.key == on)
                return state.cursor < line->text().size();
            return true; // a line has nothing to do for Up and Down, so they were meant for something else
        }

        // Whether the field should show something of the key, as it is now. When nothing changed all the same, the
        // application took the key. End at the end of the text changes nothing either, but nobody needs to know.
        bool shouldShow(const Gesture &g, const QWidget *field, const FieldState &state)
        {
            const auto *line = qobject_cast<const QLineEdit *>(field);
            if (isNavigationKey(g.key))
            {
                if (state.length() > 0 && !(g.modifiers & Qt::ShiftModifier))
                    return true;
                if (line)
                    return moves(g, line, state);
                const auto *rich = qobject_cast<const QTextEdit *>(field);
                return moves(g, rich ? rich->textCursor() : qobject_cast<const QPlainTextEdit *>(field)->textCursor());
            }
            // A letter that the field refuses is a slip.
            const bool refuses = line && (line->validator() || !line->inputMask().isEmpty()
                                          || state.text.size() >= line->maxLength());
            return isPrintableKey(g) && !refuses;
        }

        // Whether the key itself makes `now` of the text before. Return and Tab add a line break or a tab, with the spaces
        // of an editor that indents. Where Return sends the text and empties the field, or Esc clears it, it does not.
        bool isTyped(const Gesture &g, const FieldState &before, const QString &now)
        {
            if (g.kind != Gesture::Kind::Key)
                return true;
            if (!isReturnKey(g) && g.key != Qt::Key_Tab)
                return (isTypingKey(g) || g.key == Qt::Key_Backspace) && !copies(g);
            const QString left = before.text.left(before.start());
            const QString right = before.text.mid(before.start() + before.length());
            const auto added = now.size() - left.size() - right.size();
            return added > 0 && now.startsWith(left) && now.endsWith(right)
                   && now.mid(left.size(), added).trimmed().isEmpty();
        }

        // Text editors: the text read before and after a gesture (keys, input method, paste, undo, drag-and-drop) is the
        // action; Return in a line edit is pressReturn. Where only the cursor moves, or something is selected, that is
        // the action, as long as the next step needs it.
        class TextTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *) override
            {
                const auto state = stateOf(g.owner);
                g.pre["state"] = QVariant::fromValue(state);
                g.pre["shows"] = g.kind == Gesture::Kind::Key && shouldShow(g, g.owner, state);
                if (isReturnKey(g) && qobject_cast<QLineEdit *>(g.owner))
                    return Outcome::ready({makeAction(actions::PressReturn)});
                return Outcome::proceed();
            }

            Outcome end(Gesture &, QEvent *) override { return Outcome::deferred(); }

            std::optional<QList<Action>> resolve(Gesture &g) override
            {
                if (!g.owner)
                    return std::nullopt;
                const auto before = g.pre.value("state").value<FieldState>();
                const auto now = stateOf(g.owner);
                if (now.text != before.text && isTyped(g, before, now.text))
                    return QList<Action>{makeAction(actions::SetText, textArgs(now.text, g.secret), nullptr, true)};
                if (copies(g))
                    return copied(g, before);
                if (now.text != before.text)
                    return QList<Action>{keyAction(g)};
                if (g.kind != Gesture::Kind::Key)
                    return g.kind == Gesture::Kind::InputMethod ? std::optional(QList<Action>{}) : std::nullopt;
                if (now.anchor != before.anchor || now.cursor != before.cursor)
                    return g.secret ? QList<Action>{} : QList<Action>{selected(now)};
                if (now.scrolled != before.scrolled)
                    return QList<Action>{};
                if (!isTypingKey(g) || g.pre.value("shows").toBool())
                    return std::nullopt;
                return QList<Action>{};
            }

        private:
            static Action selected(const FieldState &state)
            {
                auto action =
                    makeAction(actions::SetSelection, {{"start", state.start()}, {"length", state.length()}});
                action.provisional = true;
                return action;
            }

            // Something may paste it later: with a menu, or in another program. So the key is the action, after what it
            // takes: that may have been selected before the recording began.
            static QList<Action> copied(const Gesture &g, const FieldState &before)
            {
                if (before.length() == 0 || g.secret)
                    return {};
                return {selected(before), keyAction(g)};
            }
        };
    } // namespace

    void registerTextTranslators(TranslatorRegistry &registry)
    {
        registry.add("QLineEdit", std::make_unique<TextTranslator>());
        registry.add("QTextEdit", std::make_unique<TextTranslator>());
        registry.add("QPlainTextEdit", std::make_unique<TextTranslator>());
    }

} // namespace specter
