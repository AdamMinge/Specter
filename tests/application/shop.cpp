// A small shop: the kinds of widgets Specter's round 2 is about, in a real Qt application. No Q_OBJECT, so no moc.
#include <QtWidgets>

class Shop : public QMainWindow {
public:
    Shop() {
        setObjectName("shop");
        setWindowTitle("Shop");
        auto* tabs = new QTabWidget;
        tabs->setObjectName("tabs");
        tabs->addTab(customers(), "Customers");
        tabs->addTab(stock(), "Stock");
        tabs->addTab(basket(), "Basket");
        setCentralWidget(tabs);
        auto* file = menuBar()->addMenu("&File");
        file->setObjectName("fileMenu");
        auto* clear = file->addAction("&Clear all", this, [this] { table->setRowCount(0); say("Cleared"); });
        clear->setObjectName("clearAction");
        auto* more = file->addMenu("&More");
        more->setObjectName("moreMenu");
        more->addAction("&Warn", this, [this] { qWarning("the stock is low"); say("Warned"); })->setObjectName("warnAction");
        more->addAction("&Crash", this, [] { volatile int* p = nullptr; *p = 1; })->setObjectName("crashAction");
        file->addSeparator();
        file->addAction("&Quit", QKeySequence("Ctrl+Q"), qApp, &QApplication::closeAllWindows)->setObjectName("quitAction");
        statusBar()->setObjectName("status");
        state = new QLabel("Ready");
        state->setObjectName("stateLabel");
        statusBar()->addWidget(state);
        resize(820, 560);
    }

private:
    QLineEdit* name{};
    QSpinBox* age{};
    QComboBox* role{};
    QTableWidget* table{};
    QLabel* state{};
    int added = 0;

    void say(const QString& text) { state->setText(text); }

    QWidget* customers() {
        auto* page = new QWidget;
        page->setObjectName("customersPage");
        auto* form = new QFormLayout;
        name = new QLineEdit;
        name->setObjectName("nameEdit");
        age = new QSpinBox;
        age->setObjectName("ageSpin");
        age->setMaximum(130);
        role = new QComboBox;
        role->setObjectName("roleCombo");
        role->addItems({"Guest", "Member", "Staff"});
        auto* news = new QCheckBox("Send the newsletter");
        news->setObjectName("newsCheck");
        auto* password = new QLineEdit;
        password->setObjectName("passwordEdit");
        password->setEchoMode(QLineEdit::Password);
        auto* born = new QDateEdit(QDate(2000, 1, 1));
        born->setObjectName("bornEdit");
        auto* level = new QSlider(Qt::Horizontal);
        level->setObjectName("levelSlider");
        connect(level, &QSlider::valueChanged, this, [this](int v) { say(QString("Level %1").arg(v)); });
        form->addRow("Name", name);
        form->addRow("Age", age);
        form->addRow("Role", role);
        form->addRow("Born", born);
        form->addRow("Password", password);
        form->addRow("Level", level);
        form->addRow(news);
        auto* add = new QPushButton("Add (0)"); // a text with a counter
        add->setObjectName("addButton");
        add->setEnabled(false);
        // it can only be used a moment after there is a name
        connect(name, &QLineEdit::textChanged, this, [add](const QString& t) {
            QTimer::singleShot(400, add, [add, t] { add->setEnabled(!t.isEmpty()); });
        });
        connect(add, &QPushButton::clicked, this, [this, add, news] {
            const int row = table->rowCount();
            table->insertRow(row);
            table->setItem(row, 0, new QTableWidgetItem(name->text()));
            table->setItem(row, 1, new QTableWidgetItem(QString::number(age->value())));
            auto* kind = new QTableWidgetItem(role->currentText());
            kind->setCheckState(news->isChecked() ? Qt::Checked : Qt::Unchecked);
            table->setItem(row, 2, kind);
            add->setText(QString("Add (%1)").arg(++added));
            say("Added " + name->text());
            name->clear();
        });
        auto* remove = new QPushButton("Remove…");
        remove->setObjectName("removeButton");
        connect(remove, &QPushButton::clicked, this, [this] {
            const int row = table->currentRow();
            if (row < 0) { say("Nothing is selected"); return; }
            if (QMessageBox::question(this, "Remove", "Remove " + table->item(row, 0)->text() + "?") == QMessageBox::Yes) {
                say("Removed " + table->item(row, 0)->text());
                table->removeRow(row);
            }
        });
        auto* later = new QPushButton("Offer later");
        later->setObjectName("offerButton");
        connect(later, &QPushButton::clicked, this, [this] { QTimer::singleShot(600, this, [this] {
            auto* box = new QMessageBox(QMessageBox::Information, "Offer", "Everything is cheaper today.", QMessageBox::Ok, this);
            box->setObjectName("offerBox");
            box->setAttribute(Qt::WA_DeleteOnClose);
            box->open();
        }); });
        table = new QTableWidget(0, 3);
        table->setObjectName("customerTable");
        table->setHorizontalHeaderLabels({"Name", "Age", "Role"});
        table->setSortingEnabled(false);
        table->setContextMenuPolicy(Qt::CustomContextMenu);
        connect(table, &QTableWidget::customContextMenuRequested, this, [this](const QPoint& at) {
            QMenu menu;
            menu.setObjectName("rowMenu");
            auto* item = table->itemAt(at);
            menu.addAction("Copy name", this, [this, item] { say("Copied " + (item ? table->item(item->row(), 0)->text() : "nothing")); });
            menu.addAction("Make staff", this, [this, item] { if (item) table->item(item->row(), 2)->setText("Staff"); });
            menu.exec(table->viewport()->mapToGlobal(at));
        });
        connect(table, &QTableWidget::cellDoubleClicked, this, [this](int row, int) { say("Opened " + table->item(row, 0)->text()); });
        auto* buttons = new QHBoxLayout;
        buttons->addWidget(add);
        buttons->addWidget(remove);
        buttons->addWidget(later);
        auto* left = new QVBoxLayout;
        left->addLayout(form);
        left->addLayout(buttons);
        // two buttons that nothing tells apart but their place
        for (int i = 0; i < 2; i++) {
            auto* same = new QPushButton("Help");
            connect(same, &QPushButton::clicked, this, [this, i] { say(QString("Help %1").arg(i + 1)); });
            left->addWidget(same);
        }
        left->addStretch();
        auto* all = new QHBoxLayout(page);
        all->addLayout(left);
        all->addWidget(table, 1);
        return page;
    }

