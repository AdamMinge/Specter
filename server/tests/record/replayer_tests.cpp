/* ----------------------------------- Local -------------------------------- */
#include "record/fixture.h"
#include <stdexcept>
/* -------------------------------------------------------------------------- */

using namespace specter;
using namespace fixture;

namespace
{
    // Opens a blocking context menu (nested event loop), like a typical application.
    struct MenuOwner : QWidget
    {
        int entered = 0;
        int left = 0;

        MenuOwner()
        {
            setFixedSize(100, 60);
            show();
            if (!QTest::qWaitForWindowExposed(this))
                qWarning("menu owner was not exposed");
        }

        void contextMenuEvent(QContextMenuEvent *event) override
        {
            ++entered;
            QMenu menu;
            menu.addAction("Item");
            menu.exec(event->globalPos());
            ++left;
        }
    };

    // Opens a modal dialog from its clicked() handler, like a typical "Save as..." button.
    // With `messageBox`, a QMessageBox::question; otherwise a plain QDialog::exec().
    struct ModalButton : QPushButton
    {
        int entered = 0;
        int left = 0;

        explicit ModalButton(bool messageBox = false, bool checkable = false)
            : QPushButton("Open")
        {
            setCheckable(checkable);
            QObject::connect(this, &QPushButton::clicked, this, [this, messageBox] {
                ++entered;
                if (messageBox)
                {
                    QMessageBox::question(this, "Question", "Proceed?");
                }
                else
                {
                    QDialog dialog(this);
                    dialog.exec();
                }
                // A checkable button that refuses to stay checked: its failure can only
                // be reported after the replay was already acknowledged.
                if (isCheckable())
                    setChecked(false);
                ++left;
            });
            show();
            if (!QTest::qWaitForWindowExposed(this))
                qWarning("modal button was not exposed");
        }
    };

    // Records the replies a dispatchReplay() call gives.
    struct Reply
    {
        int count = 0;
        ReplayOutcome outcome;
        bool modalOpen = false; // a modal dialog or popup was open when the reply came
        qint64 ms = -1;         // time from dispatch to reply
        QElapsedTimer clock;

        ReplayCallback callback()
        {
            clock.start();
            return [this](const ReplayOutcome &o) {
                ++count;
                outcome = o;
                modalOpen = QApplication::activeModalWidget() || QApplication::activePopupWidget();
                ms = clock.elapsed();
            };
        }
    };

    // Closes the open modal dialog / popup once `ready()` is true, or after `safetyMs`
    // anyway, so that a replay that wrongly blocks until the dialog closes cannot hang
    // the test (it then fails on the reply's timing instead).
    struct ModalCloser
    {
        QTimer timer;
        QElapsedTimer clock;

        explicit ModalCloser(
            std::function<bool()> ready = [] { return true; }, int safetyMs = 3000)
        {
            clock.start();
            QObject::connect(&timer, &QTimer::timeout, [this, ready, safetyMs] {
                if (!ready() && clock.elapsed() < safetyMs)
                    return;
                if (auto *popup = QApplication::activePopupWidget())
                    popup->close();
                else if (auto *modal = QApplication::activeModalWidget())
                    modal->close();
            });
            timer.start(20);
        }
    };
} // namespace

// Replayer dispatch: outcomes, acknowledgements and failure reporting.
class ReplayerTests : public QObject
{
    Q_OBJECT

    // Replays recorded events on `target` by resolving each query with its own searcher.
    static QString replayAll(FixtureWindow &target, const QList<RecordedEvent> &events)
    {
        Q_UNUSED(target);
        auto searcher = makeSearcher();
        Replayer replayer;
        for (const auto &e : events)
        {
            QObject *obj = searcher->getObject(ObjectQuery::fromString(e.object.query));
            if (!obj)
                return QStringLiteral("object not found for %1").arg(e.action);
            const auto out = replayer.perform(obj, e.action, e.args);
            if (!out.error.isEmpty())
                return out.error;
        }
        return {};
    }

    // What the client gets for one action.
    static QString dispatched(QObject *object, const QString &action, const QVariantMap &args = {})
    {
        static Replayer replayer;
        Reply reply;
        dispatchReplay(replayer, object, action, args, reply.callback());
        if (!QTest::qWaitFor([&reply] { return reply.count > 0; }))
            return "no answer";
        return reply.outcome.error;
    }

private slots:
    void scenario_reproducesEndState()
    {
        QList<RecordedEvent> events;
        {
            FixtureWindow a;
            RecorderHarness h;
            h.start();
            QTest::mouseClick(a.check, Qt::LeftButton);
            a.name->setFocus();
            QTest::keyClicks(a.name, "Alice");
            a.spin->setFocus();
            a.spin->selectAll();
            // QAbstractSpinBox::lineEdit() is protected.
            QTest::keyClicks(a.spin->findChild<QLineEdit *>(), "42");
            QTest::mouseClick(
                a.table->viewport(), Qt::LeftButton, Qt::NoModifier,
                a.table->visualRect(a.table->model()->index(2, 1)).center());
            events = h.drain();
            QVERIFY(!events.isEmpty());
        }
        FixtureWindow b;
        const auto error = replayAll(b, events);
        QVERIFY2(error.isEmpty(), qPrintable(error));
        QVERIFY(b.check->isChecked());
        QCOMPARE(b.name->text(), QString("Alice"));
        QCOMPARE(b.spin->value(), 42);
        QCOMPARE(b.table->currentIndex().row(), 2);
        QCOMPARE(b.table->currentIndex().column(), 1);
    }

