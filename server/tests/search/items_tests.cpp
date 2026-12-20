/* ----------------------------------- Local -------------------------------- */
#include "specter/search/items.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QtTest>
#include <QtWidgets>
/* -------------------------------------------------------------------------- */

using namespace specter;
using items::Check;
using items::Problem;

namespace
{

    // Rows that arrive ten at a time, as from a data base.
    class LazyModel : public QAbstractListModel
    {
    public:
        int rowCount(const QModelIndex &parent = {}) const override
        {
            return parent.isValid() ? 0 : m_loaded;
        }
        QVariant data(const QModelIndex &index, int role) const override
        {
            return role == Qt::DisplayRole ? QVariant(QString("row %1").arg(index.row()))
                                           : QVariant{};
        }
        bool canFetchMore(const QModelIndex &) const override { return m_loaded < 95; }
        void fetchMore(const QModelIndex &) override
        {
            const int more = qMin(10, 95 - m_loaded);
            beginInsertRows({}, m_loaded, m_loaded + more - 1);
            m_loaded += more;
            endInsertRows();
        }

    private:
        int m_loaded = 10;
    };

    // The same for a tree: every row has three children, which are only there after somebody asked for them.
    class LazyTree : public QStandardItemModel
    {
    public:
        LazyTree()
        {
            for (int row = 0; row < 2; ++row)
                appendRow(new QStandardItem(QString("top %1").arg(row)));
        }
        bool hasChildren(const QModelIndex &parent) const override { return !parent.parent().isValid(); }
        bool canFetchMore(const QModelIndex &parent) const override
        {
            return parent.isValid() && hasChildren(parent) && rowCount(parent) < 3;
        }
        void fetchMore(const QModelIndex &parent) override
        {
            itemFromIndex(parent)->appendRow(new QStandardItem(QString("child %1").arg(rowCount(parent))));
        }
    };

    // Below every row is another one, as when records point at each other.
    class Endless : public QAbstractItemModel
    {
    public:
        int rowCount(const QModelIndex & = {}) const override { return 1; }
        int columnCount(const QModelIndex & = {}) const override { return 1; }
        QVariant data(const QModelIndex &, int role) const override
        {
            return role == Qt::DisplayRole ? QVariant("next") : QVariant{};
        }
        QModelIndex index(int row, int column, const QModelIndex &parent = {}) const override
        {
            return createIndex(row, column, quintptr(parent.isValid() ? parent.internalId() + 1 : 1));
        }
        QModelIndex parent(const QModelIndex &index) const override
        {
            return index.internalId() <= 1 ? QModelIndex{} : createIndex(0, 0, quintptr(index.internalId() - 1));
        }
    };

    QStringList texts(const items::Page &page)
    {
        QStringList found;
        for (const auto &item : page.items)
            found << item.text;
        return found;
    }

    QStringList paths(const items::Page &page)
    {
        QStringList found;
        for (const auto &item : page.items)
            found << item.path;
        return found;
    }

} // namespace

class ItemsTests : public QObject
{
    Q_OBJECT

private:
    std::unique_ptr<QTableWidget> table()
    {
        auto table = std::make_unique<QTableWidget>(3, 3);
        table->setHorizontalHeaderLabels({"Name", "Age", "Since"});
        const QStringList names{"Alice", "Bob", "Carol"};
        for (int row = 0; row < 3; ++row)
        {
            table->setItem(row, 0, new QTableWidgetItem(names[row]));
            auto *age = new QTableWidgetItem;
            age->setData(Qt::DisplayRole, 1000 + row);
            table->setItem(row, 1, age);
            auto *since = new QTableWidgetItem;
            since->setData(Qt::DisplayRole, QDate(2024, 1, 2 + row));
            table->setItem(row, 2, since);
        }
        return table;
    }

