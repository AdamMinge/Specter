/* ----------------------------------- Local -------------------------------- */
#include "record/fixture.h"
/* --------------------------------- Standard ------------------------------- */
#include <functional>
/* -------------------------------------------------------------------------- */

using namespace specter;
using namespace fixture;

// Recorded queries must be replayable the way a generated script uses them: through
// ObjectService.Find (Searcher::getObjects) and ScriptModule.waitForObject, which requires
// EXACTLY ONE match, in the state the application is in when the step is replayed.

namespace
{
    // Same lookup as ObjectService.Find (service/utils.cpp tryGetObjects).
    QObjectList findAll(const Searcher &searcher, const RecordedEvent &event)
    {
        return searcher.getObjects(ObjectQuery::fromString(event.object.query));
    }

    QString describe(const RecordedEvent &event, const QObjectList &found)
    {
        QStringList names;
        for (auto *o : found)
            names << QStringLiteral("%1(%2)").arg(o->metaObject()->className(), o->objectName());
        return QStringLiteral("%1: %2 match(es) [%3] for %4")
            .arg(event.action)
            .arg(found.size())
            .arg(names.join(", "), event.object.query);
    }

    QList<RecordedEvent> withAction(const QList<RecordedEvent> &events, const QString &action)
    {
        QList<RecordedEvent> out;
        for (const auto &e : events)
            if (e.action == action)
                out << e;
        return out;
    }

    // An unnamed QWidget subclass whose class name begins with "QWidget".
    class QWidgetCanvas : public QWidget
    {
        Q_OBJECT

    public:
        using QWidget::QWidget;
    };

    // A "Delete" button and a Ctrl+D action whose slots (connected before any recording)
    // change the trigger's label/state and then ask for confirmation in a nested
    // QMessageBox loop. onBoxShown runs inside that loop (the user's second click).
    struct ConfirmWindow : QWidget
    {
        QPushButton *del = new QPushButton("Delete", this);
        QLineEdit *edit = new QLineEdit(this);
        QAction *deleteAction = new QAction("Delete row", this);
        std::function<void(QMessageBox *)> onBoxShown;
        QStringList answers;

        ConfirmWindow()
        {
            setObjectName("confirmWindow");
            auto *layout = new QVBoxLayout(this);
            del->setObjectName("deleteButton");
            edit->setObjectName("edit");
            layout->addWidget(del);
            layout->addWidget(edit);
            deleteAction->setObjectName("deleteAction");
            deleteAction->setShortcut(QKeySequence(Qt::CTRL | Qt::Key_D));
            addAction(deleteAction);
            connect(del, &QPushButton::clicked, this, [this] {
                del->setText("Deleting...");
                del->setEnabled(false);
                confirm();
            });
            connect(deleteAction, &QAction::triggered, this, [this] {
                deleteAction->setText("Deleting...");
                confirm();
            });
            show();
            if (!QTest::qWaitForWindowExposed(this))
                qWarning("confirm window was not exposed");
        }

        void reset()
        {
            del->setText("Delete");
            del->setEnabled(true);
            deleteAction->setText("Delete row");
        }

        void confirm()
        {
            QMessageBox box(QMessageBox::Question, "Confirm", "Delete the row?",
                            QMessageBox::Yes | QMessageBox::No, this);
            box.setObjectName("confirmBox");
            QTimer::singleShot(50, &box, [this, &box] {
                if (onBoxShown)
                    onBoxShown(&box);
            });
            // Safety net: a wrong implementation must fail, not hang.
            QTimer::singleShot(3000, &box, [&box] { box.reject(); });
            answers << (box.exec() == QMessageBox::Yes ? "yes" : "no");
        }
    };
} // namespace

#define VERIFY_UNIQUE(searcher, event, expected)                                           \
    do                                                                                     \
    {                                                                                      \
        const auto found_ = findAll((searcher), (event));                                  \
        QVERIFY2(found_.size() == 1 && found_.first() == (expected),                       \
                 qPrintable(describe((event), found_)));                                   \
    } while (false)