    // dispatchReplay() is what the Perform RPC runs on the GUI thread.
    void dispatch_nullObject_failsWithObjectNotFound()
    {
        Replayer replayer;
        Reply reply;
        dispatchReplay(replayer, nullptr, "click", {}, reply.callback());
        QCOMPARE(reply.count, 1);
        QCOMPARE(reply.outcome.error, QString("object not found"));
    }

    void dispatch_regularAction_reportsItsOutcome()
    {
        FixtureWindow w;
        Replayer replayer;
        Reply reply;
        dispatchReplay(replayer, w.check, "setChecked", {{"checked", true}}, reply.callback());
        QTRY_COMPARE(reply.count, 1);
        QVERIFY2(reply.outcome.error.isEmpty(), qPrintable(reply.outcome.error));
        QVERIFY(w.check->isChecked());
    }

    // An exception thrown by the replay itself is reported, not left to the deadline.
    void dispatch_throwingReplay_failsInsteadOfNeverReplying()
    {
        struct ThrowingReplayer : Replayer
        {
            ReplayOutcome perform(QObject *, const QString &, const QVariantMap &) const override
            {
                throw std::runtime_error("boom");
            }
        };
        FixtureWindow w;
        ThrowingReplayer replayer;
        Reply reply;
        dispatchReplay(replayer, w.okButton, "click", {}, reply.callback());
        QTRY_COMPARE(reply.count, 1);
        QCOMPARE(reply.outcome.error, QString("replay threw an exception: boom"));
    }

    // A failure while the action runs (no nested event loop) still reaches the caller.
    void dispatch_failingAction_reportsItsError()
    {
        FixtureWindow w;
        Replayer replayer;
        Reply notCheckable;
        dispatchReplay(replayer, w.okButton, "setChecked", {{"checked", true}},
                       notCheckable.callback());
        QTRY_COMPARE(notCheckable.count, 1);
        QCOMPARE(notCheckable.outcome.error, QString("button is not checkable"));

        w.okButton->setEnabled(false);
        Reply disabled;
        dispatchReplay(replayer, w.okButton, "click", {}, disabled.callback());
        QTRY_COMPARE(disabled.count, 1);
        QCOMPARE(disabled.outcome.error, QString("widget is disabled"));
    }

    // The watchdog only runs in a nested event loop: an action that is merely slow
    // still reports its real outcome.
    void dispatch_slowActionWithoutNestedLoop_reportsRealOutcome()
    {
        QCheckBox box("Slow");
        box.show();
        QObject::connect(&box, &QCheckBox::clicked, &box, [&box] {
            QThread::msleep(150);
            box.setChecked(false); // refuses: the replay must report it
        });
        Replayer replayer;
        Reply reply;
        dispatchReplay(replayer, &box, "setChecked", {{"checked", true}}, reply.callback(), 50);
        QTRY_COMPARE(reply.count, 1);
        QCOMPARE(reply.outcome.error, QString("button did not reach checked=true"));
    }

    void dispatch_clickOpeningModalDialog_isAcknowledgedWhileDialogIsOpen()
    {
        ModalButton button;
        Replayer replayer;
        Reply reply;
        ModalCloser closer([&reply] { return reply.count > 0; });
        dispatchReplay(replayer, &button, "click", {}, reply.callback());
        QTRY_COMPARE(reply.count, 1);
        QVERIFY2(reply.outcome.error.isEmpty(), qPrintable(reply.outcome.error));
        QVERIFY2(reply.modalOpen, "the reply must arrive while the dialog is still open");
        QVERIFY2(reply.ms < 2000, qPrintable(QString::number(reply.ms)));
        QTRY_COMPARE(button.left, 1);
        // The click returning later must not reply a second time.
        QTest::qWait(50);
        QCOMPARE(reply.count, 1);
        QCOMPARE(button.entered, 1);
    }

    void dispatch_clickOpeningMessageBox_isAcknowledgedWhileMessageBoxIsOpen()
    {
        ModalButton button(true);
        Replayer replayer;
        Reply reply;
        ModalCloser closer([&reply] { return reply.count > 0; });
        dispatchReplay(replayer, &button, "click", {}, reply.callback());
        QTRY_COMPARE(reply.count, 1);
        QVERIFY2(reply.outcome.error.isEmpty(), qPrintable(reply.outcome.error));
        QVERIFY(reply.modalOpen);
        QVERIFY2(reply.ms < 2000, qPrintable(QString::number(reply.ms)));
        QTRY_COMPARE(button.left, 1);
        QTest::qWait(50);
        QCOMPARE(reply.count, 1);
    }

