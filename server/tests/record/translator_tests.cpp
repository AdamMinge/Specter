#include "record/fixture.h"
using namespace specter;
using namespace fixture;

namespace
{
    QStringList names(const QList<RecordedEvent> &events)
    {
        QStringList out;
        for (const auto &e : events)
            out << (e.raw ? QStringLiteral("raw:") + e.action : e.action);
        return out;
    }

    // Raw events are not interesting when a test is about semantic actions.
    QList<RecordedEvent> semantic(const QList<RecordedEvent> &events)
    {
        QList<RecordedEvent> out;
        for (const auto &e : events)
            if (!e.raw)
                out << e;
        return out;
    }

    QPoint indicatorOf(const QAbstractItemView *view, const QModelIndex &index)
    {
        const QRect r = view->visualRect(index);
        return {r.left() + 10, r.center().y()};
    }
} // namespace

// The event-driven recorder: what the user did (spontaneous input events) is recorded,
// what the application did in response (slots, timers, models, sendEvent) is not.
class TranslatorTests : public QObject
{
    Q_OBJECT

private slots:
    /* ---------------------------------- buttons ------------------------------- */

    void button_click_recordsOneClick()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        QTest::mouseClick(w.okButton, Qt::LeftButton);
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"click"});
        QCOMPARE(ev[0].object.context.value("type").toString(), QString("QPushButton"));
    }

    // A slot that changes other widgets, triggers actions or opens models is not the user.
    void button_slotSideEffects_areNotRecorded()
    {
        FixtureWindow w;
        QObject::connect(w.okButton, &QPushButton::clicked, &w, [&w] {
            w.check->setChecked(!w.check->isChecked());
            w.combo->setCurrentIndex(2);
            w.spin->setValue(7);
            w.name->setText("from slot");
            w.tabs->setCurrentIndex(1);
            w.actionOpen->trigger();
            w.table->setCurrentIndex(w.table->model()->index(1, 1));
            w.table->model()->setData(w.table->model()->index(0, 0), "changed");
            QWheelEvent wheel(QPointF(5, 5), QPointF(w.canvas->mapToGlobal(QPoint(5, 5))),
                              QPoint(), QPoint(0, 120), Qt::NoButton, Qt::NoModifier,
                              Qt::NoScrollPhase, false);
            QApplication::sendEvent(w.canvas, &wheel);
            QKeyEvent key(QEvent::KeyPress, Qt::Key_X, Qt::NoModifier, "x");
            QApplication::sendEvent(w.name, &key);
        });
        RecorderHarness h;
        h.start();
        QTest::mouseClick(w.okButton, Qt::LeftButton);
        QCOMPARE(names(h.drain()), QStringList{"click"});
    }

    void checkBox_click_recordsSetChecked()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        QTest::mouseClick(w.check, Qt::LeftButton, Qt::NoModifier,
                          QPoint(8, w.check->height() / 2));
        QTest::mouseClick(w.check, Qt::LeftButton, Qt::NoModifier,
                          QPoint(8, w.check->height() / 2));
        const auto ev = h.drain();
        QCOMPARE(names(ev), (QStringList{"setChecked", "setChecked"}));
        QCOMPARE(ev[0].args.value("checked").toBool(), true);
        QCOMPARE(ev[1].args.value("checked").toBool(), false);
    }

    void space_onButton_recordsOneClick()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.okButton->setFocus();
        QTest::keyClick(w.okButton, Qt::Key_Space);
        QCOMPARE(names(h.drain()), QStringList{"click"});
    }

    void toolButton_defaultAction_recordsTriggerOnTheAction()
    {
        FixtureWindow w;
        auto *tool = new QToolButton(&w);
        tool->setDefaultAction(w.actionOpen);
        w.layout->addWidget(tool);
        tool->show();
        RecorderHarness h;
        h.start();
        QTest::mouseClick(tool, Qt::LeftButton);
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"trigger"});
        QCOMPARE(h.searcher->getObject(ObjectQuery::fromString(ev[0].object.query)),
                 static_cast<QObject *>(w.actionOpen));
    }

    void timerChangesWhileMousePressed_areNotRecorded()
    {
        FixtureWindow w;
        QTimer::singleShot(10, &w, [&w] {
            w.combo->setCurrentIndex(1);
            w.spin->setValue(9);
            w.name->setText("timer");
            w.check->setChecked(true);
        });
        RecorderHarness h;
        h.start();
        QTest::mousePress(w.canvas, Qt::LeftButton);
        QTest::qWait(60);
        QTest::mouseRelease(w.canvas, Qt::LeftButton);
        QCOMPARE(names(h.drain()), (QStringList{"raw:mousePress", "raw:mouseRelease"}));
    }

    void replayedInput_isNeverRecorded()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        Replayer r;
        QVERIFY(r.perform(w.okButton, actions::Click, {}).error.isEmpty());
        QVERIFY(r.perform(w.name, actions::SetText, {{"text", "x"}}).error.isEmpty());
        QVERIFY(r.perform(w.canvas, actions::MouseClick,
                          {{"x", 5}, {"y", 5}, {"button", "left"}, {"modifiers", ""}})
                    .error.isEmpty());
        QTest::qWait(20);
        QCOMPARE(h.drain().size(), 0);
    }

    /* ----------------------------- combo, range editors ----------------------- */

    void combo_keyboardChange_recordsTheEntry()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.combo->setFocus();
        QTest::keyClick(w.combo, Qt::Key_Down);
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"selectItem"});
        QCOMPARE(ev[0].args.value("item").toString(), QString("b"));
        w.combo->setCurrentIndex(2); // programmatic
        QCOMPARE(h.drain().size(), 0);
    }

    void spin_arrowKeysAndTyping_recordSetValue()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.spin->setFocus();
        QTest::keyClick(w.spin, Qt::Key_Up);
        auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"setValue"});
        QCOMPARE(ev[0].args.value("value").toInt(), 1);

        w.spin->selectAll();
        QTest::keyClicks(w.spin, "42");
        ev = h.drain();
        QCOMPARE(names(ev), QStringList{"setValue"}); // one value, not one per digit
        QCOMPARE(ev[0].args.value("value").toInt(), 42);
        w.spin->setValue(5); // programmatic
        QCOMPARE(h.drain().size(), 0);
    }

    void slider_keys_recordSetValue()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.slider->setFocus();
        QTest::keyClick(w.slider, Qt::Key_Right);
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"setValue"});
        QCOMPARE(ev[0].args.value("value").toInt(), 1);
    }

    void dateEdit_keys_recordSetDateTime()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.dateEdit->setFocus();
        QTest::keyClick(w.dateEdit, Qt::Key_Up);
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"setDateTime"});
        QCOMPARE(QDateTime::fromString(ev[0].args.value("value").toString(), Qt::ISODate).date(),
                 w.dateEdit->date());
    }

    /* ----------------------------------- text --------------------------------- */

    void typing_inLineEdit_recordsOneSetText()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.name->setFocus();
        QTest::keyClicks(w.name, "hello");
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"setText"});
        QCOMPARE(ev[0].args.value("text").toString(), QString("hello"));
        w.name->setText("programmatic");
        QCOMPARE(h.drain().size(), 0);
    }

    void typingThenReturn_recordsSetTextBeforePressReturn()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.name->setFocus();
        QTest::keyClicks(w.name, "go");
        QTest::keyClick(w.name, Qt::Key_Return);
        const auto ev = h.drain();
        QCOMPARE(names(ev), (QStringList{"setText", "pressReturn"}));
        QCOMPARE(ev[0].args.value("text").toString(), QString("go"));
    }

    void typing_inTextEdits_recordsSetText()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.textEdit->setFocus();
        QTest::keyClicks(w.textEdit, "rich");
        w.plainEdit->setFocus();
        QTest::keyClicks(w.plainEdit, "plain");
        const auto ev = h.drain();
        QCOMPARE(names(ev), (QStringList{"setText", "setText"}));
        QCOMPARE(ev[0].args.value("text").toString(), QString("rich"));
        QCOMPARE(ev[1].args.value("text").toString(), QString("plain"));
    }

    void typing_inPasswordField_recordsNoText()
    {
        FixtureWindow w;
        w.name->setEchoMode(QLineEdit::Password);
        RecorderHarness h;
        h.start();
        w.name->setFocus();
        QTest::keyClicks(w.name, "secret");
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"setText"});
        QVERIFY(ev[0].args.value("text").toString().isEmpty());
        QVERIFY(ev[0].args.value("masked").toBool());
    }

    /* ----------------------------------- containers --------------------------- */

    void tabs_click_recordsTheTab_programmaticIsIgnored()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        auto *bar = w.tabs->tabBar();
        QTest::mouseClick(bar, Qt::LeftButton, Qt::NoModifier, bar->tabRect(2).center());
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"selectItem"});
        QCOMPARE(ev[0].args.value("item").toString(), QString("Three"));
        QCOMPARE(ev[0].object.context.value("type").toString(), QString("QTabBar"));
        w.tabs->setCurrentIndex(0);
        bar->moveTab(0, 2);
        QCOMPARE(h.drain().size(), 0);
    }

    void tabs_dragTab_recordsMoveTab()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        auto *bar = w.tabs->tabBar();
        const QPoint from = bar->tabRect(0).center();
        const QPoint to = bar->tabRect(1).center() + QPoint(bar->tabRect(1).width() / 4, 0);
        QTest::mousePress(bar, Qt::LeftButton, Qt::NoModifier, from);
        for (int i = 1; i <= 10; ++i)
            QTest::mouseMove(bar, from + (to - from) * i / 10);
        QTest::mouseRelease(bar, Qt::LeftButton, Qt::NoModifier, to);
        QTest::qWait(300); // tab slide animation
        const auto ev = h.drain();
        QVERIFY2(names(ev) == QStringList{"moveTab"}, qPrintable(names(ev).join(", ")));

        FixtureWindow fresh;
        Replayer r;
        QVERIFY(r.perform(fresh.tabs->tabBar(), ev[0].action, ev[0].args).error.isEmpty());
        for (int i = 0; i < 3; ++i)
            QCOMPARE(fresh.tabs->tabText(i), w.tabs->tabText(i));
    }

    void tabs_closeButton_recordsCloseTab()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        auto *bar = w.tabs->tabBar();
        auto *close = qobject_cast<QAbstractButton *>(bar->tabButton(1, QTabBar::RightSide));
        QVERIFY(close);
        QTest::mouseClick(close, Qt::LeftButton);
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"closeTab"});
        QCOMPARE(ev[0].args.value("index").toInt(), 1);
    }

    void toolBox_click_recordsSetCurrentIndexOnTheToolBox()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        auto buttons = w.toolBox->findChildren<QAbstractButton *>();
        QVERIFY(buttons.size() >= 2);
        QTest::mouseClick(buttons[1], Qt::LeftButton);
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"setCurrentIndex"});
        QCOMPARE(ev[0].object.context.value("type").toString(), QString("QToolBox"));
        w.toolBox->setCurrentIndex(2);
        QCOMPARE(h.drain().size(), 0);
    }

    void splitter_drag_recordsMoveSplitter()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        auto *handle = w.splitter->handle(1);
        QTest::mousePress(handle, Qt::LeftButton);
        QTest::mouseMove(handle, QPoint(20, 0));
        QTest::mouseRelease(handle, Qt::LeftButton, Qt::NoModifier, QPoint(20, 0));
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"moveSplitter"});
        QCOMPARE(ev[0].args.value("index").toInt(), 1);
        QCOMPARE(ev[0].args.value("position").toInt(), w.splitter->sizes().first());
    }

    /* ----------------------------- menus, actions, windows -------------------- */

    void menu_click_recordsTriggerOnTheAction()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        auto *menu = w.menuBar->actions().first()->menu();
        menu->popup(w.mapToGlobal(QPoint(10, 10)));
        QVERIFY(QTest::qWaitForWindowExposed(menu));
        person::choose(menu, w.actionOpen);
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"trigger"});
        QCOMPARE(h.searcher->getObject(ObjectQuery::fromString(ev[0].object.query)),
                 static_cast<QObject *>(w.actionOpen));
        w.actionOpen->trigger(); // programmatic
        QCOMPARE(h.drain().size(), 0);
    }

    void shortcut_recordsOneTrigger()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.activateWindow();
        w.setFocus();
        QTest::keyClick(&w, Qt::Key_N, Qt::ControlModifier);
        const auto ev = h.drain();
        QCOMPARE(w.newTriggered, 1);
        QCOMPARE(names(ev), QStringList{"trigger"});
        QCOMPARE(h.searcher->getObject(ObjectQuery::fromString(ev[0].object.query)),
                 static_cast<QObject *>(w.actionNew));
    }

    void contextMenu_rightClick_recordsOpenContextMenuOnly()
    {
        FixtureWindow w;
        w.canvas->setContextMenuPolicy(Qt::CustomContextMenu);
        RecorderHarness h;
        h.start();
        // QTest does not go through the window system, which asks for the menu on the
        // right press (or release): do it as the window system does.
        QTest::mousePress(w.canvas, Qt::RightButton, Qt::NoModifier, QPoint(7, 8));
        QContextMenuEvent menu(QContextMenuEvent::Mouse, QPoint(7, 8),
                               w.canvas->mapToGlobal(QPoint(7, 8)));
        sendSpontaneous(w.canvas, &menu);
        QTest::mouseRelease(w.canvas, Qt::RightButton, Qt::NoModifier, QPoint(7, 8));
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"openContextMenu"});
        QCOMPARE(ev[0].args.value("x").toInt(), 7);
        QCOMPARE(ev[0].args.value("y").toInt(), 8);
    }

    void contextMenu_fromApplication_isNotRecorded()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        QContextMenuEvent ev(QContextMenuEvent::Mouse, QPoint(7, 8),
                             w.canvas->mapToGlobal(QPoint(7, 8)));
        QApplication::sendEvent(w.canvas, &ev);
        QCOMPARE(h.drain().size(), 0);
    }

    void window_userChanges_areRecorded_programmaticAreNot()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.showMaximized();
        w.close();
        QTest::qWait(30);
        QCOMPARE(h.drain().size(), 0);

        w.show();
        QVERIFY(QTest::qWaitForWindowExposed(&w));
        QWindowStateChangeEvent state(Qt::WindowNoState);
        sendSpontaneous(&w, &state);
        QCloseEvent close;
        sendSpontaneous(&w, &close);
        const auto ev = h.drain();
        QCOMPARE(names(ev), (QStringList{"setWindowState", "closeWindow"}));
    }

    // A click opens a modal dialog and the user clicks inside it: the click that opened
    // it comes first, then the dialog's.
    void modalDialog_openedByClick_isRecordedAfterTheOpeningClick()
    {
        FixtureWindow w;
        QObject::connect(w.okButton, &QPushButton::clicked, &w, [&w] {
            QDialog dialog(&w);
            dialog.setObjectName("modal");
            auto *choose = new QPushButton("Choose", &dialog);
            choose->setObjectName("choose");
            QObject::connect(choose, &QPushButton::clicked, &dialog, &QDialog::accept);
            QTimer::singleShot(100, &dialog, [choose] { QTest::mouseClick(choose, Qt::LeftButton); });
            QTimer::singleShot(3000, &dialog, &QDialog::reject); // safety net
            dialog.exec();
        });
        RecorderHarness h;
        h.start();
        QTest::mouseClick(w.okButton, Qt::LeftButton);
        const auto ev = h.drain();
        QCOMPARE(names(ev), (QStringList{"click", "click"}));
        QVERIFY(ev[0].object.query.contains("okButton"));
        QVERIFY(ev[1].object.query.contains("choose"));
    }

    /* ---------------------------------- item views ---------------------------- */

    void table_click_recordsSelectItem_programmaticIsIgnored()
    {
        FixtureWindow w;
        w.table->setEditTriggers(QAbstractItemView::NoEditTriggers);
        RecorderHarness h;
        h.start();
        const auto idx = w.table->model()->index(1, 1);
        QTest::mouseClick(w.table->viewport(), Qt::LeftButton, Qt::NoModifier,
                          w.table->visualRect(idx).center());
        auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"selectItem"});
        QCOMPARE(ev[0].args.value("row").toInt(), 1);
        QCOMPARE(ev[0].args.value("column").toInt(), 1);
        QCOMPARE(ev[0].args.value("extend").toBool(), false);
        QCOMPARE(ev[0].object.context.value("type").toString(), QString("QTableView"));

        w.table->setCurrentIndex(w.table->model()->index(2, 0));
        w.table->model()->setData(w.table->model()->index(0, 0), "x");
        w.table->model()->setData(w.table->model()->index(0, 2), Qt::Checked, Qt::CheckStateRole);
        QCOMPARE(h.drain().size(), 0);
    }

    void table_ctrlClick_setsExtend()
    {
        FixtureWindow w;
        w.table->setEditTriggers(QAbstractItemView::NoEditTriggers);
        w.table->setSelectionMode(QAbstractItemView::ExtendedSelection);
        RecorderHarness h;
        h.start();
        QTest::mouseClick(w.table->viewport(), Qt::LeftButton, Qt::ControlModifier,
                          w.table->visualRect(w.table->model()->index(2, 0)).center());
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"selectItem"});
        QCOMPARE(ev[0].args.value("extend").toBool(), true);
    }

    void table_clickOnCheckBox_recordsCheckItem()
    {
        FixtureWindow w;
        w.table->setEditTriggers(QAbstractItemView::NoEditTriggers);
        RecorderHarness h;
        h.start();
        const auto idx = w.table->model()->index(1, 2);
        QTest::mouseClick(w.table->viewport(), Qt::LeftButton, Qt::NoModifier,
                          indicatorOf(w.table, idx));
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"checkItem"});
        QCOMPARE(ev[0].args.value("row").toInt(), 1);
        QCOMPARE(ev[0].args.value("column").toInt(), 2);
        QCOMPARE(ev[0].args.value("checked").toBool(), true);
    }

    void table_doubleClick_recordsDoubleClickItem()
    {
        FixtureWindow w;
        w.table->setEditTriggers(QAbstractItemView::NoEditTriggers);
        RecorderHarness h;
        h.start();
        // The window system's sequence: click, then press as double click, then release.
        const QPoint pos = w.table->visualRect(w.table->model()->index(0, 1)).center();
        QTest::mouseClick(w.table->viewport(), Qt::LeftButton, Qt::NoModifier, pos);
        QTest::mouseDClick(w.table->viewport(), Qt::LeftButton, Qt::NoModifier, pos);
        QTest::mouseRelease(w.table->viewport(), Qt::LeftButton, Qt::NoModifier, pos);
        const auto ev = h.drain();
        QCOMPARE(names(ev), (QStringList{"selectItem", "doubleClickItem"}));
    }

    void tree_arrowKeys_recordExpandAndCollapse()
    {
        FixtureWindow w;
        w.tree->setCurrentIndex(w.tree->model()->index(0, 0));
        w.tree->setFocus();
        RecorderHarness h;
        h.start();
        QTest::keyClick(w.tree, Qt::Key_Right);
        auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"expandItem"});
        QTest::keyClick(w.tree, Qt::Key_Left);
        ev = h.drain();
        QCOMPARE(names(ev), QStringList{"collapseItem"});
        w.tree->expand(w.tree->model()->index(1, 0)); // programmatic
        QCOMPARE(h.drain().size(), 0);
    }

    void table_arrowKey_recordsSelectItem()
    {
        FixtureWindow w;
        w.table->setEditTriggers(QAbstractItemView::NoEditTriggers);
        w.table->setCurrentIndex(w.table->model()->index(0, 0));
        w.table->setFocus();
        RecorderHarness h;
        h.start();
        QTest::keyClick(w.table, Qt::Key_Down);
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"selectItem"});
        QCOMPARE(ev[0].args.value("row").toInt(), 1);
    }

    void table_rightClick_recordsSelectItemThenContextMenu()
    {
        FixtureWindow w;
        w.table->setContextMenuPolicy(Qt::CustomContextMenu);
        RecorderHarness h;
        h.start();
        const auto index = w.table->model()->index(1, 1);
        const QPoint pos = indicatorOf(w.table, index);
        QTest::mousePress(w.table->viewport(), Qt::RightButton, Qt::NoModifier, pos);
        QContextMenuEvent menu(QContextMenuEvent::Mouse, pos, w.table->viewport()->mapToGlobal(pos));
        sendSpontaneous(w.table->viewport(), &menu);
        QTest::mouseRelease(w.table->viewport(), Qt::RightButton, Qt::NoModifier, pos);
        const auto ev = h.drain();
        QCOMPARE(names(ev), (QStringList{"selectItem", "openContextMenu"}));
        QCOMPARE(ev[0].args.value("row").toInt(), 1);
        QCOMPARE(ev[0].args.value("column").toInt(), 1);
        QVERIFY(w.table->selectionModel()->isSelected(index));
    }

    // Windows asks for the menu on the release, after the selection happened.
    void table_rightClick_menuOnRelease_sameActions()
    {
        FixtureWindow w;
        w.table->setContextMenuPolicy(Qt::CustomContextMenu);
        RecorderHarness h;
        h.start();
        const QPoint pos = indicatorOf(w.table, w.table->model()->index(2, 0));
        QTest::mouseClick(w.table->viewport(), Qt::RightButton, Qt::NoModifier, pos);
        QContextMenuEvent menu(QContextMenuEvent::Mouse, pos, w.table->viewport()->mapToGlobal(pos));
        sendSpontaneous(w.table->viewport(), &menu);
        const auto ev = h.drain();
        QCOMPARE(names(ev), (QStringList{"selectItem", "openContextMenu"}));
        QCOMPARE(ev[0].args.value("row").toInt(), 2);
    }

    void table_rightClick_onSelectedItem_recordsOnlyContextMenu()
    {
        FixtureWindow w;
        w.table->setContextMenuPolicy(Qt::CustomContextMenu);
        const auto index = w.table->model()->index(1, 1);
        w.table->selectionModel()->select(index, QItemSelectionModel::Select);
        RecorderHarness h;
        h.start();
        const QPoint pos = indicatorOf(w.table, index);
        QTest::mouseClick(w.table->viewport(), Qt::RightButton, Qt::NoModifier, pos);
        QContextMenuEvent menu(QContextMenuEvent::Mouse, pos, w.table->viewport()->mapToGlobal(pos));
        sendSpontaneous(w.table->viewport(), &menu);
        QCOMPARE(names(h.drain()), QStringList{"openContextMenu"});
    }

    /* ------------------------------- graphics view ---------------------------- */

    void graphicsView_click_recordsClickGraphicsItem_replays()
    {
        QGraphicsScene scene(0, 0, 400, 300);
        auto *rect = scene.addRect(0, 0, 50, 50);
        rect->setPos(100, 100);
        rect->setFlag(QGraphicsItem::ItemIsSelectable);
        rect->setFlag(QGraphicsItem::ItemIsMovable);
        QGraphicsView view(&scene);
        view.setObjectName("gview");
        view.show();
        QVERIFY(QTest::qWaitForWindowExposed(&view));
        RecorderHarness h;
        h.start();
        QTest::mouseClick(view.viewport(), Qt::LeftButton, Qt::NoModifier,
                          view.mapFromScene(QPointF(120, 120)));
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"clickGraphicsItem"});
        QVERIFY(rect->isSelected());
        QCOMPARE(ev[0].args.value("x").toDouble(), 20.0);
        QCOMPARE(ev[0].args.value("index").toInt(), 0);

        scene.clearSelection();
        Replayer replayer;
        const auto outcome = replayer.perform(&view, ev[0].action, ev[0].args);
        QVERIFY2(outcome.error.isEmpty(), qPrintable(outcome.error));
        QVERIFY(rect->isSelected());
    }

    void graphicsView_drag_recordsDragGraphicsItem_replays()
    {
        QGraphicsScene scene(0, 0, 400, 300);
        scene.addRect(0, 0, 20, 20);
        auto *rect = scene.addRect(0, 0, 50, 50);
        rect->setPos(100, 100);
        rect->setFlag(QGraphicsItem::ItemIsMovable);
        QGraphicsView view(&scene);
        view.show();
        QVERIFY(QTest::qWaitForWindowExposed(&view));
        RecorderHarness h;
        h.start();
        const QPoint from = view.mapFromScene(QPointF(120, 120));
        QTest::mousePress(view.viewport(), Qt::LeftButton, Qt::NoModifier, from);
        for (int i = 1; i <= 5; ++i)
            QTest::mouseMove(view.viewport(), from + QPoint(i * 10, i * 4));
        QTest::mouseRelease(view.viewport(), Qt::LeftButton, Qt::NoModifier, from + QPoint(50, 20));
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"dragGraphicsItem"});
        QCOMPARE(rect->pos(), QPointF(150, 120));
        QCOMPARE(ev[0].args.value("dx").toDouble(), 50.0);
        QCOMPARE(ev[0].args.value("dy").toDouble(), 20.0);

        rect->setPos(100, 100);
        Replayer replayer;
        const auto outcome = replayer.perform(&view, ev[0].action, ev[0].args);
        QVERIFY2(outcome.error.isEmpty(), qPrintable(outcome.error));
        QCOMPARE(rect->pos(), QPointF(150, 120));
    }

    void graphicsView_backgroundClick_staysRaw()
    {
        QGraphicsScene scene(0, 0, 400, 300);
        QGraphicsView view(&scene);
        view.show();
        QVERIFY(QTest::qWaitForWindowExposed(&view));
        RecorderHarness h;
        h.start();
        QTest::mouseClick(view.viewport(), Qt::LeftButton, Qt::NoModifier, QPoint(30, 30));
        QCOMPARE(names(h.drain()), (QStringList{"raw:mousePress", "raw:mouseRelease"}));
    }

    void table_headerClick_recordsClickHeader()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        auto *header = w.table->horizontalHeader();
        QTest::mouseClick(header->viewport(), Qt::LeftButton, Qt::NoModifier,
                          QPoint(header->sectionViewportPosition(1) + 5, 5));
        const auto ev = h.drain();
        QVERIFY2(!semantic(ev).isEmpty(), qPrintable(names(ev).join(", ")));
        QCOMPARE(semantic(ev).first().action, QString(actions::ClickHeader));
        QCOMPARE(semantic(ev).first().args.value("section").toInt(), 1);
        QCOMPARE(semantic(ev).first().args.value("orientation").toString(), QString("horizontal"));
    }

    void table_editCell_recordsOneEditItem_onReturn()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        const auto idx = w.table->model()->index(0, 0);
        w.table->setCurrentIndex(idx);
        w.table->edit(idx);
        auto *editor = w.table->viewport()->findChild<QLineEdit *>();
        QVERIFY(editor);
        QTest::keyClicks(editor, "cell");
        QTest::keyClick(editor, Qt::Key_Return);
        QTest::qWait(50);
        const auto ev = h.drain();
        QCOMPARE(names(ev), QStringList{"editItem"});
        QCOMPARE(ev[0].object.context.value("type").toString(), QString("QTableView"));
        QVERIFY(ev[0].args.value("text").toString().endsWith("cell"));
    }

    void table_editCell_committedByClickingOutside_recordsEditItemBeforeTheClick()
    {
        FixtureWindow w;
        w.activateWindow();
        QVERIFY(QTest::qWaitForWindowActive(&w));
        RecorderHarness h;
        h.start();
        const auto idx = w.table->model()->index(1, 0);
        w.table->setCurrentIndex(idx);
        w.table->edit(idx);
        auto *editor = w.table->viewport()->findChild<QLineEdit *>();
        QVERIFY(editor);
        QTRY_VERIFY(editor->hasFocus());
        QTest::keyClicks(editor, "out");
        QTest::mouseClick(w.okButton, Qt::LeftButton);
        const auto ev = h.drain();
        QVERIFY(w.table->model()->index(1, 0).data().toString().endsWith("out"));
        QCOMPARE(names(ev), (QStringList{"editItem", "click"}));
    }
};

QTEST_MAIN(TranslatorTests)
#include "translator_tests.moc"
