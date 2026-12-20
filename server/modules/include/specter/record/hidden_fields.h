#ifndef SPECTER_RECORD_HIDDEN_FIELDS_H
#define SPECTER_RECORD_HIDDEN_FIELDS_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QHash>
#include <QLineEdit>
#include <QPointer>
#include <QWidget>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // Whether `widget`, or what has the focus in it, hides what is typed now: a password field, an editable combo box with
    // one, a widget of the application's own that tells input methods so (Qt::ImhHiddenText).
    [[nodiscard]] LIB_SPECTER_API bool hidesText(const QWidget *widget);

    // The fields whose texts are never recorded. One that was hidden once stays so, also while the application shows the
    // password in it.
    class HiddenFields
    {
    public:
        // Forgets the old ones and looks at all widgets there are.
        void start();
        // A widget came up.
        void shown(const QWidget *widget);
        [[nodiscard]] bool contains(const QWidget *widget) const;

    private:
        QHash<const QLineEdit *, QPointer<const QLineEdit>> m_fields;
    };

} // namespace specter

#endif // SPECTER_RECORD_HIDDEN_FIELDS_H
