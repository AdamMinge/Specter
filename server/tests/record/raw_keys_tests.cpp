/* ----------------------------------- Local -------------------------------- */
#include "record/fixture.h"
/* -------------------------------------------------------------------------- */

using namespace specter;
using namespace fixture;

namespace
{
    // An application table that deletes the current row on Delete and opens a modal
    // dialog on Ctrl+O, in keyPressEvent (no signal a handler could record).
    struct AppTable : QTableView
    {
        QPushButton *dialogButton = nullptr;

        AppTable()
        {
            setObjectName("appTable");
            auto *model = new QStandardItemModel(3, 2, this);
            for (int r = 0; r < 3; ++r)
                for (int c = 0; c < 2; ++c)
                    model->setItem(r, c, new QStandardItem(QStringLiteral("r%1c%2").arg(r).arg(c)));
            setModel(model);
            setEditTriggers(QAbstractItemView::NoEditTriggers);
            resize(300, 150);
            show();
            if (!QTest::qWaitForWindowExposed(this))
                qWarning("table was not exposed");
        }

        void keyPressEvent(QKeyEvent *event) override
        {
            if (event->key() == Qt::Key_Delete && currentIndex().isValid())
            {
                model()->removeRow(currentIndex().row());
                return;
            }
            if (event->key() == Qt::Key_O && event->modifiers() == Qt::ControlModifier)
            {
                QDialog dialog(this);
                dialog.setObjectName("openDialog");
                dialogButton = new QPushButton("Choose", &dialog);
                dialogButton->setObjectName("choose");
                QObject::connect(dialogButton, &QPushButton::clicked, &dialog, &QDialog::accept);
                dialog.exec();
                dialogButton = nullptr;
                return;
            }
            QTableView::keyPressEvent(event);
        }
    };

    // Ctrl+F handled in keyPressEvent of a text edit (e.g. opens a find bar).
    struct FindTextEdit : QTextEdit
    {
        int finds = 0;

        void keyPressEvent(QKeyEvent *event) override
        {
            if (event->key() == Qt::Key_F && event->modifiers() == Qt::ControlModifier)
            {
                ++finds;
                return;
            }
            QTextEdit::keyPressEvent(event);
        }
    };

    // A text edit that opens a modal dialog on Ctrl+O in keyPressEvent. From inside the
    // dialog's loop, `answer` is typed on its focused (default) button.
    struct OpenTextEdit : QTextEdit
    {
        Qt::Key answer = Qt::Key_Return;
        int result = -1;

        OpenTextEdit()
        {
            setObjectName("openEdit");
            show();
            if (!QTest::qWaitForWindowExposed(this))
                qWarning("text edit was not exposed");
            activateWindow();
            setFocus();
        }

        void keyPressEvent(QKeyEvent *event) override
        {
            if (event->key() == Qt::Key_O && event->modifiers() == Qt::ControlModifier)
            {
                QDialog dialog(this);
                dialog.setObjectName("openDialog");
                auto *layout = new QVBoxLayout(&dialog);
                auto *ok = new QPushButton("OK", &dialog);
                ok->setObjectName("ok");
                ok->setDefault(true);
                layout->addWidget(ok);
                QObject::connect(ok, &QPushButton::clicked, &dialog, &QDialog::accept);
                QTimer::singleShot(100, &dialog, [this, ok] {
                    ok->setFocus();
                    QTest::keyClick(ok, answer);
                });
                QTimer::singleShot(3000, &dialog, &QDialog::reject); // safety net
                result = dialog.exec();
                return;
            }
            QTextEdit::keyPressEvent(event);
        }
    };

    // A login dialog (shown non-modally): user name, password, OK (accepts).
    struct LoginDialog : QDialog
    {
        QLineEdit *user = new QLineEdit(this);
        QLineEdit *password = new QLineEdit(this);
        QPushButton *ok = new QPushButton("OK", this);