    std::unique_ptr<QTreeWidget> tree()
    {
        auto tree = std::make_unique<QTreeWidget>();
        tree->setHeaderLabels({"What", "Colour"});
        auto *fruit = new QTreeWidgetItem(tree.get(), {"Fruit", ""});
        new QTreeWidgetItem(fruit, {"Apple", "red"});
        new QTreeWidgetItem(fruit, {"Pear", "green"});
        auto *mixed = new QTreeWidgetItem(tree.get(), {"Red/Green", ""});
        new QTreeWidgetItem(mixed, {"Apple", "both"});
        new QTreeWidgetItem(mixed, {"Twin", "1"});
        new QTreeWidgetItem(mixed, {"Twin", "2"});
        fruit->setCheckState(0, Qt::PartiallyChecked);
        return tree;
    }

private slots:
    /* ----------------------------------- texts -------------------------------- */
    void path_slashInText()
    {
        const QStringList texts{"Red/Green", "a\\b", ""};
        QCOMPARE(items::joinPath(texts), QString("Red\\/Green/a\\b/"));
        QCOMPARE(items::splitPath(items::joinPath(texts)), texts);
    }

    void path_backslashes_data()
    {
        QTest::addColumn<QStringList>("texts");
        QTest::addColumn<QString>("path");
        QTest::newRow("at the end") << QStringList{"C:\\", "Users"} << R"(C:\\/Users)";
        QTest::newRow("at the end of the last") << QStringList{"Drives", "C:\\"} << R"(Drives/C:\)";
        QTest::newRow("in the middle") << QStringList{"a\\b", "c\\\\d"} << R"(a\b/c\\d)";
        QTest::newRow("before a slash of the text") << QStringList{"a\\/b"} << R"(a\\\/b)";
        QTest::newRow("two at the end") << QStringList{"\\\\", "x"} << R"(\\\\/x)";
        QTest::newRow("nothing at the top") << QStringList{"", "Child"} << "/Child";
        QTest::newRow("nothing at all") << QStringList{"", "", ""} << "//";
    }

    void path_backslashes()
    {
        QFETCH(QStringList, texts);
        QFETCH(QString, path);
        QCOMPARE(items::joinPath(texts), path);
        QCOMPARE(items::splitPath(path), texts);
    }

    void withoutMnemonic()
    {
        QCOMPARE(items::withoutMnemonic("&Open\tCtrl+O"), QString("Open"));
        QCOMPARE(items::withoutMnemonic("Fish && &Chips"), QString("Fish & Chips"));
        QCOMPARE(items::withoutMnemonic("end&"), QString("end"));
    }

    /* ----------------------------------- table -------------------------------- */
    void table_findsRowByFirstColumn_cellByColumn()
    {
        const auto t = table();
        auto found = items::find(t.get(), "Bob");
        QVERIFY2(found, qPrintable(found.message));
        QCOMPARE(found.index, t->model()->index(1, 0));

        for (const QVariant &column : {QVariant("Age"), QVariant(1), QVariant(1.0)})
        {
            found = items::find(t.get(), "Bob", column);
            QVERIFY2(found, qPrintable(found.message));
            QCOMPARE(found.row, 1);
            QCOMPARE(found.column, 1);
            QCOMPARE(found.parent, QString());
        }
    }

    void table_cellByItsOwnText_whenNoRowIsCalledSo()
    {
        const auto t = table();
        t->setLocale(QLocale(QLocale::English, QLocale::UnitedStates));
        QCOMPARE(items::find(t.get(), "1,001", "Age").index, t->model()->index(1, 1)); // as it is shown
        QCOMPARE(items::find(t.get(), "1001", "Age").index, t->model()->index(1, 1));  // as it is
        QCOMPARE(items::find(t.get(), "1001").problem, Problem::NoSuchItem);
    }

    void table_hiddenFirstColumnDoesNotName()
    {
        const auto t = table();
        t->setColumnHidden(0, true);
        QCOMPARE(items::find(t.get(), "1001").index, t->model()->index(1, 1));
    }

    void table_hiddenRowIsNotThere()
    {
        const auto t = table();
        t->setRowHidden(1, true);
        QCOMPARE(items::find(t.get(), "Bob").problem, Problem::NoSuchItem);
        const auto page = items::list(t.get());
        QCOMPARE(page.rowCount, 3);
        QCOMPARE(page.items.size(), 6);
    }

