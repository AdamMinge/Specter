/* ----------------------------------- Local -------------------------------- */
#include "specter/input/window.h"
#include "specter/record/replay_tools.h"
#include "specter/search/items.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractItemView>
#include <QApplication>
#include <QHeaderView>
#include <QItemSelectionModel>
#include <QListView>
#include <QMetaProperty>
#include <QMouseEvent>
#include <QPersistentModelIndex>
#include <QPointer>
#include <QStyle>
#include <QStyledItemDelegate>
#include <QTableView>
#include <QTreeView>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Protected functions of Qt's classes are reached through a member pointer: well defined, unlike a cast to a
        // derived type.
        struct ViewAccess : QAbstractItemView
        {
            static auto initOption() { return &ViewAccess::initViewItemOption; }
            static auto command() { return &ViewAccess::selectionCommand; }
        };
        struct DelegateAccess : QStyledItemDelegate
        {
            static auto initOption() { return &DelegateAccess::initStyleOption; }
        };

        /* ------------------------------------ places -------------------------------- */

        // Where the check box of an item is, as QStyledItemDelegate finds out whether a click hits it.
        QRect checkBoxOf(const QAbstractItemView *view, const QModelIndex &index)
        {
            const auto *delegate = qobject_cast<const QStyledItemDelegate *>(view->itemDelegateForIndex(index));
            if (!delegate || !index.data(Qt::CheckStateRole).isValid())
                return {};
            QStyleOptionViewItem option;
            (view->*ViewAccess::initOption())(&option);
            option.rect = view->visualRect(index);
            (delegate->*DelegateAccess::initOption())(&option, index);
            const auto *style = option.widget ? option.widget->style() : QApplication::style();
            return style->subElementRect(QStyle::SE_ItemViewItemCheckIndicator, &option, option.widget);
        }

        // `column` as a number or as the text of its header; -1 when there is no such header.
        int columnFrom(const QAbstractItemView *view, const QVariant &column)
        {
            if (column.typeId() == QMetaType::QString && view->model())
                for (int i = 0; i < view->model()->columnCount(view->rootIndex()); ++i)
                    if (view->model()->headerData(i, Qt::Horizontal).toString() == column.toString())
                        return i;
            bool isNumber = false;
            const int number = column.toInt(&isNumber);
            return isNumber || !column.isValid() ? number : -1;
        }

        bool isHidden(const QAbstractItemView *view, const QModelIndex &index)
        {
            if (const auto *table = qobject_cast<const QTableView *>(view))
                return table->isRowHidden(index.row()) || table->isColumnHidden(index.column());
            if (const auto *tree = qobject_cast<const QTreeView *>(view))
                return tree->isRowHidden(index.row(), index.parent()) || tree->isColumnHidden(index.column());
            if (const auto *list = qobject_cast<const QListView *>(view))
                return list->isRowHidden(index.row());
            return false;
        }

        // Where to click on an item: at `x` and `y` in its cell when `args` have them and it can be reached there.
        std::optional<QPoint> placeOf(const QAbstractItemView *view, const QModelIndex &index, const QVariantMap &args)
        {
            if (args.contains("x") && args.contains("y"))
            {
                const QPoint at = view->visualRect(index).topLeft() + QPoint(args.value("x").toInt(), args.value("y").toInt());
                if (view->viewport()->rect().contains(at) && view->indexAt(at) == index && !view->viewport()->childAt(at))
                    return at;
            }
            return replay::pointOf(view, index);
        }

        bool clickItem(QAbstractItemView *view, const QModelIndex &index, const QVariantMap &args,
                       Qt::KeyboardModifiers modifiers)
        {
            const auto point = placeOf(view, index, args);
            return point && replay::click(view->viewport(), *point, Qt::LeftButton, modifiers);
        }

        /* ---------------------------------- selection ------------------------------- */

        // For an item that has no point to click on: a widget covers its cell.
        void selectInModel(QAbstractItemView *view, const QPersistentModelIndex &index, Qt::KeyboardModifiers modifiers)
        {
            QPointer<QAbstractItemView> guard(view);
            input::focus(view);
            if (!guard)
                return;
            const QMouseEvent press(QEvent::MouseButtonPress, QPointF(), QPointF(), Qt::LeftButton, Qt::LeftButton,
                                    modifiers);
            const auto command = (view->*ViewAccess::command())(index, &press);
            const QModelIndex from = view->currentIndex();
            if ((modifiers & Qt::ShiftModifier) && from.isValid() && from.parent() == index.parent())
            {
                const QItemSelection range(
                    from.sibling(qMin(from.row(), index.row()), qMin(from.column(), index.column())),
                    from.sibling(qMax(from.row(), index.row()), qMax(from.column(), index.column())));
                view->selectionModel()->select(range, command);
                if (guard)
                    view->selectionModel()->setCurrentIndex(index, QItemSelectionModel::NoUpdate);
            }
            else
                view->selectionModel()->setCurrentIndex(index, command);
            if (guard && index.isValid())
                Q_EMIT view->pressed(index);
            if (guard && index.isValid())
                Q_EMIT view->clicked(index);
        }

        ReplayOutcome select(QAbstractItemView *view, const QPersistentModelIndex &index, const QVariantMap &args)
        {
            auto *selection = view->selectionModel();
            if (!selection)
                return ReplayOutcome::fail(QStringLiteral("view has no selection model"));

            Qt::KeyboardModifiers modifiers;
            const QString mode = args.value("mode").toString();
            if (mode == QLatin1String("toggle"))
                // Where every click toggles, Ctrl adds nothing.
                modifiers = Qt::ControlModifier;
            else if (mode == QLatin1String("range"))
                modifiers = Qt::ShiftModifier;
            else if (!mode.isEmpty() && mode != QLatin1String("select"))
                return ReplayOutcome::fail(
                    QStringLiteral("unknown mode '%1': there are select, toggle and range").arg(mode));
            else
            {
                const bool extend = args.value("extend").toBool(); // of recordings without `mode`
                const bool multi = view->selectionMode() == QAbstractItemView::MultiSelection;
                if ((extend || multi) && selection->isSelected(index))
                {
                    // Selected it is, and a click would take it back.
                    input::focus(view);
                    selection->setCurrentIndex(index, QItemSelectionModel::NoUpdate);
                    return ReplayOutcome::ok();
                }
                if (extend)
                    modifiers = Qt::ControlModifier;
            }

            QPointer<QAbstractItemView> guard(view);
            if (!clickItem(view, index, args, modifiers) && guard)
                selectInModel(view, index, modifiers);
            return ReplayOutcome::ok();
        }

        /* ------------------------------------ editing ------------------------------- */

        // Enters `text` in the editor of a cell. False when it is none that takes a text.
        bool enterInEditor(QWidget *editor, const QString &text, QString &why)
        {
            if (input::isTextField(editor) && !qobject_cast<QComboBox *>(editor))
            {
                why = input::replaceText(editor, text);
                return true;
            }
            // Spin boxes, dates, lists: the property that Qt's delegates use, too.
            const auto property = editor->metaObject()->userProperty();
            QVariant value(text);
            if (!property.isWritable() || !value.convert(property.metaType()) || !property.write(editor, value))
                return false;
            return property.read(editor) == value;
        }

        // The value for the model in the type that the cell has now: 77, not "77".
        QVariant inTypeOf(const QVariant &current, const QString &text)
        {
            QVariant value(text);
            if (current.isValid() && value.canConvert(current.metaType()) && value.convert(current.metaType()))
                return value;
            return text;
        }

        ReplayOutcome edit(QAbstractItemView *view, const QPersistentModelIndex &index, const QString &text)
        {
            if (!(index.flags() & Qt::ItemIsEditable))
                return ReplayOutcome::fail(QStringLiteral("item cannot be edited"));
            QPointer<QAbstractItemView> guard(view);
            QPointer<QWidget> editor = view->indexWidget(index); // a double click before this one opened it
            if (!editor)
            {
                input::focus(view);
                if (guard && view->currentIndex() != index)
                    view->setCurrentIndex(index);
                if (guard && index.isValid())
                    view->edit(index);
                editor = guard && index.isValid() ? view->indexWidget(index) : nullptr;
            }
            if (!guard || !index.isValid())
                return ReplayOutcome::fail(QStringLiteral("the item is gone"));

            const QString before = index.data(Qt::EditRole).toString();
            if (QPointer<QAbstractItemDelegate> delegate = view->itemDelegateForIndex(index); editor && delegate)
            {
                QString why;
                const bool entered = enterInEditor(editor, text, why) && why.isEmpty();
                // What the delegate does for Return, without its way through the event loop.
                if (entered && editor && delegate)
                    Q_EMIT delegate->commitData(editor);
                if (editor && delegate)
                    Q_EMIT delegate->closeEditor(editor, QAbstractItemDelegate::NoHint);
                if (!why.isEmpty())
                    return ReplayOutcome::fail(why);
            }
            if (!guard || !index.isValid()) // a filter may have taken the row away
                return ReplayOutcome::ok();
            const QVariant now = index.data(Qt::EditRole);
            if (now.toString() == text || now.toString() != before)
                return ReplayOutcome::ok();
            if (!view->model()->setData(index, inTypeOf(now, text), Qt::EditRole))
                return ReplayOutcome::fail(QStringLiteral("model rejected setData (edit)"));
            return ReplayOutcome::ok();
        }

        ReplayOutcome check(QAbstractItemView *view, const QPersistentModelIndex &index, bool want)
        {
            if (!(index.flags() & Qt::ItemIsUserCheckable))
                return ReplayOutcome::fail(QStringLiteral("item cannot be checked"));
            const auto isReached = [&] {
                return (index.data(Qt::CheckStateRole).toInt() == Qt::Checked) == want
                       && index.data(Qt::CheckStateRole).toInt() != Qt::PartiallyChecked;
            };
            QPointer<QAbstractItemView> guard(view);
            // An item with three states may need two clicks.
            for (int i = 0; i < 2 && guard && index.isValid() && !isReached(); ++i)
            {
                const QPoint box = checkBoxOf(view, index).center();
                if (view->viewport()->childAt(box) || view->indexAt(box) != index
                    || !replay::click(view->viewport(), box))
                    break;
            }
            if (!guard || !index.isValid() || isReached())
                return ReplayOutcome::ok();
            if (!view->model()->setData(index, want ? Qt::Checked : Qt::Unchecked, Qt::CheckStateRole))
                return ReplayOutcome::fail(QStringLiteral("model rejected setData (check state)"));
            return ReplayOutcome::ok();
        }

        /* ------------------------------------ header -------------------------------- */

        class HeaderReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                auto *header = qobject_cast<QHeaderView *>(widget);
                const bool twice = action == actions::DoubleClickHeader;
                const bool resizes = action == actions::ResizeSection;
                if (action != actions::ClickHeader && !twice && !resizes && action != actions::MoveSection)
                    return ReplayOutcome::unsupported();
                const auto modifiers = replay::modifiersFrom(args.value("modifiers").toString());
                const int section = args.value("section").toInt();
                if (section < 0 || section >= header->count())
                    return ReplayOutcome::fail(QStringLiteral("header section out of range"));
                if (header->isSectionHidden(section))
                    return ReplayOutcome::fail(QStringLiteral("header section is hidden"));
                if (resizes)
                    return resize(header, section, args.value("size").toInt());
                if (action == actions::MoveSection)
                    return move(header, section, args.value("to", -1).toInt());
                if (!header->sectionsClickable())
                    return ReplayOutcome::fail(QStringLiteral("the sections of this header cannot be clicked"));

                const bool across = header->orientation() == Qt::Horizontal;
                QPointer<QHeaderView> guard(header);
                // The table scrolls, its header follows.
                if (auto *view = qobject_cast<QAbstractItemView *>(header->parentWidget());
                    view && view->model() && !isInView(header, section))
                {
                    const auto cell = across ? view->model()->index(0, section, view->rootIndex())
                                             : view->model()->index(section, 0, view->rootIndex());
                    if (cell.isValid())
                        view->scrollTo(cell);
                }
                if (guard && isInView(header, section))
                {
                    const QPoint at = middleOf(header, section);
                    if (twice ? replay::doubleClick(header->viewport(), at, modifiers)
                              : replay::click(header->viewport(), at, Qt::LeftButton, modifiers))
                        return ReplayOutcome::ok();
                }
                // No row to scroll to. A click presses first (a table selects the column then) and sorts at last.
                if (guard)
                    Q_EMIT header->sectionPressed(section);
                if (guard)
                    Q_EMIT header->sectionClicked(section);
                if (guard && header->isSortIndicatorShown())
                {
                    const bool again = header->sortIndicatorSection() == section;
                    header->setSortIndicator(section, again && header->sortIndicatorOrder() == Qt::AscendingOrder
                                                          ? Qt::DescendingOrder
                                                          : Qt::AscendingOrder);
                }
                if (guard && twice)
                    Q_EMIT header->sectionDoubleClicked(section);
                return ReplayOutcome::ok();
            }

        private:
            static ReplayOutcome outside(int value, int from, int to)
            {
                return ReplayOutcome::fail(QStringLiteral("%1 is not within %2 and %3").arg(value).arg(from).arg(to));
            }

            static ReplayOutcome resize(QHeaderView *header, int section, int size)
            {
                if (header->sectionResizeMode(section) != QHeaderView::Interactive)
                    return ReplayOutcome::fail(QStringLiteral("the size of this header section is not for the user to change"));
                if (size < header->minimumSectionSize() || size > header->maximumSectionSize())
                    return outside(size, header->minimumSectionSize(), header->maximumSectionSize());
                header->resizeSection(section, size);
                return ReplayOutcome::ok();
            }

            static ReplayOutcome move(QHeaderView *header, int section, int to)
            {
                if (!header->sectionsMovable())
                    return ReplayOutcome::fail(QStringLiteral("the sections of this header cannot be moved"));
                if (to < 0 || to >= header->count())
                    return outside(to, 0, header->count() - 1);
                QPointer<QHeaderView> guard(header);
                if (header->sectionsClickable()) // the press that takes hold of it selects the column
                    Q_EMIT header->sectionPressed(section);
                if (guard)
                    header->moveSection(header->visualIndex(section), to);
                return ReplayOutcome::ok();
            }

            static QPoint middleOf(const QHeaderView *header, int section)
            {
                const int along = header->sectionViewportPosition(section) + header->sectionSize(section) / 2;
                return header->orientation() == Qt::Horizontal ? QPoint(along, header->viewport()->height() / 2)
                                                               : QPoint(header->viewport()->width() / 2, along);
            }

            static bool isInView(const QHeaderView *header, int section)
            {
                const QPoint at = middleOf(header, section);
                return header->viewport()->rect().contains(at) && header->logicalIndexAt(at) == section;
            }
        };

        /* ------------------------------------- views -------------------------------- */

        class ItemViewReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                auto *view = qobject_cast<QAbstractItemView *>(widget);
                const QString item = args.value("item").toString();
                if (action == actions::OpenContextMenu && item.isEmpty())
                    return openMenuAt(view, {args.value("x").toInt(), args.value("y").toInt()});
                if (!isItemAction(action))
                    return ReplayOutcome::unsupported();

                const int column = item.isEmpty() ? columnFrom(view, args.value("column")) : 0;
                if (column < 0)
                    return ReplayOutcome::fail(
                        QStringLiteral("There is no column '%1'.").arg(args.value("column").toString()));
                const auto target = item.isEmpty() ? items::at(view, args.value("parent").toString(),
                                                               replay::rowFrom(args), column)
                                                   : items::find(view, item, args.value("column"));
                if (!target)
                    return ReplayOutcome::fail(target.message);
                const QPersistentModelIndex index(target.index);
                if (!(index.flags() & Qt::ItemIsEnabled) && action != actions::OpenContextMenu)
                    return ReplayOutcome::fail(QStringLiteral("item is disabled"));
                if (isHidden(view, index))
                    return ReplayOutcome::fail(QStringLiteral("item is hidden"));

                if (action == actions::ExpandItem || action == actions::CollapseItem)
                    return expand(view, index, action == actions::ExpandItem);
                view->scrollTo(index); // a tree opens what it lies in
                if (action == actions::OpenContextMenu)
                    return openMenuOf(view, index);
                if (action == actions::SelectItem)
                {
                    m_selected = index;
                    m_selectedAt = replay::performed();
                    return select(view, index, args);
                }
                if (action == actions::EditItem)
                    return edit(view, index, args.value("text").toString());
                if (action == actions::CheckItem)
                    return check(view, index, args.value("checked").toBool());
                return doubleClick(view, index, args);
            }

        private:
            static bool isItemAction(const QString &action)
            {
                return action == actions::SelectItem || action == actions::EditItem || action == actions::CheckItem
                       || action == actions::ExpandItem || action == actions::CollapseItem
                       || action == actions::DoubleClickItem || action == actions::OpenContextMenu;
            }

            // A right click on an item is recorded as selectItem and openContextMenu. When the rows are in another order
            // now, the menu belongs to the item and not to the point.
            ReplayOutcome openMenuAt(QAbstractItemView *view, const QPoint &pos) const
            {
                const auto there = view->indexAt(view->viewport()->mapFrom(view, pos));
                if (const QPersistentModelIndex selected = m_selected;
                    m_selectedAt == replay::performed() - 1 && selected.isValid() && selected.model() == view->model()
                    && view->selectionModel()->isSelected(selected) && there.isValid()
                    && !view->selectionModel()->isSelected(there))
                    return openMenuOf(view, selected);
                replay::openContextMenu(view, pos);
                return ReplayOutcome::ok();
            }

            static ReplayOutcome openMenuOf(QAbstractItemView *view, const QModelIndex &index)
            {
                const QPoint pos = replay::pointOf(view, index).value_or(view->visualRect(index).center());
                replay::openContextMenu(view, view->viewport()->mapTo(view, pos));
                return ReplayOutcome::ok();
            }

            ReplayOutcome expand(QAbstractItemView *view, const QPersistentModelIndex &index, bool want) const
            {
                auto *tree = qobject_cast<QTreeView *>(view);
                if (!tree)
                    return ReplayOutcome::fail(QStringLiteral("not a tree view"));
                QPointer<QTreeView> guard(tree);
                input::focus(tree);
                // While it moves, a tree takes no clicks.
                const bool animated = guard && tree->isAnimated();
                if (guard)
                    tree->setAnimated(false);
                if (guard)
                    tree->setExpanded(index, want);
                if (!guard)
                    return ReplayOutcome::ok();
                tree->setAnimated(animated);
                if (want && index.isValid() && !tree->isExpanded(index))
                    return ReplayOutcome::fail(QStringLiteral("item cannot be expanded: there is nothing below it"));
                m_expanded = index;
                m_expandedAt = replay::performed();
                return ReplayOutcome::ok();
            }

            ReplayOutcome doubleClick(QAbstractItemView *view, const QPersistentModelIndex &index, const QVariantMap &args) const
            {
                QPointer<QAbstractItemView> guard(view);
                // A double click that opens an item is recorded as expandItem and doubleClickItem: the second must not
                // close it again.
                QPointer<QTreeView> tree = qobject_cast<QTreeView *>(view);
                const bool keep = tree && tree->expandsOnDoubleClick() && m_expanded == index
                                  && m_expandedAt == replay::performed() - 1;
                if (keep)
                    tree->setExpandsOnDoubleClick(false);
                const auto point = placeOf(view, index, args);
                const bool reached = point && replay::doubleClick(view->viewport(), *point);
                if (keep && tree)
                    tree->setExpandsOnDoubleClick(true);
                if (reached)
                    return ReplayOutcome::ok();
                if (guard && index.isValid())
                    Q_EMIT view->doubleClicked(index);
                if (guard && index.isValid())
                    Q_EMIT view->activated(index);
                return ReplayOutcome::ok();
            }

            // What was expanded or collapsed, and what was selected last, and when: see replay::performed().
            mutable QPersistentModelIndex m_expanded;
            mutable int m_expandedAt = -1;
            mutable QPersistentModelIndex m_selected;
            mutable int m_selectedAt = -1;
        };
    } // namespace

    std::optional<QPoint> replay::pointOf(const QAbstractItemView *view, const QModelIndex &index)
    {
        const auto *viewport = view->viewport();
        const QRect box = checkBoxOf(view, index);
        return pointIn(view->visualRect(index) & viewport->rect(), [&](const QPoint &pos) {
            return view->indexAt(pos) == index && !box.contains(pos) && !viewport->childAt(pos);
        });
    }

    void registerItemViewReplays(ReplayRegistry &registry)
    {
        registry.add("QAbstractItemView", std::make_unique<ItemViewReplay>());
        registry.add("QHeaderView", std::make_unique<HeaderReplay>());
    }

} // namespace specter