    // After the ack, a later failure of the same replay is logged, not replied.
    void dispatch_failureAfterAck_isLoggedNotRepliedTwice()
    {
        ModalButton button(false, true);
        Replayer replayer;
        Reply reply;
        ModalCloser closer([&reply] { return reply.count > 0; });
        QTest::ignoreMessage(QtWarningMsg,
                             QRegularExpression("replay of 'setChecked' failed after it was "
                                                "acknowledged: button did not reach"));
        dispatchReplay(replayer, &button, "setChecked", {{"checked", true}}, reply.callback());
        QTRY_COMPARE(button.left, 1);
        QTest::qWait(50);
        QCOMPARE(reply.count, 1);
        QVERIFY2(reply.outcome.error.isEmpty(), qPrintable(reply.outcome.error));
        QVERIFY(reply.modalOpen);
    }

    void dispatch_contextMenu_isAcknowledgedWhileMenuIsOpen()
    {
        MenuOwner owner;
        Replayer replayer;
        Reply reply;
        ModalCloser closer([&reply] { return reply.count > 0; });
        dispatchReplay(replayer, &owner, "openContextMenu", {{"x", 10}, {"y", 10}},
                       reply.callback());
        // Scheduled: nothing runs inside the caller (the gRPC poll timer).
        QCOMPARE(reply.count, 0);
        QCOMPARE(owner.entered, 0);
        QTRY_COMPARE(reply.count, 1);
        QVERIFY2(reply.outcome.error.isEmpty(), qPrintable(reply.outcome.error));
        QVERIFY(reply.modalOpen);
        QTRY_COMPARE(owner.left, 1);
        QCOMPARE(owner.entered, 1);
        QCOMPARE(reply.count, 1);
    }

    /* ------------------------ what a person could not do ------------------- */

    // The client asks again after these words, so nothing may have happened yet.
    void refusal_leavesTheOpenMenuAlone()
    {
        FixtureWindow w;
        w.okButton->setEnabled(false);
        QMenu menu(&w);
        menu.addAction("Entry");
        menu.popup(w.mapToGlobal(QPoint(5, 5)));
        QVERIFY(menu.isVisible());
        QCOMPARE(dispatched(w.okButton, "click"), QString("widget is disabled"));
        QVERIFY(menu.isVisible());

        // One that can be clicked closes it, as a click does.
        QCOMPARE(dispatched(w.check, "click"), QString());
        QVERIFY(!menu.isVisible());
        QVERIFY(w.check->isChecked());
    }

    void refusal_hiddenAndBlocked()
    {
        FixtureWindow w;
        w.name->hide();
        QCOMPARE(dispatched(w.name, "setText", {{"text", "a"}}), QString("widget is hidden"));
        QDialog dialog(&w);
        dialog.setWindowTitle("Save");
        dialog.open();
        QCOMPARE(dispatched(w.okButton, "click"), QString("widget is blocked by the dialog 'Save'"));
        QCOMPARE(dispatched(w.actionNew, "trigger"), QString("action is blocked by the dialog 'Save'"));
        QCOMPARE(w.newTriggered, 0);
        dialog.close();
        QCOMPARE(dispatched(w.okButton, "click"), QString());
    }

    void selection_inEveryTextField()
    {
        FixtureWindow w;
        w.name->setText("one two");
        w.textEdit->setPlainText("one\ntwo");
        w.plainEdit->setPlainText("one\ntwo");
        for (QWidget *field : {static_cast<QWidget *>(w.name), static_cast<QWidget *>(w.textEdit),
                               static_cast<QWidget *>(w.plainEdit)})
        {
            QCOMPARE(dispatched(field, "setSelection", {{"start", 4}, {"length", 3}}), QString());
            QVERIFY(field->hasFocus());
            const QString selected = field == w.name ? w.name->selectedText()
                                     : field == w.textEdit ? w.textEdit->textCursor().selectedText()
                                                           : w.plainEdit->textCursor().selectedText();
            QCOMPARE(selected, QString("two"));
            QCOMPARE(dispatched(field, "setSelection", {{"start", 5}, {"length", 3}}),
                     QString("the text has 7 characters: there is nothing from 5 to 8"));
        }
        QCOMPARE(dispatched(w.name, "setSelection", {{"start", 1}}), QString());
        QVERIFY(!w.name->hasSelectedText());
        QCOMPARE(w.name->cursorPosition(), 1);
        QVERIFY(!dispatched(w.spin, "setSelection", {{"start", 0}}).isEmpty());
    }

    // The window is larger here than at the recording, or the list is shorter.
    void scrollBar_goesAsFarAsItCan()
    {
        QListWidget list;
        for (int i = 0; i < 60; ++i)
            list.addItem(QString::number(i));
        list.resize(200, 200);
        list.show();
        QVERIFY(QTest::qWaitForWindowExposed(&list));
        auto *bar = list.verticalScrollBar();
        QVERIFY(bar->maximum() > 0);
        QCOMPARE(dispatched(bar, "setValue", {{"value", 100000}}), QString());
        QCOMPARE(bar->value(), bar->maximum());
        QCOMPARE(dispatched(bar, "setValue", {{"value", -5}}), QString());
        QCOMPARE(bar->value(), bar->minimum());
        QCOMPARE(dispatched(bar, "setValue", {{"value", "far"}}), QString("'far' is not a number"));
    }