    void problems_sayWhatIsWrong()
    {
        const auto t = table();
        t->item(2, 0)->setText("Bob");
        auto found = items::find(t.get(), "Bob");
        QCOMPARE(found.problem, Problem::Ambiguous);
        QCOMPARE(found.message, QString("Several items are called 'Bob'."));
        QVERIFY(!found);

        found = items::find(t.get(), "Nobody");
        QCOMPARE(found.problem, Problem::NoSuchItem);
        QCOMPARE(found.message, QString("There is no item 'Nobody'."));
        QVERIFY(items::find(t.get(), "km/h").message.contains("\\/"));

        found = items::find(t.get(), "Alice", "Size");
        QCOMPARE(found.problem, Problem::NoSuchColumn);
        QCOMPARE(found.message, QString("There is no column 'Size'. There are: Name, Age, Since."));
        QCOMPARE(items::find(t.get(), "Alice", 3).problem, Problem::NoSuchColumn);
        QCOMPARE(items::find(t.get(), "Alice", 0.5).problem, Problem::NoSuchColumn);

        QLabel label;
        found = items::find(&label, "x");
        QCOMPARE(found.problem, Problem::NoItems);
        QCOMPARE(found.message, QString("QLabel has no items."));
        QVERIFY(!items::hasItems(&label));
        QVERIFY(!items::hasItems(t->horizontalHeader()));
        QVERIFY(!items::hasItems(nullptr));
        QCOMPARE(items::find(nullptr, "x").problem, Problem::NoItems);
    }

    void table_twoColumnsWithTheSameHeader()
    {
        const auto t = table();
        t->setHorizontalHeaderLabels({"Name", "Value", "Value"});
        const auto found = items::find(t.get(), "Bob", "Value");
        QCOMPARE(found.problem, Problem::Ambiguous);
        QCOMPARE(found.message, QString("Several columns are called 'Value'. Say which by its number: 1, 2."));
        QCOMPARE(items::find(t.get(), "Bob", 2).column, 2);
        QCOMPARE(items::find(t.get(), "Bob", "Name").column, 0);
    }

    void table_list()
    {
        const auto t = table();
        t->setCurrentCell(1, 0);
        t->item(0, 0)->setCheckState(Qt::Checked);
        t->item(2, 0)->setFlags(Qt::NoItemFlags);
        t->resize(600, 300);
        t->show();
        QVERIFY(QTest::qWaitForWindowExposed(t.get()));

        const auto page = items::list(t.get());
        QCOMPARE(page.problem, Problem::None);
        QCOMPARE(page.rowCount, 3);
        QCOMPARE(page.columnCount, 3);
        QCOMPARE(page.columns, (QStringList{"Name", "Age", "Since"}));
        QCOMPARE(page.items.size(), 9);

        const auto &alice = page.items[0];
        QCOMPARE(alice.text, QString("Alice"));
        QCOMPARE(alice.check, Check::Checked);
        QVERIFY(!alice.value.isValid());
        QVERIFY(alice.enabled && !alice.selected && !alice.current);
        const auto &age = page.items[4];
        QCOMPARE(age.row, 1);
        QCOMPARE(age.column, 1);
        QCOMPARE(age.path, QString("Bob")); // it names the row
        QCOMPARE(age.value, QVariant(1001));
        QCOMPARE(age.check, Check::None);
        QCOMPARE(page.items[5].value, QVariant(QDate(2024, 1, 3)));
        QVERIFY(page.items[3].selected && page.items[3].current);
        QVERIFY(!page.items[6].enabled);

        // A click in the middle of the bounds hits the item, also in the coordinates of the view.
        QVERIFY(age.bounds);
        const auto inViewport = t->viewport()->mapFrom(t.get(), age.bounds->center());
        QCOMPARE(t->indexAt(inViewport), t->model()->index(1, 1));
        QVERIFY(age.bounds->top() > 0); // below the header
    }

