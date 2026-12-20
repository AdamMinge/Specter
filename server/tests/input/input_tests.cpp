/* ----------------------------------- Local -------------------------------- */
#include "person.h"
#include "specter/input/injected.h"
#include "specter/input/keyboard.h"
#include "specter/input/mouse.h"
#include "specter/input/window.h"
/* --------------------------------- Standard ------------------------------- */
#include <memory>
/* -------------------------------------------------------------------------- */

using namespace specter;

namespace
{

    class KeyRecorder : public QWidget
    {
    public:
        QString typed;
        QList<int> keys;

    protected:
        void keyPressEvent(QKeyEvent *event) override
        {
            typed += event->text();
            keys << event->key();
        }
    };

    // Records, for every input event received, whether it counts as Specter's own.
    class TagRecorder : public QWidget
    {
    public:
        QList<bool> tagged;
        int count() const { return int(tagged.size()); }
        bool allTagged() const
        {
            return std::all_of(tagged.begin(), tagged.end(), [](bool b) { return b; });
        }

    protected:
        bool event(QEvent *e) override
        {
            switch (e->type())
            {
            case QEvent::MouseButtonPress:
            case QEvent::MouseButtonRelease:
            case QEvent::MouseButtonDblClick:
            case QEvent::Wheel:
            case QEvent::KeyPress:
            case QEvent::KeyRelease:
            case QEvent::ContextMenu:
                tagged.append(injected::isInjected(e));
                break;
            default:
                break;
            }
            return QWidget::event(e);
        }
    };

    template <typename Widget>
    bool shown(Widget &widget)
    {
        widget.show();
        widget.activateWindow();
        return QTest::qWaitForWindowExposed(&widget) && QTest::qWaitForWindowActive(&widget);
    }

    // Two fields, a button, a list: enough for the focus to move.
    struct Form : QWidget
    {
        QLineEdit *first = new QLineEdit;
        QLineEdit *second = new QLineEdit;
        QPushButton *button = new QPushButton("Press");
        QListWidget *list = new QListWidget;

        Form()
        {
            auto *layout = new QVBoxLayout(this);
            for (QWidget *w : {static_cast<QWidget *>(first), static_cast<QWidget *>(second),
                               static_cast<QWidget *>(button), static_cast<QWidget *>(list)})
                layout->addWidget(w);
            list->addItems({"a", "b", "c"});
            setWindowTitle("Form");
        }
    };

    QPoint middleOf(const QWidget *widget) { return widget->mapToGlobal(widget->rect().center()); }

} // namespace

class InputTests : public QObject
{
    Q_OBJECT

private slots:
    void initTestCase() { QVERIFY2(input::atWindow(), "this Qt does not take input at its windows"); }

    /* ----------------------------------- text --------------------------------- */

    void enterText_replacesTheTextOfALineEdit()
    {
        QLineEdit edit("before");
        QVERIFY(shown(edit));
        QSignalSpy edited(&edit, &QLineEdit::textEdited);
        QCOMPARE(KeyboardController{}.enterText(&edit, "hello"), QString());
        QCOMPARE(edit.text(), QStringLiteral("hello"));
        QCOMPARE(edited.count(), 1);
        QVERIFY(edit.hasFocus());
        edit.undo();
        QCOMPARE(edit.text(), QStringLiteral("before"));
    }

    void enterText_sayWhatAValidatorRefuses()
    {
        QLineEdit edit("7");
        edit.setValidator(new QIntValidator(0, 99, &edit));
        QVERIFY(shown(edit));
        QVERIFY(KeyboardController{}.enterText(&edit, "abc").contains("does not accept"));
        QCOMPARE(edit.text(), QStringLiteral("7"));
    }

    void enterText_saysWhenAFieldTakesLess()
    {
        QLineEdit edit("before");
        edit.setMaxLength(5);
        QVERIFY(shown(edit));
        QCOMPARE(KeyboardController{}.enterText(&edit, "much too long"), QString("line edit takes 5 characters at most, and the text has 13"));
        QCOMPARE(edit.text(), QStringLiteral("befor"));
        QCOMPARE(KeyboardController{}.enterText(&edit, "short"), QString());
        QCOMPARE(edit.text(), QStringLiteral("short"));
    }