    void header_saysWhatItsSectionsCannotDo()
    {
        QTableWidget table(2, 3);
        table.show();
        QVERIFY(QTest::qWaitForWindowExposed(&table));
        auto *header = table.horizontalHeader();
        const auto asked = [header](const QString &action, int section, const QString &name, int value) {
            return dispatched(header, action, {{"orientation", "horizontal"}, {"section", section}, {name, value}});
        };
        QCOMPARE(asked("resizeSection", 1, "size", 70), QString());
        QCOMPARE(header->sectionSize(1), 70);
        QCOMPARE(asked("resizeSection", 3, "size", 70), QString("header section out of range"));
        QVERIFY(asked("resizeSection", 1, "size", -1).startsWith("-1 is not within "));
        header->setSectionResizeMode(1, QHeaderView::Fixed);
        QCOMPARE(asked("resizeSection", 1, "size", 90), QString("the size of this header section is not for the user to change"));
        QCOMPARE(asked("moveSection", 2, "to", 0), QString("the sections of this header cannot be moved"));
        header->setSectionsMovable(true);
        QCOMPARE(asked("moveSection", 2, "to", 3), QString("3 is not within 0 and 2"));
        QCOMPARE(asked("moveSection", 2, "to", 0), QString());
        QCOMPARE(header->visualIndex(2), 0);
    }

    // Steps before it may have left the action in another state than at the recording.
    void trigger_ofACheckableActionReachesTheState()
    {
        FixtureWindow w;
        w.actionNew->setCheckable(true);
        QSignalSpy triggered(w.actionNew, &QAction::triggered);
        QCOMPARE(dispatched(w.actionNew, "trigger", {{"checked", true}}), QString());
        QCOMPARE(dispatched(w.actionNew, "trigger", {{"checked", true}}), QString());
        QVERIFY(w.actionNew->isChecked());
        QCOMPARE(triggered.size(), 1);
        QCOMPARE(dispatched(w.actionNew, "trigger"), QString()); // as it is in older recordings
        QVERIFY(!w.actionNew->isChecked());
    }

    void calendar_saysWhatItCannotChoose()
    {
        QCalendarWidget calendar;
        calendar.setDateRange(QDate(2024, 2, 5), QDate(2024, 2, 20));
        calendar.setSelectedDate(QDate(2024, 2, 10));
        calendar.show();
        QVERIFY(QTest::qWaitForWindowExposed(&calendar));
        QCOMPARE(dispatched(&calendar, "selectItem", {{"item", "2024-02-20"}}), QString());
        QCOMPARE(calendar.selectedDate(), QDate(2024, 2, 20));
        QCOMPARE(dispatched(&calendar, "selectItem", {{"item", "2024-02-21"}}),
                 QString("2024-02-21 is not within 2024-02-05 and 2024-02-20"));
        QCOMPARE(dispatched(&calendar, "selectItem", {{"item", "21"}}), QString("'21' is no day like 2024-02-29"));
        calendar.setSelectionMode(QCalendarWidget::NoSelection);
        QCOMPARE(dispatched(&calendar, "selectItem", {{"item", "2024-02-11"}}), QString("nothing can be selected in this calendar"));
        QCOMPARE(calendar.selectedDate(), QDate(2024, 2, 20));
    }

    void refusal_ofAnAction()
    {
        FixtureWindow w;
        w.actionNew->setEnabled(false);
        QCOMPARE(dispatched(w.actionNew, "trigger"), QString("action is disabled"));
        w.actionNew->setEnabled(true);
        w.actionNew->setVisible(false);
        QCOMPARE(dispatched(w.actionNew, "trigger"), QString("action is disabled, because it is hidden"));
        QCOMPARE(w.newTriggered, 0);
    }

    void refusal_belowAnOpenMenu_closesWhatItOpened()
    {
        FixtureWindow w;
        QMenu menu(&w);
        auto *more = menu.addMenu("More");
        auto *entry = more->addAction("Warn");
        entry->setEnabled(false);
        menu.popup(w.mapToGlobal(QPoint(5, 5)));
        QCOMPARE(dispatched(entry, "trigger"), QString("action is disabled"));
        QVERIFY(menu.isVisible());
        QVERIFY(!more->isVisible());
        entry->setEnabled(true);
        QSignalSpy triggered(entry, &QAction::triggered);
        QCOMPARE(dispatched(entry, "trigger"), QString());
        QCOMPARE(triggered.size(), 1);
        QVERIFY(!menu.isVisible());
    }

    // A box and a slider would take the nearest value without a word.
    void refusal_ofAValueThatTheWidgetDoesNotHave()
    {
        FixtureWindow w;
        w.spin->setRange(1, 50);
        w.spin->setValue(7);
        const auto onSpin = [&w](const QVariant &value) { return dispatched(w.spin, "setValue", {{"value", value}}); };
        QCOMPARE(onSpin(51), QString("51 is not within 1 and 50"));
        QCOMPARE(onSpin(0), QString("0 is not within 1 and 50"));
        QCOMPARE(onSpin(2.5), QString("2.5 is not a whole number"));
        QCOMPARE(onSpin("many"), QString("'many' is not a number"));
        QCOMPARE(w.spin->value(), 7);
        QCOMPARE(onSpin(50.0), QString()); // every number of the protocol is a double
        QCOMPARE(w.spin->value(), 50);

        QDoubleSpinBox price;
        price.setRange(0, 1);
        price.setDecimals(2);
        price.show();
        QCOMPARE(dispatched(&price, "setValue", {{"value", 1.5}}), QString("1.5 is not within 0 and 1"));
        QCOMPARE(dispatched(&price, "setValue", {{"value", 1.004}}), QString()); // what it shows as 1.00
        QCOMPARE(price.value(), 1.0);

        QSlider slider(Qt::Horizontal);
        slider.setRange(0, 10);
        slider.show();
        QCOMPARE(dispatched(&slider, "setValue", {{"value", 11}}), QString("11 is not within 0 and 10"));
        QCOMPARE(slider.value(), 0);
        QCOMPARE(dispatched(&slider, "setValue", {{"value", 10}}), QString());
        QCOMPARE(slider.value(), 10);
    }