    void table_boundsOnlyOfWhatIsSeen()
    {
        QTableWidget t(200, 1);
        for (int row = 0; row < 200; ++row)
            t.setItem(row, 0, new QTableWidgetItem(QString::number(row)));
        t.resize(200, 200);
        QVERIFY(!items::list(&t).items[0].bounds); // not shown yet
        t.show();
        QVERIFY(QTest::qWaitForWindowExposed(&t));
        const auto page = items::list(&t);
        QVERIFY(page.items[0].bounds);
        QVERIFY(!page.items[199].bounds);
        for (const auto &item : page.items)
            QVERIFY(!item.bounds || t.rect().contains(*item.bounds));
    }

    void table_pages()
    {
        QTableWidget t(2500, 1);
        for (int row = 0; row < 2500; ++row)
            t.setItem(row, 0, new QTableWidgetItem(QString::number(row)));
        QCOMPARE(items::list(&t).items.size(), items::kRowsAtOnce);
        QCOMPARE(items::list(&t, {}, 2000).items.size(), 500);
        QCOMPARE(items::list(&t, {}, 2000).items[0].text, QString("2000"));
        QCOMPARE(texts(items::list(&t, {}, 3, 2)), (QStringList{"3", "4"}));
        QCOMPARE(items::list(&t, {}, 0, 5000).items.size(), items::kRowsAtOnce);
        QVERIFY(items::list(&t, {}, 9999).items.isEmpty());
        QCOMPARE(items::list(&t, {}, -5, 1).items.size(), 1);
        QCOMPARE(items::list(&t, {}, 2147483647, 1000).items.size(), 0);
    }

    /* ------------------------------------ tree --------------------------------- */
    void tree_find()
    {
        const auto t = tree();
        auto found = items::find(t.get(), "Fruit/Apple");
        QVERIFY2(found, qPrintable(found.message));
        QCOMPARE(found.parent, QString("0:0"));
        QCOMPARE(found.row, 0);
        QCOMPARE(t->itemFromIndex(found.index)->text(1), QString("red"));
        QCOMPARE(items::find(t.get(), "Red\\/Green/Apple", "Colour").index.data().toString(),
                 QString("both"));
        QCOMPARE(items::find(t.get(), "Red\\/Green/Twin").problem, Problem::Ambiguous);
        QCOMPARE(items::find(t.get(), "Apple").problem, Problem::NoSuchItem);
        QCOMPARE(items::find(t.get(), "").problem, Problem::NoSuchItem);
    }

    void tree_list()
    {
        const auto t = tree();
        t->topLevelItem(1)->setExpanded(true);
        auto page = items::list(t.get());
        QCOMPARE(page.items.size(), 4);
        QCOMPARE(page.items[0].children, 2);
        QCOMPARE(page.items[0].check, Check::Partially);
        QVERIFY(!page.items[0].expanded);
        QVERIFY(page.items[2].expanded);

        page = items::list(t.get(), "0:0");
        QCOMPARE(page.rowCount, 2);
        QCOMPARE(texts(page), (QStringList{"Apple", "red", "Pear", "green"}));
        QCOMPARE(page.items[2].path, QString("Fruit/Pear"));
        QCOMPARE(page.items[2].parent, QString("0:0"));

        page = items::list(t.get(), {}, 0, 0, true);
        QCOMPARE(page.rowCount, 2);
        QStringList first;
        for (const auto &item : page.items)
            if (item.column == 0)
                first << item.path;
        QCOMPARE(first, (QStringList{"Fruit", "Fruit/Apple", "Fruit/Pear", "Red\\/Green",
                                     "Red\\/Green/Apple", "Red\\/Green/Twin", "Red\\/Green/Twin"}));
        QCOMPARE(items::list(t.get(), "7:0").problem, Problem::NoSuchItem);
        QCOMPARE(items::list(t.get(), "rubbish").problem, Problem::NoSuchItem);
    }

