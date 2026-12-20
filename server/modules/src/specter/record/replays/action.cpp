/* ----------------------------------- Local -------------------------------- */
#include "specter/input/window.h"
#include "specter/record/replay_tools.h"
#include "specter/search/items.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QApplication>
#include <QMenu>
#include <QMenuBar>
#include <QPointer>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
/* -------------------------------------------------------------------------- */

namespace specter::replay
{

    namespace
    {
        // The entries from `menu` down to `action`; empty when it is not in there.
        QList<QAction *> wayTo(const QWidget *menu, QAction *action, int depth = 0)
        {
            constexpr int kDeepest = 20; // a menu may contain itself
            const auto entries = menu->actions();
            if (entries.contains(action))
                return {action};
            if (depth < kDeepest)
                for (auto *entry : entries)
                    if (const auto *below = entry->menu<QMenu *>())
                        if (auto way = wayTo(below, action, depth + 1); !way.isEmpty())
                            return way << entry;
            return {};
        }

        // The open menu that leads to `action` on the shortest way, and that way (the outermost entry first).
        QMenu *openMenuWith(QAction *action, QList<QAction *> &way)
        {
            QMenu *found = nullptr;
            for (auto *widget : QApplication::topLevelWidgets())
            {
                auto *menu = qobject_cast<QMenu *>(widget);
                if (!menu || !menu->isVisible())
                    continue;
                auto candidate = wayTo(menu, action);
                if (candidate.isEmpty() || (found && candidate.size() >= way.size()))
                    continue;
                std::reverse(candidate.begin(), candidate.end());
                way = candidate;
                found = menu;
            }
            return found;
        }

        QString unavailable(const QAction *action)
        {
            // A hidden action counts as disabled, too.
            if (!action->isVisible())
                return QStringLiteral("action is disabled, because it is hidden");
            return action->isEnabled() ? QString() : QStringLiteral("action is disabled");
        }

        // The widgets through which a person gets at an action: bars, buttons, windows. Menus lead on to theirs.
        void collectUsers(const QAction *action, QList<QWidget *> &users, int depth = 0)
        {
            if (depth > 20)
                return;
            for (auto *object : action->associatedObjects())
            {
                if (auto *menu = qobject_cast<QMenu *>(object))
                    collectUsers(menu->menuAction(), users, depth + 1);
                else if (auto *widget = qobject_cast<QWidget *>(object))
                    users << widget;
            }
        }

        // The dialog that keeps a person from all of them, or null.
        QWidget *blockingDialog(const QAction *action)
        {
            QList<QWidget *> users;
            collectUsers(action, users);
            if (users.isEmpty())
                if (auto *window = windowFor(action))
                    users << window;
            QWidget *dialog = nullptr;
            for (const auto *user : users)
            {
                dialog = input::blockingDialog(user);
                if (!dialog)
                    return nullptr;
            }
            return dialog;
        }

        // Opening a menu tells the application, which often only then decides what is enabled in it.
        void askMenus(QAction *action, int depth = 0)
        {
            if (depth > 20)
                return;
            QPointer<QAction> guard(action);
            QList<QPointer<QMenu>> menus; // the application may delete any of them when it is asked
            for (auto *object : action->associatedObjects())
                if (auto *menu = qobject_cast<QMenu *>(object); menu && !menu->isVisible())
                    menus << menu;
            for (const auto &menu : std::as_const(menus))
            {
                if (menu)
                    askMenus(menu->menuAction(), depth + 1);
                if (menu)
                    Q_EMIT menu->aboutToShow();
                if (menu)
                    Q_EMIT menu->aboutToHide();
                if (!guard)
                    return;
            }
        }

        // The same for the menus on the way to the entry `path` of `widget`: some have no entries before they open.
        void askMenusTo(QWidget *widget, const QString &path)
        {
            QPointer<QWidget> guard(widget);
            QPointer<QMenu> menu = qobject_cast<QMenu *>(widget);
            const auto texts = items::splitPath(path);
            for (qsizetype i = 1; i <= texts.size(); ++i)
            {
                if (menu && !menu->isVisible())
                {
                    Q_EMIT menu->aboutToShow();
                    if (menu)
                        Q_EMIT menu->aboutToHide();
                }
                if (!guard || i == texts.size())
                    return;
                const auto entry = items::find(widget, items::joinPath(texts.first(i)));
                menu = entry ? entry.actions.last()->menu<QMenu *>() : nullptr;
                if (!menu)
                    return;
            }
        }

        // An entry of a menu that opens on the way. Many applications make the entries anew each time a menu opens, so
        // one that is gone by then is the one with the same text.
        struct Entry
        {
            QPointer<QAction> action;
            QString text;