    void refusal_ofADateThatTheWidgetDoesNotHave()
    {
        QDateEdit day(QDate(2024, 1, 10));
        day.setDisplayFormat("yyyy-MM-dd");
        day.setDateRange({2024, 1, 1}, {2024, 1, 31});
        day.show();
        QCOMPARE(dispatched(&day, "setDateTime", {{"value", "2024-02-01T00:00:00"}}),
                 QString("2024-02-01 is not within 2024-01-01 and 2024-01-31"));
        QCOMPARE(day.date(), QDate(2024, 1, 10));
        // The time of the last day is later than the last moment that a date edit knows.
        QCOMPARE(dispatched(&day, "setDateTime", {{"value", "2024-01-31T23:59:59"}}), QString());
        QCOMPARE(day.date(), QDate(2024, 1, 31));

        QTimeEdit time(QTime(9, 0));
        time.setTimeRange(QTime(8, 0), QTime(16, 0));
        time.show();
        QCOMPARE(dispatched(&time, "setDateTime", {{"value", "2030-05-05T12:30:00"}}), QString());
        QCOMPARE(time.time(), QTime(12, 30));
        QVERIFY(dispatched(&time, "setDateTime", {{"value", "2000-01-01T17:00:00"}}).contains("is not within"));
        QCOMPARE(time.time(), QTime(12, 30));
    }

    void refusal_ofAGraphicsItem()
    {
        QGraphicsScene scene(0, 0, 200, 200);
        auto *item = scene.addRect(0, 0, 50, 50);
        item->setFlag(QGraphicsItem::ItemIsSelectable);
        QGraphicsView view(&scene);
        view.show();
        QVERIFY(QTest::qWaitForWindowExposed(&view));
        const QVariantMap args{{"type", int(QGraphicsRectItem::Type)}, {"index", 0}, {"x", 10}, {"y", 10}};
        item->hide();
        QCOMPARE(dispatched(&view, "clickGraphicsItem", args), QString("graphics item is hidden"));
        item->show();
        item->setEnabled(false);
        QCOMPARE(dispatched(&view, "clickGraphicsItem", args), QString("graphics item is disabled"));
        QVERIFY(!item->isSelected());
        item->setEnabled(true);
        QCOMPARE(dispatched(&view, "clickGraphicsItem", args), QString());
        QVERIFY(item->isSelected());
    }

    // The client looks for these words to find another way.
    void refusal_wrongAction_namesTheClass()
    {
        FixtureWindow w;
        QCOMPARE(dispatched(w.canvas, "click"), QString("action 'click' is not supported by QWidget"));
    }

    /* -------------------------------- items --------------------------------- */

    void item_inEveryWidgetThatHasSome()
    {
        FixtureWindow w;
        QCOMPARE(dispatched(w.combo, "selectItem", {{"item", "b"}}), QString());
        QCOMPARE(w.combo->currentText(), QString("b"));
        QCOMPARE(dispatched(w.tabs, "selectItem", {{"item", "Three"}}), QString());
        QCOMPARE(w.tabs->currentIndex(), 2);
        QCOMPARE(dispatched(w.tabs->tabBar(), "selectItem", {{"item", "Two"}}), QString());
        QCOMPARE(w.tabs->currentIndex(), 1);
        QCOMPARE(dispatched(w.menuBar, "selectItem", {{"item", "File/New"}}), QString());
        QCOMPARE(dispatched(w.findChild<QMenu *>("fileMenu"), "selectItem", {{"item", "New"}}), QString());
        QCOMPARE(w.newTriggered, 2);
        QCOMPARE(dispatched(w.tree, "selectItem", {{"item", "top1/child1.0"}}), QString());
        QCOMPARE(w.tree->currentIndex().data().toString(), QString("child1.0"));
        QVERIFY(!dispatched(w.combo, "selectItem", {{"item", "z"}}).isEmpty());
        QCOMPARE(w.combo->currentText(), QString("b"));
    }

    // Neither an item nor a row: the first one must not be taken for it.
    void item_thatIsNotNamed()
    {
        FixtureWindow w;
        w.combo->setCurrentIndex(1);
        w.tabs->setCurrentIndex(1);
        for (QWidget *widget : QList<QWidget *>{w.combo, w.tabs, w.menuBar, w.tree, w.table})
            QVERIFY2(!dispatched(widget, "selectItem").isEmpty(), widget->metaObject()->className());
        QCOMPARE(w.combo->currentIndex(), 1);
        QCOMPARE(w.tabs->currentIndex(), 1);
        QCOMPARE(w.newTriggered, 0);
        QVERIFY(!w.tree->currentIndex().isValid());
    }