    // The items below a row always come whole, so the client can go on with the next row.
    void tree_list_below_endsAfterAWholeRow()
    {
        QTreeWidget t;
        for (int row = 0; row < 5; ++row)
        {
            auto *top = new QTreeWidgetItem(&t, {QString("top %1").arg(row)});
            for (int child = 0; child < 400; ++child)
                new QTreeWidgetItem(top, {QString::number(child)});
        }
        const auto page = items::list(&t, {}, 0, 0, true);
        QCOMPARE(page.items.size(), 3 * 401);
        QCOMPARE(items::list(&t, {}, 3, 0, true).items.size(), 2 * 401);
    }

    void tree_belowARowThatIsCalledNothing()
    {
        QTreeWidget t;
        auto *nameless = new QTreeWidgetItem(&t, {""});
        auto *child = new QTreeWidgetItem(nameless, {"Child"});
        new QTreeWidgetItem(child, {"Grandchild"});
        auto *drive = new QTreeWidgetItem(&t, {"C:\\"});
        new QTreeWidgetItem(drive, {"Users"});
        const auto page = items::list(&t, {}, 0, 0, true);
        QCOMPARE(paths(page), (QStringList{"", "/Child", "/Child/Grandchild", "C:\\", "C:\\\\/Users"}));
        for (const auto &item : page.items)
        {
            const auto found = items::find(&t, item.path);
            QVERIFY2(found, qPrintable(found.message));
            QCOMPARE(items::describe(&t, found).text, item.text);
            QCOMPARE(items::describe(&t, found).path, item.path);
        }
        QCOMPARE(paths(items::list(&t, "0:0/0:0")), QStringList{"/Child/Grandchild"});
    }

    void tree_withoutAnEnd()
    {
        Endless model;
        QTreeView view;
        view.setModel(&model);
        const auto page = items::list(&view, {}, 0, 0, true);
        QVERIFY(page.items.size() >= 50);
        QVERIFY(page.items.size() <= 200);
        QVERIFY(page.more);
    }

    // The same as Qt says, but also in the last of many rows without counting through all of them.
    void tree_boundsOnlyOfWhatIsSeen_data()
    {
        QTest::addColumn<Qt::LayoutDirection>("direction");
        QTest::newRow("left to right") << Qt::LeftToRight;
        QTest::newRow("right to left") << Qt::RightToLeft;
    }

    void tree_boundsOnlyOfWhatIsSeen()
    {
        QTreeWidget t;
        t.setColumnCount(2);
        for (int row = 0; row < 300; ++row)
        {
            auto *top = new QTreeWidgetItem(&t, {QString("top %1").arg(row), "x"});
            new QTreeWidgetItem(top, {"child", "y"});
            top->setExpanded(row % 2);
        }
        QFETCH(Qt::LayoutDirection, direction);
        t.setLayoutDirection(direction);
        t.resize(300, 250);
        t.show();
        QVERIFY(QTest::qWaitForWindowExposed(&t));
        for (const int scrolled : {0, 1, 200, t.verticalScrollBar()->maximum()})
        {
            t.verticalScrollBar()->setValue(scrolled);
            int seen = 0;
            for (const auto &item : items::list(&t, {}, 0, 0, true).items)
            {
                const auto target = items::at(&t, item.parent, item.row, item.column);
                const auto rect = t.visualRect(target.index) & t.viewport()->rect();
                QCOMPARE(item.bounds.has_value(), !rect.isEmpty());
                QCOMPARE(items::describe(&t, target).bounds, item.bounds);
                if (!item.bounds)
                    continue;
                ++seen;
                QCOMPARE(t.indexAt(t.viewport()->mapFrom(&t, item.bounds->center())), target.index);
            }
            QVERIFY(seen > 5);
        }
    }

