/* ----------------------------------- Local -------------------------------- */
#include "record/roundtrip.h"
/* -------------------------------------------------------------------------- */

using namespace roundtrip;

namespace
{
    /* ------------------------------- applications ----------------------------- */

    QStandardItemModel *people(QObject *parent)
    {
        auto *model = new QStandardItemModel(0, 3, parent);
        model->setHorizontalHeaderLabels({"Name", "Age", "City"});
        const struct
        {
            const char *name;
            int age;
            const char *city;
        } rows[] = {{"Carol", 41, "Bern"}, {"Alice", 30, "Oslo"}, {"Dave", 25, "Rome"}, {"Bob", 35, "Oslo"}};
        for (const auto &row : rows)
        {
            QList<QStandardItem *> items{new QStandardItem(row.name), new QStandardItem, new QStandardItem(row.city)};
            items[1]->setData(row.age, Qt::EditRole);
            model->appendRow(items);
        }
        return model;
    }

    Make peopleTable(const std::function<void(QTableView *)> &setUp = [](QTableView *) {})
    {
        return window([setUp](QWidget *w, QLayout *layout) {
            auto *table = add(layout, "table", new QTableView);
            auto *sorted = new QSortFilterProxyModel(table);
            sorted->setSourceModel(people(table));
            table->setModel(sorted);
            QObject::connect(table, &QTableView::clicked, w, [w](const QModelIndex &index) {
                note(w, "clicked " + index.data().toString());
            });
            setUp(table);
        });
    }

    void clickCell(QWidget *w, int row, int column, Qt::KeyboardModifiers modifiers = {})
    {
        auto *table = get<QTableView>(w, "table");
        person::click(table->viewport(), person::cell(table, table->model()->index(row, column)), Qt::LeftButton,
                      modifiers);
    }

    Make fruitTree(const std::function<void(QTreeView *)> &setUp = [](QTreeView *) {})
    {
        return window([setUp](QWidget *, QLayout *layout) {
            auto *tree = add(layout, "tree", new QTreeView);
            auto *model = new QStandardItemModel(tree);
            for (const char *kind : {"Fruit", "Roots"})
            {
                auto *top = new QStandardItem(kind);
                for (const char *name : {"Apple", "Red/Green", "Pear"})
                {
                    auto *item = new QStandardItem(name);
                    item->setCheckable(true);
                    top->appendRow(item);
                }
                model->appendRow(top);
            }
            tree->setModel(model);
            tree->setAnimated(false);
            setUp(tree);
        });
    }

    QPoint branchOf(const QTreeView *tree, const QModelIndex &index)
    {
        const auto rect = tree->visualRect(index);
        return {rect.left() - tree->indentation() / 2, rect.center().y()};
    }

    // Shows a menu with exec() and does what it returns, as Qt's documentation has it.
    class MenuLabel : public QLabel
    {
    public:
        using QLabel::QLabel;

    protected:
        void contextMenuEvent(QContextMenuEvent *event) override
        {
            QMenu menu(this);
            auto *copy = menu.addAction("Copy");
            copy->setObjectName("copy");
            auto *more = menu.addMenu("More");
            auto *paste = more->addAction("Paste");
            paste->setObjectName("paste");
            menu.addAction("Off")->setEnabled(false);
            const auto *chosen = menu.exec(event->globalPos());
            note(window(), chosen == copy ? "copy" : chosen == paste ? "paste" : "nothing");
        }
    };

    class Canvas : public QWidget
    {
    public:
        Canvas()
        {
            setFixedSize(200, 100);
            setFocusPolicy(Qt::StrongFocus);
        }

    protected:
        void mousePressEvent(QMouseEvent *e) override { say("press", e->position().toPoint()); }
        void mouseReleaseEvent(QMouseEvent *e) override { say("release", e->position().toPoint()); }
        void mouseDoubleClickEvent(QMouseEvent *e) override { say("double", e->position().toPoint()); }
        void keyPressEvent(QKeyEvent *e) override { note(window(), "key " + e->text()); }
        void wheelEvent(QWheelEvent *e) override { say("wheel", e->angleDelta()); }

    private:
        void say(const QString &what, const QPoint &at)
        {
            note(window(), QStringLiteral("%1 %2,%3").arg(what).arg(at.x()).arg(at.y()));
        }
    };
} // namespace

class RoundtripTests : public QObject
{
    Q_OBJECT

private slots:

    /* --------------------------------- buttons -------------------------------- */