    // As "Recent files" is done in many applications: the entries are made anew each time the menu opens.
    void item_ofAMenuThatFillsItself()
    {
        FixtureWindow w;
        QStringList opened;
        auto *recent = w.menuBar->addMenu("&Recent");
        QObject::connect(recent, &QMenu::aboutToShow, recent, [recent, &opened] {
            recent->clear();
            for (const QString name : {"a.txt", "b.txt"})
                recent->addAction(name, recent, [name, &opened] { opened << name; });
        });
        QCOMPARE(dispatched(w.menuBar, "selectItem", {{"item", "Recent/b.txt"}}), QString());
        QCOMPARE(opened, QStringList{"b.txt"});
        QCOMPARE(dispatched(w.menuBar, "selectItem", {{"item", "Recent/a.txt"}}), QString());
        QCOMPARE(opened, QStringList({"b.txt", "a.txt"}));

        // From a menu that is open: what was found there is gone as soon as "Recent" opens.
        QMenu menu(&w);
        menu.addMenu(recent);
        const QPoint corner = w.mapToGlobal(QPoint(5, 5));
        menu.popup(corner);
        QCOMPARE(dispatched(recent->actions().at(1), "trigger"), QString());
        QCOMPARE(opened, QStringList({"b.txt", "a.txt", "b.txt"}));
        QVERIFY(!menu.isVisible() && !recent->isVisible());

        // And an entry that the menu does not have any more then.
        menu.popup(corner);
        QCOMPARE(dispatched(recent->addAction("old.txt"), "trigger"),
                 QString("the menu has no entry 'old.txt' any more"));
        QCOMPARE(opened.size(), 3);
        QVERIFY(menu.isVisible());
        QVERIFY(!recent->isVisible());
        QVERIFY(dispatched(w.menuBar, "selectItem", {{"item", "Recent/c.txt"}}).contains("There is no item"));
    }

    void item_columnByItsHeader()
    {
        FixtureWindow w;
        static_cast<QStandardItemModel *>(w.table->model())->setHorizontalHeaderLabels({"Name", "Age", "2024"});
        QCOMPARE(dispatched(w.table, "selectItem", {{"item", "r1c0"}, {"column", "Age"}}), QString());
        QCOMPARE(w.table->currentIndex(), w.table->model()->index(1, 1));
        // Beside `row`, too: a recording has both.
        QCOMPARE(dispatched(w.table, "editItem", {{"row", 2}, {"column", "Age"}, {"text", "x"}}), QString());
        QCOMPARE(w.table->model()->index(2, 1).data().toString(), QString("x"));
        QCOMPARE(dispatched(w.table, "selectItem", {{"row", 2.0}, {"column", "2024"}}), QString());
        QCOMPARE(w.table->currentIndex(), w.table->model()->index(2, 2));
        QCOMPARE(dispatched(w.table, "selectItem", {{"row", 2}, {"column", "1"}}), QString());
        QCOMPARE(w.table->currentIndex(), w.table->model()->index(2, 1));
        QCOMPARE(dispatched(w.table, "selectItem", {{"row", 2}, {"column", "Size"}}),
                 QString("There is no column 'Size'."));
    }

    void item_modes()
    {
        FixtureWindow w;
        const auto selected = [&w] {
            QStringList texts;
            for (const auto &index : w.table->selectionModel()->selectedIndexes())
                texts << index.data().toString();
            texts.sort();
            return texts.join(' ');
        };
        QCOMPARE(dispatched(w.table, "selectItem", {{"item", "r0c0"}}), QString());
        QCOMPARE(dispatched(w.table, "selectItem", {{"item", "r2c0"}, {"mode", "toggle"}}), QString());
        QCOMPARE(selected(), QString("r0c0 r2c0"));
        QCOMPARE(dispatched(w.table, "selectItem", {{"item", "r2c0"}, {"mode", "toggle"}}), QString());
        QCOMPARE(selected(), QString("r0c0"));
        QCOMPARE(dispatched(w.table, "selectItem", {{"item", "r0c0"}, {"mode", "select"}}), QString());
        QCOMPARE(dispatched(w.table, "selectItem", {{"item", "r2c0"}, {"mode", "range"}}), QString());
        QCOMPARE(selected(), QString("r0c0 r1c0 r2c0"));
        QCOMPARE(dispatched(w.table, "selectItem", {{"item", "r0c0"}, {"mode", "all"}}),
                 QString("unknown mode 'all': there are select, toggle and range"));
    }