    void tree_farRowsAreAsQuickAsTheFirst()
    {
        QStandardItemModel model;
        for (int row = 0; row < 60000; ++row)
            model.appendRow({new QStandardItem(QString::number(row)), new QStandardItem("x"), new QStandardItem("y")});
        QTreeView view;
        view.setModel(&model);
        view.resize(400, 300);
        view.show();
        QVERIFY(QTest::qWaitForWindowExposed(&view));

        const auto time = [&view](int first)
        {
            QElapsedTimer timer;
            timer.start();
            const auto page = items::list(&view, {}, first, 500);
            return page.items.size() == 1500 ? timer.nsecsElapsed() : -1;
        };
        time(0); // whatever is made only once
        const auto near = time(0);
        const auto far = time(59000);
        QVERIFY(near > 0 && far > 0);
        QVERIFY2(far < 10 * near + 20'000'000, qPrintable(QString("%1 ns, %2 ns").arg(near).arg(far)));
    }

    // `at` leads to what `list` gave, and a view that shows a part of its model starts there.
    void view_withRootIndex()
    {
        QStandardItemModel model;
        auto *fruit = new QStandardItem("Fruit");
        fruit->appendRow(new QStandardItem("Apple"));
        model.appendRow(new QStandardItem("Vegetables"));
        model.appendRow(fruit);
        QListView view;
        view.setModel(&model);
        view.setRootIndex(fruit->index());
        const auto page = items::list(&view);
        QCOMPARE(page.rowCount, 1);
        QCOMPARE(page.items[0].path, QString("Apple"));
        QCOMPARE(page.items[0].parent, QString("1:0"));
        QCOMPARE(items::find(&view, "Apple").index, fruit->child(0)->index());
        QCOMPARE(items::at(&view, page.items[0].parent, 0).index, fruit->child(0)->index());
        QCOMPARE(items::at(&view, {}, 0).index, fruit->child(0)->index()); // what the user sees in the first row
        QCOMPARE(items::at(&view, {}, 1).problem, Problem::NoSuchItem);
        QCOMPARE(items::uniquePath(&view, 0), std::optional<QString>("Apple"));
    }

    void view_loadsMoreUntilItIsThere()
    {
        LazyModel model;
        QListView view;
        view.setModel(&model);
        const int before = model.rowCount();
        QCOMPARE(items::find(&view, QString("row %1").arg(before + 21)).row, before + 21);
        QVERIFY(model.rowCount() < 95);
        QCOMPARE(items::find(&view, "row 95").problem, Problem::NoSuchItem);
        QCOMPARE(model.rowCount(), 95);
    }

    // Page by page, as clients read them: on and on while there are rows behind the last one.
    void view_thatLoadsBitByBit_isListedToItsEnd()
    {
        LazyModel model;
        QListView view;
        view.setModel(&model);
        QStringList all;
        for (;;)
        {
            const auto page = items::list(&view, {}, int(all.size()), 20);
            all += texts(page);
            QCOMPARE(page.more, model.canFetchMore({}));
            if (all.size() >= page.rowCount)
                break;
            QVERIFY2(page.items.size() == 20, "a page has all the rows that were asked for");
            QVERIFY(model.rowCount() <= all.size() + 11); // and no more are loaded than that takes
        }
        QCOMPARE(all.size(), 95);
        QCOMPARE(all.last(), QString("row 94"));
        QVERIFY(!items::list(&view).more);
    }

    void view_thatLoadsBitByBit_hasTheRowWithThisNumber()
    {
        LazyModel model;
        QListView view;
        view.setModel(&model);
        const auto found = items::at(&view, {}, 42);
        QVERIFY2(found, qPrintable(found.message));
        QCOMPARE(found.index.data().toString(), QString("row 42"));
        QVERIFY(model.rowCount() < 95);
        QCOMPARE(items::at(&view, {}, 95).problem, Problem::NoSuchItem);
    }

    void tree_thatLoadsBitByBit()
    {
        LazyTree model;
        QTreeView view;
        view.setModel(&model);
        QCOMPARE(texts(items::list(&view, "1:0")), (QStringList{"child 0", "child 1", "child 2"}));
        QCOMPARE(items::at(&view, "0:0", 2).index.data().toString(), QString("child 2"));

        LazyTree other;
        view.setModel(&other);
        QCOMPARE(texts(items::list(&view, {}, 0, 0, true)),
                 (QStringList{"top 0", "child 0", "child 1", "child 2", "top 1", "child 0", "child 1", "child 2"}));
    }

