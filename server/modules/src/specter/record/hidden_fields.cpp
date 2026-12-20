/* ----------------------------------- Local -------------------------------- */
#include "specter/record/hidden_fields.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QApplication>
#include <QComboBox>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // What is typed in `widget` goes into this one, or null.
        const QLineEdit *lineOf(const QWidget *widget)
        {
            if (const auto *box = qobject_cast<const QComboBox *>(widget))
                return box->lineEdit();
            return qobject_cast<const QLineEdit *>(widget);
        }
    } // namespace

    bool hidesText(const QWidget *widget)
    {
        if (!widget)
            return false;
        if (const auto *line = lineOf(widget))
            return line->echoMode() != QLineEdit::Normal;
        return widget->inputMethodQuery(Qt::ImHints).toInt() & Qt::ImhHiddenText;
    }

    void HiddenFields::start()
    {
        m_fields.clear();
        for (const auto *widget : QApplication::allWidgets())
            shown(widget);
    }

    void HiddenFields::shown(const QWidget *widget)
    {
        if (const auto *line = qobject_cast<const QLineEdit *>(widget); line && hidesText(line))
            m_fields.insert(line, line);
    }

    bool HiddenFields::contains(const QWidget *widget) const
    {
        const auto *line = lineOf(widget);
        // Another field may have got the address of one that is gone.
        return (line && m_fields.value(line) == line) || hidesText(widget);
    }

} // namespace specter