    // A right click on an item is recorded as these two, and the rows may have moved since.
    // A widget in a graphics scene has no window on the screen.
    void widgetsInAScene()
    {
        QGraphicsScene scene;
        auto *inner = new QWidget;
        auto *layout = new QVBoxLayout(inner);
        auto *add = new QPushButton("Add");
        auto *wrap = new QCheckBox("Wrap");
        auto *name = new QLineEdit;
        auto *box = new QComboBox;
        box->addItems({"Red", "Green"});
        auto *list = new QListWidget;
        list->addItems({"one", "two"});
        for (QWidget *widget : std::initializer_list<QWidget *>{add, wrap, name, box, list})
            layout->addWidget(widget);
        scene.addWidget(inner);

        // The view lies in a dialog: that does not keep anybody from what is in it.
        QDialog dialog;
        dialog.setModal(true);
        auto *around = new QVBoxLayout(&dialog);
        around->addWidget(new QGraphicsView(&scene));
        dialog.resize(500, 500);
        dialog.show();
        QVERIFY(QTest::qWaitForWindowActive(&dialog));

        QSignalSpy clicked(add, &QPushButton::clicked);
        QCOMPARE(dispatched(add, "click"), QString());
        QCOMPARE(clicked.size(), 1);
        QCOMPARE(dispatched(wrap, "setChecked", {{"checked", true}}), QString());
        QVERIFY(wrap->isChecked());
        QCOMPARE(dispatched(name, "setText", {{"text", "abc"}}), QString());
        QCOMPARE(dispatched(name, "typeText", {{"text", "d"}}), QString());
        QCOMPARE(name->text(), QString("abcd"));
        QCOMPARE(dispatched(box, "selectItem", {{"item", "Green"}}), QString());
        QCOMPARE(box->currentText(), QString("Green"));
        QCOMPARE(dispatched(list, "selectItem", {{"item", "two"}}), QString());
        QVERIFY(list->currentItem());
        QCOMPARE(list->currentItem()->text(), QString("two"));
    }

    void contextMenu_belongsToTheItemThatWasSelected()
    {
        FixtureWindow w;
        w.table->setContextMenuPolicy(Qt::CustomContextMenu);
        QStringList asked;
        QObject::connect(w.table, &QWidget::customContextMenuRequested, &w,
                         [&](const QPoint &pos) { asked << w.table->indexAt(pos).data().toString(); });
        const QPoint first = w.table->viewport()->mapTo(
            w.table, w.table->visualRect(w.table->model()->index(0, 0)).center());
        const QVariantMap there{{"x", first.x()}, {"y", first.y()}};
        QCOMPARE(dispatched(w.table, "selectItem", {{"item", "r2c0"}}), QString());
        QCOMPARE(dispatched(w.table, "openContextMenu", there), QString());
        QCOMPARE(asked, QStringList{"r2c0"});
        // Something in between, and the point is meant.
        QCOMPARE(dispatched(w.okButton, "click"), QString());
        QCOMPARE(dispatched(w.table, "openContextMenu", there), QString());
        QCOMPARE(asked, (QStringList{"r2c0", "r0c0"}));
        // An item that is selected, too: the menu of all of them was asked for at this one.
        QCOMPARE(dispatched(w.table, "selectItem", {{"item", "r0c0"}}), QString());
        QCOMPARE(dispatched(w.table, "selectItem", {{"item", "r2c0"}, {"mode", "toggle"}}), QString());
        QCOMPARE(dispatched(w.table, "openContextMenu", there), QString());
        QCOMPARE(asked.last(), QString("r0c0"));
    }

    void contextMenu_ofAnItem()
    {
        FixtureWindow w;
        QStringList asked;
        for (QWidget *widget : {static_cast<QWidget *>(w.table), static_cast<QWidget *>(w.tabs->tabBar())})
            widget->setContextMenuPolicy(Qt::CustomContextMenu);
        QObject::connect(w.table, &QWidget::customContextMenuRequested, &w,
                         [&](const QPoint &pos) { asked << w.table->indexAt(pos).data().toString(); });
        QObject::connect(w.tabs->tabBar(), &QWidget::customContextMenuRequested, &w, [&](const QPoint &pos) {
            asked << w.tabs->tabText(w.tabs->tabBar()->tabAt(pos));
        });
        w.table->model()->insertRows(3, 40); // the last one is out of view
        w.table->model()->setData(w.table->model()->index(42, 0), "far");
        QCOMPARE(dispatched(w.table, "openContextMenu", {{"item", "r1c0"}}), QString());
        QCOMPARE(dispatched(w.table, "openContextMenu", {{"item", "far"}}), QString());
        QCOMPARE(dispatched(w.tabs, "openContextMenu", {{"item", "Two"}}), QString());
        QCOMPARE(asked, (QStringList{"r1c0", "far", "Two"}));
        QVERIFY(dispatched(w.table, "openContextMenu", {{"item", "none"}}).contains("none"));
        QCOMPARE(dispatched(w.okButton, "openContextMenu", {{"item", "r1c0"}}),
                 QString("only lists, tables, trees and tab bars have a context menu for an item"));
        QCOMPARE(asked.size(), 3);
    }

    /* ---------------------- the application deletes it ---------------------- */