    void comboBox_thatLoadsBitByBit()
    {
        LazyModel model;
        QComboBox combo;
        combo.setModel(&model);
        QCOMPARE(items::find(&combo, "row 60").row, 60);
        QVERIFY(model.rowCount() < 95);
        QCOMPARE(items::at(&combo, {}, 80).index.data().toString(), QString("row 80"));
        QCOMPARE(items::list(&combo).items.size(), 95);
        QCOMPARE(items::find(&combo, "row 95").problem, Problem::NoSuchItem);

        LazyModel other;
        combo.setModel(&other);
        const auto page = items::list(&combo, {}, 20, 5);
        QCOMPARE(texts(page), (QStringList{"row 20", "row 21", "row 22", "row 23", "row 24"}));
        QVERIFY(page.rowCount > 25);
        QVERIFY(page.more);
    }

    void viewport_isItsView()
    {
        const auto t = table();
        QVERIFY(items::hasItems(t->viewport()));
        QCOMPARE(items::find(t->viewport(), "Bob").row, 1);
    }

    /* ----------------------------- combo box, tabs, menu ------------------------ */
    void comboBox()
    {
        QComboBox combo;
        combo.addItems({"red", "km/h"});
        combo.insertSeparator(1);
        combo.addItem("red");
        combo.setCurrentIndex(2);
        QCOMPARE(items::find(&combo, "km\\/h").row, 2);
        QVERIFY(items::find(&combo, "km\\/h").index.isValid());
        QCOMPARE(items::find(&combo, "red").problem, Problem::Ambiguous);
        QCOMPARE(items::find(&combo, "km/h").problem, Problem::NoSuchItem);
        QCOMPARE(items::find(&combo, "km\\/h", "Name").problem, Problem::NoSuchColumn);
        const auto page = items::list(&combo);
        QCOMPARE(page.rowCount, 4);
        QCOMPARE(paths(page), (QStringList{"red", "km\\/h", "red"}));
        QVERIFY(page.items[1].current && page.items[1].selected);
        QCOMPARE(page.items[1].row, 2);
        QCOMPARE(items::uniquePath(&combo, 2), std::optional<QString>("km\\/h"));
        QVERIFY(!items::uniquePath(&combo, 0)); // two are called so
        QVERIFY(!items::uniquePath(&combo, 99));
        QCOMPARE(items::at(&combo, {}, 4).problem, Problem::NoSuchItem);
    }

    void tabs()
    {
        QTabWidget tabs;
        for (const auto &text : {"&General", "Fish && Chips", "Hidden"})
            tabs.addTab(new QWidget, text);
        tabs.setTabVisible(2, false);
        tabs.setTabEnabled(1, false);
        tabs.resize(400, 200);
        tabs.show();
        QVERIFY(QTest::qWaitForWindowExposed(&tabs));
        QCOMPARE(items::find(&tabs, "General").row, 0);
        QCOMPARE(items::find(tabs.tabBar(), "Fish & Chips").row, 1);
        QCOMPARE(items::find(&tabs, "Hidden").problem, Problem::NoSuchItem);
        const auto page = items::list(&tabs);
        QCOMPARE(texts(page), (QStringList{"General", "Fish & Chips"}));
        QVERIFY(page.items[0].current);
        QVERIFY(!page.items[1].enabled);
        QVERIFY(page.items[1].bounds);
        QCOMPARE(tabs.tabBar()->tabAt(
                     tabs.tabBar()->mapFrom(&tabs, page.items[1].bounds->center())),
                 1);
    }

