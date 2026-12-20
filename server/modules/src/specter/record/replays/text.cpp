/* ----------------------------------- Local -------------------------------- */
#include "specter/input/window.h"
#include "specter/record/replay_tools.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QLineEdit>
#include <QPlainTextEdit>
#include <QPointer>
#include <QTextEdit>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Line edits and text edits. The argument `masked` (a recorded password) only informs. Rich text is recorded
        // and entered as plain text.
        class TextReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                if (action == actions::PressReturn && qobject_cast<QLineEdit *>(widget))
                    return replay::pressReturn(widget);
                if (action == actions::SetSelection)
                    return select(widget, args.value("start").toInt(), args.value("length").toInt());
                if (action != actions::SetText)
                    return ReplayOutcome::unsupported();
                QPointer<QWidget> guard(widget);
                replay::giveFocus(widget);
                const QString why = guard ? input::replaceText(widget, args.value("text").toString()) : QString();
                return why.isEmpty() ? ReplayOutcome::ok() : ReplayOutcome::fail(why);
            }

        private:
            // `length` 0 puts the cursor there.
            static ReplayOutcome select(QWidget *field, int start, int length)
            {
                QPointer<QWidget> guard(field);
                replay::giveFocus(field);
                if (!guard)
                    return ReplayOutcome::ok();
                auto *line = qobject_cast<QLineEdit *>(field);
                auto *rich = qobject_cast<QTextEdit *>(field);
                auto *plain = qobject_cast<QPlainTextEdit *>(field);
                const int size = line ? int(line->text().size())
                                      : (rich ? rich->document() : plain->document())->characterCount() - 1;
                if (start < 0 || length < 0 || length > size - start)
                    return ReplayOutcome::fail(QStringLiteral("the text has %1 characters: there is nothing from %2 to %3")
                                                   .arg(size)
                                                   .arg(start)
                                                   .arg(qint64(start) + length));
                if (line)
                {
                    line->setCursorPosition(start); // and nothing is selected
                    if (length > 0)
                        line->setSelection(start, length);
                    return ReplayOutcome::ok();
                }
                QTextCursor cursor = rich ? rich->textCursor() : plain->textCursor();
                cursor.setPosition(start);
                cursor.setPosition(start + length, QTextCursor::KeepAnchor);
                if (rich)
                    rich->setTextCursor(cursor);
                else
                    plain->setTextCursor(cursor);
                return ReplayOutcome::ok();
            }
        };
    } // namespace

    void registerTextReplays(ReplayRegistry &registry)
    {
        registry.add("QLineEdit", std::make_unique<TextReplay>());
        registry.add("QTextEdit", std::make_unique<TextReplay>());
        registry.add("QPlainTextEdit", std::make_unique<TextReplay>());
    }

} // namespace specter
