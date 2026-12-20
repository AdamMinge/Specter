/* ----------------------------------- Local -------------------------------- */
#include "specter/input/window.h"
#include "specter/record/replay_tools.h"
#include "specter/search/items.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractButton>
#include <QPointer>
#include <QSplitter>
#include <QTabBar>
#include <QTabWidget>
#include <QToolBox>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        bool inRange(int index, int count) { return index >= 0 && index < count; }

        ReplayOutcome outOfRange() { return ReplayOutcome::fail(QStringLiteral("index out of range")); }

        class TabBarReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                auto *bar = qobject_cast<QTabBar *>(widget);
                if (action == actions::SetCurrentIndex)
                    return choose(bar, args.value("index").toInt());
                if (action == actions::SelectItem)
                {
                    const QString item = args.value("item").toString();
                    const auto target = item.isEmpty() ? items::at(bar, {}, replay::rowFrom(args))
                                                       : items::find(bar, item, args.value("column"));
                    return target ? choose(bar, target.row) : ReplayOutcome::fail(target.message);
                }
                if (const QString item = args.value("item").toString();
                    action == actions::OpenContextMenu && !item.isEmpty())
                {
                    const auto target = items::find(bar, item);
                    if (!target)
                        return ReplayOutcome::fail(target.message);
                    replay::openContextMenu(bar, bar->tabRect(target.row).center());
                    return ReplayOutcome::ok();
                }
                if (action == actions::CloseTab)
                {
                    const int index = args.value("index").toInt();
                    if (!inRange(index, bar->count()))
                        return outOfRange();
                    QPointer<QTabBar> guard(bar);
                    for (const auto side : {QTabBar::RightSide, QTabBar::LeftSide})
                        if (auto *button = qobject_cast<QAbstractButton *>(bar->tabButton(index, side));
                            button && replay::click(button, button->rect().center()))
                            return ReplayOutcome::ok();
                    if (guard)
                        Q_EMIT bar->tabCloseRequested(index); // scrolled out, or closed by a button elsewhere
                    return ReplayOutcome::ok();
                }
                if (action == actions::MoveTab)
                {
                    const int from = args.value("from").toInt();
                    const int to = args.value("to").toInt();
                    if (!inRange(from, bar->count()) || !inRange(to, bar->count()))
                        return outOfRange();
                    QPointer<QTabBar> guard(bar);
                    // Taking hold of a tab makes it the current one.
                    if (auto outcome = choose(bar, from); !outcome.error.isEmpty())
                        return outcome;
                    if (guard)
                        bar->moveTab(from, to);
                    return ReplayOutcome::ok();
                }
                return ReplayOutcome::unsupported();
            }

        private:
            static ReplayOutcome choose(QTabBar *bar, int index)
            {
                if (!inRange(index, bar->count()))
                    return outOfRange();
                if (!bar->isTabVisible(index))
                    return ReplayOutcome::fail(QStringLiteral("tab is hidden"));
                if (!bar->isTabEnabled(index))
                    return ReplayOutcome::fail(QStringLiteral("tab is disabled"));
                // Not on its close button.
                const auto point = replay::pointIn(
                    bar->tabRect(index), [=](const QPoint &pos) { return bar->tabAt(pos) == index && !bar->childAt(pos); });
                QPointer<QTabBar> guard(bar);
                if (!(point && replay::click(bar, *point)) && guard)
                    bar->setCurrentIndex(index); // scrolled out of the bar
                return ReplayOutcome::ok();
            }
        };

        // A tab widget's tabs are its bar's.
        class TabWidgetReplay : public TabBarReplay
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                return TabBarReplay::replay(qobject_cast<QTabWidget *>(widget)->tabBar(), action, args);
            }
        };

        class ToolBoxReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                auto *box = qobject_cast<QToolBox *>(widget);
                if (action != actions::SetCurrentIndex)
                    return ReplayOutcome::unsupported();
                const int index = args.value("index").toInt();
                if (!inRange(index, box->count()))
                    return outOfRange();
                if (!box->isItemEnabled(index))
                    return ReplayOutcome::fail(QStringLiteral("page is disabled"));
                if (index == box->currentIndex())
                    return ReplayOutcome::ok();
                QPointer<QToolBox> guard(box);
                auto *button = buttonOf(box, index);
                const bool clicked = button && replay::click(button, button->rect().center());
                if (guard && !clicked)
                    box->setCurrentIndex(index);
                return ReplayOutcome::ok();
            }

        private:
            // Qt does not give them out. They lie in the order of the pages.
            static QAbstractButton *buttonOf(const QToolBox *box, int index)
            {
                auto buttons = box->findChildren<QAbstractButton *>(QStringLiteral("qt_toolbox_toolboxbutton"),
                                                                    Qt::FindDirectChildrenOnly);
                if (buttons.size() != box->count())
                    return nullptr;
                std::sort(buttons.begin(), buttons.end(), [](const auto *a, const auto *b) { return a->y() < b->y(); });
                return buttons[index];
            }
        };

        class SplitterReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                auto *splitter = qobject_cast<QSplitter *>(widget);
                if (action != actions::MoveSplitter)
                    return ReplayOutcome::unsupported();
                const int index = args.value("index").toInt();
                // Handle 0 is never shown.
                if (index < 1 || index >= splitter->count())
                    return ReplayOutcome::fail(QStringLiteral("splitter handle index out of range"));
                struct Access : QSplitter
                {
                    static auto function() { return &Access::moveSplitter; }
                };
                (splitter->*Access::function())(args.value("position").toInt(), index);
                return ReplayOutcome::ok();
            }
        };
    } // namespace

    void registerContainerReplays(ReplayRegistry &registry)
    {
        registry.add("QTabBar", std::make_unique<TabBarReplay>());
        registry.add("QTabWidget", std::make_unique<TabWidgetReplay>());
        registry.add("QToolBox", std::make_unique<ToolBoxReplay>());
        registry.add("QSplitter", std::make_unique<SplitterReplay>());
    }

} // namespace specter