    void button()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "save", new QPushButton("Save")); }),
                   [](QWidget *w) { person::click(get<QPushButton>(w, "save")); }, {{"save.click()"}});
    }

    void checkBoxes()
    {
        ROUND_TRIP(
            window([](QWidget *, QLayout *l) {
                add(l, "plain", new QCheckBox("Plain"));
                add(l, "three", new QCheckBox("Three"))->setTristate(true);
                add(l, "a", new QRadioButton("A"))->setChecked(true);
                add(l, "b", new QRadioButton("B"));
                add(l, "toggle", new QPushButton("Toggle"))->setCheckable(true);
            }),
            [](QWidget *w) {
                for (const char *name : {"plain", "b", "toggle"})
                    person::click(get<QAbstractButton>(w, name), {8, 8});
                person::click(get<QAbstractButton>(w, "plain"), {8, 8});
                person::click(get<QAbstractButton>(w, "three"), {8, 8});
                person::click(get<QAbstractButton>(w, "three"), {8, 8});
            });
    }

    // The button takes the focus, so the field is left: the application stores its text then.
    void buttonAfterField_endsTheEditing()
    {
        ROUND_TRIP(
            window([](QWidget *w, QLayout *l) {
                auto *name = add(l, "name", new QLineEdit);
                auto *save = add(l, "save", new QPushButton("Save"));
                QObject::connect(name, &QLineEdit::editingFinished, w, [=] { w->setProperty("stored", name->text()); });
                QObject::connect(save, &QPushButton::clicked, w,
                                 [=] { note(w, "saved " + w->property("stored").toString()); });
            }),
            [](QWidget *w) {
                auto *name = get<QLineEdit>(w, "name");
                person::click(name);
                person::type(name, "Alice");
                person::click(get<QPushButton>(w, "save"));
            },
            {{"name.setText(text=Alice)", "save.click()"}});
    }

    void groupBox()
    {
        ROUND_TRIP(
            window([](QWidget *, QLayout *l) {
                auto *box = add(l, "box", new QGroupBox("Proxy"));
                box->setCheckable(true);
                add(new QVBoxLayout(box), "host", new QLineEdit);
            }),
            [](QWidget *w) {
                auto *box = get<QGroupBox>(w, "box");
                QStyleOptionGroupBox option;
                option.initFrom(box);
                option.text = box->title();
                option.subControls = QStyle::SC_GroupBoxCheckBox | QStyle::SC_GroupBoxLabel;
                person::click(box, box->style()
                                       ->subControlRect(QStyle::CC_GroupBox, &option, QStyle::SC_GroupBoxCheckBox, box)
                                       .center());
            },
            {{"box.setChecked(checked=false)"}});
    }

    void groupBox_space()
    {
        ROUND_TRIP(
            window([](QWidget *, QLayout *l) { add(l, "box", new QGroupBox("Proxy"))->setCheckable(true); }),
            [](QWidget *w) {
                get<QGroupBox>(w, "box")->setFocus(Qt::TabFocusReason);
                person::key(w, Qt::Key_Space);
            },
            {{"box.setChecked(checked=false)"}});
    }

    void toolButtons()
    {
        ROUND_TRIP(
            window([](QWidget *w, QLayout *l) {
                auto *run = new QAction("Run", w);
                run->setObjectName("run");
                add(l, "runButton", new QToolButton)->setDefaultAction(run);
                auto *more = add(l, "more", new QToolButton);
                more->setText("More");
                more->setPopupMode(QToolButton::InstantPopup);
                auto *menu = new QMenu(more);
                menu->setObjectName("moreMenu");
                menu->addAction("One")->setObjectName("one");
                menu->addAction("Two")->setObjectName("two");
                more->setMenu(menu);
            }),
            [](QWidget *w) {
                person::click(get<QToolButton>(w, "runButton"));
                later(50, [w] { person::choose(get<QMenu>(w, "moreMenu"), get<QAction>(w, "two")); });
                person::click(get<QToolButton>(w, "more"));
            },
            // What the buttons stand for is triggered, not the buttons.
            {{"run.trigger()", "two.trigger()"}, {"runButton.", "more.", "moreMenu."}});
    }

    // Alt+letter belongs to Qt's shortcuts: no key event reaches the button.
    void letters_ofButtonsAndLabels()
    {
        ROUND_TRIP(
            window([](QWidget *, QLayout *l) {
                add(l, "save", new QPushButton("&Save"));
                add(l, "wrap", new QCheckBox("&Wrap"));
                add(l, "label", new QLabel("&Name"))->setBuddy(add(l, "name", new QLineEdit));
                add(l, "box", new QGroupBox("&Proxy"))->setCheckable(true);
            }),
            [](QWidget *w) {
                for (const auto key : {Qt::Key_S, Qt::Key_W, Qt::Key_P})
                {
                    person::key(w, key, Qt::AltModifier);
                    QTest::qWait(150); // the button is seen pressed for a moment
                }
            },
            {{"save.click()", "wrap.setChecked(checked=true)", "box.setChecked(checked=false)"}});
    }

    void letters_ofTabs()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       auto *tabs = add(l, "tabs", new QTabBar);
                       tabs->addTab("&One");
                       tabs->addTab("&Two");
                   }),
                   [](QWidget *w) { person::key(w, Qt::Key_T, Qt::AltModifier); },
                   // The replay clicks on the tab.
                   {{"tabs.selectItem(item=Two)"}, {"tabs.tabBarClicked"}});
    }

    // The application is slow, so the shortcut is there before it is done with the last letter.
    void shortcut_rightAfterTyping()
    {
        ROUND_TRIP(
            window([](QWidget *w, QLayout *l) {
                auto *name = add(l, "name", new QLineEdit);
                auto *save = new QAction("Save", w);
                save->setObjectName("save");
                save->setShortcut(QKeySequence("Ctrl+S"));
                w->addAction(save);
                QObject::connect(save, &QAction::triggered, w, [=] {
                    note(w, "saved " + name->text());
                    name->clear();
                });
            }),
            [](QWidget *w) {
                person::click(get<QLineEdit>(w, "name"));
                person::hurry(w, "abc");
                person::hurry(w, "s", Qt::ControlModifier);
            },
            {{"name.setText(text=abc)", "save.trigger()"}});
    }

    // A window that forgets its text when it closes.
    void closedRightAfterTyping()
    {
        const auto first = record(window([](QWidget *w, QLayout *l) {
                                      struct Forgets : QObject
                                      {
                                          using QObject::QObject;
                                          bool eventFilter(QObject *window, QEvent *event) override
                                          {
                                              if (event->type() == QEvent::Close)
                                                  get<QLineEdit>(static_cast<QWidget *>(window), "name")->clear();
                                              return false;
                                          }
                                      };
                                      add(l, "name", new QLineEdit);
                                      w->installEventFilter(new Forgets(w));
                                  }),
                                  [](QWidget *w) {
                                      get<QLineEdit>(w, "name")->setFocus();
                                      person::hurry(w, "abc");
                                      QCloseEvent close;
                                      fixture::sendSpontaneous(w, &close);
                                  });
        QCOMPARE(actionTexts(first.events), (QStringList{"name.setText(text=abc)", "window.closeWindow()"}));
    }

    // A QShortcut has no object that a person sees: its keys are recorded.
    void shortcut()
    {
        ROUND_TRIP(window([](QWidget *w, QLayout *) {
                       auto *find = new QShortcut(QKeySequence("Ctrl+F"), w);
                       QObject::connect(find, &QShortcut::activated, w, [w] { note(w, "find"); });
                       auto *chord = new QShortcut(QKeySequence("Ctrl+K, Ctrl+C"), w);
                       QObject::connect(chord, &QShortcut::activated, w, [w] { note(w, "comment"); });
                   }),
                   [](QWidget *w) {
                       person::key(w, Qt::Key_F, Qt::ControlModifier);
                       person::key(w, Qt::Key_K, Qt::ControlModifier);
                       person::key(w, Qt::Key_C, Qt::ControlModifier);
                       QCOMPARE(w->property("log").toStringList(), (QStringList{"find", "comment"}));
                   },
                   {.raw = true});
    }

    // The release comes to the next widget, the key is still one.
    void tab_movesOn()
    {
        const auto make = window([](QWidget *, QLayout *l) {
            add(l, "name", new QLineEdit);
            add(l, "wrap", new QCheckBox("Wrap"));
        });
        const auto person = [](QWidget *w) {
            person::click(get<QLineEdit>(w, "name"));
            person::type(w, "Al");
            person::key(w, Qt::Key_Tab);
            person::key(w, Qt::Key_Space);
        };
        const auto events = normalised(record(make, person).events);
        QStringList actions;
        for (const auto &event : events)
            actions << event.object.context["objectName"].toString() + '.' + event.action;
        QCOMPARE(actions, (QStringList{"name.setText", "name.keyClick", "wrap.setChecked"}));
        ROUND_TRIP(make, person, {.raw = true});
    }

    /* ---------------------------------- texts --------------------------------- */

    void lineEdit_return()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "name", new QLineEdit("old")); }),
                   [](QWidget *w) {
                       auto *name = get<QLineEdit>(w, "name");
                       person::click(name);
                       person::key(name, Qt::Key_A, Qt::ControlModifier);
                       person::type(name, "new");
                       person::key(name, Qt::Key_Return);
                   },
                   {{"name.setText(text=new)", "name.pressReturn()"}});
    }

    void textEdits()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       add(l, "rich", new QTextEdit("<b>bold</b>"));
                       add(l, "plain", new QPlainTextEdit);
                   }),
                   [](QWidget *w) {
                       auto *rich = get<QTextEdit>(w, "rich");
                       person::click(rich->viewport());
                       person::key(rich, Qt::Key_End, Qt::ControlModifier);
                       person::type(rich, " text");
                       auto *plain = get<QPlainTextEdit>(w, "plain");
                       person::click(plain->viewport());
                       person::type(plain, "one");
                       person::key(plain, Qt::Key_Return);
                       person::type(plain, "two");
                   });
    }

    // A chat or a console: the key sends the text and empties the field.
    static Make chat(Qt::KeyboardModifiers modifiers)
    {
        class Chat : public QPlainTextEdit
        {
        public:
            explicit Chat(Qt::KeyboardModifiers sends) : m_sends(sends) {}

        protected:
            void keyPressEvent(QKeyEvent *e) override
            {
                if (e->key() != Qt::Key_Return || e->modifiers() != m_sends)
                    return QPlainTextEdit::keyPressEvent(e);
                note(window(), "sent " + toPlainText());
                clear();
            }

        private:
            Qt::KeyboardModifiers m_sends;
        };
        return window([modifiers](QWidget *, QLayout *l) { add(l, "chat", new Chat(modifiers)); });
    }

    void textEdit_returnSendsTheText()
    {
        ROUND_TRIP(chat({}),
                   [](QWidget *w) {
                       auto *field = get<QPlainTextEdit>(w, "chat");
                       person::click(field->viewport());
                       for (const char *text : {"hello", "bye"})
                       {
                           person::type(field, text);
                           QTest::qWait(20);
                           person::key(field, Qt::Key_Return);
                           QTest::qWait(20);
                       }
                   },
                   {{"chat.setText(text=hello)", "chat.keyClick(key=16777220, modifiers=, text=\r)",
                     "chat.setText(text=bye)", "chat.keyClick(key=16777220, modifiers=, text=\r)"}});
    }

    void textEdit_ctrlReturnSendsTheText()
    {
        ROUND_TRIP(chat(Qt::ControlModifier),
                   [](QWidget *w) {
                       auto *field = get<QPlainTextEdit>(w, "chat");
                       person::click(field->viewport());
                       person::type(field, "one");
                       person::key(field, Qt::Key_Return);
                       person::type(field, "two");
                       person::key(field, Qt::Key_Return, Qt::ControlModifier);
                   },
                   {{"chat.setText(text=one\ntwo)", "chat.keyClick(key=16777220, modifiers=ctrl, text=\r)"}});
    }

    // Esc empties many search fields.
    void lineEdit_escapeClears()
    {
        ROUND_TRIP(window([](QWidget *w, QLayout *l) {
                       auto *search = add(l, "search", new QLineEdit);
                       struct Clears : QObject
                       {
                           using QObject::QObject;
                           bool eventFilter(QObject *field, QEvent *event) override
                           {
                               if (event->type() != QEvent::KeyPress
                                   || static_cast<QKeyEvent *>(event)->key() != Qt::Key_Escape)
                                   return false;
                               static_cast<QLineEdit *>(field)->clear();
                               note(static_cast<QWidget *>(field)->window(), "all shown again");
                               return true;
                           }
                       };
                       search->installEventFilter(new Clears(w));
                   }),
                   [](QWidget *w) {
                       person::click(get<QLineEdit>(w, "search"));
                       person::type(w, "ab");
                       person::key(w, Qt::Key_Escape);
                   },
                   {{"search.setText(text=ab)", "search.keyClick(key=16777216, modifiers=, text=\x1b)"}});
    }

    // Two buttons that work on the text and leave the focus in it.
    static Make editor()
    {
        return window([](QWidget *w, QLayout *l) {
            auto *text = add(l, "text", new QTextEdit);
            text->setPlainText("one two three");
            const auto button = [&](const char *name, const std::function<void()> &does) {
                auto *made = add(l, name, new QToolButton);
                made->setText(name);
                made->setFocusPolicy(Qt::NoFocus);
                QObject::connect(made, &QToolButton::clicked, w, does);
            };
            button("bold", [=] {
                QTextCharFormat bold;
                bold.setFontWeight(QFont::Bold);
                text->mergeCurrentCharFormat(bold);
                note(w, "bold: " + text->textCursor().selectedText());
            });
            button("insert", [=] { text->textCursor().insertText("[date]"); });
        });
    }

    void selectionByKeys_thenAButton()
    {
        ROUND_TRIP(editor(),
                   [](QWidget *w) {
                       auto *text = get<QTextEdit>(w, "text");
                       person::click(text->viewport());
                       person::key(text, Qt::Key_A, Qt::ControlModifier);
                       person::click(get<QToolButton>(w, "bold"));
                       person::key(text, Qt::Key_Home, Qt::ControlModifier);
                       for (int i = 0; i < 3; ++i)
                           person::key(text, Qt::Key_Right, Qt::ShiftModifier);
                       person::click(get<QToolButton>(w, "bold"));
                   },
                   {{"text.setSelection(length=13, start=0)", "bold.click()", "text.setSelection(length=3, start=0)",
                     "bold.click()"}});
    }

    void cursorByKeys_thenAButton()
    {
        ROUND_TRIP(editor(),
                   [](QWidget *w) {
                       auto *text = get<QTextEdit>(w, "text");
                       person::click(text->viewport());
                       person::key(text, Qt::Key_Home, Qt::ControlModifier);
                       person::click(get<QToolButton>(w, "insert"));
                   },
                   {{"text.setSelection(length=0, start=0)", "insert.click()"}});
    }

    // Where the cursor was on the way to the text does not matter.
    void cursorByKeys_thenTyping()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "name", new QLineEdit("Adams")); }),
                   [](QWidget *w) {
                       auto *name = get<QLineEdit>(w, "name");
                       person::click(name);
                       person::key(name, Qt::Key_Home);
                       person::type(name, "J. ");
                       person::key(name, Qt::Key_End);
                       person::type(name, "on");
                       person::key(name, Qt::Key_Home);
                       leave(w);
                   },
                   {{"name.setText(text=J. Adamson)"}});
    }

    // What is copied has to be in the clipboard when the menu pastes it.
    void copiedByKeys_pastedByTheMenu()
    {
        const auto make = [] {
            QApplication::clipboard()->setText("something else");
            auto window = std::make_unique<QMainWindow>();
            window->setObjectName("window");
            auto *middle = new QWidget;
            auto *layout = new QVBoxLayout(middle);
            add(layout, "from", new QLineEdit("number 7"));
            add(layout, "other", new QLineEdit("cut me"));
            add(layout, "to", new QLineEdit);
            window->setCentralWidget(middle);
            auto *edit = window->menuBar()->addMenu("Edit");
            edit->setObjectName("edit");
            auto *paste = edit->addAction("Paste");
            paste->setObjectName("paste");
            QObject::connect(paste, &QAction::triggered, window.get(), [] {
                if (auto *field = qobject_cast<QLineEdit *>(QApplication::focusWidget()))
                    field->paste();
            });
            window->resize(400, 300);
            return std::unique_ptr<QWidget>(std::move(window));
        };
        ROUND_TRIP(make,
                   [](QWidget *w) {
                       const auto paste = [w] {
                           person::click(get<QLineEdit>(w, "to"));
                           person::key(w, Qt::Key_End);
                           auto *bar = static_cast<QMainWindow *>(w)->menuBar();
                           person::click(bar, bar->actionGeometry(bar->actions()[0]).center());
                           QTest::qWait(50);
                           person::choose(get<QMenu>(w, "edit"), get<QAction>(w, "paste"));
                           QTest::qWait(50);
                       };
                       person::click(get<QLineEdit>(w, "from"));
                       person::key(w, Qt::Key_A, Qt::ControlModifier);
                       person::key(w, Qt::Key_C, Qt::ControlModifier);
                       paste();
                       person::click(get<QLineEdit>(w, "other"));
                       person::key(w, Qt::Key_A, Qt::ControlModifier);
                       person::key(w, Qt::Key_X, Qt::ControlModifier);
                       paste();
                       QCOMPARE(get<QLineEdit>(w, "to")->text(), QString("number 7cut me"));
                   },
                   {{"from.setSelection(length=8, start=0)", "from.keyClick(key=67, modifiers=ctrl, text=\x03)",
                     "paste.trigger()", "other.setSelection(length=6, start=0)",
                     "other.keyClick(key=88, modifiers=ctrl, text=\x18)", "paste.trigger()"},
                    {"edit."}});
    }

    // Takes the key in a field or a list before that gets it, and notes it.
    static void takeKey(QWidget *widget, Qt::Key key)
    {
        class Takes : public QObject
        {
        public:
            Takes(QWidget *from, Qt::Key key) : QObject(from), m_key(key) { from->installEventFilter(this); }

            bool eventFilter(QObject *object, QEvent *event) override
            {
                if (event->type() != QEvent::KeyPress || static_cast<QKeyEvent *>(event)->key() != m_key)
                    return false;
                note(static_cast<QWidget *>(object)->window(), "key " + QKeySequence(m_key).toString());
                return true;
            }

        private:
            Qt::Key m_key;
        };
        new Takes(widget, key);
    }

    // Down in a search field goes to the results; a letter marks the row of a list.
    void keysOfTheApplication()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       takeKey(add(l, "search", new QLineEdit), Qt::Key_Down);
                       auto *list = add(l, "list", new QListWidget);
                       list->addItems({"alpha", "xenon", "beta"});
                       takeKey(list, Qt::Key_X);
                       takeKey(list, Qt::Key_Space);
                   }),
                   [](QWidget *w) {
                       person::click(get<QLineEdit>(w, "search"));
                       person::type(w, "ab");
                       person::key(w, Qt::Key_Down);
                       auto *list = get<QListWidget>(w, "list");
                       person::click(list->viewport(), person::cell(list, list->model()->index(2, 0)));
                       person::key(w, Qt::Key_X);
                       person::key(w, Qt::Key_Space);
                   },
                   {.actions = {"search.setText(text=ab)", "search.keyClick(key=16777237, modifiers=, text=)",
                                "list.selectItem(column=0, extend=false, item=beta, parent=, row=2)",
                                "list.typeText(text=x )"},
                    .raw = true});
    }

    // Keys that have nothing to do where the cursor is, or that search in the list, are no steps.
    void keysWithoutEffect()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       add(l, "name", new QLineEdit);
                       add(l, "note", new QPlainTextEdit);
                       add(l, "list", new QListWidget)->addItems({"Ada", "Alan", "Bob"});
                   }),
                   [](QWidget *w) {
                       person::click(get<QLineEdit>(w, "name"));
                       for (const auto key : {Qt::Key_Home, Qt::Key_End, Qt::Key_Left, Qt::Key_Delete})
                           person::key(w, key);
                       for (const auto key : {Qt::Key_A, Qt::Key_C, Qt::Key_X, Qt::Key_Z})
                           person::key(w, key, Qt::ControlModifier);
                       person::click(get<QPlainTextEdit>(w, "note")->viewport());
                       for (const auto key : {Qt::Key_Up, Qt::Key_Down, Qt::Key_PageDown, Qt::Key_End, Qt::Key_Right})
                           person::key(w, key);
                       auto *list = get<QListWidget>(w, "list");
                       person::click(list->viewport(), person::cell(list, list->model()->index(0, 0)));
                       person::type(w, "al");
                       person::key(w, Qt::Key_End);
                       person::key(w, Qt::Key_Down);
                   },
                   {{"list.selectItem(column=0, extend=false, item=Ada, parent=, row=0)",
                     "list.selectItem(column=0, extend=false, item=Alan, parent=, row=1)",
                     "list.selectItem(column=0, extend=false, item=Bob, parent=, row=2)"},
                    // The mouse makes the item the current one before it selects it, a key after that.
                    {"list.pressed", "list.itemPressed", "list.clicked", "list.itemClicked", "list.current"}});
    }

    // A completion is the text it makes; the completer itself is not told again.
    void completer()
    {
        ROUND_TRIP(
            window([](QWidget *w, QLayout *l) {
                auto *city = add(l, "city", new QLineEdit);
                auto *completer = new QCompleter({"Berlin", "Bern", "Oslo"}, w);
                completer->setCompletionMode(QCompleter::PopupCompletion);
                city->setCompleter(completer);
            }),
            [](QWidget *w) {
                auto *city = get<QLineEdit>(w, "city");
                person::click(city);
                person::type(city, "Be");
                QTest::qWait(50);
                auto *popup = city->completer()->popup();
                person::click(popup->viewport(), person::cell(popup, popup->model()->index(1, 0)));
                QTest::qWait(50);
                leave(w);
            },
            {{"city.setText(text=Bern)"}, {"city.textEdited"}});
    }

    /* ------------------------------- combo boxes ------------------------------ */

    static Make comboWindow(bool editable)
    {
        return window([editable](QWidget *w, QLayout *l) {
            auto *box = add(l, "box", new QComboBox);
            box->addItems({"Red", "Green", "Blue"});
            box->setEditable(editable);
            box->setCompleter(nullptr);
            QObject::connect(box, &QComboBox::textActivated, w, [w](const QString &t) { note(w, "chose " + t); });
        });
    }

    static void chooseEntry(QWidget *w, int row)
    {
        auto *box = get<QComboBox>(w, "box");
        QStyleOptionComboBox option;
        option.initFrom(box);
        option.editable = box->isEditable();
        option.subControls = QStyle::SC_All;
        person::click(box, box->style()->subControlRect(QStyle::CC_ComboBox, &option, QStyle::SC_ComboBoxArrow, box).center());
        QTest::qWait(QApplication::doubleClickInterval() + 100); // the list ignores a release right after it opened
        auto *list = box->view();
        const auto at = person::cell(list, list->model()->index(row, 0));
        person::move(list->viewport(), at + QPoint(3, 0));
        person::click(list->viewport(), at);
        QTest::qWait(20);
    }

    void comboBox_otherEntry()
    {
        ROUND_TRIP(comboWindow(false), [](QWidget *w) { chooseEntry(w, 1); }, {{"box.selectItem(item=Green)"}});
    }

    void comboBox_sameEntry()
    {
        ROUND_TRIP(comboWindow(false), [](QWidget *w) { chooseEntry(w, 0); }, {{"box.selectItem(item=Red)"}});
    }

    // Its text does not tell which one it is.
    void comboBox_oneOfTwoWithTheSameText()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "box", new QComboBox)->addItems({"None", "A/B", "A/B"}); }),
                   [](QWidget *w) { chooseEntry(w, 2); }, {{"box.setCurrentIndex(index=2)"}});
    }

    // The text is the one that was there when it was chosen.
    void comboBox_thatFillsItselfAnew()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       auto *box = add(l, "box", new QComboBox);
                       box->addItems({"Red", "Green", "Blue"});
                       QObject::connect(box, &QComboBox::textActivated, box, [box](const QString &text) {
                           box->clear();
                           box->addItems({"Back", text + " 1", text + " 2"});
                       });
                   }),
                   [](QWidget *w) { chooseEntry(w, 1); }, {{"box.selectItem(item=Green)"}});
    }

    void comboBox_keys()
    {
        ROUND_TRIP(comboWindow(false),
                   [](QWidget *w) {
                       auto *box = get<QComboBox>(w, "box");
                       box->setFocus();
                       person::key(box, Qt::Key_Down);
                       person::key(box, Qt::Key_B);
                   },
                   {{"box.selectItem(item=Green)", "box.selectItem(item=Blue)"}});
    }

    void comboBox_keysInTheList()
    {
        ROUND_TRIP(comboWindow(false),
                   [](QWidget *w) {
                       auto *box = get<QComboBox>(w, "box");
                       box->setFocus();
                       person::key(box, Qt::Key_Space);
                       QTest::qWait(50);
                       person::key(box, Qt::Key_Return); // the entry it has already
                       QTest::qWait(50);
                       person::key(box, Qt::Key_Space);
                       QTest::qWait(50);
                       person::key(box, Qt::Key_Down);
                       person::key(box, Qt::Key_Return);
                       QTest::qWait(50);
                   },
                   {{"box.selectItem(item=Red)", "box.selectItem(item=Green)"}});
    }

    void comboBox_givenUp()
    {
        ROUND_TRIP(comboWindow(false),
                   [](QWidget *w) {
                       auto *box = get<QComboBox>(w, "box");
                       person::click(box);
                       QTest::qWait(50);
                       person::key(box, Qt::Key_Escape);
                       QTest::qWait(50);
                       person::click(get<QLineEdit>(w, "other"));
                       person::type(get<QLineEdit>(w, "other"), "x");
                   },
                   {{"other.setText(text=x)"}});
    }

    // "Choose several": the list stays open, and nothing becomes the current entry.
    void comboBox_withCheckBoxes()
    {
        struct Several : QComboBox
        {
            Several()
            {
                auto *entries = new QStandardItemModel(this);
                for (const char *text : {"Red", "Green", "Blue"})
                {
                    auto *entry = new QStandardItem(text);
                    entry->setFlags(Qt::ItemIsEnabled | Qt::ItemIsUserCheckable);
                    entry->setData(Qt::Unchecked, Qt::CheckStateRole);
                    entries->appendRow(entry);
                }
                setModel(entries);
                view()->viewport()->installEventFilter(this);
            }

            bool eventFilter(QObject *object, QEvent *event) override
            {
                if (object == view()->viewport() && event->type() == QEvent::MouseButtonRelease)
                    return true; // which would choose the entry and close the list
                if (object != view()->viewport() || event->type() != QEvent::MouseButtonPress)
                    return QComboBox::eventFilter(object, event);
                const auto at = static_cast<QMouseEvent *>(event)->position().toPoint();
                if (const auto entry = view()->indexAt(at); entry.isValid())
                {
                    const bool on = entry.data(Qt::CheckStateRole).toInt() == Qt::Checked;
                    model()->setData(entry, on ? Qt::Unchecked : Qt::Checked, Qt::CheckStateRole);
                    note(window(), entry.data().toString() + (on ? " off" : " on"));
                }
                return true;
            }
        };
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "box", new Several); }),
                   [](QWidget *w) {
                       auto *box = get<QComboBox>(w, "box");
                       person::click(box);
                       QTest::qWait(QApplication::doubleClickInterval() + 100);
                       auto *list = box->view();
                       for (const int row : {0, 2, 0})
                       {
                           const auto at = person::cell(list, list->model()->index(row, 0));
                           person::move(list->viewport(), at + QPoint(3, 0));
                           person::click(list->viewport(), at);
                           QTest::qWait(20);
                       }
                       QCOMPARE(w->property("log").toStringList(), (QStringList{"Red on", "Blue on", "Red off"}));
                       box->hidePopup();
                   },
                   {{"box.checkItem(checked=true, item=Red)", "box.checkItem(checked=true, item=Blue)",
                     "box.checkItem(checked=false, item=Red)"}});
    }

    void editableComboBox_chosen()
    {
        ROUND_TRIP(comboWindow(true), [](QWidget *w) { chooseEntry(w, 2); }, {{"box.selectItem(item=Blue)"}});
    }

    void editableComboBox_typed()
    {
        ROUND_TRIP(comboWindow(true),
                   [](QWidget *w) {
                       auto *line = get<QComboBox>(w, "box")->lineEdit();
                       person::click(line);
                       person::key(line, Qt::Key_A, Qt::ControlModifier);
                       person::type(line, "Pink");
                       leave(w);
                   },
                   {{"box.setText(text=Pink)"}});
    }

    void editableComboBox_typedAndEntered()
    {
        ROUND_TRIP(comboWindow(true),
                   [](QWidget *w) {
                       auto *line = get<QComboBox>(w, "box")->lineEdit();
                       person::click(line);
                       person::key(line, Qt::Key_A, Qt::ControlModifier);
                       person::type(line, "Pink");
                       person::key(line, Qt::Key_Return);
                   },
                   {{"box.setText(text=Pink)", "box.pressReturn()"}});
    }

    /* --------------------------------- values --------------------------------- */

    void spinBoxes()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       add(l, "count", new QSpinBox)->setSuffix(" pcs");
                       add(l, "price", new QDoubleSpinBox)->setDecimals(3);
                   }),
                   [](QWidget *w) {
                       auto *count = get<QSpinBox>(w, "count");
                       person::click(count, {10, 10});
                       person::key(count, Qt::Key_Up);
                       person::key(count, Qt::Key_A, Qt::ControlModifier);
                       person::type(count, "42");
                       auto *price = get<QDoubleSpinBox>(w, "price");
                       person::click(price, {10, 10});
                       person::key(price, Qt::Key_A, Qt::ControlModifier);
                       person::type(price, "1.125");
                       leave(w);
                   },
                   {{"count.setValue(value=42)", "price.setValue(value=1.125)"}});
    }

    void spinBox_return()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "count", new QSpinBox)->setKeyboardTracking(false); }),
                   [](QWidget *w) {
                       auto *count = get<QSpinBox>(w, "count");
                       person::click(count, {10, 10});
                       person::key(count, Qt::Key_A, Qt::ControlModifier);
                       person::type(count, "42");
                       person::key(count, Qt::Key_Return);
                       person::key(count, Qt::Key_A, Qt::ControlModifier);
                       person::type(count, "7");
                       leave(w); // the value only comes with this click
                   },
                   {{"count.setValue(value=42)", "count.pressReturn()", "count.setValue(value=7)"}});
    }

    void dates()
    {
        ROUND_TRIP(
            window([](QWidget *, QLayout *l) {
                add(l, "day", new QDateEdit(QDate(2024, 1, 31)))->setDisplayFormat("dd.MM.yyyy");
                add(l, "time", new QTimeEdit(QTime(8, 15, 30, 250)))->setDisplayFormat("HH:mm:ss.zzz");
                add(l, "moment", new QDateTimeEdit(QDateTime(QDate(2024, 2, 1), QTime(1, 2, 3))));
            }),
            [](QWidget *w) {
                auto *day = get<QDateEdit>(w, "day");
                person::click(day, {10, 10});
                person::key(day, Qt::Key_Up);
                auto *time = get<QTimeEdit>(w, "time");
                person::click(time, {10, 10});
                person::key(time, Qt::Key_End);
                person::key(time, Qt::Key_Up);
                leave(w);
            });
    }

    void milliseconds()
    {
        const auto first = record(
            window([](QWidget *, QLayout *l) {
                auto *time = add(l, "time", new QTimeEdit(QTime(8, 15, 30, 250)));
                time->setDisplayFormat("HH:mm:ss.zzz");
            }),
            [](QWidget *w) {
                auto *time = get<QTimeEdit>(w, "time");
                time->setFocus();
                time->setCurrentSection(QDateTimeEdit::MSecSection);
                person::key(time, Qt::Key_Up);
            });
        QCOMPARE(first.events.size(), 1);
        QVERIFY2(first.events[0].args["value"].toString().contains("08:15:30.251"),
                 qPrintable(actionText(first.events[0])));
    }

    void calendar()
    {
        ROUND_TRIP(
            window([](QWidget *, QLayout *l) {
                auto *day = add(l, "day", new QDateEdit(QDate(2024, 1, 10)));
                day->setCalendarPopup(true);
            }),
            [](QWidget *w) {
                auto *day = get<QDateEdit>(w, "day");
                person::click(day, {day->width() - 8, day->height() / 2});
                QTest::qWait(QApplication::doubleClickInterval() + 100);
                auto *calendar = day->calendarWidget();
                auto *view = calendar->findChild<QAbstractItemView *>("qt_calendar_calendarview");
                for (int r = 1; r < view->model()->rowCount(); ++r)
                    for (int c = 1; c < view->model()->columnCount(); ++c)
                        if (view->model()->index(r, c).data().toInt() == 17)
                        {
                            person::click(view->viewport(), person::cell(view, view->model()->index(r, c)));
                            QTest::qWait(50);
                            leave(w);
                            return;
                        }
            },
            // The closing calendar tells the date and the end of the editing once more.
            {.actions = {"day.setDateTime(value=2024-01-17T00:00:00Z)"},
             .differs = {"day.dateTimeChanged", "day.userDateChanged", "day.dateChanged", "day.editingFinished"}});
    }

    void slider()
    {
        ROUND_TRIP(
            window([](QWidget *, QLayout *l) { add(l, "volume", new QSlider(Qt::Horizontal))->setRange(0, 100); }),
            [](QWidget *w) {
                auto *slider = get<QSlider>(w, "volume");
                const int y = slider->height() / 2;
                person::press(slider, {6, y});
                for (int x = 10; x <= 200; x += 10)
                    person::move(slider, {x, y});
                person::release(slider, {200, y});
            });
    }

    /* ------------------------------- containers ------------------------------- */

    void tabs()
    {
        const auto make = window([](QWidget *w, QLayout *l) {
            auto *bar = add(l, "bar", new QTabBar);
            for (const char *text : {"One", "Two", "Three", "Four"})
                bar->addTab(text);
            bar->setTabsClosable(true);
            bar->setMovable(true);
            QObject::connect(bar, &QTabBar::tabCloseRequested, w, [bar](int i) { bar->removeTab(i); });
        });
        ROUND_TRIP(make, [](QWidget *w) {
            auto *bar = get<QTabBar>(w, "bar");
            const auto at = [bar](int i) { return QPoint(bar->tabRect(i).left() + 12, bar->tabRect(i).center().y()); };
            person::click(bar, at(1));
            auto *close = bar->tabButton(2, QTabBar::RightSide) ? bar->tabButton(2, QTabBar::RightSide)
                                                                : bar->tabButton(2, QTabBar::LeftSide);
            person::click(close);
            QTest::qWait(QApplication::doubleClickInterval());
            person::press(bar, at(0));
            for (int x = at(0).x(); x < at(2).x(); x += 8)
                person::move(bar, {x, at(0).y()});
            person::release(bar, at(2));
            QTest::qWait(400);
        },
        // Dragged it passes every place on the way; here it goes at once.
        {{"bar.selectItem(item=Two)", "bar.closeTab(index=2)", "bar.moveTab(from=0, to=2)"},
         {"bar.tabMoved", "bar.currentChanged"}});
    }

    // The number of new messages goes away as soon as the tab is chosen.
    void tab_thatChangesItsText()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       auto *bar = add(l, "bar", new QTabBar);
                       bar->addTab("Home");
                       bar->addTab("Inbox (3)");
                       QObject::connect(bar, &QTabBar::currentChanged, bar, [bar](int i) {
                           if (i == 1)
                               bar->setTabText(1, "Inbox");
                       });
                   }),
                   [](QWidget *w) {
                       auto *bar = get<QTabBar>(w, "bar");
                       person::click(bar, bar->tabRect(1).center());
                   },
                   {{"bar.selectItem(item=Inbox (3))"}});
    }

    /* -------------------------------- held down ------------------------------- */

    void button_heldDown()
    {
        ROUND_TRIP(window([](QWidget *w, QLayout *l) {
                       auto *plus = add(l, "plus", new QPushButton("+"));
                       plus->setAutoRepeat(true);
                       plus->setAutoRepeatDelay(60);
                       plus->setAutoRepeatInterval(30);
                       QObject::connect(plus, &QPushButton::clicked, w, [w] { note(w, "+"); });
                   }),
                   [](QWidget *w) {
                       auto *plus = get<QPushButton>(w, "plus");
                       person::press(plus, person::middle(plus));
                       QTRY_VERIFY(w->property("log").toStringList().size() >= 4);
                       person::release(plus, person::middle(plus));
                   });
    }

    void key_heldDown()
    {
        struct Ship : QWidget
        {
            Ship() { setFocusPolicy(Qt::StrongFocus); }
            void keyPressEvent(QKeyEvent *e) override { note(window(), QKeySequence(e->key()).toString()); }
        };
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "ship", new Ship); }),
                   [](QWidget *w) {
                       get<QWidget>(w, "ship")->setFocus();
                       person::hold(w, Qt::Key_Right, {}, 5);
                       person::hold(w, Qt::Key_X, "x", 3);
                       QCOMPARE(w->property("log").toStringList().size(), 8);
                   },
                   {{"ship.keyClick(key=16777236, modifiers=, text=, times=5)", "ship.typeText(text=xxx)"}, {}, true});
    }

    // A press beside the button's own click, or a long one: what is chosen from the menu is the step.
    void button_withAMenuOfMore()
    {
        const auto button = [](QToolButton::ToolButtonPopupMode mode) {
            return window([mode](QWidget *w, QLayout *l) {
                auto *more = add(l, "more", new QToolButton);
                more->setText("Run");
                more->setPopupMode(mode);
                more->setMenu(new QMenu(more));
                more->menu()->setObjectName("moreMenu");
                for (const char *name : {"one", "two"})
                    more->menu()->addAction(name)->setObjectName(name);
                QObject::connect(more, &QToolButton::clicked, w, [w] { note(w, "run"); });
                QObject::connect(more->menu(), &QMenu::triggered, w, [w](const QAction *entry) { note(w, entry->text()); });
            });
        };
        const auto chooseTwo = [](QWidget *w) { person::choose(get<QMenu>(w, "moreMenu"), get<QAction>(w, "two")); };
        const Expect expect{{"two.trigger()"}, {"more.", "moreMenu.", "focus"}};
        ROUND_TRIP(button(QToolButton::MenuButtonPopup),
                   [chooseTwo](QWidget *w) {
                       auto *more = get<QToolButton>(w, "more");
                       later(50, [=] { chooseTwo(w); });
                       person::press(more, {more->width() - 4, more->height() / 2});
                       QCOMPARE(w->property("log").toStringList(), QStringList{"two"});
                   }, expect);
        // With a click in the menu, or by letting go of the button there.
        for (const bool is_drawn : {false, true})
            ROUND_TRIP(button(QToolButton::DelayedPopup),
                       [=](QWidget *w) {
                           auto *more = get<QToolButton>(w, "more");
                           person::press(more, person::middle(more));
                           // From inside the menu's own event loop.
                           auto *poll = new QTimer(w);
                           QObject::connect(poll, &QTimer::timeout, w, [=] {
                               auto *menu = get<QMenu>(w, "moreMenu");
                               if (!menu->isVisible())
                                   return;
                               poll->stop();
                               if (!is_drawn)
                                   return chooseTwo(w);
                               const QPoint at = menu->actionGeometry(get<QAction>(w, "two")).center();
                               for (int i = 8; i >= 0; --i)
                                   person::move(menu, at - QPoint(i, 0));
                               person::release(menu, at);
                           });
                           poll->start(20);
                           QTRY_COMPARE(w->property("log").toStringList(), QStringList{"two"});
                       }, expect);
    }

    void button_clickedWithAKeyHeld()
    {
        ROUND_TRIP(window([](QWidget *w, QLayout *l) {
                       auto *run = add(l, "run", new QPushButton("Run"));
                       QObject::connect(run, &QPushButton::clicked, w, [w] {
                           note(w, QGuiApplication::keyboardModifiers() & Qt::ControlModifier ? "run as administrator" : "run");
                       });
                   }),
                   [](QWidget *w) {
                       auto *run = get<QPushButton>(w, "run");
                       person::click(run, person::middle(run), Qt::LeftButton, Qt::ControlModifier);
                       QTest::qWait(QApplication::doubleClickInterval() + 10);
                       person::click(run);
                   },
                   {{"run.click(modifiers=ctrl)", "run.click()"}});
    }

    // Chinese and Japanese, accents and emojis come whole, not as keys.
    void inputMethod_onAnOwnWidget()
    {
        struct Terminal : QWidget
        {
            Terminal()
            {
                setAttribute(Qt::WA_InputMethodEnabled);
                setFocusPolicy(Qt::StrongFocus);
                setFixedSize(200, 40);
            }
            void inputMethodEvent(QInputMethodEvent *event) override { write(event->commitString()); }
            void keyPressEvent(QKeyEvent *event) override { write(event->text()); }
            void write(const QString &text) { window()->setProperty("log", window()->property("log").toString() + text); }
        };
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "terminal", new Terminal); }),
                   [](QWidget *w) {
                       auto *terminal = get<QWidget>(w, "terminal");
                       terminal->setFocus();
                       for (const char *text : {"ab", "日本"})
                       {
                           QInputMethodEvent shown(QString::fromUtf8(text), {});
                           fixture::sendSpontaneous(terminal, &shown); // it is being chosen still
                           QInputMethodEvent event;
                           event.setCommitString(QString::fromUtf8(text));
                           fixture::sendSpontaneous(terminal, &event);
                       }
                       QCOMPARE(w->property("log").toString(), QString::fromUtf8("ab日本"));
                   },
                   {{QString::fromUtf8("terminal.typeText(text=ab日本)")}, {}, true});
    }

    // The cells only have the number of the day, the same for two months, and the number of the week.
    void calendarWidget()
    {
        ROUND_TRIP(window([](QWidget *w, QLayout *l) {
                       auto *calendar = add(l, "calendar", new QCalendarWidget);
                       calendar->setSelectedDate(QDate(2024, 1, 10));
                       calendar->setMaximumDate(QDate(2024, 3, 2));
                       QObject::connect(calendar, &QCalendarWidget::clicked, w,
                                        [w](QDate day) { note(w, "clicked " + day.toString(Qt::ISODate)); });
                       QObject::connect(calendar, &QCalendarWidget::activated, w,
                                        [w](QDate day) { note(w, "activated " + day.toString(Qt::ISODate)); });
                   }),
                   [](QWidget *w) {
                       auto *calendar = get<QCalendarWidget>(w, "calendar");
                       auto *days = calendar->findChild<QAbstractItemView *>("qt_calendar_calendarview");
                       const auto click = [days](int week, int weekday) { // February 2024 begins on a Thursday
                           person::click(days->viewport(), person::cell(days, days->model()->index(week, weekday)));
                           QTest::qWait(QApplication::doubleClickInterval() + 10);
                       };
                       calendar->setFirstDayOfWeek(Qt::Monday);
                       person::click(calendar->findChild<QToolButton *>("qt_calendar_nextmonth"));
                       click(5, 4); // the 29th
                       click(5, 4); // once more
                       click(5, 5); // a day of March, which is shown then
                       person::key(days, Qt::Key_Left);
                       person::doubleClick(days->viewport(), person::cell(days, days->model()->index(2, 2)));
                       QCOMPARE(w->property("log").toStringList(),
                                (QStringList{"clicked 2024-02-29", "clicked 2024-02-29", "clicked 2024-03-01",
                                             "clicked 2024-02-06", "activated 2024-02-06"}));
                   },
                   {{"qt_calendar_nextmonth.click()", "calendar.selectItem(item=2024-02-29)",
                     "calendar.selectItem(item=2024-02-29)", "calendar.selectItem(item=2024-03-01)",
                     "calendar.selectItem(item=2024-02-29)", "calendar.selectItem(item=2024-02-06)",
                     "calendar.doubleClickItem(item=2024-02-06)"},
                    // A day chosen with the keys is clicked in the replay.
                    {"qt_calendar_calendarview.", "log", "calendar.clicked"}});
    }

    /* ---------------------------- there only for a while ---------------------- */

    // A box in a menu is there while the menu is open, so opening it is a step here.
    void widgetsInMenus()
    {
        ROUND_TRIP(window([](QWidget *w, QLayout *l) {
                       const auto fill = [w](QMenu *menu, const char *name) {
                           auto *box = new QSpinBox;
                           box->setObjectName(name);
                           box->setRange(0, 400);
                           auto *entry = new QWidgetAction(menu);
                           entry->setDefaultWidget(box);
                           menu->addAction(entry);
                           QObject::connect(box, &QSpinBox::valueChanged, w,
                                            [w, name](int value) { note(w, QString("%1 %2").arg(name).arg(value)); });
                       };
                       auto *bar = new QMenuBar;
                       bar->setObjectName("bar");
                       l->setMenuBar(bar);
                       auto *view = bar->addMenu("&View");
                       view->setObjectName("view");
                       auto *zoom = view->addMenu("&Zoom");
                       zoom->setObjectName("zoom");
                       fill(zoom, "percent");
                       auto *font = add(l, "font", new QToolButton);
                       font->setText("Font");
                       font->setPopupMode(QToolButton::InstantPopup);
                       font->setMenu(new QMenu(font));
                       font->menu()->setObjectName("fontMenu");
                       fill(font->menu(), "points");
                   }),
                   [](QWidget *w) {
                       const auto up = [w](const char *name) {
                           auto *box = get<QSpinBox>(w, name);
                           person::click(box, {box->width() - 6, 6});
                       };
                       const auto closeAll = [] {
                           while (auto *popup = QApplication::activePopupWidget())
                               popup->close();
                       };
                       auto *bar = get<QMenuBar>(w, "bar");
                       person::click(bar, bar->actionGeometry(bar->actions()[0]).center());
                       QTRY_VERIFY(get<QMenu>(w, "view")->isVisible());
                       person::choose(get<QMenu>(w, "view"), get<QMenu>(w, "zoom")->menuAction());
                       QTRY_VERIFY(get<QMenu>(w, "zoom")->isVisible());
                       up("percent");
                       up("percent");
                       closeAll();
                       later(50, [=] {
                           up("points");
                           closeAll();
                       });
                       person::click(get<QToolButton>(w, "font"));
                       QCOMPARE(w->property("log").toStringList(), (QStringList{"percent 1", "percent 2", "points 1"}));
                       auto *other = get<QLineEdit>(w, "other");
                       person::click(other); // in the replay this closes the menu
                       person::type(other, "x");
                   },
                   {{"bar.selectItem(item=View/Zoom)", "percent.setValue(value=2)", "font.click()", "points.setValue(value=1)",
                     "other.setText(text=x)"},
                    // The box is told the last value at once, and the menus open and close at other times.
                    {"percent.", "log", "view.", "zoom.", "fontMenu.", "font.", "points.", "focus", "popup"}});
    }

    // Many lists show "delete" only in the row with the mouse.
    void button_thatShowsUnderTheMouse()
    {
        struct Row : QWidget
        {
            QPushButton *remove = new QPushButton("x", this);

            Row()
            {
                setFixedSize(200, 40);
                remove->setObjectName("remove");
                remove->setGeometry(160, 5, 30, 30);
                remove->hide();
                QObject::connect(remove, &QPushButton::clicked, this, [this] { note(window(), "removed"); });
            }
            void enterEvent(QEnterEvent *) override { remove->show(); }
            void leaveEvent(QEvent *) override { remove->hide(); }
        };
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "row", new Row); }),
                   [](QWidget *w) {
                       person::move(get<QLineEdit>(w, "other"), {20, 10}); // it comes from somewhere
                       person::move(get<QWidget>(w, "row"), {20, 20});
                       auto *remove = get<QPushButton>(w, "remove");
                       QVERIFY(remove->isVisible());
                       person::move(remove, person::middle(remove));
                       person::click(remove);
                       person::click(remove);
                   },
                   {{"row.mouseMove(button=none, modifiers=, x=20, y=20)", "remove.click()", "remove.click()"}, {}, true});
    }

    /* ------------------------------ what is disabled -------------------------- */

    // It does nothing, and in the replay it would be refused.
    void disabledButton_clicked()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       add(l, "save", new QPushButton("Save"))->setEnabled(false);
                       add(l, "next", new QPushButton("Next"));
                   }),
                   [](QWidget *w) {
                       person::click(get<QPushButton>(w, "save"));
                       person::click(get<QPushButton>(w, "next"));
                   },
                   {{"next.click()"}});
    }

    // The mouse goes on to what is around it: a card that opens, an area that scrolls.
    void disabledWidgets_passTheMouseOn()
    {
        struct Card : QWidget
        {
            void mousePressEvent(QMouseEvent *) override { note(window(), "card"); }
        };
        ROUND_TRIP(window([](QWidget *w, QLayout *l) {
                       auto *card = add(l, "card", new Card);
                       auto *inside = new QVBoxLayout(card);
                       add(inside, "details", new QLabel("Details"))->setEnabled(false);
                       auto *area = add(l, "area", new QScrollArea);
                       auto *page = new QWidget;
                       page->setFixedSize(200, 2000);
                       auto *amount = new QSpinBox(page);
                       amount->setObjectName("amount");
                       amount->setGeometry(10, 10, 100, 30);
                       amount->setEnabled(false);
                       area->setWidget(page);
                       QObject::connect(area->verticalScrollBar(), &QScrollBar::valueChanged, w,
                                        [w](int value) { note(w, QString("at %1").arg(value)); });
                   }),
                   [](QWidget *w) {
                       person::click(get<QLabel>(w, "details"));
                       person::wheel(get<QSpinBox>(w, "amount"), {20, 10}, -120);
                       QCOMPARE(w->property("log").toStringList().size(), 2);
                   },
                   {.raw = true});
    }

    void tab_thatIsCurrent_tellsItWasClicked()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       auto *tabs = add(l, "tabs", new QTabWidget);
                       tabs->addTab(new QWidget, "One");
                       tabs->addTab(new QWidget, "Two");
                   }),
                   [](QWidget *w) {
                       auto *bar = get<QTabWidget>(w, "tabs")->tabBar();
                       person::click(bar, bar->tabRect(1).center());
                   });
    }

    void toolBoxAndSplitter()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       auto *box = add(l, "toolBox", new QToolBox);
                       for (const char *text : {"A", "B", "C"})
                           box->addItem(new QWidget, text);
                       auto *splitter = add(l, "splitter", new QSplitter);
                       for (int i = 0; i < 2; ++i)
                       {
                           auto *side = new QTextEdit;
                           side->setMinimumWidth(20);
                           splitter->addWidget(side);
                       }
                   }),
                   [](QWidget *w) {
                       auto *box = get<QToolBox>(w, "toolBox");
                       person::click(box->findChildren<QAbstractButton *>("qt_toolbox_toolboxbutton")[1]);
                       auto *handle = get<QSplitter>(w, "splitter")->handle(1);
                       const QPoint from = handle->rect().center();
                       person::press(handle, from);
                       const QPoint start = handle->pos();
                       for (int i = 1; i <= 10; ++i)
                           person::move(handle, from + start + QPoint(4 * i, 0) - handle->pos());
                       person::release(handle, from);
                   });
    }

    /* --------------------------------- tables --------------------------------- */

    void table_wholeRows()
    {
        ROUND_TRIP(peopleTable([](QTableView *t) { t->setSelectionBehavior(QAbstractItemView::SelectRows); }),
                   [](QWidget *w) { clickCell(w, 1, 2); });
    }

    void table_ctrlClicks()
    {
        ROUND_TRIP(peopleTable([](QTableView *t) { t->setSelectionBehavior(QAbstractItemView::SelectRows); }),
                   [](QWidget *w) {
                       clickCell(w, 0, 0);
                       clickCell(w, 2, 0, Qt::ControlModifier);
                       clickCell(w, 3, 0, Qt::ControlModifier);
                       clickCell(w, 0, 0, Qt::ControlModifier);
                   });
    }

    void table_shiftClick()
    {
        ROUND_TRIP(peopleTable(), [](QWidget *w) {
            clickCell(w, 0, 0);
            clickCell(w, 2, 1, Qt::ShiftModifier);
        });
    }

    void table_draggedSelection()
    {
        ROUND_TRIP(peopleTable(),
                   [](QWidget *w) {
                       auto *table = get<QTableView>(w, "table");
                       const auto at = [table](int r, int c) { return person::cell(table, table->model()->index(r, c)); };
                       person::press(table->viewport(), at(0, 0));
                       person::move(table->viewport(), at(1, 0));
                       person::move(table->viewport(), at(2, 1));
                       person::release(table->viewport(), at(2, 1));
                   },
                   // The last cell is pressed here, and the first one there.
                   {{}, {"table.pressed", "table.clicked", "table.activated", "log"}});
    }

    void table_keys()
    {
        ROUND_TRIP(peopleTable(), [](QWidget *w) {
            clickCell(w, 0, 0);
            auto *table = get<QTableView>(w, "table");
            person::key(table, Qt::Key_Down);
            person::key(table, Qt::Key_Down, Qt::ShiftModifier);
            person::key(table, Qt::Key_Right, Qt::ShiftModifier);
        }, {{}, {"table.pressed", "table.clicked", "table.activated", "log"}});
    }

    void table_headerSorts()
    {
        ROUND_TRIP(peopleTable([](QTableView *t) {
                       t->setSortingEnabled(true);
                       t->horizontalHeader()->setObjectName("header");
                   }),
                   [](QWidget *w) {
                       auto *table = get<QTableView>(w, "table");
                       auto *header = table->horizontalHeader();
                       const auto click = [&] {
                           person::click(header->viewport(),
                                         {header->sectionViewportPosition(0) + 20, header->height() / 2});
                           QTest::qWait(QApplication::doubleClickInterval() + 10);
                       };
                       click();
                       click();
                       clickCell(w, 1, 0);
                   });
    }

    // Nothing but the place in the cell tells that it was the button.
    void table_buttonPaintedInACell()
    {
        struct Removes : QStyledItemDelegate
        {
            using QStyledItemDelegate::QStyledItemDelegate;
            bool editorEvent(QEvent *event, QAbstractItemModel *, const QStyleOptionViewItem &option,
                             const QModelIndex &index) override
            {
                if (event->type() != QEvent::MouseButtonRelease
                    || static_cast<QMouseEvent *>(event)->position().x() < option.rect.right() - 20)
                    return false;
                note(option.widget->window(), "remove " + index.data().toString());
                return true;
            }
        };
        ROUND_TRIP(peopleTable([](QTableView *t) { t->setItemDelegate(new Removes(t)); }),
                   [](QWidget *w) {
                       auto *table = get<QTableView>(w, "table");
                       const auto cell = table->visualRect(table->model()->index(1, 0));
                       person::click(table->viewport(), {cell.right() - 8, cell.center().y()});
                       clickCell(w, 2, 0);
                       QVERIFY(w->property("log").toStringList().contains("remove " + table->model()->index(1, 0).data().toString()));
                   });
    }

    static QPoint sectionOf(const QHeaderView *header, int section, int from_middle = 0)
    {
        const int along = header->sectionViewportPosition(section) + header->sectionSize(section) / 2 + from_middle;
        return header->orientation() == Qt::Horizontal ? QPoint(along, header->height() / 2)
                                                       : QPoint(header->width() / 2, along);
    }

    static Make tableWithHeaders(bool sorting)
    {
        return peopleTable([sorting](QTableView *t) {
            t->setSortingEnabled(sorting);
            t->horizontalHeader()->setObjectName("header");
            t->verticalHeader()->setObjectName("rows");
        });
    }

    void header_ctrlAndShiftClicks()
    {
        ROUND_TRIP(tableWithHeaders(false),
                   [](QWidget *w) {
                       auto *table = get<QTableView>(w, "table");
                       const auto click = [](QHeaderView *header, int section, Qt::KeyboardModifiers modifiers) {
                           person::click(header->viewport(), sectionOf(header, section), Qt::LeftButton, modifiers);
                           QTest::qWait(QApplication::doubleClickInterval() + 10);
                       };
                       click(table->horizontalHeader(), 0, {});
                       click(table->horizontalHeader(), 2, Qt::ControlModifier);
                       QCOMPARE(table->selectionModel()->selectedColumns().size(), 2);
                       click(table->verticalHeader(), 0, {});
                       click(table->verticalHeader(), 2, Qt::ShiftModifier);
                       QCOMPARE(table->selectionModel()->selectedRows().size(), 3);
                   },
                   {{"header.clickHeader(orientation=horizontal, section=0)",
                     "header.clickHeader(modifiers=ctrl, orientation=horizontal, section=2)",
                     "rows.clickHeader(orientation=vertical, section=0)",
                     "rows.clickHeader(modifiers=shift, orientation=vertical, section=2)"}});
    }

    // Sorted once, and not a second time the other way round.
    void header_doubleClick()
    {
        ROUND_TRIP(tableWithHeaders(true),
                   [](QWidget *w) {
                       auto *header = get<QTableView>(w, "table")->horizontalHeader();
                       person::doubleClick(header->viewport(), sectionOf(header, 0));
                   },
                   {{"header.clickHeader(orientation=horizontal, section=0)",
                     "header.doubleClickHeader(orientation=horizontal, section=0)"}});
    }

    // With the mouse on the edge between two sections, which belongs to none of them: a double click makes the left one fit.
    void header_resizeAndMove()
    {
        const auto make = [] {
            auto window = tableWithHeaders(true)();
            auto *table = get<QTableView>(window.get(), "table");
            table->setMinimumWidth(500);
            for (auto *header : {table->horizontalHeader(), table->verticalHeader()})
                QObject::connect(header, &QHeaderView::sectionResized, window.get(), [table] {
                    QStringList sizes;
                    for (const auto *each : {table->horizontalHeader(), table->verticalHeader()})
                        for (int i = 0; i < 3; ++i)
                            sizes << QString::number(each->sectionSize(i));
                    table->window()->setProperty("log", sizes);
                });
            table->horizontalHeader()->setSectionsMovable(true);
            table->horizontalHeader()->resizeSection(1, 80);
            return window;
        };
        ROUND_TRIP(make,
                   [](QWidget *w) {
                       auto *header = get<QTableView>(w, "table")->horizontalHeader();
                       auto *rows = get<QTableView>(w, "table")->verticalHeader();
                       const auto edgeOf = [](const QHeaderView *of, int section) {
                           return sectionOf(of, section, of->sectionSize(section) / 2 - 1);
                       };
                       person::drag(header->viewport(), edgeOf(header, 0), {40, 0});
                       person::drag(rows->viewport(), edgeOf(rows, 1), {0, 25});
                       QTest::qWait(QApplication::doubleClickInterval() + 10);
                       person::click(header->viewport(), edgeOf(header, 1)); // and nothing
                       QTest::qWait(QApplication::doubleClickInterval() + 10);
                       person::doubleClick(header->viewport(), edgeOf(header, 1));
                       QVERIFY(header->sectionSize(1) != 80);
                       QTest::qWait(QApplication::doubleClickInterval() + 10);
                       person::drag(header->viewport(), sectionOf(header, 2), {-200, 0});
                       QCOMPARE(header->visualIndex(2), 0);
                   });
        const auto recorded = actionTexts(normalised(record(make, [](QWidget *w) {
                                  auto *header = get<QTableView>(w, "table")->horizontalHeader();
                                  person::drag(header->viewport(), sectionOf(header, 1, 39), {40, 0});
                                  person::drag(header->viewport(), sectionOf(header, 2), {-250, 0});
                              }).events));
        QCOMPARE(recorded, (QStringList{"header.resizeSection(orientation=horizontal, section=1, size=120)",
                                        "header.moveSection(orientation=horizontal, section=2, to=0)"}));
    }

    void table_edited()
    {
        ROUND_TRIP(
            peopleTable([](QTableView *t) {
                t->setEditTriggers(QAbstractItemView::AllEditTriggers);
                t->setSortingEnabled(true);
            }),
            [](QWidget *w) {
                auto *table = get<QTableView>(w, "table");
                clickCell(w, 1, 0);
                person::key(table, Qt::Key_F2);
                auto *line = table->viewport()->findChild<QLineEdit *>();
                person::key(line, Qt::Key_A, Qt::ControlModifier);
                person::type(line, "Zoe");
                person::key(line, Qt::Key_Return);
                QTest::qWait(20);
                clickCell(w, 0, 1);
                person::key(table, Qt::Key_F2);
                auto *age = table->viewport()->findChild<QSpinBox *>();
                person::key(age, Qt::Key_A, Qt::ControlModifier);
                person::type(age, "77");
                person::key(age, Qt::Key_Return);
                QTest::qWait(20);
            },
            // How often the model tells of a change depends on the view's sorting in between.
            {{}, {"table.model.dataChanged", "table.model.layout"}});
    }

    static Make cellTable(QAbstractItemView::EditTriggers triggers)
    {
        return window([triggers](QWidget *, QLayout *l) {
            auto *table = add(l, "table", new QTableWidget(3, 2));
            table->setHorizontalHeaderLabels({"Name", "City"});
            table->setEditTriggers(triggers);
            for (int i = 0; i < 6; ++i)
                table->setItem(i / 2, i % 2, new QTableWidgetItem(QStringLiteral("old%1").arg(i)));
        });
    }

    static void typeInCell(QWidget *w, const QString &text)
    {
        QTest::qWait(20); // the editor opens
        person::key(w, Qt::Key_A, Qt::ControlModifier);
        person::type(w, text);
        QTest::qWait(20);
    }

    // Tab closes one editor and opens the next.
    void table_editedCellAfterCell()
    {
        ROUND_TRIP(cellTable(QAbstractItemView::DoubleClicked),
                   [](QWidget *w) {
                       auto *table = get<QTableWidget>(w, "table");
                       person::doubleClick(table->viewport(), person::cell(table, table->model()->index(0, 0)));
                       typeInCell(w, "Anna");
                       person::key(w, Qt::Key_Tab);
                       typeInCell(w, "Paris");
                       person::key(w, Qt::Key_Tab);
                       typeInCell(w, "Bert");
                       person::key(w, Qt::Key_Return);
                       QTest::qWait(20);
                   },
                   {{"table.selectItem(column=Name, extend=false, item=old0, parent=, row=0)",
                     "table.doubleClickItem(column=Name, item=old0, parent=, row=0)",
                     "table.editItem(column=Name, item=old0, parent=, row=0, text=Anna)",
                     "table.editItem(column=City, item=Anna, parent=, row=0, text=Paris)",
                     "table.editItem(column=Name, item=old2, parent=, row=1, text=Bert)"},
                    // Each text is entered for itself: the cells are not walked through.
                    {"table.currentCellChanged", "table.currentItemChanged", "table.itemSelectionChanged"}});
    }

    // The first cell is open from the start, as it gets the focus.
    void table_clickOpensTheNextEditor()
    {
        ROUND_TRIP(cellTable(QAbstractItemView::AllEditTriggers),
                   [](QWidget *w) {
                       auto *table = get<QTableWidget>(w, "table");
                       for (int row = 0; row < 3; ++row)
                       {
                           person::click(table->viewport(), person::cell(table, table->model()->index(row, 0)));
                           typeInCell(w, QStringLiteral("new%1").arg(row));
                       }
                       leave(w);
                       QTest::qWait(20);
                   },
                   {{"table.editItem(column=Name, item=old0, parent=, row=0, text=new0)",
                     "table.selectItem(column=Name, extend=false, item=old2, parent=, row=1)",
                     "table.editItem(column=Name, item=old2, parent=, row=1, text=new1)",
                     "table.selectItem(column=Name, extend=false, item=old4, parent=, row=2)",
                     "table.editItem(column=Name, item=old4, parent=, row=2, text=new2)"}});
    }

    void table_doubleClick()
    {
        ROUND_TRIP(peopleTable([](QTableView *t) { t->setEditTriggers(QAbstractItemView::NoEditTriggers); }),
                   [](QWidget *w) {
                       auto *table = get<QTableView>(w, "table");
                       person::doubleClick(table->viewport(), person::cell(table, table->model()->index(2, 0)));
                   });
    }

    void table_checkBoxItems()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       auto *list = add(l, "list", new QListWidget);
                       for (const char *text : {"Milk", "Bread"})
                       {
                           auto *item = new QListWidgetItem(text, list);
                           item->setCheckState(Qt::Unchecked);
                       }
                   }),
                   [](QWidget *w) {
                       auto *list = get<QListWidget>(w, "list");
                       const auto rect = list->visualItemRect(list->item(1));
                       person::click(list->viewport(), {rect.left() + 10, rect.center().y()});
                   });
    }

    // 5.4: what lies in a cell was taken for an editor, and left out.
    void table_widgetsInCells()
    {
        ROUND_TRIP(
            window([](QWidget *w, QLayout *l) {
                auto *table = add(l, "table", new QTableWidget(2, 4));
                for (int r = 0; r < 2; ++r)
                {
                    auto *button = new QPushButton("Delete");
                    button->setObjectName(QStringLiteral("delete%1").arg(r));
                    QObject::connect(button, &QPushButton::clicked, w, [w, r] { note(w, QString("delete %1").arg(r)); });
                    table->setCellWidget(r, 0, button);
                    auto *check = new QCheckBox("On");
                    check->setObjectName(QStringLiteral("on%1").arg(r));
                    table->setCellWidget(r, 1, check);
                    auto *box = new QComboBox;
                    box->setObjectName(QStringLiteral("box%1").arg(r));
                    box->addItems({"x", "y"});
                    table->setCellWidget(r, 2, box);
                    auto *line = new QLineEdit;
                    line->setObjectName(QStringLiteral("line%1").arg(r));
                    table->setCellWidget(r, 3, line);
                }
            }),
            [](QWidget *w) {
                person::click(get<QPushButton>(w, "delete1"));
                person::click(get<QCheckBox>(w, "on0"), {8, 8});
                auto *box = get<QComboBox>(w, "box1");
                box->setFocus();
                person::key(box, Qt::Key_Down);
                auto *line = get<QLineEdit>(w, "line0");
                person::click(line);
                person::type(line, "abc");
            },
            {{"delete1.click()", "on0.setChecked(checked=true)", "box1.selectItem(item=y)",
              "line0.setText(text=abc)"}});
    }

    /* ---------------------------------- trees --------------------------------- */

    void tree_expandAndSelect()
    {
        ROUND_TRIP(fruitTree(), [](QWidget *w) {
            auto *tree = get<QTreeView>(w, "tree");
            const auto fruit = tree->model()->index(0, 0);
            person::click(tree->viewport(), branchOf(tree, fruit));
            person::click(tree->viewport(), person::cell(tree, tree->model()->index(1, 0, fruit)));
            person::click(tree->viewport(), branchOf(tree, fruit));
        });
    }

    void tree_doubleClickExpands()
    {
        ROUND_TRIP(fruitTree([](QTreeView *t) { t->setEditTriggers(QAbstractItemView::NoEditTriggers); }),
                   [](QWidget *w) {
                       auto *tree = get<QTreeView>(w, "tree");
                       person::doubleClick(tree->viewport(), person::cell(tree, tree->model()->index(1, 0)));
                   },
                   // Recorded as expandItem and doubleClickItem, so it opens a little earlier; the state tells that it
                   // is open in the end.
                   {{}, {"tree.expanded"}});
    }

    void tree_asteriskOpensEverythingBelow()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       auto *tree = add(l, "tree", new QTreeWidget);
                       for (const char *name : {"a", "b"})
                           new QTreeWidgetItem(new QTreeWidgetItem(new QTreeWidgetItem(tree, {name}), {"below"}), {"last"});
                       tree->setAnimated(false);
                   }),
                   [](QWidget *w) {
                       auto *tree = get<QTreeWidget>(w, "tree");
                       person::click(tree->viewport(), person::cell(tree, tree->model()->index(0, 0)));
                       person::key(tree, Qt::Key_Asterisk);
                   },
                   {.raw = true});
    }

    void tree_keys()
    {
        ROUND_TRIP(fruitTree(),
                   [](QWidget *w) {
                       auto *tree = get<QTreeView>(w, "tree");
                       person::click(tree->viewport(), person::cell(tree, tree->model()->index(0, 0)));
                       person::key(tree, Qt::Key_Right);
                       person::key(tree, Qt::Key_Down);
                       person::key(tree, Qt::Key_Space); // checks it
                   },
                   {{}, {"tree.pressed", "tree.clicked", "tree.activated"}});
    }

    /* ---------------------------------- menus --------------------------------- */

    static Make menuWindow()
    {
        return [] {
            auto window = std::make_unique<QMainWindow>();
            window->setObjectName("window");
            auto *file = window->menuBar()->addMenu("&File");
            file->setObjectName("file");
            auto *open = file->addAction("&Open");
            open->setObjectName("open");
            open->setShortcut(QKeySequence("Ctrl+O"));
            auto *recent = file->addMenu("&Recent");
            recent->setObjectName("recent");
            recent->addAction("a.txt")->setObjectName("a.txt");
            auto *w = window.get();
            QObject::connect(open, &QAction::triggered, w, [w] {
                note(w, QString("open, menu %1").arg(QApplication::activePopupWidget() ? "up" : "down"));
            });
            auto *label = new MenuLabel("Right-click me");
            label->setObjectName("label");
            window->setCentralWidget(label);
            window->resize(400, 300);
            return std::unique_ptr<QWidget>(std::move(window));
        };
    }

    void menuBar()
    {
        ROUND_TRIP(menuWindow(),
                   [](QWidget *w) {
                       auto *bar = static_cast<QMainWindow *>(w)->menuBar();
                       person::click(bar, bar->actionGeometry(bar->actions()[0]).center());
                       QTest::qWait(50);
                       person::choose(get<QMenu>(w, "file"), get<QAction>(w, "open"));
                       QTest::qWait(50);
                       person::key(w, Qt::Key_O, Qt::ControlModifier);
                   },
                   // The replay does not open the menu to get at its entries.
                   {{"open.trigger()", "open.trigger()"}, {"file."}});
    }

    // The entries are made when the menu opens, and have no names of their own.
    void menus_thatFillThemselves()
    {
        const auto make = [] {
            auto window = std::make_unique<QMainWindow>();
            window->setObjectName("window");
            window->menuBar()->setObjectName("bar");
            auto *w = window.get();
            const auto fills = [w](QMenu *menu, const char *name) {
                menu->setObjectName(name);
                QObject::connect(menu, &QMenu::aboutToShow, menu, [w, menu] {
                    menu->clear();
                    for (const QString file : {"a.txt", "b.txt"})
                        QObject::connect(menu->addAction(file), &QAction::triggered, w, [w, file] { note(w, "open " + file); });
                });
            };
            auto *file = window->menuBar()->addMenu("&File");
            file->setObjectName("file");
            fills(file->addMenu("&Old/New"), "recent");
            auto *last = new QToolButton;
            last->setObjectName("last");
            last->setText("Last");
            last->setPopupMode(QToolButton::InstantPopup);
            last->setMenu(new QMenu(last));
            fills(last->menu(), "lastMenu");
            window->setCentralWidget(last);
            window->resize(400, 300);
            return std::unique_ptr<QWidget>(std::move(window));
        };
        ROUND_TRIP(make,
                   [](QWidget *w) {
                       auto *bar = static_cast<QMainWindow *>(w)->menuBar();
                       person::click(bar, bar->actionGeometry(bar->actions()[0]).center());
                       QTRY_VERIFY(get<QMenu>(w, "file")->isVisible());
                       person::choose(get<QMenu>(w, "file"), get<QMenu>(w, "recent")->menuAction());
                       QTRY_VERIFY(get<QMenu>(w, "recent")->isVisible());
                       person::choose(get<QMenu>(w, "recent"), get<QMenu>(w, "recent")->actions()[1]);
                       later(50, [w] { person::choose(get<QMenu>(w, "lastMenu"), get<QMenu>(w, "lastMenu")->actions()[0]); });
                       person::click(get<QToolButton>(w, "last"));
                   },
                   {{"bar.selectItem(item=File/Old\\/New/b.txt)", "lastMenu.selectItem(item=a.txt)"},
                    {"file.", "recent.", "last.", "lastMenu."}});
    }

    // The same entry again is chosen again, so the replay must not turn it off.
    void menus_checkable()
    {
        const auto make = [] {
            auto window = std::make_unique<QMainWindow>();
            window->setObjectName("window");
            auto *w = window.get();
            auto *bar = window->menuBar();
            bar->setObjectName("bar");
            auto *view = bar->addMenu("&View");
            view->setObjectName("view");
            auto *sides = new QActionGroup(view);
            for (const char *name : {"grid", "left", "right"})
            {
                auto *entry = view->addAction(name);
                entry->setObjectName(name);
                entry->setCheckable(true);
                if (name != QString("grid"))
                    sides->addAction(entry);
                QObject::connect(entry, &QAction::triggered, w,
                                 [w, name](bool on) { note(w, QString("%1 %2").arg(name).arg(on)); });
            }
            auto *tools = new QToolBar;
            tools->setObjectName("tools");
            tools->addAction(get<QAction>(w, "grid"));
            window->addToolBar(tools);
            window->resize(400, 300);
            return std::unique_ptr<QWidget>(std::move(window));
        };
        ROUND_TRIP(make,
                   [](QWidget *w) {
                       const auto choose = [w](const char *name) {
                           auto *bar = get<QMenuBar>(w, "bar");
                           person::click(bar, bar->actionGeometry(bar->actions()[0]).center());
                           QTRY_VERIFY(get<QMenu>(w, "view")->isVisible());
                           person::choose(get<QMenu>(w, "view"), get<QAction>(w, name));
                           QTest::qWait(QApplication::doubleClickInterval() + 10);
                       };
                       choose("grid");
                       choose("left");
                       choose("left");
                       auto *tools = get<QToolBar>(w, "tools");
                       person::click(tools->widgetForAction(get<QAction>(w, "grid")));
                       QCOMPARE(w->property("log").toStringList(), (QStringList{"grid 1", "left 1", "left 1", "grid 0"}));
                   },
                   // Not through the menu in the replay, so the bar hears of it at another time.
                   {{"grid.trigger(checked=true)", "left.trigger(checked=true)", "left.trigger()", "grid.trigger(checked=false)"},
                    {"view.", "bar.triggered"}});
    }

    // 5.2: exec() has to end, with the action.
    void contextMenu()
    {
        ROUND_TRIP(menuWindow(),
                   [](QWidget *w) {
                       later(100, [] {
                           auto *menu = qobject_cast<QMenu *>(QApplication::activePopupWidget());
                           person::choose(menu, menu->actions()[0]);
                       });
                       person::click(get<QLabel>(w, "label"), {30, 30}, Qt::RightButton);
                       QTest::qWait(250);
                   },
                   {{"label.openContextMenu(x=30, y=30)", "copy.trigger()"}});
    }

    void contextMenu_byItsKey()
    {
        ROUND_TRIP(peopleTable([](QTableView *table) {
                       table->setContextMenuPolicy(Qt::CustomContextMenu);
                       QObject::connect(table, &QWidget::customContextMenuRequested, table, [table](const QPoint &pos) {
                           note(table->window(), "menu " + table->indexAt(pos).data().toString());
                       });
                   }),
                   [](QWidget *w) {
                       clickCell(w, 2, 0);
                       // What Qt makes of the key: at the current item.
                       auto *table = get<QTableView>(w, "table");
                       const QPoint at = person::cell(table, table->currentIndex());
                       QContextMenuEvent event(QContextMenuEvent::Keyboard, at, table->viewport()->mapToGlobal(at));
                       fixture::sendSpontaneous(table->viewport(), &event);
                   },
                   // The replay asks with the right button.
                   {.differs = {"table.pressed"}});
    }

    /* ---------------------------------- mouse --------------------------------- */

    // A map zooms once for each of them.
    void wheel_manyTurns()
    {
        struct Map : QWidget
        {
            void wheelEvent(QWheelEvent *e) override
            {
                note(window(), QString("%1 %2").arg(e->angleDelta().x()).arg(e->angleDelta().y()));
                e->accept();
            }
        };
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "map", new Map)->setMinimumSize(200, 100); }),
                   [](QWidget *w) {
                       auto *map = get<QWidget>(w, "map");
                       for (int i = 0; i < 4; ++i)
                           person::wheel(map, {20, 20}, 120);
                       person::wheel(map, {20, 20}, -120);
                   },
                   {{"map.wheel(dx=0, dy=480, modifiers=, x=20, y=20)", "map.wheel(dx=0, dy=-120, modifiers=, x=20, y=20)"},
                    {}, true});
    }

    // The label has no use for it, and leaves it to the area around it.
    void wheel_overALabelInAScrollArea()
    {
        ROUND_TRIP(window([](QWidget *w, QLayout *l) {
                       auto *area = add(l, "area", new QScrollArea);
                       auto *text = new QLabel("Terms and conditions");
                       text->setObjectName("text");
                       text->setFixedSize(200, 2000);
                       area->setWidget(text);
                       QObject::connect(area->verticalScrollBar(), &QScrollBar::valueChanged, w,
                                        [w](int value) { note(w, QString("at %1").arg(value)); });
                   }),
                   [](QWidget *w) {
                       for (int i = 0; i < 3; ++i) // the mouse stays where it is, and the label moves
                           person::wheel(get<QScrollArea>(w, "area")->viewport(), {20, 10}, -120);
                       QCOMPARE(w->property("log").toStringList().size(), 3);
                   },
                   {.raw = true});
    }

    void backAndForwardButtons()
    {
        struct Pages : QWidget
        {
            void mousePressEvent(QMouseEvent *e) override
            {
                note(window(), e->button() == Qt::BackButton ? "back" : e->button() == Qt::ForwardButton ? "forward" : "?");
            }
        };
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "pages", new Pages)->setMinimumSize(200, 100); }),
                   [](QWidget *w) {
                       auto *pages = get<QWidget>(w, "pages");
                       person::click(pages, {20, 20}, Qt::BackButton);
                       person::click(pages, {20, 20}, Qt::ForwardButton);
                   },
                   {{"pages.mouseClick(button=back, modifiers=, x=20, y=20)",
                     "pages.mouseClick(button=forward, modifiers=, x=20, y=20)"}, {}, true});
    }

    void menuBar_entryWithoutAMenu()
    {
        ROUND_TRIP(window([](QWidget *w, QLayout *l) {
                       auto *bar = new QMenuBar;
                       bar->setObjectName("bar");
                       l->setMenuBar(bar);
                       auto *help = bar->addAction("&Help");
                       help->setObjectName("help");
                       QObject::connect(help, &QAction::triggered, w, [w] { note(w, "help"); });
                   }),
                   [](QWidget *w) {
                       auto *bar = get<QMenuBar>(w, "bar");
                       person::click(bar, bar->actionGeometry(bar->actions()[0]).center());
                   },
                   {{"help.trigger()"}});
    }

    void contextMenu_submenu()
    {
        ROUND_TRIP(menuWindow(),
                   [](QWidget *w) {
                       later(100, [] {
                           auto *menu = qobject_cast<QMenu *>(QApplication::activePopupWidget());
                           auto *more = menu->actions()[1]->menu();
                           person::choose(menu, menu->actions()[1]);
                           QTest::qWait(300);
                           person::choose(more, more->actions()[0]);
                       });
                       person::click(get<QLabel>(w, "label"), {30, 30}, Qt::RightButton);
                       QTest::qWait(500);
                   },
                   {{"label.openContextMenu(x=30, y=30)", "paste.trigger()"}});
    }

    /* --------------------------------- dialogs -------------------------------- */

    static Make dialogWindow()
    {
        return window([](QWidget *w, QLayout *l) {
            auto *edit = add(l, "edit", new QPushButton("Edit…"));
            QObject::connect(edit, &QPushButton::clicked, w, [w] {
                QDialog dialog(w);
                dialog.setObjectName("dialog");
                dialog.setWindowTitle("Edit");
                auto *layout = new QVBoxLayout(&dialog);
                auto *name = add(layout, "name", new QLineEdit);
                auto *ok = add(layout, "ok", new QPushButton("OK"));
                auto *remove = add(layout, "remove", new QPushButton("Remove"));
                QObject::connect(ok, &QPushButton::clicked, &dialog, &QDialog::accept);
                QObject::connect(remove, &QPushButton::clicked, &dialog, [&dialog, w] {
                    const auto answer = QMessageBox::question(&dialog, "Sure", "Remove it?");
                    note(w, answer == QMessageBox::Yes ? "removed" : "kept");
                });
                note(w, dialog.exec() == QDialog::Accepted ? "ok " + name->text() : QString("cancelled"));
            });
        });
    }

    void dialog()
    {
        ROUND_TRIP(dialogWindow(),
                   [](QWidget *w) {
                       later(100, [] {
                           auto *dialog = QApplication::activeModalWidget();
                           auto *name = get<QLineEdit>(dialog, "name");
                           person::click(name);
                           person::type(name, "Bob");
                           person::click(get<QPushButton>(dialog, "ok"));
                       });
                       person::click(get<QPushButton>(w, "edit"));
                       QTest::qWait(50);
                       leave(w);
                   },
                   {{"edit.click()", "name.setText(text=Bob)", "ok.click()"}});
    }

    void dialogInDialog()
    {
        ROUND_TRIP(dialogWindow(), [](QWidget *w) {
            later(100, [] {
                auto *dialog = QApplication::activeModalWidget();
                later(100, [] {
                    auto *box = qobject_cast<QMessageBox *>(QApplication::activeModalWidget());
                    person::click(box->button(QMessageBox::Yes));
                });
                person::click(get<QPushButton>(dialog, "remove"));
                later(50, [dialog] { person::key(dialog, Qt::Key_Escape); });
            });
            person::click(get<QPushButton>(w, "edit"));
            QTest::qWait(50);
        }, {{}, {}, true}); // Escape is a key
    }

    /* ------------------------------- own widgets ------------------------------ */

    void canvas()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) { add(l, "canvas", new Canvas); }),
                   [](QWidget *w) {
                       auto *canvas = get<QWidget>(w, "canvas");
                       person::click(canvas, {20, 30});
                       person::type(canvas, "aB");
                       QTest::qWait(QApplication::doubleClickInterval() + 10);
                       person::doubleClick(canvas, {60, 30});
                       person::wheel(canvas, {60, 30}, -120);
                       QTest::qWait(20);
                   },
                   {{}, {}, true});
    }

    // Nodes of a diagram and title bars of one's own do this, and QMdiSubWindow.
    void widgetThatFollowsTheMouse()
    {
        class Node : public QWidget
        {
        public:
            using QWidget::QWidget;

        protected:
            void mousePressEvent(QMouseEvent *e) override { m_from = e->position().toPoint(); }
            void mouseMoveEvent(QMouseEvent *e) override { move(mapToParent(e->position().toPoint() - m_from)); }
            void mouseReleaseEvent(QMouseEvent *) override
            {
                note(window(), QStringLiteral("at %1,%2").arg(x()).arg(y()));
            }

        private:
            QPoint m_from;
        };
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       auto *area = add(l, "area", new QWidget);
                       area->setFixedSize(300, 200);
                       auto *node = new Node(area);
                       node->setObjectName("node");
                       node->setGeometry(10, 10, 60, 30);
                   }),
                   [](QWidget *w) { person::drag(get<QWidget>(w, "node"), {10, 10}, {120, 80}); },
                   {.actions = {"node.drag(button=left, modifiers=, x1=10, x2=130, y1=10, y2=90)"}, .raw = true});
    }

    /* ------------------------- widgets in a graphics scene -------------------- */

    static Make sceneWindow(const std::function<QWidget *(QWidget *)> &make)
    {
        return window([make](QWidget *w, QLayout *l) {
            auto *view = add(l, "view", new QGraphicsView);
            auto *scene = new QGraphicsScene(view);
            auto *frame = scene->addRect(0, 0, 200, 120);
            frame->setFlag(QGraphicsItem::ItemIsMovable);
            auto *inner = scene->addWidget(make(w));
            inner->setParentItem(frame);
            inner->setPos(20, 20);
            view->setScene(scene);
        });
    }

    // A point of a widget in the scene, as the view has it.
    static QPoint inView(QWidget *w, QWidget *inner, const QPoint &pos)
    {
        auto *view = get<QGraphicsView>(w, "view");
        return view->mapFromScene(inner->graphicsProxyWidget()->mapToScene(pos));
    }

    static QWidget *innerOf(QWidget *w)
    {
        for (auto *item : get<QGraphicsView>(w, "view")->scene()->items())
            if (auto *proxy = qgraphicsitem_cast<QGraphicsProxyWidget *>(item))
                return proxy->widget();
        return nullptr;
    }

    // The click comes to the view and to the button: it is one step.
    void buttonInAScene()
    {
        ROUND_TRIP(sceneWindow([](QWidget *w) {
                       auto *button = new QPushButton("Add");
                       button->setObjectName("add");
                       QObject::connect(button, &QPushButton::clicked, w, [w] { note(w, "added"); });
                       return button;
                   }),
                   [](QWidget *w) {
                       auto *button = innerOf(w);
                       person::click(get<QGraphicsView>(w, "view")->viewport(), inView(w, button, person::middle(button)));
                   },
                   {{"add.click()"}});
    }

    void fieldInAScene()
    {
        ROUND_TRIP(sceneWindow([](QWidget *w) {
                       auto *name = new QLineEdit;
                       name->setObjectName("name");
                       QObject::connect(name, &QLineEdit::editingFinished, w, [=] { note(w, "stored " + name->text()); });
                       return name;
                   }),
                   [](QWidget *w) {
                       auto *name = innerOf(w);
                       person::click(get<QGraphicsView>(w, "view")->viewport(), inView(w, name, person::middle(name)));
                       person::type(w, "Al");
                       person::key(w, Qt::Key_Return);
                   });
    }

    // The label leaves the mouse to what it lies on.
    void labelInAScene_movesItsItem()
    {
        ROUND_TRIP(sceneWindow([](QWidget *) { return new QLabel("Title"); }),
                   [](QWidget *w) {
                       auto *view = get<QGraphicsView>(w, "view");
                       auto *label = innerOf(w);
                       person::drag(view->viewport(), inView(w, label, {5, 5}), {30, 20});
                       const auto at = label->graphicsProxyWidget()->parentItem()->pos();
                       note(w, QStringLiteral("at %1,%2").arg(at.x()).arg(at.y()));
                   },
                   {.differs = {"log"}});
    }

    // Two alike widgets without a name: the query has to say which one.
    // A label in a cell takes no clicks: they are the table's.
    void table_labelInACell()
    {
        ROUND_TRIP(peopleTable([](QTableView *table) {
                       auto *label = new QLabel("a label");
                       table->setIndexWidget(table->model()->index(1, 2), label);
                   }),
                   [](QWidget *w) {
                       clickCell(w, 3, 0);
                       clickCell(w, 1, 2);
                   },
                   // There is no point of this cell to click on that is not the label's.
                   {.actions = {"table.selectItem(column=Name, extend=false, item=Bob, parent=, row=3)",
                                "table.selectItem(column=City, extend=false, item=Alice, parent=, row=1)"}});
    }

    // Sorted the other way in the replay: the text finds the row, its number would not.
    void item_whereItIsNow()
    {
        const auto person = [](QWidget *w) { clickCell(w, 0, 0); };
        const auto first = record(peopleTable(), person);
        QCOMPARE(first.events.size(), 1);
        const auto second = play(peopleTable([](QTableView *table) { table->sortByColumn(0, Qt::AscendingOrder); }),
                                 first.events);
        QCOMPARE(second.error, QString());
        QVERIFY(first.state.contains("log = clicked Carol"));
        QVERIFY(second.state.contains("log = clicked Carol"));
    }

    void buttonThatDeletesItself()
    {
        ROUND_TRIP(window([](QWidget *w, QLayout *l) {
                       auto *button = add(l, "gone", new QPushButton("Remove"));
                       QObject::connect(button, &QPushButton::clicked, w, [w, button] {
                           note(w, "removed");
                           delete button;
                       });
                       auto *field = add(l, "field", new QLineEdit);
                       QObject::connect(field, &QLineEdit::returnPressed, field, &QObject::deleteLater);
                   }),
                   [](QWidget *w) {
                       person::click(get<QPushButton>(w, "gone"));
                       person::click(get<QLineEdit>(w, "field"));
                       person::key(get<QLineEdit>(w, "field"), Qt::Key_Return);
                       QTest::qWait(20);
                   });
    }

    void twins()
    {
        ROUND_TRIP(window([](QWidget *w, QLayout *l) {
                       for (int i = 0; i < 2; ++i)
                       {
                           auto *side = new QWidget;
                           auto *inner = new QVBoxLayout(side);
                           auto *button = new QPushButton("Add");
                           QObject::connect(button, &QPushButton::clicked, w, [w, i] { note(w, QString("add %1").arg(i)); });
                           inner->addWidget(button);
                           l->addWidget(side);
                       }
                   }),
                   [](QWidget *w) { person::click(w->findChildren<QPushButton *>()[1]); });
    }
};

QTEST_MAIN(RoundtripTests)
#include "roundtrip_tests.moc"
