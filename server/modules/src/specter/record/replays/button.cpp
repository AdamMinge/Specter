/* ----------------------------------- Local -------------------------------- */
#include "specter/input/window.h"
#include "specter/record/replay_tools.h"
#include "specter/search/items.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractButton>
#include <QAbstractItemView>
#include <QCheckBox>
#include <QComboBox>
#include <QGroupBox>
#include <QPointer>
#include <QStyle>
#include <QStyleOptionGroupBox>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        QString truth(bool value) { return value ? QStringLiteral("true") : QStringLiteral("false"); }

        // Where a press takes the button: of a check box only the box and its text do.
        bool hits(const QAbstractButton *button, const QPoint &pos)
        {
            struct Access : QAbstractButton
            {
                static auto function() { return &Access::hitButton; }
            };
            return (button->*Access::function())(pos);
        }

        void clickButton(QAbstractButton *button, Qt::KeyboardModifiers modifiers = Qt::NoModifier)
        {
            const auto point = replay::pointIn(button->rect(), [button](const QPoint &pos) { return hits(button, pos); });
            QPointer<QAbstractButton> guard(button);
            if (point && replay::click(button, *point, Qt::LeftButton, modifiers))
                return;
            // Covered, or cut off by its parent.
            if (guard)
                input::focus(button);
            if (guard)
                button->click();
        }

        class ButtonReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                auto *button = qobject_cast<QAbstractButton *>(widget);
                if (action == actions::Click)
                {
                    const auto times = replay::timesFrom(args);
                    if (!times)
                        return ReplayOutcome::fail(QStringLiteral("times must be between 1 and 1000"));
                    QPointer<QAbstractButton> pressed(button);
                    for (int i = 0; i < *times && pressed && pressed->isEnabled(); ++i)
                        clickButton(pressed, replay::modifiersFrom(args.value("modifiers").toString()));
                    return ReplayOutcome::ok();
                }
                if (action != actions::SetChecked)
                    return ReplayOutcome::unsupported();

                const bool want = args.value("checked").toBool();
                if (!button->isCheckable())
                    return ReplayOutcome::fail(QStringLiteral("button is not checkable"));
                if (button->isChecked() == want)
                    return ReplayOutcome::ok();
                if (!want && button->autoExclusive())
                    return ReplayOutcome::fail(QStringLiteral("cannot uncheck an exclusive button"));
                QPointer<QAbstractButton> guard(button);
                clickButton(button);
                // From the third state it is one more.
                if (const auto *box = guard ? qobject_cast<QCheckBox *>(button) : nullptr;
                    box && box->isTristate() && box->isEnabled() && box->isChecked() != want)
                    clickButton(button);
                if (guard && button->isChecked() != want)
                    return ReplayOutcome::fail(QStringLiteral("button did not reach checked=%1").arg(truth(want)));
                return ReplayOutcome::ok();
            }
        };

        class GroupBoxReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                auto *box = qobject_cast<QGroupBox *>(widget);
                if (action != actions::SetChecked)
                    return ReplayOutcome::unsupported();
                if (!box->isCheckable())
                    return ReplayOutcome::fail(QStringLiteral("group box is not checkable"));
                const bool want = args.value("checked").toBool();
                if (box->isChecked() == want)
                    return ReplayOutcome::ok();
                QPointer<QGroupBox> guard(box);
                if (!replay::click(box, checkBoxOf(box).center()) && guard)
                    box->setChecked(want);
                if (guard && box->isChecked() != want)
                    return ReplayOutcome::fail(QStringLiteral("group box did not reach checked=%1").arg(truth(want)));
                return ReplayOutcome::ok();
            }

        private:
            static QRect checkBoxOf(const QGroupBox *box)
            {
                struct Access : QGroupBox
                {
                    static auto function() { return &Access::initStyleOption; }
                };
                QStyleOptionGroupBox option;
                (box->*Access::function())(&option);
                return box->style()->subControlRect(QStyle::CC_GroupBox, &option, QStyle::SC_GroupBoxCheckBox, box);
            }
        };

        class ComboReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                auto *box = qobject_cast<QComboBox *>(widget);
                if (action == actions::SetCurrentIndex)
                    return replay::chooseEntry(box, args.value("index").toInt());
                if (action == actions::SelectItem || action == actions::CheckItem)
                {
                    const QString item = args.value("item").toString();
                    const auto target = item.isEmpty() ? items::at(box, {}, replay::rowFrom(args))
                                                       : items::find(box, item, args.value("column"));
                    if (!target)
                        return ReplayOutcome::fail(target.message);
                    return action == actions::SelectItem ? replay::chooseEntry(box, target.row)
                                                         : check(box, target.row, args.value("checked").toBool());
                }
                if (action == actions::SetText)
                {
                    if (!box->isEditable())
                        return ReplayOutcome::fail(QStringLiteral("combo box is not editable"));
                    QPointer<QComboBox> guard(box);
                    replay::giveFocus(box);
                    const QString why = guard ? input::replaceText(box, args.value("text").toString()) : QString();
                    return why.isEmpty() ? ReplayOutcome::ok() : ReplayOutcome::fail(why);
                }
                if (action == actions::PressReturn)
                    return replay::pressReturn(box);
                return ReplayOutcome::unsupported();
            }

        private:
            // In the list, which opens for it and closes again.
            static ReplayOutcome check(QComboBox *box, int index, bool want)
            {
                const QPersistentModelIndex entry(
                    box->model()->index(index, box->modelColumn(), box->rootModelIndex()));
                if (!(entry.flags() & Qt::ItemIsUserCheckable))
                    return ReplayOutcome::fail(QStringLiteral("item cannot be checked"));
                const auto isReached = [&entry, want] {
                    return (entry.data(Qt::CheckStateRole).toInt() == Qt::Checked) == want;
                };
                if (isReached())
                    return ReplayOutcome::ok();
                QPointer<QComboBox> guard(box);
                replay::giveFocus(box);
                if (guard)
                    box->showPopup();
                if (QPointer<QAbstractItemView> list = guard ? box->view() : nullptr; list && list->isVisible())
                {
                    list->scrollTo(entry);
                    if (const auto point = replay::pointOf(list, entry))
                        replay::click(list->viewport(), *point);
                }
                bool done = !guard || !entry.isValid() || isReached();
                if (!done)
                    done = box->model()->setData(entry, want ? Qt::Checked : Qt::Unchecked, Qt::CheckStateRole);
                if (guard)
                    box->hidePopup();
                return done ? ReplayOutcome::ok()
                            : ReplayOutcome::fail(QStringLiteral("model rejected setData (check state)"));
            }
        };
    } // namespace

    ReplayOutcome replay::chooseEntry(QComboBox *box, int index)
    {
        if (index < 0 || index >= box->count())
            return ReplayOutcome::fail(QStringLiteral("index out of range"));
        const QPersistentModelIndex entry(box->model()->index(index, box->modelColumn(), box->rootModelIndex()));
        if (entry.isValid() && !(entry.flags() & Qt::ItemIsEnabled))
            return ReplayOutcome::fail(QStringLiteral("item is disabled"));

        QPointer<QComboBox> guard(box);
        giveFocus(box);
        if (guard)
            box->showPopup();
        if (!guard)
            return ReplayOutcome::ok();
        if (QPointer<QAbstractItemView> list = box->view(); list && list->isVisible() && entry.isValid())
        {
            // Return, also for the entry that is the current one: the application hears that it was chosen.
            list->setCurrentIndex(entry);
            if (list)
                input::tapKey(list, Qt::Key_Return);
            if (!guard || !list || !list->isVisible())
                return ReplayOutcome::ok();
            box->hidePopup();
        }
        // It shows no list of its own.
        if (guard)
            box->setCurrentIndex(index);
        if (guard)
            Q_EMIT box->activated(index);
        if (guard)
            Q_EMIT box->textActivated(box->itemText(index));
        return ReplayOutcome::ok();
    }

    void registerButtonReplays(ReplayRegistry &registry)
    {
        registry.add("QAbstractButton", std::make_unique<ButtonReplay>());
        registry.add("QGroupBox", std::make_unique<GroupBoxReplay>());
        registry.add("QComboBox", std::make_unique<ComboReplay>());
    }

} // namespace specter