    void enterText_setsPlainTextEditText()
    {
        QPlainTextEdit edit;
        QVERIFY(shown(edit));
        KeyboardController{}.enterText(&edit, "a\nb");
        QCOMPARE(edit.toPlainText(), QStringLiteral("a\nb"));
    }

    void enterText_keepsTheFormatsOfWhatStays()
    {
        QTextEdit edit;
        edit.setHtml("<b>bold</b> plain");
        QVERIFY(shown(edit));
        KeyboardController{}.enterText(&edit, "bold plain text");
        QCOMPARE(edit.toPlainText(), QStringLiteral("bold plain text"));
        QTextCursor cursor(edit.document());
        cursor.setPosition(2);
        QVERIFY(cursor.charFormat().fontWeight() > QFont::Normal);
    }

    void enterText_otherWidgetGetsKeyEvents()
    {
        KeyRecorder widget;
        widget.setFocusPolicy(Qt::StrongFocus);
        QVERIFY(shown(widget));
        KeyboardController{}.enterText(&widget, "aB\n");
        QTRY_COMPARE(widget.typed, QStringLiteral("aB\r"));
        QCOMPARE(widget.keys, (QList<int>{Qt::Key_A, Qt::Key_B, Qt::Key_Return}));
    }

    /* ----------------------------------- keys --------------------------------- */

    void nullTargetIsRefused()
    {
        KeyboardController controller;
        QVERIFY(!controller.enterText(nullptr, "x").isEmpty());
        QVERIFY(!controller.tapKey(nullptr, Qt::Key_A).isEmpty());
        QVERIFY(!controller.pressKey(nullptr, Qt::Key_A).isEmpty());
        QVERIFY(!controller.releaseKey(nullptr, Qt::Key_A).isEmpty());
    }

    void tapKey_returnPressedOnLineEdit()
    {
        QLineEdit edit;
        QVERIFY(shown(edit));
        QSignalSpy spy(&edit, &QLineEdit::returnPressed);
        KeyboardController{}.tapKey(&edit, Qt::Key_Return);
        QCOMPARE(spy.count(), 0); // posted, not synchronous
        QTRY_COMPARE(spy.count(), 1);
    }

    // 5.8: a letter typed nothing, because its event carried no text.
    void tapKey_letterTypesItself()
    {
        QLineEdit edit;
        QVERIFY(shown(edit));
        KeyboardController keys;
        keys.tapKey(&edit, Qt::Key_A);
        keys.tapKey(&edit, Qt::Key_B, Qt::ShiftModifier);
        keys.tapKey(&edit, Qt::Key_1);
        QTRY_COMPARE(edit.text(), QStringLiteral("aB1"));
    }

    void tapKey_runsShortcuts()
    {
        Form form;
        auto *action = new QAction("Save", &form);
        action->setShortcut(QKeySequence("Ctrl+S"));
        form.addAction(action);
        QSignalSpy action_spy(action, &QAction::triggered);
        QShortcut shortcut(QKeySequence("F5"), &form);
        QSignalSpy shortcut_spy(&shortcut, &QShortcut::activated);
        QVERIFY(shown(form));
        KeyboardController keys;
        keys.tapKey(&form, Qt::Key_S, Qt::ControlModifier);
        keys.tapKey(&form, Qt::Key_F5);
        QTRY_COMPARE(shortcut_spy.count(), 1);
        QCOMPARE(action_spy.count(), 1);
    }

    void tapKey_tabMovesTheFocus()
    {
        Form form;
        QVERIFY(shown(form));
        form.first->setFocus();
        person::type(form.first, "x"); // Qt tells only of the end of a change
        QSignalSpy finished(form.first, &QLineEdit::editingFinished);
        KeyboardController{}.tapKey(form.first, Qt::Key_Tab);
        QTRY_VERIFY(form.second->hasFocus());
        QCOMPARE(finished.count(), 1);
    }

    /* ---------------------------------- mouse --------------------------------- */