    void menu()
    {
        QMainWindow window;
        auto *file = window.menuBar()->addMenu("&File");
        file->addAction("&Open…\tCtrl+O");
        file->addSeparator();
        auto *gone = file->addAction("Gone");
        gone->setVisible(false);
        auto *more = file->addMenu("&Export");
        auto *pdf = more->addAction("PDF");
        pdf->setCheckable(true);
        pdf->setChecked(true);
        window.menuBar()->addMenu("&Help");
        window.resize(300, 200);
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));

        const auto found = items::find(window.menuBar(), "File/Export/PDF");
        QVERIFY2(found, qPrintable(found.message));
        QCOMPARE(found.actions, (QList<QAction *>{file->menuAction(), more->menuAction(), pdf}));
        QCOMPARE(found.parent, QString("0:0/3:0"));
        QCOMPARE(found.row, 0);
        QCOMPARE(items::at(window.menuBar(), found.parent, 0).actions, found.actions);
        QCOMPARE(items::find(file, "Export/PDF").actions.last(), pdf);
        QCOMPARE(items::find(file, "Gone").problem, Problem::NoSuchItem);
        QCOMPARE(items::find(file, "Open…").row, 0);
        QCOMPARE(items::find(file, "Open…/PDF").problem, Problem::NoSuchItem);

        auto page = items::list(window.menuBar());
        QCOMPARE(texts(page), (QStringList{"File", "Help"}));
        QCOMPARE(page.items[0].children, 4);
        QVERIFY(page.items[0].bounds);
        QCOMPARE(window.menuBar()->actionAt(page.items[1].bounds->center())->text(), QString("&Help"));
        page = items::list(window.menuBar(), {}, 0, 0, true);
        QCOMPARE(paths(page), (QStringList{"File", "File/Open…", "File/Export", "File/Export/PDF", "Help"}));
        QCOMPARE(page.items[3].check, Check::Checked);
        QCOMPARE(page.items[3].parent, QString("0:0/3:0"));
        QCOMPARE(items::list(window.menuBar(), "0:0/3:0").items.size(), 1);
        QCOMPARE(items::uniquePath(file, 3), std::optional<QString>("Export"));
        QVERIFY(!items::uniquePath(file, 2));
        QVERIFY(!items::uniquePath(file, 77));
    }

    /* ----------------------------------- record ---------------------------------- */
    void uniquePath_leadsBackOrIsNotGiven()
    {
        const auto t = tree();
        auto *model = t->model();
        const auto fruit = model->index(0, 0);
        const auto mixed = model->index(1, 0);
        QCOMPARE(items::uniquePath(t.get(), model->index(1, 1, fruit)),
                 std::optional<QString>("Fruit/Pear"));
        QCOMPARE(items::uniquePath(t.get(), model->index(0, 0, mixed)),
                 std::optional<QString>("Red\\/Green/Apple"));
        QVERIFY(!items::uniquePath(t.get(), model->index(1, 0, mixed))); // Twin
        QVERIFY(!items::uniquePath(t.get(), QModelIndex{}));
        t->topLevelItem(0)->setText(0, "");
        QVERIFY(!items::uniquePath(t.get(), model->index(0, 0)));
    }

    void columnName()
    {
        const auto t = table();
        QCOMPARE(items::columnName(t.get(), 1), QVariant("Age"));
        t->setHorizontalHeaderLabels({"Name", "Age", "Age"});
        QCOMPARE(items::columnName(t.get(), 1), QVariant(1));
        QTableWidget plain(1, 3);
        QCOMPARE(items::columnName(&plain, 2), QVariant(2));
        QComboBox combo;
        QCOMPARE(items::columnName(&combo, 0), QVariant(0));
    }

    void describe_isWhatListSays()
    {
        const auto t = tree();
        const auto found = items::find(t.get(), "Fruit/Pear", "Colour");
        const auto item = items::describe(t.get(), found);
        QCOMPARE(item.text, QString("green"));
        QCOMPARE(item.path, QString("Fruit/Pear"));
        QCOMPARE(item.column, 1);
        // and back again
        QCOMPARE(items::find(t.get(), item.path, item.column).index, found.index);
    }
};

int main(int argc, char **argv)
{
    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM"))
        qputenv("QT_QPA_PLATFORM", "offscreen");
    QApplication app(argc, argv);
    ItemsTests tests;
    return QTest::qExec(&tests, argc, argv);
}

#include "items_tests.moc"