        LoginDialog()
        {
            setObjectName("loginDialog");
            auto *layout = new QVBoxLayout(this);
            user->setObjectName("user");
            password->setObjectName("password");
            password->setEchoMode(QLineEdit::Password);
            ok->setObjectName("ok");
            ok->setAutoDefault(false);
            layout->addWidget(user);
            layout->addWidget(password);
            layout->addWidget(ok);
            QObject::connect(ok, &QPushButton::clicked, this, &QDialog::accept);
            show();
            if (!QTest::qWaitForWindowExposed(this))
                qWarning("login dialog was not exposed");
            activateWindow();
        }
    };

    QStringList describe(const QList<RecordedEvent> &events)
    {
        QStringList out;
        for (const auto &e : events)
        {
            QString s = e.action;
            if (e.raw)
                s += QStringLiteral("[raw key=%1 mods=%2]")
                         .arg(e.args.value("key").toInt())
                         .arg(e.args.value("modifiers").toString());
            out << s;
        }
        return out;
    }

    qsizetype indexOfRawKey(const QList<RecordedEvent> &events, const QString &action, int key)
    {
        for (qsizetype i = 0; i < events.size(); ++i)
            if (events[i].raw && events[i].action == action
                && events[i].args.value("key").toInt() == key)
                return i;
        return -1;
    }

    qsizetype indexOfAction(const QList<RecordedEvent> &events, const QString &action)
    {
        for (qsizetype i = 0; i < events.size(); ++i)
            if (events[i].action == action)
                return i;
        return -1;
    }
} // namespace

// Raw key recording: keys without a semantic effect, modal dialogs, plus key replay.
class RawKeysTests : public QObject
{
    Q_OBJECT

private slots:
    void delete_inTableThatRemovesRow_isRecordedRawBeforeItsSideEffects()
    {
        AppTable table;
        table.setCurrentIndex(table.model()->index(2, 0)); // last row
        table.setFocus();
        RecorderHarness h;
        h.start();
        QTest::keyClick(&table, Qt::Key_Delete);
        const auto ev = h.drain();
        QCOMPARE(table.model()->rowCount(), 2);
        const auto press = indexOfRawKey(ev, actions::KeyPress, Qt::Key_Delete);
        const auto release = indexOfRawKey(ev, actions::KeyRelease, Qt::Key_Delete);
        QVERIFY2(press >= 0 && release > press, qPrintable(describe(ev).join(", ")));
        // The current row moved as a side effect (selectItem): the key must come first,
        // or replay would select row 1 and then delete it.
        const auto select = indexOfAction(ev, actions::SelectItem);
        QVERIFY2(select < 0 || select > release, qPrintable(describe(ev).join(", ")));
        // The raw key is recorded on the table, with the state from before the key.
        QCOMPARE(h.searcher->getObject(ObjectQuery::fromString(ev[press].object.query)),
                 static_cast<QObject *>(&table));

        // Replaying the recording on a fresh table deletes the same row.
        AppTable fresh;
        fresh.setCurrentIndex(fresh.model()->index(2, 0));
        Replayer replayer;
        for (const auto &e : ev)
        {
            QVERIFY(replayer.perform(&fresh, e.action, e.args).error.isEmpty());
            QTest::qWait(0); // raw input is posted: deliver it before the next step
        }
        QCOMPARE(fresh.model()->rowCount(), 2);
        QCOMPARE(fresh.model()->index(1, 0).data().toString(), QString("r1c0"));
    }