    void clickOn_movesTheFocus()
    {
        Form form;
        QVERIFY(shown(form));
        form.first->setFocus();
        person::type(form.first, "x"); // Qt tells only of the end of a change
        QSignalSpy finished(form.first, &QLineEdit::editingFinished);
        QCOMPARE(MouseController{}.clickOn(form.second, {5, 5}, Qt::LeftButton), QString());
        QTRY_VERIFY(form.second->hasFocus());
        QCOMPARE(finished.count(), 1);
    }

    // 5.8: an item view handles the mouse in its viewport, not in itself.
    void clickOn_selectsInAList()
    {
        Form form;
        QVERIFY(shown(form));
        const QPoint pos =
            form.list->viewport()->mapTo(form.list, form.list->visualItemRect(form.list->item(1)).center());
        QSignalSpy clicked(form.list, &QListWidget::itemClicked);
        MouseController{}.clickOn(form.list, pos, Qt::LeftButton);
        QTRY_COMPARE(clicked.count(), 1);
        QCOMPARE(form.list->currentRow(), 1);
    }

    void twoClicks_areNoDoubleClick()
    {
        Form form;
        QVERIFY(shown(form));
        QSignalSpy clicked(form.list, &QListWidget::itemClicked);
        QSignalSpy twice(form.list, &QListWidget::itemDoubleClicked);
        MouseController mouse;
        const QPoint pos = form.list->visualItemRect(form.list->item(0)).center();
        mouse.clickOn(form.list->viewport(), pos, Qt::LeftButton);
        mouse.clickOn(form.list->viewport(), pos, Qt::LeftButton);
        QTRY_COMPARE(clicked.count(), 2);
        QCOMPARE(twice.count(), 0);

        mouse.clickOn(form.list->viewport(), pos, Qt::LeftButton, true);
        QTRY_COMPARE(twice.count(), 1);
        QCOMPARE(clicked.count(), 3); // the first half
    }

    void clickAt_takesAPointOfTheScreen()
    {
        Form form;
        form.move(120, 80);
        QVERIFY(shown(form));
        QSignalSpy clicked(form.button, &QPushButton::clicked);
        QCOMPARE(MouseController{}.clickAt(middleOf(form.button), Qt::LeftButton), QString());
        QTRY_COMPARE(clicked.count(), 1);
        QVERIFY(MouseController{}.clickAt({7000, 7000}, Qt::LeftButton).contains("no window"));
    }

    void pressAndReleaseAt_clickTheButton()
    {
        Form form;
        form.move(120, 80);
        QVERIFY(shown(form));
        QSignalSpy clicked(form.button, &QPushButton::clicked);
        MouseController mouse;
        mouse.pressAt(middleOf(form.button), Qt::LeftButton);
        QTRY_VERIFY(form.button->isDown());
        mouse.releaseAt(middleOf(form.button), Qt::LeftButton);
        QTRY_COMPARE(clicked.count(), 1);
    }

    void rightClick_asksForTheContextMenu()
    {
        Form form;
        form.button->setContextMenuPolicy(Qt::CustomContextMenu);
        QVERIFY(shown(form));
        QSignalSpy menu(form.button, &QWidget::customContextMenuRequested);
        MouseController{}.clickOn(form.button, {4, 5}, Qt::RightButton);
        QTRY_COMPARE(menu.count(), 1);
        QCOMPARE(menu[0][0].toPoint(), QPoint(4, 5));
    }

    void scroll_turnsWhereTheMouseIs()
    {
        Form form;
        for (int i = 0; i < 200; ++i)
            form.list->addItem(QString::number(i));
        QVERIFY(shown(form));
        MouseController mouse;
        mouse.hoverOver(form.list, form.list->rect().center());
        QTRY_VERIFY(form.list->viewport()->underMouse());
        mouse.scroll({0, -240});
        QTRY_VERIFY(form.list->verticalScrollBar()->value() > 0);
    }

    void hover_entersTheWidget()
    {
        Form form;
        QVERIFY(shown(form));
        MouseController{}.hoverOver(form.button, form.button->rect().center());
        QTRY_VERIFY(form.button->underMouse());
    }

    // The mouse does not move, but something else is under it now.
    void hover_whereTheMouseIsAlready()
    {
        for (int i = 0; i < 2; ++i)
        {
            Form form;
            form.move(120, 80);
            QVERIFY(shown(form));
            MouseController{}.hoverOver(form.button, form.button->rect().center());
            QTRY_VERIFY2(form.button->underMouse(), qPrintable(QString("window %1").arg(i)));
        }
    }