class ResolverTests : public QObject
{
    Q_OBJECT

private slots:
    // C1: the app's own clicked slot (connected first) hides the dialog before the
    // recorder's slot runs; the query must describe the button as it was when clicked.
    void dialogOk_acceptHidesButton()
    {
        QDialog dialog;
        dialog.setObjectName("dialog");
        auto *layout = new QVBoxLayout(&dialog);
        auto *ok = new QPushButton("OK", &dialog);
        ok->setObjectName("okButton");
        layout->addWidget(ok);
        connect(ok, &QPushButton::clicked, &dialog, &QDialog::accept);
        dialog.show();
        QVERIFY(QTest::qWaitForWindowExposed(&dialog));

        RecorderHarness h;
        h.start();
        QTest::mouseClick(ok, Qt::LeftButton);
        const auto clicks = withAction(h.drain(), actions::Click);
        QVERIFY(!dialog.isVisible());
        QCOMPARE(clicks.size(), 1);

        dialog.show(); // replay starts with the dialog open
        QVERIFY(QTest::qWaitForWindowExposed(&dialog));
        VERIFY_UNIQUE(*h.searcher, clicks[0], ok);
    }

    // C1: a Start button whose slot renames it "Stop" (and back).
    void startStop_renamesItself()
    {
        QWidget window;
        window.setObjectName("startStopWindow");
        auto *layout = new QVBoxLayout(&window);
        auto *toggle = new QPushButton("Start", &window);
        toggle->setObjectName("toggle");
        layout->addWidget(toggle);
        connect(toggle, &QPushButton::clicked, toggle, [toggle] {
            toggle->setText(toggle->text() == "Start" ? "Stop" : "Start");
        });
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));

        RecorderHarness h;
        h.start();
        QTest::mouseClick(toggle, Qt::LeftButton);
        QTest::mouseClick(toggle, Qt::LeftButton);
        const auto clicks = withAction(h.drain(), actions::Click);
        h.recorder.stop();
        QCOMPARE(clicks.size(), 2);

        toggle->setText("Start");
        Replayer replayer;
        for (const auto &e : clicks)
        {
            VERIFY_UNIQUE(*h.searcher, e, toggle);
            QVERIFY(replayer.perform(toggle, e.action, e.args).error.isEmpty());
        }
        QCOMPARE(toggle->text(), QString("Start"));
    }

    // C1: a button that disables itself.
    void button_disablesItself()
    {
        QWidget window;
        window.setObjectName("disableWindow");
        auto *layout = new QVBoxLayout(&window);
        auto *button = new QPushButton("Once", &window);
        button->setObjectName("once");
        layout->addWidget(button);
        connect(button, &QPushButton::clicked, button, [button] { button->setEnabled(false); });
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));

        RecorderHarness h;
        h.start();
        QTest::mouseClick(button, Qt::LeftButton);
        const auto clicks = withAction(h.drain(), actions::Click);
        QCOMPARE(clicks.size(), 1);

        button->setEnabled(true);
        VERIFY_UNIQUE(*h.searcher, clicks[0], button);
    }

    // C1: a QAction whose slot renames it, triggered through its shortcut.
    void action_renamesItselfViaShortcut()
    {
        QWidget window;
        window.setObjectName("actionWindow");
        auto *layout = new QVBoxLayout(&window);
        auto *edit = new QLineEdit(&window);
        edit->setObjectName("edit");
        layout->addWidget(edit);
        auto *action = new QAction("Start", &window);
        action->setObjectName("toggleAction");
        action->setShortcut(QKeySequence(Qt::CTRL | Qt::Key_T));
        window.addAction(action);
        connect(action, &QAction::triggered, action, [action] {
            action->setText(action->text() == "Start" ? "Stop" : "Start");
        });
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));
        window.activateWindow();
        edit->setFocus();

        RecorderHarness h;
        h.start();
        QTest::keyClick(edit, Qt::Key_T, Qt::ControlModifier);
        const auto triggers = withAction(h.drain(), actions::Trigger);
        QCOMPARE(action->text(), QString("Stop"));
        QCOMPARE(triggers.size(), 1);

        action->setText("Start");
        VERIFY_UNIQUE(*h.searcher, triggers[0], action);
    }

    // C1: a menu item whose slot renames it; the menu closes (hides) when it triggers.
    void action_renamesItselfViaMenu()
    {
        QWidget window;
        window.setObjectName("menuWindow");
        window.resize(200, 100);
        auto *menu = new QMenu(&window);
        menu->setObjectName("menu");
        auto *action = menu->addAction("Start");
        action->setObjectName("toggleAction");
        connect(action, &QAction::triggered, action, [action] {
            action->setText(action->text() == "Start" ? "Stop" : "Start");
        });
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));
        menu->popup(window.mapToGlobal(QPoint(10, 10)));
        QVERIFY(QTest::qWaitForWindowExposed(menu));

        RecorderHarness h;
        h.start();
        person::choose(menu, action);
        const auto triggers = withAction(h.drain(), actions::Trigger);
        QCOMPARE(action->text(), QString("Stop"));
        QCOMPARE(triggers.size(), 1);

        action->setText("Start");
        VERIFY_UNIQUE(*h.searcher, triggers[0], action);
    }

    // Unnamed pages of a QStackedWidget hold identically named buttons: the query must
    // still pick the clicked one (its page's visibility tells them apart), even though
    // the click itself switches the page.
    void stackedPages_duplicateNames()
    {
        QWidget window;
        window.setObjectName("stackWindow");
        auto *layout = new QVBoxLayout(&window);
        auto *stack = new QStackedWidget(&window);
        stack->setObjectName("stack");
        layout->addWidget(stack);
        QList<QPushButton *> buttons;
        for (int i = 0; i < 2; ++i)
        {
            auto *page = new QWidget;
            auto *pageLayout = new QVBoxLayout(page);
            auto *go = new QPushButton("Go", page);
            go->setObjectName("go");
            pageLayout->addWidget(go);
            stack->addWidget(page);
            buttons << go;
            connect(go, &QPushButton::clicked, stack, [stack, i] { stack->setCurrentIndex(1 - i); });
        }
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));

        RecorderHarness h;
        h.start();
        QTest::mouseClick(buttons[0], Qt::LeftButton);
        QCOMPARE(stack->currentIndex(), 1);
        QTest::mouseClick(buttons[1], Qt::LeftButton);
        const auto clicks = withAction(h.drain(), actions::Click);
        h.recorder.stop();
        QCOMPARE(clicks.size(), 2);

        stack->setCurrentIndex(0);
        Replayer replayer;
        for (int i = 0; i < 2; ++i)
        {
            VERIFY_UNIQUE(*h.searcher, clicks[i], buttons[i]);
            QVERIFY(replayer.perform(buttons[i], clicks[i].action, clicks[i].args).error.isEmpty());
        }
        QCOMPARE(stack->currentIndex(), 0);
    }

    // M2: regex metacharacters in an objectName.
    void objectName_withRegexMetacharacters()
    {
        QWidget window;
        window.setObjectName("meta.Window");
        auto *layout = new QVBoxLayout(&window);
        auto *button = new QPushButton("Save", &window);
        button->setObjectName("save(1).btn+[x]");
        layout->addWidget(button);
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));

        RecorderHarness h;
        h.start();
        QTest::mouseClick(button, Qt::LeftButton);
        const auto clicks = withAction(h.drain(), actions::Click);
        QCOMPARE(clicks.size(), 1);
        VERIFY_UNIQUE(*h.searcher, clicks[0], button);
    }

    // M2: an unnamed QWidget canvas holding an unnamed QWidget (path prefix), next to a
    // QWidget subclass whose class name starts with "QWidget" and to containers.
    void canvas_unnamedNestedWidgets()
    {
        QWidget window;
        window.setObjectName("canvasWindow");
        window.resize(400, 300);
        auto *canvas = new QWidget(&window); // first child: order_index 0
        canvas->setGeometry(0, 0, 200, 120);
        auto *inner = new QWidget(canvas); // first child of the canvas: order_index 0
        inner->setGeometry(0, 0, 10, 10);
        auto *sub = new QWidgetCanvas(canvas);
        sub->setGeometry(150, 0, 10, 10);
        auto *stack = new QStackedWidget(&window);
        stack->setGeometry(0, 130, 100, 50);
        stack->addWidget(new QWidget);
        auto *tabs = new QTabWidget(&window);
        tabs->setGeometry(200, 130, 100, 100);
        tabs->addTab(new QWidget, "One");
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));

        RecorderHarness h;
        h.start();
        QTest::mouseClick(canvas, Qt::LeftButton, Qt::NoModifier, QPoint(80, 80));
        const auto events = h.drain();
        int checked = 0;
        for (const auto &e : events)
        {
            if (!e.raw)
                continue;
            VERIFY_UNIQUE(*h.searcher, e, canvas);
            ++checked;
        }
        QVERIFY(checked >= 2); // press + release
    }

    // I3: the order_index of a parentless top-level window must not depend on the
    // process's QSet hash order. Every iteration recreates the windows (as a replay in
    // another process would) in a different creation order.
    void topLevels_twoParentlessWindows()
    {
        RecordedEvent recorded;
        {
            QWidget alpha;
            alpha.setObjectName("alphaWindow");
            QWidget beta;
            beta.setObjectName("betaWindow");
            alpha.show();
            beta.show();
            QVERIFY(QTest::qWaitForWindowExposed(&alpha));
            QVERIFY(QTest::qWaitForWindowExposed(&beta));
            RecorderHarness h;
            h.start();
            // The user closes it through the window system (a spontaneous close event).
            QCloseEvent close;
            QSpontaneKeyEvent::setSpontaneous(&close);
            QApplication::instance()->notify(&alpha, &close); // sendEvent would clear it
            const auto closes = withAction(h.drain(), actions::CloseWindow);
            QCOMPARE(closes.size(), 1);
            recorded = closes[0];
        }
        auto searcher = makeSearcher();
        for (int i = 0; i < 16; ++i)
        {
            std::vector<std::unique_ptr<QObject>> padding(i);
            for (auto &p : padding)
                p = std::make_unique<QObject>();
            std::unique_ptr<QWidget> alpha, beta;
            if (i % 2)
            {
                beta = std::make_unique<QWidget>();
                alpha = std::make_unique<QWidget>();
            }
            else
            {
                alpha = std::make_unique<QWidget>();
                beta = std::make_unique<QWidget>();
            }
            alpha->setObjectName("alphaWindow");
            beta->setObjectName("betaWindow");
            alpha->show();
            beta->show();
            VERIFY_UNIQUE(*searcher, recorded, alpha.get());
        }
    }

    // A1: a Delete button whose slot (connected before recording) renames and disables
    // it, then asks for confirmation in a nested QMessageBox loop. The user's click on
    // "Yes" happens while the Delete slot has not returned yet. Recorded: the Delete click
    // with its pre-slot query, then the Yes click, in that order; both replay.
    void deleteButton_confirmsInNestedMessageBox()
    {
        ConfirmWindow window;
        window.onBoxShown = [](QMessageBox *box) {
            QTest::mouseClick(box->button(QMessageBox::Yes), Qt::LeftButton);
        };

        RecorderHarness h;
        h.start();
        QTest::mouseClick(window.del, Qt::LeftButton);
        QCOMPARE(window.answers, QStringList{"yes"});
        const auto clicks = withAction(h.drain(), actions::Click);
        h.recorder.stop();
        QCOMPARE(clicks.size(), 2);
        QVERIFY2(clicks[0].object.query.contains("\"Delete\""), qPrintable(clicks[0].object.query));
        QVERIFY2(clicks[1].object.query.contains("Yes"), qPrintable(clicks[1].object.query));

        // Replay: the Delete click opens the message box again, the Yes step finds its
        // button inside the nested loop.
        window.reset();
        VERIFY_UNIQUE(*h.searcher, clicks[0], window.del);
        Replayer replayer;
        QString yesError = "message box not shown";
        window.onBoxShown = [&](QMessageBox *box) {
            const auto found = findAll(*h.searcher, clicks[1]);
            if (found.size() != 1 || found.first() != box->button(QMessageBox::Yes))
            {
                yesError = describe(clicks[1], found);
                box->reject();
                return;
            }
            yesError = replayer.perform(found.first(), clicks[1].action, clicks[1].args).error;
        };
        QVERIFY(replayer.perform(window.del, clicks[0].action, clicks[0].args).error.isEmpty());
        QVERIFY2(yesError.isEmpty(), qPrintable(yesError));
        QCOMPARE(window.answers, (QStringList{"yes", "yes"}));
    }

    // A1 with a key answering the nested box: Esc on the box's focused button is an
    // unexplained key (I2; the box closes itself programmatically, which is not recorded).
    // It must still come after the Delete click that opened the box, which is recorded
    // only once the nested loop has returned.
    void deleteButton_nestedMessageBoxAnsweredWithEscape()
    {
        ConfirmWindow window;
        window.onBoxShown = [](QMessageBox *box) {
            QWidget *focus = QApplication::focusWidget();
            QTest::keyClick(focus ? focus : box, Qt::Key_Escape);
        };

        RecorderHarness h;
        h.start();
        QTest::mouseClick(window.del, Qt::LeftButton);
        QCOMPARE(window.answers, QStringList{"no"});
        const auto events = h.drain();
        h.recorder.stop();
        QStringList actionsSeen;
        for (const auto &e : events)
            actionsSeen << e.action;
        QVERIFY2(actionsSeen == (QStringList{"click", "keyPress", "keyRelease"}),
                 qPrintable(actionsSeen.join(", ")));
        QVERIFY2(events[0].object.query.contains("\"Delete\""), qPrintable(events[0].object.query));
        QCOMPARE(events[1].args.value("key").toInt(), int(Qt::Key_Escape));
        QVERIFY2(events[1].object.query.contains("confirmBox"), qPrintable(events[1].object.query));
    }

    // A1: the same through a QAction shortcut whose slot renames the action.
    void deleteAction_confirmsInNestedMessageBox()
    {
        ConfirmWindow window;
        window.onBoxShown = [](QMessageBox *box) {
            QTest::mouseClick(box->button(QMessageBox::Yes), Qt::LeftButton);
        };
        window.activateWindow();
        window.edit->setFocus();

        RecorderHarness h;
        h.start();
        QTest::keyClick(window.edit, Qt::Key_D, Qt::ControlModifier);
        QCOMPARE(window.answers, QStringList{"yes"});
        const auto events = h.drain();
        h.recorder.stop();
        QList<RecordedEvent> semantic;
        for (const auto &e : events)
            if (e.action == actions::Trigger || e.action == actions::Click)
                semantic << e;
        QCOMPARE(semantic.size(), 2);
        QCOMPARE(semantic[0].action, QString(actions::Trigger));
        QCOMPARE(semantic[1].action, QString(actions::Click));

        window.reset();
        VERIFY_UNIQUE(*h.searcher, semantic[0], window.deleteAction);
    }

    // A1: Space and Enter activate a button that renames itself.
    void button_keyboardActivation_renamesItself()
    {
        QDialog dialog;
        dialog.setObjectName("keyDialog");
        auto *layout = new QVBoxLayout(&dialog);
        auto *toggle = new QPushButton("Start", &dialog);
        toggle->setObjectName("toggle");
        toggle->setAutoDefault(true);
        layout->addWidget(toggle);
        connect(toggle, &QPushButton::clicked, toggle, [toggle] {
            toggle->setText(toggle->text() == "Start" ? "Stop" : "Start");
        });
        dialog.show();
        QVERIFY(QTest::qWaitForWindowExposed(&dialog));
        dialog.activateWindow();
        toggle->setFocus();

        RecorderHarness h;
        h.start();
        QTest::keyClick(toggle, Qt::Key_Space);
        QTest::keyClick(toggle, Qt::Key_Return);
        const auto clicks = withAction(h.drain(), actions::Click);
        h.recorder.stop();
        QCOMPARE(clicks.size(), 2);
        toggle->setText("Start");
        VERIFY_UNIQUE(*h.searcher, clicks[0], toggle);
        toggle->setText("Stop");
        VERIFY_UNIQUE(*h.searcher, clicks[1], toggle);
    }

    // A2: an action added directly to a menu bar (the bar is the owner).
    void menuBarAction_renamesItself()
    {
        QWidget window;
        window.setObjectName("barWindow");
        window.resize(300, 100);
        auto *layout = new QVBoxLayout(&window);
        auto *bar = new QMenuBar(&window);
        bar->setNativeMenuBar(false);
        bar->setObjectName("bar");
        layout->setMenuBar(bar);
        layout->addWidget(new QLabel("body", &window));
        bar->addMenu("File")->addAction("Quit");
        auto *action = bar->addAction("Start");
        action->setObjectName("barAction");
        connect(action, &QAction::triggered, action, [action] {
            action->setText(action->text() == "Start" ? "Stop" : "Start");
        });
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));

        RecorderHarness h;
        h.start();
        QTest::mouseClick(bar, Qt::LeftButton, Qt::NoModifier, bar->actionGeometry(action).center());
        const auto triggers = withAction(h.drain(), actions::Trigger);
        QCOMPARE(action->text(), QString("Stop"));
        QCOMPARE(triggers.size(), 1);

        action->setText("Start");
        VERIFY_UNIQUE(*h.searcher, triggers[0], action);
    }

    // A2: a menu item fired by its mnemonic letter while another item is active.
    void menuMnemonic_renamesItself()
    {
        QWidget window;
        window.setObjectName("mnemonicWindow");
        window.resize(200, 100);
        auto *menu = new QMenu(&window);
        menu->setObjectName("menu");
        auto *other = menu->addAction("&Other");
        other->setObjectName("otherAction");
        auto *action = menu->addAction("&Start");
        action->setObjectName("toggleAction");
        connect(action, &QAction::triggered, action, [action] {
            action->setText(action->text() == "&Start" ? "&Stop" : "&Start");
        });
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));
        menu->popup(window.mapToGlobal(QPoint(10, 10)));
        QVERIFY(QTest::qWaitForWindowExposed(menu));
        menu->setActiveAction(other);

        RecorderHarness h;
        h.start();
        QTest::keyClick(menu, Qt::Key_S);
        const auto triggers = withAction(h.drain(), actions::Trigger);
        QCOMPARE(action->text(), QString("&Stop"));
        QCOMPARE(triggers.size(), 1);

        action->setText("&Start");
        VERIFY_UNIQUE(*h.searcher, triggers[0], action);
    }

    // A2: a tool button's popup action that is not its default action (the popup menu
    // runs in a nested loop opened by the press).
    void toolButtonMenuAction_renamesItself()
    {
        QWidget window;
        window.setObjectName("toolWindow");
        auto *layout = new QVBoxLayout(&window);
        auto *tool = new QToolButton(&window);
        tool->setObjectName("tool");
        tool->setText("Tools");
        tool->setPopupMode(QToolButton::InstantPopup);
        layout->addWidget(tool);
        auto *first = new QAction("First", &window);
        first->setObjectName("firstAction");
        auto *action = new QAction("Start", &window);
        action->setObjectName("toggleAction");
        tool->addAction(first);
        tool->addAction(action);
        connect(action, &QAction::triggered, action, [action] {
            action->setText(action->text() == "Start" ? "Stop" : "Start");
        });
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));

        RecorderHarness h;
        h.start();
        QTimer::singleShot(50, &window, [action] {
            auto *menu = qobject_cast<QMenu *>(QApplication::activePopupWidget());
            if (!menu)
                return;
            person::choose(menu, action);
        });
        QTimer::singleShot(2000, &window, [] {
            if (auto *popup = QApplication::activePopupWidget())
                popup->close(); // safety net: never hang on a wrong implementation
        });
        QTest::mousePress(tool, Qt::LeftButton);
        QTest::mouseRelease(tool, Qt::LeftButton);
        const auto triggers = withAction(h.drain(), actions::Trigger);
        QCOMPARE(action->text(), QString("Stop"));
        QCOMPARE(triggers.size(), 1);

        action->setText("Start");
        VERIFY_UNIQUE(*h.searcher, triggers[0], action);
    }

    // A3: the order_index of parentless twins (same objectName and class) must not depend
    // on mutable data such as their window titles.
    void topLevels_twinsKeepTheirOrderWhenTitlesChange()
    {
        QWidget first;
        first.setObjectName("docWindow");
        first.setWindowTitle("Doc 2");
        QWidget second;
        second.setObjectName("docWindow");
        second.setWindowTitle("Doc 1");
        first.show();
        second.show();
        QVERIFY(QTest::qWaitForWindowExposed(&first));
        QVERIFY(QTest::qWaitForWindowExposed(&second));

        RecorderHarness h;
        h.start();
        first.setWindowState(Qt::WindowMaximized);
        // The window system reports the change the user made (programmatic ones are not recorded).
        QWindowStateChangeEvent stateChange(Qt::WindowNoState);
        fixture::sendSpontaneous(&first, &stateChange);
        const auto states = withAction(h.drain(), actions::SetWindowState);
        h.recorder.stop();
        QVERIFY(!states.isEmpty());

        // The other twin's title changes (e.g. a "*" for unsaved changes).
        second.setWindowTitle("Doc 3*");
        VERIFY_UNIQUE(*h.searcher, states.last(), &first);
    }
};

QTEST_MAIN(ResolverTests)
#include "resolver_tests.moc"