            QAction *in(const QWidget *menu) const
            {
                const auto entries = menu->actions();
                if (action && entries.contains(action))
                    return action;
                const auto same = std::find_if(entries.begin(), entries.end(),
                                               [this](const QAction *entry) { return entry->text() == text; });
                return text.isEmpty() || same == entries.end() ? nullptr : *same;
            }
        };
    } // namespace

    ReplayOutcome chooseInMenu(QWidget *menu, const QList<QAction *> &way)
    {
        QList<Entry> entries;
        for (auto *action : way)
            entries << Entry{action, action->text()};
        QPointer<QWidget> current(menu);
        QPointer<QMenu> opened; // the first one that was not open before
        for (qsizetype i = 0; i < entries.size(); ++i)
        {
            QPointer<QAction> action(entries[i].in(current));
            const auto why = action ? unavailable(action)
                                    : QStringLiteral("the menu has no entry '%1' any more")
                                          .arg(items::withoutMnemonic(entries[i].text));
            if (!why.isEmpty())
            {
                // The client asks again later, and expects that nothing has changed until then.
                if (opened)
                    opened->close();
                return ReplayOutcome::fail(why);
            }
            QPointer<QMenu> below = action->menu<QMenu *>();
            const bool wasOpen = below && below->isVisible();
            if (auto *bar = qobject_cast<QMenuBar *>(current))
            {
                if (!action->menu<QMenu *>())
                    return trigger(action);
                bar->setActiveAction(action); // opens it
            }
            else if (auto *open = qobject_cast<QMenu *>(current))
            {
                // Of another entry of this menu.
                while (QPointer<QWidget> popup = QApplication::activePopupWidget())
                {
                    if (popup == open || !open->isVisible())
                        break;
                    popup->close();
                    if (popup && popup->isVisible())
                        break;
                }
                if (!current || !action)
                    return ReplayOutcome::fail(QStringLiteral("the menu is gone"));
                open->setActiveAction(action); // opens a menu below it
                if (current && action && !action->menu<QMenu *>())
                    input::tapKey(open, Qt::Key_Return);
            }
            if (i + 1 < entries.size())
            {
                current = below.data();
                if (!opened && !wasOpen)
                    opened = below;
                if (!current || !current->isVisible())
                    return ReplayOutcome::fail(QStringLiteral("the menu '%1' did not open")
                                                   .arg(action ? items::withoutMnemonic(action->text()) : QString()));
            }
        }
        return ReplayOutcome::ok();
    }

    ReplayOutcome trigger(QAction *action)
    {
        QList<QAction *> way;
        if (auto *menu = openMenuWith(action, way))
            return chooseInMenu(menu, way);

        if (const auto *dialog = blockingDialog(action))
            return ReplayOutcome::fail(
                QStringLiteral("action is blocked by the dialog %1").arg(input::windowName(dialog)));
        QPointer<QAction> guard(action);
        if (!unavailable(action).isEmpty())
            askMenus(action);
        if (!guard)
            return ReplayOutcome::fail(QStringLiteral("action is gone"));
        if (const auto why = unavailable(action); !why.isEmpty())
            return ReplayOutcome::fail(why);
        action->trigger();
        return ReplayOutcome::ok();
    }

    namespace
    {
        // An entry by its texts: "Open" in a menu, "File/Open" in a menu bar.
        class MenuReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                if (action != actions::SelectItem)
                    return ReplayOutcome::unsupported();
                const QString item = args.value("item").toString();
                auto target = item.isEmpty() ? items::at(widget, args.value("parent").toString(),
                                                         replay::rowFrom(args), args.value("column").toInt())
                                             : items::find(widget, item, args.value("column"));
                if (target.problem == items::Problem::NoSuchItem && !item.isEmpty())
                {
                    QPointer<QWidget> guard(widget);
                    askMenusTo(widget, item);
                    if (!guard)
                        return ReplayOutcome::fail(QStringLiteral("the menu is gone"));
                    target = items::find(widget, item, args.value("column"));
                }
                if (!target)
                    return ReplayOutcome::fail(target.message);
                if (auto *last = target.actions.last(); !last->menu<QMenu *>())
                    return trigger(last);
                if (!widget->isVisible())
                    return ReplayOutcome::fail(QStringLiteral("widget is hidden"));
                return chooseInMenu(widget, target.actions);
            }
        };
    } // namespace

} // namespace specter::replay

namespace specter
{
    void registerMenuReplays(ReplayRegistry &registry)
    {
        registry.add("QMenu", std::make_unique<replay::MenuReplay>());
        registry.add("QMenuBar", std::make_unique<replay::MenuReplay>());
    }
} // namespace specter