    // Where the cursor cannot be moved, the window system tells nothing of the mouse: in a locked session, for example.
    void moveMouse_entersWithoutTheCursor()
    {
        for (int i = 0; i < 2; ++i)
        {
            Form form;
            form.move(200, 200);
            QCursor::setPos(0, 0);
            QVERIFY(shown(form));
            QTRY_VERIFY(!form.underMouse());
            for (QWidget *widget : {static_cast<QWidget *>(form.button), static_cast<QWidget *>(form.first)})
            {
                input::moveMouse(widget, widget->mapToGlobal(widget->rect().center()));
                QVERIFY2(widget->underMouse(), qPrintable(QString("window %1").arg(i)));
            }
            QVERIFY(!form.button->underMouse());
        }
    }

    void clickOn_closesAPopupFirst()
    {
        Form form;
        QVERIFY(shown(form));
        QMenu menu;
        menu.addAction("Entry");
        menu.popup(form.mapToGlobal(QPoint(300, 300)));
        QVERIFY(QTest::qWaitForWindowExposed(&menu));
        QSignalSpy clicked(form.button, &QPushButton::clicked);
        MouseController{}.clickOn(form.button, form.button->rect().center(), Qt::LeftButton);
        QTRY_VERIFY(!menu.isVisible());
        QCOMPARE(clicked.count(), 0); // as with a person: the first click only closes the menu
    }

    // The press runs a nested event loop; the release must not wait for its end.
    void press_thatOpensADialog_isReleasedInside()
    {
        QPushButton button("Open");
        QVERIFY(shown(button));
        bool down_inside = true;
        QObject::connect(&button, &QPushButton::pressed, &button, [&] {
            QDialog dialog(&button);
            QTimer::singleShot(100, &dialog, [&] {
                down_inside = QGuiApplication::mouseButtons() != Qt::NoButton;
                dialog.accept();
            });
            dialog.exec();
        });
        QSignalSpy pressed(&button, &QPushButton::pressed);
        MouseController{}.clickOn(&button, button.rect().center(), Qt::LeftButton);
        QTRY_COMPARE(pressed.count(), 1);
        QTRY_VERIFY(!down_inside);
    }

    /* ---------------------------- what is in the way -------------------------- */

    void obstacles_areNamed()
    {
        Form form;
        QCOMPARE(input::obstacle(form.button), QString("widget is hidden"));
        QVERIFY(shown(form));
        QCOMPARE(input::obstacle(form.button), QString());
        form.button->setEnabled(false);
        QCOMPARE(input::obstacle(form.button), QString("widget is disabled"));
        QVERIFY(MouseController{}.clickOn(form.button, {1, 1}, Qt::LeftButton).contains("is disabled"));

        QDialog dialog(&form);
        dialog.setWindowTitle("Save");
        QPushButton inside("Inside", &dialog);
        dialog.setWindowModality(Qt::ApplicationModal);
        QVERIFY(shown(dialog));
        QCOMPARE(input::obstacle(form.first), QString("widget is blocked by the dialog 'Save'"));
        QCOMPARE(input::obstacle(&inside), QString());

        QMenu menu;
        menu.addAction("x");
        menu.popup({0, 0});
        QCOMPARE(input::obstacle(&menu), QString());
    }

    void windowModalDialog_blocksOnlyItsParent()
    {
        Form form;
        Form other;
        QVERIFY(shown(form));
        QVERIFY(shown(other));
        QDialog dialog(&form);
        dialog.setWindowTitle("Sheet");
        dialog.setWindowModality(Qt::WindowModal);
        QVERIFY(shown(dialog));
        QCOMPARE(input::obstacle(form.button), QString("widget is blocked by the dialog 'Sheet'"));
        QCOMPARE(input::obstacle(other.button), QString());
    }

    /* --------------------------- whose input it is ---------------------------- */

