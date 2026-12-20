/* ----------------------------------- Local -------------------------------- */
#include "specter/record/translator.h"

#include "specter/record/hidden_fields.h"
#include "specter/record/replay_tools.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractItemView>
#include <QApplication>
#include <QElapsedTimer>
#include <QHeaderView>
#include <QItemDelegate>
#include <QItemSelectionModel>
#include <QMouseEvent>
#include <QPersistentModelIndex>
#include <QScrollBar>
#include <QStyle>
#include <QStyledItemDelegate>
#include <QTableView>
#include <QTreeView>
/* --------------------------------- Standard ------------------------------- */
#include <typeinfo>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        QVariant persistent(const QModelIndex &i) { return QVariant::fromValue(QPersistentModelIndex(i)); }

        QModelIndex indexOf(const QVariant &v)
        {
            return QModelIndex(v.value<QPersistentModelIndex>());
        }

        bool isExpanded(const QAbstractItemView *view, const QModelIndex &i)
        {
            auto *tree = qobject_cast<const QTreeView *>(view);
            return tree && i.isValid() && tree->isExpanded(i);
        }

        Action expandedAction(const QAbstractItemView *view, const QModelIndex &i, const QVariantMap &args)
        {
            return makeAction(isExpanded(view, i) ? actions::ExpandItem : actions::CollapseItem, args);
        }

        // The state of one item that a gesture on it can change, and where it is now: the gesture may sort the view
        // or rename the item.
        void captureItem(QVariantMap &pre, const QAbstractItemView *view, const QModelIndex &i)
        {
            pre["item"] = persistent(i);
            if (i.isValid())
                pre["args"] = itemArgs(view, i);
            pre["check"] = i.data(Qt::CheckStateRole);
            pre["expanded"] = isExpanded(view, i);
            pre["selected"] = i.isValid() && view->selectionModel()
                              && view->selectionModel()->isSelected(i);
        }

        // Keys that belong to using an item view: moving around, typing a search,
        // expanding, toggling. Delete, Esc, application shortcuts do not.
        bool isItemKey(const Gesture &g)
        {
            switch (g.key)
            {
            case Qt::Key_Plus:
            case Qt::Key_Minus:
            case Qt::Key_Asterisk:
            case Qt::Key_Tab:
            case Qt::Key_Backtab:
            case Qt::Key_Select:
                return true;
            default:
                return isNavigationKey(g.key) || isPrintableKey(g);
            }
        }

        class HeaderTranslator
        {
        public:
            static Outcome begin(Gesture &g, QHeaderView *header)
            {
                if (g.kind != Gesture::Kind::Mouse)
                    return Outcome::proceed();
                const int section = header->logicalIndexAt(g.receiverPos);
                g.pre["section"] = section;
                if (section >= 0)
                {
                    g.pre["visual"] = header->visualIndex(section);
                    const int held = heldAt(header, g.receiverPos);
                    g.pre["held"] = held;
                    g.pre["size"] = held >= 0 ? header->sectionSize(held) : 0;
                }
                return Outcome::proceed();
            }

            static Outcome end(Gesture &g, QHeaderView *header, QEvent *closing)
            {
                if (g.kind != Gesture::Kind::Mouse || !closing
                    || closing->type() != QEvent::MouseButtonRelease || g.button != Qt::LeftButton)
                    return Outcome::unhandled();
                auto *e = static_cast<QMouseEvent *>(closing);
                g.pre["release"] = header->logicalIndexAt(
                    header->viewport()->mapFromGlobal(e->globalPosition().toPoint()));
                return Outcome::deferred();
            }

            static std::optional<QList<Action>> resolve(Gesture &g, QHeaderView *header)
            {
                const int section = g.pre.value("section", -1).toInt();
                if (section < 0)
                    return std::nullopt;
                QVariantMap args{{"orientation", header->orientation() == Qt::Horizontal ? "horizontal" : "vertical"},
                                 {"section", section}};
                // The edge is only there to change the size, and a click on it is nothing.
                if (const int held = g.pre.value("held").toInt(); held >= 0)
                {
                    const int size = header->sectionSize(held);
                    if (size == g.pre.value("size").toInt())
                        return QList<Action>{};
                    args.insert({{"section", held}, {"size", size}});
                    return QList<Action>{makeAction(actions::ResizeSection, std::move(args))};
                }
                if (const int place = header->visualIndex(section); place != g.pre.value("visual").toInt())
                {
                    args["to"] = place;
                    return QList<Action>{makeAction(actions::MoveSection, std::move(args))};
                }
                if (section != g.pre.value("release", -2).toInt() || !header->sectionsClickable())
                    return std::nullopt;
                if (const QString held = replay::modifiersName(g.modifiers); !held.isEmpty())
                    args["modifiers"] = held;
                // Of a double click the first one came before, as a step of its own.
                return QList<Action>{
                    makeAction(g.doubleClick ? actions::DoubleClickHeader : actions::ClickHeader, std::move(args))};
            }

        private:
            // The section whose end a press there takes hold of, as QHeaderView decides it; -1: none.
            static int heldAt(const QHeaderView *header, const QPoint &pos)
            {
                const bool across = header->orientation() == Qt::Horizontal;
                const int at = across ? pos.x() : pos.y();
                const int section = header->logicalIndexAt(at);
                const int start = header->sectionViewportPosition(section);
                const int grip = header->style()->pixelMetric(QStyle::PM_HeaderGripMargin, nullptr, header);
                bool before = at < start + grip;
                bool after = at > start + header->sectionSize(section) - grip;
                if (across && header->isRightToLeft())
                    std::swap(before, after);
                if (!before)
                    return after ? section : -1;
                for (int visual = header->visualIndex(section) - 1; visual >= 0; --visual)
                    if (const int left = header->logicalIndex(visual); !header->isSectionHidden(left))
                        return left;
                return -1;
            }
        };

        // Selection, check boxes, expansion, double clicks, cell editing and header
        // clicks. The item is located from the position of the press, before the
        // application can change the model.
        class ItemViewTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *) override
            {
                if (auto *header = qobject_cast<QHeaderView *>(g.owner))
                    return HeaderTranslator::begin(g, header);
                auto *view = qobject_cast<QAbstractItemView *>(g.owner);
                if (!view)
                    return Outcome::proceed();

                g.pre["editing"] = isEditing(view);
                trackIfEditing(view, g.secret);
                g.pre["current"] = persistent(view->currentIndex());
                g.pre["scrolled"] = scrolledBy(view);
                g.pre["shows"] = g.kind == Gesture::Kind::Key && shouldShow(g, view);
                if (g.kind == Gesture::Kind::Mouse)
                {
                    const bool editor = isInEditor(view, g.receiver);
                    g.pre["editor"] = editor;
                    const QPoint pos = view->viewport()->mapFrom(view, g.pos);
                    if (!editor && view->viewport()->rect().contains(pos))
                    {
                        const QModelIndex item = view->indexAt(pos);
                        captureItem(g.pre, view, item);
                        if (item.isValid() && mayHaveButtons(view->itemDelegateForIndex(item)))
                            g.pre["place"] = pos - view->visualRect(item).topLeft();
                    }
                }
                else
                {
                    captureItem(g.pre, view, view->currentIndex());
                }
                return Outcome::proceed();
            }

            Outcome end(Gesture &g, QEvent *closing) override
            {
                if (auto *header = qobject_cast<QHeaderView *>(g.owner))
                    return HeaderTranslator::end(g, header, closing);
                switch (g.kind)
                {
                case Gesture::Kind::Mouse:
                    if (g.pre.value("editor").toBool())
                        return Outcome::ready(); // clicks inside a cell editor
                    if (g.button == Qt::RightButton)
                        return rightClick(g, qobject_cast<QAbstractItemView *>(g.owner));
                    if (g.button != Qt::LeftButton || !indexOf(g.pre.value("item")).isValid())
                        return Outcome::unhandled();
                    if (auto *view = qobject_cast<QAbstractItemView *>(g.owner);
                        view && closing && closing->type() == QEvent::MouseButtonRelease)
                        g.pre["released"] = persistent(view->indexAt(view->viewport()->mapFromGlobal(
                            static_cast<QMouseEvent *>(closing)->globalPosition().toPoint())));
                    return Outcome::deferred();
                case Gesture::Kind::Key:
                    return Outcome::deferred();
                case Gesture::Kind::InputMethod:
                    return g.pre.value("editing").toBool() ? Outcome::ready()
                                                           : Outcome::unhandled();
                case Gesture::Kind::Wheel:
                    break;
                }
                return Outcome::unhandled();
            }

            std::optional<QList<Action>> resolve(Gesture &g) override
            {
                if (auto *header = qobject_cast<QHeaderView *>(g.owner))
                    return HeaderTranslator::resolve(g, header);
                auto *view = qobject_cast<QAbstractItemView *>(g.owner);
                if (!view)
                    return std::nullopt;

                QList<Action> out = commitIfClosed(view);
                const bool wasEditing = g.pre.value("editing").toBool();
                trackIfEditing(view, g.secret);
                const auto result = g.kind == Gesture::Kind::Mouse ? resolveMouse(g, view, out)
                                                                   : resolveKey(g, view, out);
                if (result)
                    return *result;
                if (!out.isEmpty() || wasEditing || isEditing(view))
                    return out; // an editor is being used or was committed: not raw input
                return std::nullopt;
            }

            std::function<QList<Action>()> settle(QWidget *nextOwner) override
            {
                bool other = false;
                for (const auto &t : std::as_const(m_tracked))
                    other = other || t.view != nextOwner;
                if (!other)
                    return nullptr;
                return [this, next = QPointer<QWidget>(nextOwner)] {
                    QList<Action> out;
                    for (auto it = m_tracked.begin(); it != m_tracked.end();)
                    {
                        if (it->view && it->view == next)
                            ++it; // that view's own gesture commits it
                        else if (!it->view)
                            it = m_tracked.erase(it);
                        else if (isEditing(it->view))
                            ++it; // still open: tracked until a later gesture
                        else
                        {
                            appendCommit(out, *it);
                            it = m_tracked.erase(it);
                        }
                    }
                    return out;
                };
            }

            void reset() override
            {
                m_tracked.clear();
                m_searched.invalidate();
            }

        private:
            struct Tracked
            {
                QPointer<QAbstractItemView> view;
                QPersistentModelIndex index;
                QVariantMap args; // where it was when the editor opened
                QString before;
                bool secret = false; // the editor hides its text
            };

            // Whether the application paints this cell itself. Then there may be something to click on in it: a button, stars.
            static bool mayHaveButtons(const QAbstractItemDelegate *delegate)
            {
                return delegate && typeid(*delegate) != typeid(QStyledItemDelegate) && typeid(*delegate) != typeid(QItemDelegate);
            }

            static QPoint scrolledBy(const QAbstractItemView *view)
            {
                return {view->horizontalScrollBar()->value(), view->verticalScrollBar()->value()};
            }

            // Whether the view should show something of the key. When nothing changed all the same, the application took the
            // key: it marks the row with the space bar, or has a meaning for a letter. Down in the last row changes nothing
            // either, but nobody needs to know.
            static bool shouldShow(const Gesture &g, const QAbstractItemView *view)
            {
                if (isPrintableKey(g))
                {
                    // A character of AltGr, which no view searches for. And in a tree, plus and minus open and close items.
                    const bool with_alt_gr = (g.modifiers & Qt::ControlModifier) && (g.modifiers & Qt::AltModifier);
                    const bool folds = g.key == Qt::Key_Plus || g.key == Qt::Key_Minus;
                    return !with_alt_gr && !(folds && qobject_cast<const QTreeView *>(view));
                }
                return isNavigationKey(g.key) && goesSomewhere(g, view);
            }

            // Told from the items around the current one. The view itself would know better, but a tree that is asked where
            // the key leads opens the item.
            static bool goesSomewhere(const Gesture &g, const QAbstractItemView *view)
            {
                const QModelIndex at = view->currentIndex();
                if (!at.isValid())
                    return view->model() && view->model()->rowCount(view->rootIndex()) > 0;
                const bool up = g.key == Qt::Key_Up || g.key == Qt::Key_PageUp;
                const bool down = g.key == Qt::Key_Down || g.key == Qt::Key_PageDown;
                if (const auto *tree = qobject_cast<const QTreeView *>(view))
                {
                    if (up || g.key == Qt::Key_Home)
                        return tree->indexAbove(at).isValid();
                    if (down || g.key == Qt::Key_End)
                        return tree->indexBelow(at).isValid();
                    return g.key == Qt::Key_Left ? at.parent() != view->rootIndex()
                                                 : tree->isExpanded(at) && view->model()->hasChildren(at);
                }
                const int last = view->model()->rowCount(view->rootIndex()) - 1;
                if (up || down)
                    return up ? at.row() > 0 : at.row() < last;
                if (!qobject_cast<const QTableView *>(view))
                    return g.key == Qt::Key_Home  ? at.row() > 0
                           : g.key == Qt::Key_End ? at.row() < last
                                                  : true; // a list has nothing to do for Left and Right
                const auto first = view->isRightToLeft() ? Qt::Key_Right : Qt::Key_Left;
                return g.key == Qt::Key_Home || g.key == first
                           ? at.column() > 0
                           : at.column() < view->model()->columnCount(view->rootIndex()) - 1;
            }

            // The letters of one search come quickly, and the next one may well fit the item that the last one found.
            bool isSearching(const QAbstractItemView *view) const
            {
                return m_searched.isValid() && m_searchedIn == view
                       && m_searched.elapsed() < QApplication::keyboardInputInterval();
            }

            void noteSearch(const Gesture &g, const QAbstractItemView *view)
            {
                if (!isPrintableKey(g))
                    return;
                m_searched.start();
                m_searchedIn = view;
            }

            // Its editor may hold other widgets: the field of a spin box, the list of a combo box.
            static bool isInEditor(const QAbstractItemView *view, const QWidget *widget)
            {
                for (const auto *w = widget; w && w != view->viewport(); w = w->parentWidget())
                    if (w->parentWidget() == view->viewport())
                        return isCellEditor(view, w);
                return widget != view->viewport() && !view->isAncestorOf(widget);
            }

            // `secret`: what is typed now goes into an editor that hides it.
            void trackIfEditing(QAbstractItemView *view, bool secret)
            {
                if (!isEditing(view))
                    return;
                const QModelIndex current = view->currentIndex();
                secret = secret || hidesText(view->indexWidget(current));
                for (auto &t : m_tracked)
                    if (t.view == view)
                    {
                        t.secret = t.secret || secret;
                        return;
                    }
                if (current.isValid())
                    m_tracked.append({view, QPersistentModelIndex(current), itemArgs(view, current),
                                      current.data(Qt::EditRole).toString(), secret});
            }

            static void appendCommit(QList<Action> &out, const Tracked &t)
            {
                const QModelIndex index(t.index);
                if (!t.view || !index.isValid())
                    return;
                const QString text = index.data(Qt::EditRole).toString();
                if (text == t.before)
                    return;
                auto args = t.args;
                args.insert(textArgs(text, t.secret));
                out << makeAction(actions::EditItem, std::move(args), t.view);
            }

            // An editor of `view` closed since it was tracked: its commit is an action. The next one may be open already,
            // as Tab and a click on another cell do it in one go.
            QList<Action> commitIfClosed(QAbstractItemView *view)
            {
                QList<Action> out;
                const bool editing = isEditing(view);
                for (auto it = m_tracked.begin(); it != m_tracked.end();)
                {
                    const bool open = editing && QModelIndex(it->index) == view->currentIndex();
                    if (it->view == view && !open)
                    {
                        appendCommit(out, *it);
                        it = m_tracked.erase(it);
                    }
                    else
                        ++it;
                }
                return out;
            }

            // A right click selects the item it is on (the press does, before the context
            // menu that may depend on the selection opens). The menu itself is recorded as
            // openContextMenu. Nothing is recorded when the item was already selected: that
            // keeps a multi-selection, and replaying selectItem would collapse it.
            static Outcome rightClick(const Gesture &g, const QAbstractItemView *view)
            {
                const QModelIndex item = indexOf(g.pre.value("item"));
                if (!view || !item.isValid() || !view->selectionModel()
                    || !view->selectionModel()->isSelected(item))
                    return Outcome::unhandled();
                if (g.pre.value("selected").toBool())
                    return Outcome::ready();
                return Outcome::ready({selected(g.pre.value("args").toMap(),
                                                g.modifiers & (Qt::ControlModifier | Qt::ShiftModifier))});
            }

            // `mode` only where it is not the plain "select"; `extend` is what older servers know.
            static Action selected(QVariantMap args, bool extend, const char *mode = nullptr)
            {
                args["extend"] = extend;
                if (mode)
                    args["mode"] = QString::fromLatin1(mode);
                return makeAction(actions::SelectItem, std::move(args));
            }

            static std::optional<QList<Action>> resolveMouse(
                Gesture &g, QAbstractItemView *view, QList<Action> &out)
            {
                const QModelIndex item = indexOf(g.pre.value("item"));
                if (!item.isValid())
                    return std::nullopt;
                const auto args = g.pre.value("args").toMap();
                auto there = args;
                if (g.pre.contains("place"))
                    there.insert({{"x", g.pre.value("place").toPoint().x()}, {"y", g.pre.value("place").toPoint().y()}});

                const QVariant check = item.data(Qt::CheckStateRole);
                if ((item.flags() & Qt::ItemIsUserCheckable) && check.isValid()
                    && check != g.pre.value("check"))
                {
                    auto a = args;
                    a["checked"] = check.toInt() == Qt::Checked;
                    out << makeAction(actions::CheckItem, std::move(a));
                    return out;
                }
                const bool expandedChanged =
                    isExpanded(view, item) != g.pre.value("expanded").toBool();
                if (expandedChanged)
                    out << expandedAction(view, item, args);
                if (g.doubleClick)
                {
                    out << makeAction(actions::DoubleClickItem, there);
                    return out;
                }
                if (expandedChanged)
                    return out;
                return resolveSelection(g, view, item, there, out);
            }

            static std::optional<QList<Action>> resolveSelection(
                const Gesture &g, const QAbstractItemView *view, const QModelIndex &item, const QVariantMap &args,
                QList<Action> &out)
            {
                const auto *selection = view->selectionModel();
                const bool before = g.pre.value("selected").toBool();
                const bool after = selection && selection->isSelected(item);
                if (!after && !before && view->currentIndex() != item)
                {
                    // Drawn to another item, where there is one selected at a time.
                    const QModelIndex released = indexOf(g.pre.value("released"));
                    if (!released.isValid() || view->currentIndex() != released)
                        return std::nullopt;
                    out << selected(itemArgs(view, released), false);
                    return out;
                }

                const bool ctrl = g.modifiers & Qt::ControlModifier;
                const bool shift = g.modifiers & Qt::ShiftModifier;
                const auto mode = view->selectionMode();
                const bool ranges =
                    mode == QAbstractItemView::ExtendedSelection || mode == QAbstractItemView::ContiguousSelection;
                if (shift && ranges)
                {
                    if (ctrl)
                        return std::nullopt; // one more range: no action has that, so the click itself
                    out << selected(args, true, "range");
                    return out;
                }
                if (before && !after && (ctrl || mode == QAbstractItemView::MultiSelection))
                {
                    out << selected(args, true, "toggle");
                    return out;
                }
                if (ctrl && mode == QAbstractItemView::ExtendedSelection)
                    out << selected(args, true, "toggle");
                else
                    out << selected(args, ctrl || shift);
                // Drawn over several items.
                if (const QModelIndex released = indexOf(g.pre.value("released"));
                    ranges && !ctrl && released.isValid() && released != item && after
                    && selection->isSelected(released) && view->currentIndex() == released)
                    out << selected(itemArgs(view, released), true, "range");
                return out;
            }

            std::optional<QList<Action>> resolveKey(Gesture &g, QAbstractItemView *view, QList<Action> &out)
            {
                if (g.pre.value("editing").toBool())
                    return out; // typing in a cell editor: recorded when it commits
                // The current item also moves as a side effect of what the application
                // does for a key (Delete removing a row): only the keys of using the
                // view are an action.
                if (!isItemKey(g))
                    return std::nullopt;
                // Opens everything below the item: expandItem opens one level.
                if (g.key == Qt::Key_Asterisk && qobject_cast<QTreeView *>(view))
                    return std::nullopt;

                const QModelIndex before = indexOf(g.pre.value("item"));
                const auto args = g.pre.value("args").toMap();
                if (before.isValid())
                {
                    const QVariant check = before.data(Qt::CheckStateRole);
                    if ((before.flags() & Qt::ItemIsUserCheckable) && check.isValid()
                        && check != g.pre.value("check"))
                    {
                        auto a = args;
                        a["checked"] = check.toInt() == Qt::Checked;
                        out << makeAction(actions::CheckItem, std::move(a));
                        return out;
                    }
                    if (isExpanded(view, before) != g.pre.value("expanded").toBool())
                    {
                        out << expandedAction(view, before, args);
                        return out;
                    }
                }
                const QModelIndex now = view->currentIndex();
                const auto *selection = view->selectionModel();
                if (now.isValid() && now != indexOf(g.pre.value("current")))
                {
                    // With Ctrl it only moves, and selects nothing: that is what the key does, and no action.
                    if ((g.modifiers & Qt::ControlModifier) && selection && !selection->isSelected(now))
                        return std::nullopt;
                    const bool shift = g.modifiers & Qt::ShiftModifier;
                    const bool range = shift && view->selectionMode() != QAbstractItemView::SingleSelection
                                       && view->selectionMode() != QAbstractItemView::NoSelection;
                    out << selected(itemArgs(view, now), shift, range ? "range" : nullptr);
                    noteSearch(g, view);
                    return out;
                }
                if (before.isValid() && selection
                    && selection->isSelected(before) != g.pre.value("selected").toBool())
                {
                    out << selected(args, true, "toggle"); // the space bar
                    return out;
                }
                if (isPrintableKey(g) && isSearching(view))
                {
                    noteSearch(g, view);
                    return out;
                }
                if (g.pre.value("shows").toBool() && !isEditing(view) && scrolledBy(view) == g.pre.value("scrolled").toPoint())
                    return std::nullopt;
                return out; // it had nowhere to go: still not raw input
            }

            QList<Tracked> m_tracked;
            QElapsedTimer m_searched; // since the last letter of a search that found something
            QPointer<const QAbstractItemView> m_searchedIn;
        };
    } // namespace

    void registerItemViewTranslators(TranslatorRegistry &registry)
    {
        registry.add("QAbstractItemView", std::make_unique<ItemViewTranslator>());
    }

} // namespace specter