    void escape_inLineEdit_isRecordedRaw()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.name->setFocus();
        QTest::keyClick(w.name, Qt::Key_Escape);
        const auto ev = h.drain();
        QCOMPARE(describe(ev), (QStringList{
            QStringLiteral("keyPress[raw key=%1 mods=]").arg(int(Qt::Key_Escape)),
            QStringLiteral("keyRelease[raw key=%1 mods=]").arg(int(Qt::Key_Escape))}));
        QCOMPARE(h.searcher->getObject(ObjectQuery::fromString(ev[0].object.query)),
                 static_cast<QObject *>(w.name));
    }

    void ctrlKey_handledByTextEdit_isRecordedRaw()
    {
        FindTextEdit edit;
        edit.show();
        QVERIFY(QTest::qWaitForWindowExposed(&edit));
        edit.setFocus();
        RecorderHarness h;
        h.start();
        QTest::keyClick(&edit, Qt::Key_F, Qt::ControlModifier);
        const auto ev = h.drain();
        QCOMPARE(edit.finds, 1);
        QCOMPARE(describe(ev), (QStringList{
            QStringLiteral("keyPress[raw key=%1 mods=ctrl]").arg(int(Qt::Key_F)),
            QStringLiteral("keyRelease[raw key=%1 mods=ctrl]").arg(int(Qt::Key_F))}));
    }

    void typing_inLineEdit_recordsOnlySetText()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.name->setFocus();
        QTest::keyClicks(w.name, "abc");
        QTest::keyClick(w.name, Qt::Key_Backspace);
        // Cursor movement and focus keys in a text field carry no replayable meaning.
        QTest::keyClick(w.name, Qt::Key_Left);
        QTest::keyClick(w.name, Qt::Key_Home, Qt::ShiftModifier);
        const auto ev = h.drain();
        QVERIFY(!ev.isEmpty());
        QCOMPARE(describe(ev), QStringList{"setText"});
        QCOMPARE(ev.last().args.value("text").toString(), QString("ab"));
    }

    void enter_inLineEdit_recordsOnlyPressReturn()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.name->setFocus();
        QTest::keyClick(w.name, Qt::Key_Return);
        QCOMPARE(describe(h.drain()), QStringList{"pressReturn"});
    }

    void space_onButton_recordsOnlyClick()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.okButton->setFocus();
        QTest::keyClick(w.okButton, Qt::Key_Space);
        QCOMPARE(describe(h.drain()), QStringList{"click"});
    }

    void arrowKey_inTable_recordsOnlySelectItem()
    {
        AppTable table;
        table.setCurrentIndex(table.model()->index(0, 0));
        table.setFocus();
        RecorderHarness h;
        h.start();
        QTest::keyClick(&table, Qt::Key_Down);
        QCOMPARE(describe(h.drain()), QStringList{"selectItem"});
    }

    void keyOpeningModalDialog_isRecordedBeforeTheDialogsEvents()
    {
        AppTable table;
        table.setFocus();
        RecorderHarness h;
        h.start();
        // Clicks the dialog's button from inside the dialog's event loop.
        QTimer::singleShot(100, &table, [&table] {
            if (table.dialogButton)
                QTest::mouseClick(table.dialogButton, Qt::LeftButton);
        });
        QTimer safety; // closes the dialog if the click did not
        QObject::connect(&safety, &QTimer::timeout, [] {
            if (auto *modal = QApplication::activeModalWidget())
                modal->close();
        });
        safety.start(3000);
        QTest::keyClick(&table, Qt::Key_O, Qt::ControlModifier);
        const auto ev = h.drain();
        const auto press = indexOfRawKey(ev, actions::KeyPress, Qt::Key_O);
        const auto click = indexOfAction(ev, actions::Click);
        QVERIFY2(press >= 0 && click > press, qPrintable(describe(ev).join(", ")));
    }

    // D1: Return in a line edit whose returnPressed slot (connected before recording)
    // runs a modal dialog; the user clicks inside the dialog before the slot returns.
    // pressReturn explains the key: no raw Return, and it comes before the dialog's click.
    void enter_inLineEdit_openingModalDialog_recordsPressReturnOnce()
    {
        FixtureWindow w;
        QPushButton *choose = nullptr;
        QObject::connect(w.name, &QLineEdit::returnPressed, &w, [&] {
            QDialog dialog(&w);
            dialog.setObjectName("returnDialog");
            choose = new QPushButton("Choose", &dialog);
            choose->setObjectName("choose");
            QObject::connect(choose, &QPushButton::clicked, &dialog, &QDialog::accept);
            QTimer::singleShot(100, &dialog, [&] { QTest::mouseClick(choose, Qt::LeftButton); });
            QTimer::singleShot(3000, &dialog, &QDialog::reject); // safety net
            dialog.exec();
            choose = nullptr;
        });
        RecorderHarness h;
        h.start();
        w.name->setFocus();
        QTest::keyClick(w.name, Qt::Key_Return);
        const auto ev = describe(h.drain());
        QVERIFY2(ev == (QStringList{"pressReturn", "click"}), qPrintable(ev.join(", ")));
    }

    // D1: Enter on a focused autoDefault button whose clicked slot opens a message box.
    void enter_onAutoDefaultButton_openingModalDialog_recordsClickOnce()
    {
        QDialog owner;
        owner.setObjectName("ownerDialog");
        auto *layout = new QVBoxLayout(&owner);
        auto *ask = new QPushButton("Ask", &owner);
        ask->setObjectName("ask");
        ask->setAutoDefault(true);
        layout->addWidget(ask);
        QObject::connect(ask, &QPushButton::clicked, &owner, [&owner] {
            QMessageBox box(QMessageBox::Question, "Ask", "Sure?",
                            QMessageBox::Yes | QMessageBox::No, &owner);
            QTimer::singleShot(100, &box, [&box] {
                QTest::mouseClick(box.button(QMessageBox::Yes), Qt::LeftButton);
            });
            QTimer::singleShot(3000, &box, [&box] { box.reject(); });
            box.exec();
        });
        owner.show();
        QVERIFY(QTest::qWaitForWindowExposed(&owner));
        owner.activateWindow();
        ask->setFocus();
        RecorderHarness h;
        h.start();
        QTest::keyClick(ask, Qt::Key_Return);
        const auto ev = h.drain();
        QVERIFY2(describe(ev) == (QStringList{"click", "click"}), qPrintable(describe(ev).join(", ")));
        QVERIFY2(ev[0].object.query.contains("\"Ask\""), qPrintable(ev[0].object.query));
    }

    // D1: the Return release reaches the dialog (the user releases the key while the
    // dialog is already open), before the click that closes it.
    void enter_inLineEdit_releaseInsideModalDialog_recordsPressReturnOnce()
    {
        FixtureWindow w;
        QObject::connect(w.name, &QLineEdit::returnPressed, &w, [&w] {
            QDialog dialog(&w);
            dialog.setObjectName("returnDialog");
            auto *choose = new QPushButton("Choose", &dialog);
            choose->setObjectName("choose");
            QObject::connect(choose, &QPushButton::clicked, &dialog, &QDialog::accept);
            QTimer::singleShot(50, &dialog, [&dialog] {
                QWidget *focus = QApplication::focusWidget();
                QTest::keyRelease(focus ? focus : &dialog, Qt::Key_Return);
            });
            QTimer::singleShot(100, &dialog, [choose] { QTest::mouseClick(choose, Qt::LeftButton); });
            QTimer::singleShot(3000, &dialog, &QDialog::reject); // safety net
            dialog.exec();
        });
        RecorderHarness h;
        h.start();
        w.name->setFocus();
        QTest::keyPress(w.name, Qt::Key_Return);
        const auto ev = describe(h.drain());
        QVERIFY2(ev == (QStringList{"pressReturn", "click"}), qPrintable(ev.join(", ")));
    }

    // E1: an unexplained key (Ctrl+O handled in keyPressEvent) opens a modal dialog that
    // the user answers with a key (Return on the default button, or Esc). The outer key
    // press comes first, then what the user did inside the dialog: replay needs the
    // press to open the dialog.
    void keyOpeningModalDialog_answeredWithKeys_keepsTheOuterKey()
    {
        for (const auto answer : {Qt::Key_Return, Qt::Key_Escape})
        {
            OpenTextEdit edit;
            edit.answer = answer;
            RecorderHarness h;
            h.start();
            QTest::keyClick(&edit, Qt::Key_O, Qt::ControlModifier);
            QCOMPARE(edit.result, answer == Qt::Key_Return ? int(QDialog::Accepted)
                                                           : int(QDialog::Rejected));
            const auto ev = h.drain();
            const QStringList got = describe(ev);
            const QString ctrlO = QStringLiteral("[raw key=%1 mods=ctrl]").arg(int(Qt::Key_O));
            QStringList expected{"keyPress" + ctrlO};
            if (answer == Qt::Key_Return)
                expected << "click";
            else
                expected << QStringLiteral("keyPress[raw key=%1 mods=]").arg(int(Qt::Key_Escape))
                         << QStringLiteral("keyRelease[raw key=%1 mods=]").arg(int(Qt::Key_Escape));
            expected << "keyRelease" + ctrlO;
            QVERIFY2(got == expected, qPrintable(got.join(", ")));
        }
    }

    // E2: Esc in a login dialog's password field rejects the dialog. It carries no
    // character, so it is recorded as a raw key; the programmatic close it causes is not
    // recorded (replaying the key closes the dialog again).
    void escape_inPasswordFieldOfDialog_isRecordedRaw()
    {
        LoginDialog dialog;
        RecorderHarness h;
        h.start();
        dialog.password->setFocus();
        QTest::keyClick(dialog.password, Qt::Key_Escape);
        QVERIFY(!dialog.isVisible());
        const auto ev = h.drain();
        QVERIFY2(describe(ev) == (QStringList{
                     QStringLiteral("keyPress[raw key=%1 mods=]").arg(int(Qt::Key_Escape)),
                     QStringLiteral("keyRelease[raw key=%1 mods=]").arg(int(Qt::Key_Escape))}),
                 qPrintable(describe(ev).join(", ")));
        QVERIFY2(ev[0].object.query.contains("password"), qPrintable(ev[0].object.query));
    }

    // E2: with raw recording off the Esc is not recorded, and neither is the close.
    void escape_withRawRecordingOff_recordsNothing()
    {
        LoginDialog dialog;
        RecorderHarness h;
        h.start(/*raw=*/false);
        dialog.user->setFocus();
        QTest::keyClick(dialog.user, Qt::Key_Escape);
        QVERIFY(!dialog.isVisible());
        QCOMPARE(h.drain().size(), 0);
    }

    // E2: a programmatic close (a click on a button that accepts the dialog) is the
    // click's side effect: only the click is recorded. Esc is a raw key.
    void explainedClose_isNotRecorded()
    {
        {
            LoginDialog dialog;
            RecorderHarness h;
            h.start();
            QTest::mouseClick(dialog.ok, Qt::LeftButton);
            QVERIFY(!dialog.isVisible());
            const auto ev = describe(h.drain());
            QVERIFY2(ev == QStringList{"click"}, qPrintable(ev.join(", ")));
        }
        {
            LoginDialog dialog;
            RecorderHarness h;
            h.start();
            dialog.user->setFocus();
            QTest::keyClick(dialog.user, Qt::Key_Escape);
            QVERIFY(!dialog.isVisible());
            const auto ev = describe(h.drain());
            QVERIFY2(ev == (QStringList{
                         QStringLiteral("keyPress[raw key=%1 mods=]").arg(int(Qt::Key_Escape)),
                         QStringLiteral("keyRelease[raw key=%1 mods=]").arg(int(Qt::Key_Escape))}),
                     qPrintable(ev.join(", ")));
        }
    }

    // D2: cursor movement, selection and standard edit shortcuts with Ctrl in text
    // fields are not unexplained keys (the resulting text, if any, is recorded).
    void ctrlEditingKeys_inTextFields_areNotRecordedRaw()
    {
        FixtureWindow w;
        w.name->setText("hello world");
        w.textEdit->setPlainText("hello\nworld");
        w.spin->setValue(42);
        RecorderHarness h;
        h.start();
        for (QWidget *field : {static_cast<QWidget *>(w.name), static_cast<QWidget *>(w.textEdit),
                               static_cast<QWidget *>(w.spin)})
        {
            field->setFocus();
            QTest::keyClick(field, Qt::Key_Left, Qt::ControlModifier);
            QTest::keyClick(field, Qt::Key_Right, Qt::ControlModifier);
            QTest::keyClick(field, Qt::Key_End, Qt::ControlModifier | Qt::ShiftModifier);
            QTest::keyClick(field, Qt::Key_Home, Qt::ControlModifier);
            QTest::keyClick(field, Qt::Key_A, Qt::ControlModifier);
            QTest::keyClick(field, Qt::Key_C, Qt::ControlModifier);
        }
        const auto ev = h.drain();
        for (const auto &e : ev)
            QVERIFY2(!e.raw, qPrintable(describe(ev).join(", ")));
    }

    // D2: AltGr characters arrive as Ctrl+Alt with printable text: typing (here into an
    // item view's keyboard search), not shortcuts.
    void altGrCharacters_inItemView_areNotRecordedRaw()
    {
        AppTable table;
        table.setCurrentIndex(table.model()->index(0, 0));
        table.setFocus();
        RecorderHarness h;
        h.start();
        for (const char c : {'@', '{', '\\', '~'})
            QTest::keyClick(&table, c, Qt::ControlModifier | Qt::AltModifier);
        const auto ev = h.drain();
        for (const auto &e : ev)
            QVERIFY2(!e.raw, qPrintable(describe(ev).join(", ")));
    }

    // A character typed into a password field is never recorded, not even as a raw key.
    void passwordField_characters_areNeverRecorded()
    {
        FixtureWindow w;
        w.name->setEchoMode(QLineEdit::Password);
        RecorderHarness h;
        h.start();
        w.name->setFocus();
        QTest::keyClicks(w.name, "secret");
        QTest::keyClick(w.name, Qt::Key_A, Qt::ControlModifier);
        const auto ev = h.drain();
        QVERIFY(!ev.isEmpty());
        for (const auto &e : ev)
        {
            QVERIFY2(e.action == actions::SetText && !e.raw, qPrintable(describe(ev).join(", ")));
            QVERIFY(e.args.value("text").toString().isEmpty());
            QVERIFY(e.args.value("masked").toBool());
        }
    }