    void injected_marksAndDetects()
    {
        QMouseEvent plain(
            QEvent::MouseButtonPress, QPointF(1, 1), QPointF(1, 1), Qt::LeftButton,
            Qt::LeftButton, Qt::NoModifier);
        QVERIFY(!injected::isInjected(&plain));

        QMouseEvent tagged(
            QEvent::MouseButtonPress, QPointF(1, 1), QPointF(1, 1), Qt::LeftButton,
            Qt::LeftButton, Qt::NoModifier);
        injected::mark(&tagged);
        QVERIFY(injected::isInjected(&tagged));
    }

    // Windows counts the milliseconds since its start, which get into the range of our stamps after 24.9 days.
    void injected_timeBetweenTwoStampsIsAPersons()
    {
        const int first = injected::nextStamp(1000);
        const int second = injected::nextStamp(1000);
        const auto isOurs = [](int stamp) {
            QMouseEvent event(QEvent::MouseButtonPress, QPointF(1, 1), QPointF(1, 1), Qt::LeftButton, Qt::LeftButton,
                              Qt::NoModifier);
            event.setTimestamp(static_cast<quint64>(static_cast<unsigned long>(stamp)));
            return injected::isInjected(&event);
        };
        QVERIFY(isOurs(first) && isOurs(second));
        QVERIFY(!isOurs(first + 1) && !isOurs(second - 1) && !isOurs(second + 1));
    }

    void injected_nonInputEventIsNeverInjected()
    {
        QEvent ev(QEvent::Close);
        QVERIFY(!injected::isInjected(&ev));
    }

    void injected_everythingSpecterSendsIsTagged()
    {
        TagRecorder w;
        w.setFocusPolicy(Qt::StrongFocus);
        w.resize(100, 100);
        QVERIFY(shown(w));
        KeyboardController kb;
        MouseController mouse;
        const QPoint pos(10, 10);

        auto check = [&](auto &&drive) {
            w.tagged.clear();
            drive();
            QTRY_VERIFY(w.count() >= 1);
            QTest::qWait(0);
            QVERIFY(w.allTagged());
        };
        check([&] { kb.pressKey(&w, Qt::Key_A, Qt::NoModifier); });
        check([&] { kb.releaseKey(&w, Qt::Key_A, Qt::NoModifier); });
        check([&] { kb.enterText(&w, "ab"); });
        check([&] { mouse.pressButton(&w, pos, Qt::LeftButton, false); });
        check([&] { mouse.releaseButton(&w, pos, Qt::LeftButton); });
        check([&] { mouse.clickButton(&w, pos, Qt::LeftButton, true); });
        check([&] { mouse.clickButton(&w, pos, Qt::RightButton, false); });
        check([&] { mouse.scrollWheel(&w, QPoint(0, 120)); });
    }

    void injected_aPersonsInputIsNot()
    {
        TagRecorder w;
        w.setFocusPolicy(Qt::StrongFocus);
        w.resize(100, 100);
        QVERIFY(shown(w));
        person::click(&w, {10, 10});
        person::click(&w, {10, 10}, Qt::RightButton);
        person::key(&w, Qt::Key_A);
        QCOMPARE(w.count(), 7); // press, release; press, menu, release; press, release
        QCOMPARE(w.tagged.count(true), 0);
    }

    // A person goes on in the dialog that a replayed click opened.
    void injected_notInsideADialogOfAReplayedClick()
    {
        QPushButton button("Open");
        QVERIFY(shown(button));
        TagRecorder w;
        w.setFocusPolicy(Qt::StrongFocus);
        w.resize(100, 100);
        QObject::connect(&button, &QPushButton::clicked, &button, [&] {
            QEventLoop loop;
            QTimer::singleShot(0, &loop, [&] {
                w.show();
                QVERIFY(QTest::qWaitForWindowActive(&w));
                person::key(&w, Qt::Key_A);
                loop.quit();
            });
            loop.exec();
        });
        MouseController{}.clickOn(&button, button.rect().center(), Qt::LeftButton);
        QTRY_COMPARE(w.count(), 2);
        QCOMPARE(w.tagged.count(true), 0);
    }
};

int main(int argc, char **argv)
{
    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM"))
        qputenv("QT_QPA_PLATFORM", "offscreen");
    QApplication app(argc, argv);
    InputTests tests;
    return QTest::qExec(&tests, argc, argv);
}

#include "input_tests.moc"
