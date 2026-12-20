/* ----------------------------------- Local -------------------------------- */
#include "specter/record/translator.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractButton>
#include <QAction>
#include <QKeyEvent>
#include <QKeySequence>
#include <QMenu>
#include <QMenuBar>
#include <QMouseEvent>
#include <QPushButton>
#include <QToolButton>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Only leaf actions are recorded: opening a menu is not an action, the item
        // chosen in it is.
        bool isTriggerable(const QAction *a)
        {
            return a && a->isEnabled() && a->isVisible() && !a->isSeparator() && !a->menu();
        }

        // The menu bar that opens `menu`, or the outermost menu when a button does; `path` gets the texts that lead from
        // there to the menu. Null when the texts do not tell, and for a context menu: the step before opens that one.
        QWidget *startOf(QMenu *menu, QString &path)
        {
            constexpr int kDeepest = 20; // a menu may contain itself
            for (int depth = 0; menu && depth < kDeepest; ++depth)
            {
                QMenu *around = nullptr;
                QWidget *user = nullptr;
                for (auto *object : menu->menuAction()->associatedObjects())
                {
                    if (auto *bar = qobject_cast<QMenuBar *>(object))
                        user = bar;
                    else if (!user && qobject_cast<QAbstractButton *>(object))
                        user = menu;
                    else if (auto *other = qobject_cast<QMenu *>(object); other && other->isVisible())
                        around = other;
                }
                if (user == menu)
                    return menu;
                QWidget *from = user ? user : around;
                const QString text = from ? entryText(from, int(from->actions().indexOf(menu->menuAction()))) : QString();
                if (text.isEmpty())
                    return nullptr;
                path.prepend(text + '/');
                if (user)
                    return user;
                menu = around;
            }
            return nullptr;
        }

        // The button that opens `menu` when it is pressed. A tool button that has something else to do opens it in another
        // way, for which there is no action.
        QAbstractButton *openerOf(const QMenu *menu)
        {
            for (auto *object : menu->menuAction()->associatedObjects())
            {
                const auto *tool = qobject_cast<QToolButton *>(object);
                if (qobject_cast<QPushButton *>(object) || (tool && tool->popupMode() == QToolButton::InstantPopup))
                    return qobject_cast<QAbstractButton *>(object);
            }
            return nullptr;
        }

        // Many applications make the entries of a menu when it opens ("Recent files"). In the replay they are not there
        // before. So an entry without a name of its own is chosen in its menu, by the texts that a person reads.
        Action chosenIn(QMenu *menu, QAction *entry)
        {
            const bool is_known = !entry->objectName().isEmpty() || entry->isCheckable();
            const QString text = is_known ? QString() : entryText(menu, int(menu->actions().indexOf(entry)));
            QString path;
            if (auto *start = text.isEmpty() ? nullptr : startOf(menu, path))
                return makeAction(actions::SelectItem, {{"item", path + text}}, start);
            return triggerAction(entry);
        }

        // The item a menu popup activates is read from the menu before the application
        // handles the event, so a click that opens a dialog is recorded before it.
        class MenuTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *event) override
            {
                auto *menu = qobject_cast<QMenu *>(g.owner);
                if (!menu || g.kind != Gesture::Kind::Key)
                    return Outcome::proceed();
                if (g.key == Qt::Key_Return || g.key == Qt::Key_Enter || g.key == Qt::Key_Space)
                    return choose(menu, menu->activeAction());
                if (const QString typed = static_cast<QKeyEvent *>(event)->text(); typed.size() == 1)
                    if (auto *a = mnemonicTarget(menu, typed.at(0)))
                        return choose(menu, a);
                return Outcome::proceed();
            }

            Outcome end(Gesture &g, QEvent *closing) override
            {
                auto *menu = qobject_cast<QMenu *>(g.owner);
                if (menu && closing && g.kind == Gesture::Kind::Mouse
                    && closing->type() == QEvent::MouseButtonRelease)
                {
                    auto *e = static_cast<QMouseEvent *>(closing);
                    // Qt activates the item under the cursor if it is the highlighted one.
                    QAction *a = menu->actionAt(menu->mapFromGlobal(e->globalPosition().toPoint()));
                    if (e->button() == Qt::LeftButton && a && a == menu->activeAction())
                        return choose(menu, a);
                }
                return Outcome::ready(); // menu navigation is not recorded
            }

        private:
            static Outcome choose(QMenu *menu, QAction *a)
            {
                return isTriggerable(a) ? Outcome::ready({chosenIn(menu, a)}) : Outcome::ready();
            }

            // The one item whose mnemonic (&Letter) is `typed`.
            static QAction *mnemonicTarget(const QMenu *menu, QChar typed)
            {
                const QKeySequence wanted(Qt::ALT | Qt::Key(typed.toUpper().unicode()));
                QAction *found = nullptr;
                for (auto *a : menu->actions())
                {
                    if (a->isSeparator() || !a->isEnabled() || !a->isVisible()
                        || QKeySequence::mnemonic(a->text()) != wanted)
                        continue;
                    if (found)
                        return nullptr; // ambiguous: Qt cycles through the items
                    found = a;
                }
                return found;
            }
        };

        // Opening a menu from the menu bar is not recorded; clicking an action added
        // directly to the bar (no menu) triggers it.
        class MenuBarTranslator : public ActionTranslator
        {
        public:
            Outcome end(Gesture &g, QEvent *closing) override
            {
                auto *bar = qobject_cast<QMenuBar *>(g.owner);
                if (bar && closing && g.kind == Gesture::Kind::Mouse
                    && closing->type() == QEvent::MouseButtonRelease)
                {
                    auto *e = static_cast<QMouseEvent *>(closing);
                    QAction *a = bar->actionAt(bar->mapFromGlobal(e->globalPosition().toPoint()));
                    if (e->button() == Qt::LeftButton && a && a == bar->activeAction()
                        && isTriggerable(a))
                        return Outcome::ready({triggerAction(a)});
                }
                return Outcome::ready();
            }
        };
    } // namespace

    QList<Action> openingOf(QMenu *menu)
    {
        QString path;
        QWidget *start = startOf(menu, path);
        if (!start)
            return {};
        QList<Action> steps;
        if (const auto *outermost = qobject_cast<QMenu *>(start))
        {
            auto *button = openerOf(outermost);
            if (!button)
                return {};
            steps << makeAction(actions::Click, {}, button);
        }
        if (!path.isEmpty())
            steps << makeAction(actions::SelectItem, {{"item", path.chopped(1)}}, start); // without the last slash
        return steps;
    }

    void registerMenuTranslators(TranslatorRegistry &registry)
    {
        registry.add("QMenu", std::make_unique<MenuTranslator>());
        registry.add("QMenuBar", std::make_unique<MenuBarTranslator>());
    }

} // namespace specter