    QWidget* stock() {
        auto* page = new QWidget;
        page->setObjectName("stockPage");
        auto* tree = new QTreeWidget;
        tree->setObjectName("stockTree");
        tree->setHeaderLabels({"Article", "Count"});
        for (const auto& [kind, articles] : std::initializer_list<std::pair<QString, QStringList>>{
                 {"Fruit", {"Apple", "Pear", "Fig/Date"}}, {"Tools", {"Hammer", "Saw"}}}) {
            auto* top = new QTreeWidgetItem(tree, {kind, QString::number(articles.size())});
            for (const auto& a : articles) {
                auto* leaf = new QTreeWidgetItem(top, {a, QString::number(a.size())});
                leaf->setCheckState(0, Qt::Unchecked);
            }
        }
        connect(tree, &QTreeWidget::itemClicked, this, [this](QTreeWidgetItem* i) { say("Chose " + i->text(0)); });
        connect(tree, &QTreeWidget::itemChanged, this, [this](QTreeWidgetItem* i, int) {
            if (state) say((i->checkState(0) == Qt::Checked ? "Checked " : "Unchecked ") + i->text(0));
        });
        auto* big = new QTableView;
        big->setObjectName("bigTable");
        auto* model = new QStandardItemModel(2000, 3, big);
        model->setHorizontalHeaderLabels({"Number", "Article", "Price"});
        for (int r = 0; r < 2000; r++) {
            model->setItem(r, 0, new QStandardItem(QString::number(r)));
            model->setItem(r, 1, new QStandardItem(QString("Article %1").arg(r)));
            model->setItem(r, 2, new QStandardItem(QString::number(r * 1.5)));
        }
        big->setModel(model);
        big->setSelectionBehavior(QAbstractItemView::SelectRows);
        connect(big->selectionModel(), &QItemSelectionModel::currentRowChanged, this,
                [this](const QModelIndex& i) { say(QString("Row %1").arg(i.row())); });
        auto* all = new QHBoxLayout(page);
        all->addWidget(tree);
        all->addWidget(big);
        return page;
    }

    QWidget* basket() {
        auto* page = new QWidget;
        page->setObjectName("basketPage");
        auto* all = new QHBoxLayout(page);
        for (const char* id : {"shelfList", "basketList"}) {
            auto* list = new QListWidget;
            list->setObjectName(id);
            list->setDragDropMode(QAbstractItemView::DragDrop);
            list->setDefaultDropAction(Qt::MoveAction);
            list->setSelectionMode(QAbstractItemView::ExtendedSelection);
            all->addWidget(list);
        }
        page->findChild<QListWidget*>("shelfList")->addItems({"Apple", "Pear", "Hammer", "Saw"});
        auto* notes = new QTextEdit;
        notes->setObjectName("notesEdit");
        all->addWidget(notes);
        return page;
    }
};

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    Shop shop;
    shop.show();
    printf("the shop is open\n");
    fflush(stdout);
    return app.exec();
}