    // Found with the address sanitizer, if at all.
    void deletedByItsOwnSignal()
    {
        QWidget window;
        auto *layout = new QVBoxLayout(&window);
        const auto add = [layout](auto *widget) {
            layout->addWidget(widget);
            return widget;
        };
        auto *button = add(new QPushButton("Remove"));
        QObject::connect(button, &QPushButton::clicked, &window, [=] { delete button; });
        auto *box = add(new QCheckBox("Remove"));
        box->setTristate(true);
        QObject::connect(box, &QCheckBox::clicked, &window, [=] { delete box; });
        auto *group = add(new QGroupBox("Remove"));
        group->setCheckable(true);
        QObject::connect(group, &QGroupBox::toggled, &window, [=] { group->deleteLater(); });
        auto *field = add(new QLineEdit);
        QObject::connect(field, &QLineEdit::returnPressed, &window, [=] { field->deleteLater(); });
        auto *left = add(new QLineEdit);
        QObject::connect(left, &QLineEdit::editingFinished, left, &QObject::deleteLater);
        auto *list = add(new QListWidget);
        list->addItems({"One", "Two"});
        QObject::connect(list, &QListWidget::itemPressed, &window, [=] { list->clear(); });
        auto *second = add(new QListWidget);
        second->addItems({"One", "Two"});
        QObject::connect(second, &QListWidget::itemClicked, &window, [=] { second->deleteLater(); });
        auto *combo = add(new QComboBox);
        combo->addItems({"One", "Two"});
        QObject::connect(combo, &QComboBox::activated, &window, [=] { combo->deleteLater(); });
        auto *tabs = add(new QTabBar);
        tabs->addTab("One");
        tabs->addTab("Two");
        QObject::connect(tabs, &QTabBar::currentChanged, &window, [=] { tabs->deleteLater(); });
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));

        QPointer<QObject> gone = button;
        QCOMPARE(dispatched(button, "click"), QString());
        QVERIFY(!gone);
        gone = box;
        QCOMPARE(dispatched(box, "setChecked", {{"checked", true}}), QString());
        QVERIFY(!gone);
        gone = group;
        QCOMPARE(dispatched(group, "setChecked", {{"checked", false}}), QString());
        QTRY_VERIFY(!gone);
        gone = field;
        QCOMPARE(dispatched(field, "setText", {{"text", "a"}}), QString());
        QCOMPARE(dispatched(field, "pressReturn"), QString());
        QTRY_VERIFY(!gone);
        gone = left;
        QCOMPARE(dispatched(left, "setText", {{"text", "a"}}), QString());
        QCOMPARE(dispatched(list, "selectItem", {{"item", "Two"}}), QString());
        QTRY_VERIFY(!gone);
        QCOMPARE(list->count(), 0);
        gone = second;
        QCOMPARE(dispatched(second, "selectItem", {{"item", "Two"}}), QString());
        QTRY_VERIFY(!gone);
        gone = combo;
        QCOMPARE(dispatched(combo, "selectItem", {{"item", "Two"}}), QString());
        QTRY_VERIFY(!gone);
        gone = tabs;
        QCOMPARE(dispatched(tabs, "selectItem", {{"item", "Two"}}), QString());
        QTRY_VERIFY(!gone);
    }

    void dispatch_targetDestroyedBeforeRun_fails()
    {
        Replayer replayer;
        ModalCloser closer; // keeps a (wrongly) synchronous replay from hanging the test
        auto *owner = new MenuOwner;
        Reply reply;
        dispatchReplay(replayer, owner, "openContextMenu", {{"x", 10}, {"y", 10}},
                       reply.callback());
        QCOMPARE(reply.count, 0);
        QCOMPARE(owner->entered, 0);
        // Only dispatchReplay's guard keeps the scheduled call from replaying on the
        // deleted widget (best effort: a use after free is not guaranteed to crash).
        delete owner;
        QTRY_COMPARE(reply.count, 1);
        QCOMPARE(reply.outcome.error, QString("object was destroyed before the replay ran"));
    }

    void dispatch_replayerDestroyedBeforeRun_isDropped()
    {
        MenuOwner owner;
        ModalCloser closer;
        auto replayer = std::make_unique<Replayer>();
        Reply reply;
        dispatchReplay(*replayer, &owner, "openContextMenu", {{"x", 10}, {"y", 10}},
                       reply.callback());
        replayer.reset(); // e.g. the module deleted on aboutToQuit
        QTest::qWait(50);
        QCOMPARE(owner.entered, 0);
        QCOMPARE(reply.count, 0);
    }

    void dispatch_disabledWidget_fails()
    {
        MenuOwner owner;
        owner.setEnabled(false);
        Replayer replayer;
        Reply reply;
        dispatchReplay(replayer, &owner, "openContextMenu", {{"x", 10}, {"y", 10}},
                       reply.callback());
        QTRY_COMPARE(reply.count, 1);
        QCOMPARE(reply.outcome.error, QString("widget is disabled"));
        QTest::qWait(50);
        QCOMPARE(owner.entered, 0);
    }
    void replay_onDisabledWidget_failsWithoutHanging()
    {
        FixtureWindow w;
        Replayer r;
        w.okButton->setEnabled(false);
        QVERIFY(!r.perform(w.okButton, actions::Click, {}).error.isEmpty());
    }

    void replay_unknownAction_reportsClassName()
    {
        FixtureWindow w;
        Replayer r;
        const auto out = r.perform(w.okButton, "frobnicate", {});
        QVERIFY(out.handled);
        QVERIFY(out.error.contains("QPushButton"));
    }
};

QTEST_MAIN(ReplayerTests)
#include "replayer_tests.moc"