private:
    // Nothing of the secret may be in what is recorded, neither at once nor letter by letter.
    static void nothingOf(const QString &secret, const QList<RecordedEvent> &events)
    {
        QString letters;
        for (const auto &e : events)
            for (const auto &value : e.args)
            {
                QVERIFY2(!value.toString().contains(secret), qPrintable(describe(events).join(", ")));
                if (e.action == actions::KeyPress)
                    letters += value.toString();
            }
        for (const auto &e : events)
            if (e.action == actions::KeyPress && !e.args.value("text").toString().isEmpty())
                QVERIFY2(!e.args.value("text").toString().at(0).isPrint(), qPrintable(describe(events).join(", ")));
    }

    static bool tellsOfASecret(const QList<RecordedEvent> &events, const QString &action)
    {
        return std::any_of(events.begin(), events.end(), [&action](const auto &e) {
            return e.action == action && e.args.value("masked").toBool() && e.args.value("text").toString().isEmpty();
        });
    }

private slots:
    // "Show password" was ticked before anything was typed.
    void password_shownWhileTyping()
    {
        QWidget window;
        auto *layout = new QVBoxLayout(&window);
        auto *password = new QLineEdit;
        password->setEchoMode(QLineEdit::Password);
        layout->addWidget(password);
        window.show();
        QVERIFY(QTest::qWaitForWindowActive(&window));
        RecorderHarness h;
        h.start();
        password->setEchoMode(QLineEdit::Normal);
        // And one that came up hidden during the recording.
        auto *second = new QLineEdit;
        second->setEchoMode(QLineEdit::Password);
        layout->addWidget(second);
        QTest::qWait(10);
        second->setEchoMode(QLineEdit::Normal);
        for (auto *field : {password, second})
        {
            field->setFocus();
            person::type(&window, "s3cret");
            const auto ev = h.drain();
            nothingOf("s3cret", ev);
            QVERIFY(tellsOfASecret(ev, "setText"));
        }
    }

    void password_inACell()
    {
        class Hides : public QStyledItemDelegate
        {
        public:
            using QStyledItemDelegate::QStyledItemDelegate;
            QWidget *createEditor(QWidget *parent, const QStyleOptionViewItem &, const QModelIndex &) const override
            {
                auto *line = new QLineEdit(parent);
                line->setEchoMode(QLineEdit::Password);
                return line;
            }
        };
        QTableWidget table(2, 2);
        table.setItemDelegate(new Hides(&table));
        table.show();
        QVERIFY(QTest::qWaitForWindowActive(&table));
        RecorderHarness h;
        h.start();
        person::doubleClick(table.viewport(), person::cell(&table, table.model()->index(0, 0)));
        QTest::qWait(20);
        person::type(&table, "s3cret");
        person::key(&table, Qt::Key_Return);
        QTest::qWait(20);
        QCOMPARE(table.item(0, 0)->text(), QString("s3cret"));
        const auto ev = h.drain();
        nothingOf("s3cret", ev);
        QVERIFY(tellsOfASecret(ev, "editItem"));
    }

    void password_inAScene()
    {
        QGraphicsScene scene;
        auto *password = new QLineEdit;
        password->setEchoMode(QLineEdit::Password);
        scene.addWidget(password);
        QGraphicsView view(&scene);
        view.show();
        QVERIFY(QTest::qWaitForWindowActive(&view));
        RecorderHarness h;
        h.start();
        view.setFocus();
        password->setFocus();
        person::type(&view, "s3cret");
        QCOMPARE(password->text(), QString("s3cret"));
        const auto ev = h.drain();
        nothingOf("s3cret", ev);
        QVERIFY(tellsOfASecret(ev, "setText"));
    }

    void password_inAComboBox()
    {
        QComboBox box;
        box.setEditable(true);
        box.lineEdit()->setEchoMode(QLineEdit::Password);
        box.show();
        QVERIFY(QTest::qWaitForWindowActive(&box));
        RecorderHarness h;
        h.start();
        box.setFocus();
        person::type(&box, "s3cret");
        const auto ev = h.drain();
        nothingOf("s3cret", ev);
        QVERIFY(tellsOfASecret(ev, "setText"));
    }

    // The dialog goes away with the field at the last digit.
    void pin_thatClosesItsDialog()
    {
        auto *dialog = new QDialog;
        dialog->setAttribute(Qt::WA_DeleteOnClose);
        auto *pin = new QLineEdit(dialog);
        pin->setEchoMode(QLineEdit::Password);
        connect(pin, &QLineEdit::textEdited, dialog, [dialog](const QString &text) {
            if (text.size() == 4)
                dialog->accept();
        });
        dialog->show();
        QVERIFY(QTest::qWaitForWindowActive(dialog));
        QPointer<QDialog> open(dialog);
        RecorderHarness h;
        h.start();
        pin->setFocus();
        person::hurry(dialog, "471");
        qt_handleKeyEvent(dialog->windowHandle(), QEvent::KeyPress, Qt::Key_9, {}, "9");
        const auto ev = h.drain();
        QVERIFY(!open);
        nothingOf("9", ev);
        QVERIFY(tellsOfASecret(ev, "setText"));
    }

    // A widget of the application's own that tells input methods to hide what is typed.
    void password_inAWidgetOfItsOwn()
    {
        FixtureWindow w;
        w.canvas->setFocusPolicy(Qt::StrongFocus);
        w.canvas->setAttribute(Qt::WA_InputMethodEnabled);
        w.canvas->setInputMethodHints(Qt::ImhHiddenText);
        RecorderHarness h;
        h.start();
        w.canvas->setFocus();
        QTest::keyClicks(w.canvas, "s3cret");
        QTest::keyClick(w.canvas, Qt::Key_Return);
        const auto ev = h.drain();
        nothingOf("s3cret", ev);
        QCOMPARE(describe(ev).size(), 3); // that something was typed, and Return
        QVERIFY(tellsOfASecret(ev, "typeText"));
    }

    void rawDisabled_recordsNoUnhandledKeys()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start(false);
        w.name->setFocus();
        QTest::keyClick(w.name, Qt::Key_Escape);
        QCOMPARE(h.drain().size(), 0);
    }

    // A key held down when recording stops is recorded as far as it went.
    void stop_whileKeyHeld_flushesItsPress()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start();
        w.name->setFocus();
        QTest::keyPress(w.name, Qt::Key_Escape);
        h.recorder.stop();
        QCOMPARE(describe(h.drain()), (QStringList{
            QStringLiteral("keyPress[raw key=%1 mods=]").arg(int(Qt::Key_Escape))}));
        QTest::keyRelease(w.name, Qt::Key_Escape);
    }

    // Auto-repeat of a held key is one gesture.
    void keyAutoRepeat_isOneGesture()
    {
        FixtureWindow w;
        RecorderHarness h; h.start();
        w.canvas->setFocusPolicy(Qt::StrongFocus); w.canvas->setFocus();
        QTest::keyPress(w.canvas, Qt::Key_X);
        for (int i = 0; i < 3; ++i)
        {
            QKeyEvent repeat(QEvent::KeyPress, Qt::Key_X, Qt::NoModifier, "x", true);
            sendSpontaneous(w.canvas, &repeat);
        }
        QTest::keyRelease(w.canvas, Qt::Key_X);
        QCOMPARE(describe(h.drain()).size(), 2);
    }

    void keys_onUnclaimedWidget_recordPressAndRelease()
    {
        FixtureWindow w; RecorderHarness h; h.start();
        w.canvas->setFocusPolicy(Qt::StrongFocus); w.canvas->setFocus();
        QTest::keyClick(w.canvas, Qt::Key_X);
        const auto ev = h.drain();
        QCOMPARE(ev.size(), 2);
        QCOMPARE(ev[0].action, QString(actions::KeyPress));
        QCOMPARE(ev[0].args.value("text").toString(), QString("x"));
        QCOMPARE(ev[1].action, QString(actions::KeyRelease));
        QVERIFY(ev[0].raw && ev[1].raw);
    }

    void modifierKeys_areCarriedByTheKeyEvent_notRecordedAlone()
    {
        FixtureWindow w; RecorderHarness h; h.start();
        w.canvas->setFocusPolicy(Qt::StrongFocus); w.canvas->setFocus();
        QTest::keyClick(w.canvas, Qt::Key_X, Qt::ControlModifier | Qt::ShiftModifier);
        const auto ev = h.drain();
        QCOMPARE(ev.size(), 2);
        QCOMPARE(ev[0].action, QString(actions::KeyPress));
        QCOMPARE(ev[0].args.value("key").toInt(), int(Qt::Key_X));
        QCOMPARE(ev[0].args.value("modifiers").toString(), QString("ctrl+shift"));
        QCOMPARE(ev[1].action, QString(actions::KeyRelease));
        QCOMPARE(ev[1].args.value("key").toInt(), int(Qt::Key_X));
    }

    void lockAndSuperKeys_aloneAreNotRecorded()
    {
        FixtureWindow w; RecorderHarness h; h.start();
        w.canvas->setFocusPolicy(Qt::StrongFocus); w.canvas->setFocus();
        QTest::keyClick(w.canvas, Qt::Key_CapsLock);
        QTest::keyClick(w.canvas, Qt::Key_Super_L);
        QTest::keyClick(w.canvas, Qt::Key_X); // control: an ordinary key is still recorded
        const auto ev = h.drain();
        QCOMPARE(ev.size(), 2);
        QCOMPARE(ev[0].args.value("key").toInt(), int(Qt::Key_X));
    }

    void replay_typeText_deliversKeys()
    {
        FixtureWindow w; Replayer r;
        const auto out = r.perform(w.name, actions::TypeText, {{"text", "abc"}});
        QVERIFY2(out.error.isEmpty(), qPrintable(out.error));
        QTest::qWait(0);
        QCOMPARE(w.name->text(), QString("abc"));
    }

    void replay_typeText_tooLong_isRejectedWithoutInput()
    {
        FixtureWindow w; Replayer r;
        const auto out = r.perform(w.name, actions::TypeText, {{"text", QString(10001, 'x')}});
        QCOMPARE(out.error, QString("typeText text is limited to 10000 characters"));
        QTest::qWait(0);
        QVERIFY(w.name->text().isEmpty());
    }
};

QTEST_MAIN(RawKeysTests)
#include "raw_keys_tests.moc"
