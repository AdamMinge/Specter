/* ----------------------------------- Local -------------------------------- */
#include "specter/search/items.h"

#include "specter/record/item_path.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractItemDelegate>
#include <QAbstractItemModel>
#include <QAbstractItemView>
#include <QAction>
#include <QComboBox>
#include <QHeaderView>
#include <QListView>
#include <QMenu>
#include <QMenuBar>
#include <QSet>
#include <QStyledItemDelegate>
#include <QTabBar>
#include <QTabWidget>
#include <QTableView>
#include <QTreeView>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
#include <cmath>
#include <limits>
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter::items
{

    namespace
    {
        // A model that loads bit by bit is asked for more while it has more, but not for ever.
        constexpr int kMostRowsToLoad = 100000;
        // With `below`: a model need not have an end, as when records point at each other.
        constexpr int kMostLevels = 100;
        // Naming an item means to look at all rows beside it, while the user's click waits.
        constexpr int kMostRowsToCompare = 10000;
        // With `below` one row can bring any number of items with it.
        constexpr int kMostItems = 100000;

        /* ---------------------------- Which widget it is -------------------------- */

        QAbstractItemView *viewOf(QObject *object)
        {
            auto *view = qobject_cast<QAbstractItemView *>(object);
            if (!view && object && object->isWidgetType())
            {
                // What lies under the pointer is the viewport, not the view.
                auto *parent = qobject_cast<QAbstractItemView *>(object->parent());
                if (parent && parent->viewport() == object)
                    view = parent;
            }
            return qobject_cast<QHeaderView *>(view) ? nullptr : view;
        }

        QTabBar *tabBarOf(QObject *object)
        {
            if (auto *tabs = qobject_cast<QTabWidget *>(object))
                return tabs->tabBar();
            return qobject_cast<QTabBar *>(object);
        }

        bool isMenu(const QObject *object)
        {
            return qobject_cast<const QMenu *>(object) || qobject_cast<const QMenuBar *>(object);
        }

        /* ---------------------------------- Models -------------------------------- */

        // A model that loads its rows bit by bit is asked for more until so many are there, as if the user scrolled down.
        // The answer is how many there are. They may be fewer: there are no more, or the model loads them in another
        // thread and has them for the next question.
        int loadRows(QAbstractItemModel *model, const QModelIndex &parent, qint64 wanted)
        {
            wanted = std::min<qint64>(wanted, kMostRowsToLoad);
            int count = model->rowCount(parent);
            while (count < wanted && model->canFetchMore(parent))
            {
                model->fetchMore(parent);
                if (model->rowCount(parent) <= count)
                    break;
                count = model->rowCount(parent);
            }
            return count;
        }

        // The rows that `matches` says yes to, at most two: more are as good as two. No more rows are loaded than it takes
        // to find one.
        template <typename MATCHES>
        QList<int> rowsThat(QAbstractItemModel *model, const QModelIndex &parent, MATCHES &&matches)
        {
            QList<int> found;
            int row = 0;
            int count = model->rowCount(parent);
            for (;;)
            {
                for (; row < count && found.size() < 2; ++row)
                {
                    if (matches(row))
                        found.append(row);
                }
                const int before = count;
                if (!found.isEmpty() || (count = loadRows(model, parent, qint64(count) + 1)) <= before)
                    return found;
            }
        }

        QModelIndex childAt(QAbstractItemModel *model, const QModelIndex &parent, int row, int column)
        {
            loadRows(model, parent, qint64(row) + 1);
            return model->hasIndex(row, column, parent) ? model->index(row, column, parent) : QModelIndex{};
        }

        // The item that a `parent` such as "1:0/0:0" names, from the top of the model.
        QModelIndex indexOfParent(QAbstractItemModel *model, const QString &parent)
        {
            QModelIndex at;
            for (const auto &step : parent.split(QLatin1Char('/'), Qt::SkipEmptyParts))
            {
                const auto place = step.split(QLatin1Char(':'));
                bool row_ok = false;
                bool column_ok = false;
                const int row = place[0].toInt(&row_ok);
                const int column = place.value(1).toInt(&column_ok);
                if (place.size() != 2 || !row_ok || !column_ok)
                    return {};
                at = childAt(model, at, row, column);
                if (!at.isValid())
                    return {};
            }
            return at;
        }

        /* ---------------------------------- Views --------------------------------- */

        bool isColumnHidden(const QAbstractItemView *view, int column)
        {
            if (auto *table = qobject_cast<const QTableView *>(view))
                return table->isColumnHidden(column);
            if (auto *tree = qobject_cast<const QTreeView *>(view))
                return tree->isColumnHidden(column);
            return false;
        }

        bool isRowHidden(const QAbstractItemView *view, int row, const QModelIndex &parent)
        {
            if (auto *table = qobject_cast<const QTableView *>(view))
                return table->isRowHidden(row);
            if (auto *tree = qobject_cast<const QTreeView *>(view))
                return tree->isRowHidden(row, parent);
            if (auto *list = qobject_cast<const QListView *>(view))
                return list->isRowHidden(row);
            return false;
        }

        // The column whose texts name the rows.
        int firstColumn(const QAbstractItemView *view, const QModelIndex &parent)
        {
            if (auto *list = qobject_cast<const QListView *>(view))
                return list->modelColumn();
            const int count = view->model()->columnCount(parent);
            for (int column = 0; column < count; ++column)
            {
                if (!isColumnHidden(view, column))
                    return column;
            }
            return 0;
        }

        QString shownText(const QAbstractItemView *view, const QModelIndex &index)
        {
            const auto value = index.data(Qt::DisplayRole);
            if (!value.isValid())
                return {};
            auto text = value.toString();
            // Numbers and dates look the way the user's language writes them.
            if (auto *delegate =
                    qobject_cast<QStyledItemDelegate *>(view->itemDelegateForIndex(index)))
                text = delegate->displayText(value, view->locale());
            return text.replace(QChar::LineSeparator, QLatin1Char('\n'));
        }

        bool hasText(
            const QAbstractItemView *view, const QModelIndex &index, const QString &text)
        {
            return shownText(view, index) == text ||
                   index.data(Qt::DisplayRole).toString() == text;
        }

        QList<int> rowsWithText(
            const QAbstractItemView *view, const QModelIndex &parent, int column,
            const QString &text)
        {
            auto *model = view->model();
            return rowsThat(model, parent, [&](int row)
            {
                return !isRowHidden(view, row, parent) &&
                       hasText(view, model->index(row, column, parent), text);
            });
        }

        QString rowText(const QAbstractItemView *view, const QModelIndex &index)
        {
            return shownText(view, index.siblingAtColumn(firstColumn(view, index.parent())));
        }

        // Of the rows on the way down to this one.
        QStringList textsOf(const QAbstractItemView *view, const QModelIndex &index)
        {
            QStringList texts;
            for (auto at = index; at.isValid() && at != view->rootIndex(); at = at.parent())
                texts.prepend(rowText(view, at));
            return texts;
        }

        /* ---------------------------------- Answers ------------------------------- */

        Target problem(Problem what, const QString &message)
        {
            Target target;
            target.problem = what;
            target.message = message;
            return target;
        }

        Target noItems(const QObject *object)
        {
            return problem(
                Problem::NoItems,
                object ? QStringLiteral("%1 has no items.")
                             .arg(QString::fromLatin1(object->metaObject()->className()))
                       : QStringLiteral("There is no object."));
        }

        Target noSuchItem(const QString &path)
        {
            auto message = QStringLiteral("There is no item '%1'.").arg(path);
            if (path.contains(QLatin1Char('/')) && !path.contains(QStringLiteral("\\/")))
                message += QStringLiteral(" A slash that belongs to a text is written \\/.");
            return problem(Problem::NoSuchItem, message);
        }

        Target noSuchPlace(const QString &parent, int row, int column)
        {
            return problem(
                Problem::NoSuchItem,
                parent.isEmpty()
                    ? QStringLiteral("There is no item in row %1, column %2.").arg(row).arg(column)
                    : QStringLiteral("There is no item in row %1, column %2 below %3.")
                          .arg(row)
                          .arg(column)
                          .arg(parent));
        }

        Target ambiguous(const QString &path)
        {
            return problem(
                Problem::Ambiguous, QStringLiteral("Several items are called '%1'.").arg(path));
        }

        Target found(const QModelIndex &index)
        {
            Target target;
            target.row = index.row();
            target.column = index.column();
            target.parent = itemPath(index);
            target.index = index;
            return target;
        }

        Target foundRow(int row)
        {
            Target target;
            target.row = row;
            return target;
        }

        /* ---------------------------------- Columns ------------------------------- */

        QStringList headerOf(const QAbstractItemView *view, const QModelIndex &parent)
        {
            QStringList texts;
            const int count = view->model()->columnCount(parent);
            for (int column = 0; column < count; ++column)
                texts.append(view->model()
                                 ->headerData(column, Qt::Horizontal, Qt::DisplayRole)
                                 .toString());
            return texts;
        }

        // The answer has the column or says what is wrong.
        Target columnWithText(const QStringList &header, const QString &text)
        {
            QStringList numbers;
            for (int column = 0; column < header.size(); ++column)
            {
                if (header[column] == text)
                    numbers.append(QString::number(column));
            }
            if (numbers.size() > 1)
                return problem(
                    Problem::Ambiguous,
                    QStringLiteral("Several columns are called '%1'. Say which by its number: %2.")
                        .arg(text, numbers.join(QStringLiteral(", "))));
            if (numbers.isEmpty())
                return problem(
                    Problem::NoSuchColumn, QStringLiteral("There is no column '%1'. There are: %2.")
                                               .arg(text, header.join(QStringLiteral(", "))));
            Target target;
            target.column = numbers[0].toInt();
            return target;
        }

        Target columnOf(const QAbstractItemView *view, const QModelIndex &parent, const QVariant &column)
        {
            const auto header = headerOf(view, parent);
            if (column.typeId() == QMetaType::QString)
                return columnWithText(header, column.toString());
            bool ok = false;
            const double number = column.toDouble(&ok);
            if (!ok || number != std::floor(number) || number < 0 || number >= header.size())
                return problem(
                    Problem::NoSuchColumn, QStringLiteral("There is no column %1. There are %2, counted from 0.")
                                               .arg(column.toString())
                                               .arg(header.size()));
            Target target;
            target.column = int(number);
            return target;
        }

        Target findInView(QAbstractItemView *view, const QString &path, const QVariant &column)
        {
            auto *model = view->model();
            if (!model)
                return noSuchItem(path);

            const auto texts = splitPath(path);
            auto parent = view->rootIndex();
            for (qsizetype level = 0; level < texts.size(); ++level)
            {
                const bool last = level == texts.size() - 1;
                int cell = -1;
                if (last && column.isValid())
                {
                    const auto wanted = columnOf(view, parent, column);
                    if (!wanted)
                        return wanted;
                    cell = wanted.column;
                }

                const int first = firstColumn(view, parent);
                auto rows = rowsWithText(view, parent, first, texts[level]);
                // No row is called so, but a column was named: then the cell with that text is meant.
                if (rows.isEmpty() && cell >= 0 && cell != first)
                    rows = rowsWithText(view, parent, cell, texts[level]);
                if (rows.isEmpty())
                    return noSuchItem(path);
                if (rows.size() > 1)
                    return ambiguous(path);

                if (last)
                    return found(model->index(rows[0], cell >= 0 ? cell : first, parent));
                parent = model->index(rows[0], 0, parent); // rows hang below the first column of the model
            }
            return noSuchItem(path);
        }

        /* -------------------------- Combo boxes, tabs and menus ------------------- */

        bool isSeparator(const QComboBox *combo, int row)
        {
            // How QComboBox marks them, and how its own delegate knows them again.
            return combo->itemData(row, Qt::AccessibleDescriptionRole).toString() ==
                   QLatin1String("separator");
        }

        QList<QAction *> actionsOf(const QObject *menu)
        {
            auto *widget = qobject_cast<const QWidget *>(menu);
            return widget ? widget->actions() : QList<QAction *>{};
        }

        bool isEntry(const QAction *action) { return action->isVisible() && !action->isSeparator(); }

        // The entries with that text; `textOf` gives a null string for what does not count.
        template <typename TEXT_OF>
        QList<int> rowsWithText(int count, const QString &text, TEXT_OF &&textOf)
        {
            QList<int> rows;
            for (int row = 0; row < count; ++row)
            {
                const QString candidate = textOf(row);
                if (!candidate.isNull() && candidate == text)
                    rows.append(row);
            }
            return rows;
        }

        QString notNull(const QString &text) { return text.isNull() ? QStringLiteral("") : text; }

        QString comboText(const QComboBox *combo, int row)
        {
            return isSeparator(combo, row) ? QString{} : notNull(combo->itemText(row));
        }

        QString tabText(const QTabBar *bar, int tab)
        {
            return bar->isTabVisible(tab) ? notNull(withoutMnemonic(bar->tabText(tab)))
                                          : QString{};
        }

        QString actionText(const QAction *action)
        {
            return isEntry(action) ? notNull(withoutMnemonic(action->text())) : QString{};
        }

        Target comboTarget(QComboBox *combo, int row)
        {
            auto target = foundRow(row);
            target.index =
                combo->model()->index(row, combo->modelColumn(), combo->rootModelIndex());
            return target;
        }

        Target oneOf(const QList<int> &rows, const QString &path)
        {
            if (rows.isEmpty())
                return noSuchItem(path);
            return rows.size() > 1 ? ambiguous(path) : foundRow(rows[0]);
        }

        QString nextParent(const Target &target)
        {
            const auto own = QStringLiteral("%1:%2").arg(target.row).arg(target.column);
            return target.parent.isEmpty() ? own : target.parent + QLatin1Char('/') + own;
        }

        Target findInMenu(QObject *menu, const QString &path)
        {
            Target target;
            for (const auto &text : splitPath(path))
            {
                const auto parent = target.actions.isEmpty() ? QString{} : nextParent(target);
                const auto *level =
                    target.actions.isEmpty() ? menu : target.actions.last()->menu<QMenu *>();
                const auto actions = actionsOf(level);
                const auto rows = rowsWithText(
                    int(actions.size()), text, [&](int row) { return actionText(actions[row]); });
                if (rows.size() != 1)
                    return oneOf(rows, path);
                target.row = rows[0];
                target.parent = parent;
                target.actions.append(actions[rows[0]]);
            }
            return target;
        }

        // The actions on the way down, from a parent "2:0/0:0". False when the way leads nowhere.
        bool menuAt(const QObject *menu, const QString &parent, QList<QAction *> &way)
        {
            for (const auto &part : parent.split(QLatin1Char('/'), Qt::SkipEmptyParts))
            {
                const auto actions =
                    actionsOf(way.isEmpty() ? menu : way.last()->menu<QMenu *>());
                bool ok = false;
                const int row = part.section(QLatin1Char(':'), 0, 0).toInt(&ok);
                if (!ok || row < 0 || row >= actions.size())
                    return false;
                way.append(actions[row]);
            }
            return true;
        }

        /* ----------------------------------- Look --------------------------------- */

        QVariant dataBehind(const QModelIndex &index)
        {
            for (const int role : {Qt::DisplayRole, Qt::EditRole})
            {
                const auto value = index.data(role);
                switch (value.typeId())
                {
                case QMetaType::Bool:
                case QMetaType::Short:
                case QMetaType::UShort:
                case QMetaType::Int:
                case QMetaType::UInt:
                case QMetaType::Long:
                case QMetaType::ULong:
                case QMetaType::LongLong:
                case QMetaType::ULongLong:
                case QMetaType::Float:
                case QMetaType::Double:
                case QMetaType::QDate:
                case QMetaType::QTime:
                case QMetaType::QDateTime:
                    return value;
                default:
                    break;
                }
            }
            return {};
        }

        Check checkOf(const QVariant &state)
        {
            if (!state.isValid())
                return Check::None;
            switch (static_cast<Qt::CheckState>(state.toInt()))
            {
            case Qt::Unchecked:
                return Check::Unchecked;
            case Qt::PartiallyChecked:
                return Check::Partially;
            case Qt::Checked:
                return Check::Checked;
            }
            return Check::None;
        }

        // `rect` is inside `part`, which is `object` or a widget in it.
        std::optional<QRect> seenPart(const QObject *object, const QWidget *part, const QRect &rect)
        {
            auto *widget = qobject_cast<const QWidget *>(object);
            if (!widget || !part->isVisible())
                return std::nullopt;
            const auto seen = rect & part->rect();
            if (seen.isEmpty())
                return std::nullopt;
            return widget == part ? seen : seen.translated(part->mapTo(widget, QPoint(0, 0)));
        }

        // The rows that can be seen, when asking for the place of each one costs too much: a tree counts through all its rows
        // to find out where one of them is. Nothing for the views that simply know it.
        using SeenRows = std::optional<QSet<QModelIndex>>;

        SeenRows seenRows(const QAbstractItemView *view)
        {
            auto *tree = qobject_cast<const QTreeView *>(view);
            if (!tree || !tree->model())
                return std::nullopt;
            QSet<QModelIndex> seen;
            const int x = tree->columnViewportPosition(firstColumn(tree, tree->rootIndex()));
            const int bottom = tree->viewport()->height();
            for (auto at = tree->indexAt(QPoint(x, 0)); at.isValid() && tree->visualRect(at).top() < bottom;
                 at = tree->indexBelow(at))
                seen.insert(at.siblingAtColumn(0));
            return seen;
        }

        Item describeCell(
            QObject *object, const QAbstractItemView *view, const QModelIndex &index,
            const QString &path, const SeenRows &seen)
        {
            Item item;
            item.row = index.row();
            item.column = index.column();
            item.parent = itemPath(index);
            item.text = shownText(view, index);
            item.path = path;
            item.value = dataBehind(index);
            item.check = checkOf(index.data(Qt::CheckStateRole));
            if (auto *selection = view->selectionModel())
            {
                item.selected = selection->isSelected(index);
                item.current = selection->currentIndex() == index;
            }
            item.enabled = view->isEnabled() && index.flags().testFlag(Qt::ItemIsEnabled);
            if (index.column() == 0)
            {
                if (auto *tree = qobject_cast<const QTreeView *>(view))
                    item.expanded = tree->isExpanded(index);
                item.children = index.model()->rowCount(index);
            }
            if (view->isVisible() && (!seen || seen->contains(index.siblingAtColumn(0))))
                item.bounds = seenPart(object, view->viewport(), view->visualRect(index));
            return item;
        }

        Item describeEntry(const QComboBox *combo, int row)
        {
            Item item;
            item.row = row;
            item.text = combo->itemText(row);
            item.path = joinPath({item.text});
            const auto index =
                combo->model()->index(row, combo->modelColumn(), combo->rootModelIndex());
            item.value = dataBehind(index);
            item.check = checkOf(index.data(Qt::CheckStateRole));
            item.selected = item.current = row == combo->currentIndex();
            item.enabled = combo->isEnabled() && index.flags().testFlag(Qt::ItemIsEnabled);
            return item;
        }

        Item describeTab(QObject *object, const QTabBar *bar, int tab)
        {
            Item item;
            item.row = tab;
            item.text = withoutMnemonic(bar->tabText(tab));
            item.path = joinPath({item.text});
            item.selected = item.current = tab == bar->currentIndex();
            item.enabled = bar->isEnabled() && bar->isTabEnabled(tab);
            item.bounds = seenPart(object, bar, bar->tabRect(tab));
            return item;
        }

        Item describeAction(
            QObject *object, const QList<QAction *> &way, int row, const QString &parent)
        {
            auto *action = way.last();
            Item item;
            item.row = row;
            item.parent = parent;
            item.text = withoutMnemonic(action->text());
            QStringList texts;
            for (const auto *step : way)
                texts.append(withoutMnemonic(step->text()));
            item.path = joinPath(texts);
            if (action->isCheckable())
                item.check = action->isChecked() ? Check::Checked : Check::Unchecked;
            item.enabled = action->isEnabled();
            if (auto *menu = action->menu<QMenu *>())
            {
                item.children = int(menu->actions().size());
                item.expanded = menu->isVisible();
            }
            if (way.size() == 1) // the others are in a window of their own
            {
                if (auto *menu = qobject_cast<QMenu *>(object))
                {
                    item.current = menu->activeAction() == action;
                    item.bounds = seenPart(object, menu, menu->actionGeometry(action));
                }
                else if (auto *bar = qobject_cast<QMenuBar *>(object))
                {
                    item.current = bar->activeAction() == action;
                    item.bounds = seenPart(object, bar, bar->actionGeometry(action));
                }
            }
            return item;
        }

        Page pageProblem(const Target &target)
        {
            Page page;
            page.problem = target.problem;
            page.message = target.message;
            return page;
        }

        // Which rows somebody asked for. They need not all be there.
        struct Rows
        {
            int first;
            int end;

            Rows(int firstRow, int rows)
                : first(std::max(0, firstRow)),
                  end(int(std::min<qint64>(
                      std::numeric_limits<int>::max(),
                      qint64(first) + (rows <= 0 ? kRowsAtOnce : std::min(rows, kRowsAtOnce)))))
            {
            }

            [[nodiscard]] int endAmong(int count) const { return std::min(end, count); }
        };

        // How many rows there are, for a page with the rows that are `wanted`. One more than those is loaded: whoever reads
        // page by page goes on while there are rows behind the last one.
        void countRows(QAbstractItemModel *model, const QModelIndex &parent, const Rows &wanted, Page &page)
        {
            page.rowCount = loadRows(model, parent, qint64(wanted.end) + 1);
            page.more = model->canFetchMore(parent);
        }

        // Puts rows of a view into a page.
        struct ViewRows
        {
            QObject *object;
            const QAbstractItemView *view;
            bool below;
            Page &page;
            SeenRows seen = seenRows(view);
            int added = 0;

            // `texts`: of the rows on the way down to `parent`.
            void add(const QModelIndex &parent, const QStringList &texts, int row, int level = 0)
            {
                if (isRowHidden(view, row, parent))
                    return;
                if (page.items.size() >= kMostItems)
                {
                    page.more = true;
                    return;
                }
                auto *model = view->model();
                const int first = firstColumn(view, parent);
                const auto way = texts + QStringList{shownText(view, model->index(row, first, parent))};
                const auto path = joinPath(way);

                ++added;
                if (qobject_cast<const QListView *>(view))
                {
                    page.items.append(describeCell(object, view, model->index(row, first, parent), path, seen));
                }
                else
                {
                    const int columns = model->columnCount(parent);
                    for (int column = 0; column < columns; ++column)
                        page.items.append(
                            describeCell(object, view, model->index(row, column, parent), path, seen));
                }
                if (below)
                    addBelow(model->index(row, 0, parent), way, level + 1);
            }

            void addBelow(const QModelIndex &parent, const QStringList &texts, int level)
            {
                auto *model = view->model();
                if (level >= kMostLevels)
                {
                    page.more |= model->hasChildren(parent);
                    return;
                }
                const int count = loadRows(model, parent, kMostItems);
                page.more |= model->canFetchMore(parent);
                for (int row = 0; row < count; ++row)
                    add(parent, texts, row, level);
            }
        };

        Page listView(
            QObject *object, QAbstractItemView *view, const QString &parent, int firstRow,
            int rows, bool below)
        {
            Page page;
            auto *model = view->model();
            if (!model)
                return page;

            QModelIndex top = view->rootIndex();
            if (!parent.isEmpty())
            {
                top = indexOfParent(model, parent);
                if (!top.isValid())
                    return pageProblem(noSuchItem(parent));
            }

            const Rows wanted(firstRow, rows);
            countRows(model, top, wanted, page);
            page.columnCount = model->columnCount(top);
            page.columns = headerOf(view, top);
            const auto texts = textsOf(view, top);
            ViewRows reader{object, view, below, page};
            for (int row = wanted.first; row < wanted.endAmong(page.rowCount) && reader.added < kRowsAtOnce; ++row)
                reader.add(top, texts, row);
            return page;
        }

        void addAction(
            QObject *object, QList<QAction *> &way, int row, const QString &parent, bool below,
            int &rows, Page &page)
        {
            if (!isEntry(way.last()) || page.items.size() >= kMostItems)
                return;
            ++rows;
            page.items.append(describeAction(object, way, row, parent));
            if (!below || way.size() > 20) // a menu can be its own submenu
                return;
            const auto actions = actionsOf(way.last()->menu<QMenu *>());
            const auto own = QStringLiteral("%1:0").arg(row);
            const auto next = parent.isEmpty() ? own : parent + QLatin1Char('/') + own;
            for (int child = 0; child < actions.size(); ++child)
            {
                way.append(actions[child]);
                addAction(object, way, child, next, true, rows, page);
                way.removeLast();
            }
        }

        Page listMenu(QObject *menu, const QString &parent, int firstRow, int rows, bool below)
        {
            QList<QAction *> way;
            if (!menuAt(menu, parent, way))
                return pageProblem(noSuchItem(parent));

            Page page;
            const auto actions = actionsOf(way.isEmpty() ? menu : way.last()->menu<QMenu *>());
            page.rowCount = int(actions.size());
            page.columnCount = 1;
            const Rows wanted(firstRow, rows);
            int added = 0;
            for (int row = wanted.first; row < wanted.endAmong(page.rowCount) && added < kRowsAtOnce; ++row)
            {
                way.append(actions[row]);
                addAction(menu, way, row, parent, below, added, page);
                way.removeLast();
            }
            return page;
        }

    } // namespace

    /* ----------------------------------- Texts -------------------------------- */

    QString joinPath(const QStringList &texts)
    {
        constexpr QLatin1Char backslash('\\');
        constexpr QLatin1Char slash('/');
        QString path;
        for (qsizetype i = 0; i < texts.size(); ++i)
        {
            qsizetype backslashes = 0; // right before this place
            for (const auto letter : texts[i])
            {
                if (letter == slash)
                    path += QString(backslashes + 1, backslash);
                path += letter;
                backslashes = letter == backslash ? backslashes + 1 : 0;
            }
            if (i + 1 < texts.size())
                path += QString(backslashes, backslash) + slash;
        }
        return path;
    }

    QStringList splitPath(const QString &path)
    {
        QStringList texts;
        QString text;
        qsizetype backslashes = 0; // right before this place
        for (const auto letter : path)
        {
            const bool is_slash = letter == QLatin1Char('/');
            if (is_slash)
                text.chop(backslashes - backslashes / 2); // two stand for one, and the odd one belongs to the slash
            if (is_slash && backslashes % 2 == 0)
                texts.append(std::exchange(text, {}));
            else
                text += letter;
            backslashes = letter == QLatin1Char('\\') ? backslashes + 1 : 0;
        }
        texts.append(text);
        return texts;
    }

    QString withoutMnemonic(const QString &text)
    {
        QString shown;
        for (qsizetype i = 0; i < text.size(); ++i)
        {
            if (text[i] == QLatin1Char('\t'))
                break; // the shortcut follows
            if (text[i] == QLatin1Char('&') && ++i >= text.size())
                break;
            shown += text[i];
        }
        return shown;
    }

    /* ------------------------------------ Find -------------------------------- */

    bool hasItems(const QObject *object)
    {
        auto *any = const_cast<QObject *>(object);
        return viewOf(any) || tabBarOf(any) || isMenu(any) || qobject_cast<QComboBox *>(any);
    }

    Target find(QObject *object, const QString &path, const QVariant &column)
    {
        if (auto *view = viewOf(object))
            return findInView(view, path, column);
        if (!hasItems(object))
            return noItems(object);

        // The others have one column.
        bool ok = false;
        if (column.isValid() && (column.toDouble(&ok) != 0 || !ok))
            return problem(
                Problem::NoSuchColumn,
                QStringLiteral("%1 has no columns.")
                    .arg(QString::fromLatin1(object->metaObject()->className())));
        if (isMenu(object))
            return findInMenu(object, path);

        const auto texts = splitPath(path);
        if (texts.size() != 1)
            return noSuchItem(path);
        if (auto *combo = qobject_cast<QComboBox *>(object))
        {
            const auto rows = rowsThat(combo->model(), combo->rootModelIndex(), [&](int row)
            {
                const auto text = comboText(combo, row);
                return !text.isNull() && text == texts[0];
            });
            const auto target = oneOf(rows, path);
            return target ? comboTarget(combo, target.row) : target;
        }
        auto *bar = tabBarOf(object);
        return oneOf(
            rowsWithText(bar->count(), texts[0], [bar](int tab) { return tabText(bar, tab); }),
            path);
    }

    Target at(QObject *object, const QString &parent, int row, int column)
    {
        if (auto *view = viewOf(object))
        {
            auto *model = view->model();
            if (!model)
                return noSuchPlace(parent, row, column);
            // Without a parent the row is meant that `list` has at this number. That is not the top of the model in a view
            // that shows a part of it.
            const auto above = parent.isEmpty() ? view->rootIndex() : indexOfParent(model, parent);
            if (!above.isValid() && !parent.isEmpty())
                return noSuchPlace(parent, row, column);
            const auto index = childAt(model, above, row, column);
            return index.isValid() ? found(index) : noSuchPlace(parent, row, column);
        }
        if (isMenu(object))
        {
            QList<QAction *> way;
            if (menuAt(object, parent, way))
            {
                const auto actions =
                    actionsOf(way.isEmpty() ? object : way.last()->menu<QMenu *>());
                if (row >= 0 && row < actions.size() && column == 0)
                {
                    auto target = foundRow(row);
                    target.parent = parent;
                    target.actions = way << actions[row];
                    return target;
                }
            }
            return noSuchPlace(parent, row, column);
        }
        if (auto *combo = qobject_cast<QComboBox *>(object))
            return parent.isEmpty() && column == 0 &&
                           childAt(combo->model(), combo->rootModelIndex(), row, 0).isValid()
                       ? comboTarget(combo, row)
                       : noSuchPlace(parent, row, column);
        if (auto *bar = tabBarOf(object))
            return parent.isEmpty() && row >= 0 && row < bar->count() && column == 0
                       ? foundRow(row)
                       : noSuchPlace(parent, row, column);
        return noItems(object);
    }

    /* ----------------------------------- Record ------------------------------- */

    std::optional<QString> uniquePath(QObject *object, const QModelIndex &index)
    {
        auto *view = viewOf(object);
        if (!view || !index.isValid() || index.model() != view->model())
            return std::nullopt;
        for (auto at = index; at.isValid() && at != view->rootIndex(); at = at.parent())
        {
            if (index.model()->rowCount(at.parent()) > kMostRowsToCompare ||
                rowText(view, at).isEmpty())
                return std::nullopt;
        }
        const auto path = joinPath(textsOf(view, index));
        const auto target = findInView(view, path, {});
        if (!target || target.index.siblingAtColumn(0) != index.siblingAtColumn(0))
            return std::nullopt;
        return path;
    }

    std::optional<QString> uniquePath(QObject *object, int row)
    {
        if (auto *view = viewOf(object))
        {
            if (!view->model())
                return std::nullopt;
            const auto root = view->rootIndex();
            return uniquePath(object, view->model()->index(row, firstColumn(view, root), root));
        }

        QString text;
        if (auto *combo = qobject_cast<QComboBox *>(object))
            text = row >= 0 && row < combo->count() ? comboText(combo, row) : QString{};
        else if (auto *bar = tabBarOf(object))
            text = row >= 0 && row < bar->count() ? tabText(bar, row) : QString{};
        else if (isMenu(object))
            {
            const auto actions = actionsOf(object);
            text = row >= 0 && row < actions.size() ? actionText(actions[row]) : QString{};
        }
        if (text.isEmpty())
            return std::nullopt;
        const auto path = joinPath({text});
        const auto target = find(object, path);
        return target && target.row == row ? std::optional(path) : std::nullopt;
    }

    QVariant columnName(QObject *object, int column)
    {
        auto *view = viewOf(object);
        if (!view || !view->model())
            return column;
        const auto header = headerOf(view, view->rootIndex());
        const auto text = header.value(column);
        // Without a header of its own a model numbers the columns, from 1.
        const bool says_more = !text.isEmpty() && text != QString::number(column + 1);
        return says_more && header.count(text) == 1 ? QVariant(text) : QVariant(column);
    }

    /* ------------------------------------ Look -------------------------------- */

    Item describe(QObject *object, const Target &target)
    {
        if (!target)
            return {};
        if (auto *view = viewOf(object))
            return describeCell(object, view, target.index, joinPath(textsOf(view, target.index)), seenRows(view));
        if (auto *combo = qobject_cast<QComboBox *>(object))
            return describeEntry(combo, target.row);
        if (auto *bar = tabBarOf(object))
            return describeTab(object, bar, target.row);
        if (!target.actions.isEmpty())
            return describeAction(object, target.actions, target.row, target.parent);
        return {};
    }

    Page list(QObject *object, const QString &parent, int firstRow, int rows, bool below)
    {
        if (auto *view = viewOf(object))
            return listView(object, view, parent, firstRow, rows, below);
        if (isMenu(object))
            return listMenu(object, parent, firstRow, rows, below);
        if (!hasItems(object))
            return pageProblem(noItems(object));
        if (!parent.isEmpty())
            return pageProblem(noSuchItem(parent));

        Page page;
        page.columnCount = 1;
        if (auto *combo = qobject_cast<QComboBox *>(object))
        {
            const Rows wanted(firstRow, rows);
            countRows(combo->model(), combo->rootModelIndex(), wanted, page);
            for (int row = wanted.first; row < wanted.endAmong(page.rowCount); ++row)
                if (!isSeparator(combo, row))
                    page.items.append(describeEntry(combo, row));
            return page;
        }
        auto *bar = tabBarOf(object);
        page.rowCount = bar->count();
        const Rows wanted(firstRow, rows);
        for (int tab = wanted.first; tab < wanted.endAmong(page.rowCount); ++tab)
            if (bar->isTabVisible(tab))
                page.items.append(describeTab(object, bar, tab));
        return page;
    }

} // namespace specter::items
