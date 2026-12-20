/* ----------------------------------- Local -------------------------------- */
#include "record/roundtrip.h"
/* -------------------------------------------------------------------------- */

#ifdef Q_OS_WIN
#include <qt_windows.h>
#endif

using namespace roundtrip;

namespace
{
    struct Step
    {
        enum What { Move, Press, Release } what;
        QPoint screen;
    };

#ifdef Q_OS_WIN
    // Windows looks at the real mouse and its button, and Qt begins a drag only when the mouse moves on. No timer runs
    // until then: the hand has a thread of its own.
    void perform(QWidget *, const QList<Step> &steps, bool &done)
    {
        auto *hand = QThread::create([steps] {
            for (const auto &step : steps)
            {
                INPUT input = {};
                input.type = INPUT_MOUSE;
                input.mi.dwFlags = step.what == Step::Press ? MOUSEEVENTF_LEFTDOWN : MOUSEEVENTF_LEFTUP;
                SetCursorPos(step.screen.x(), step.screen.y());
                if (step.what != Step::Move)
                    SendInput(1, &input, sizeof(INPUT));
                QThread::msleep(30);
            }
        });
        QObject::connect(hand, &QThread::finished, qApp, [hand, &done] {
            hand->deleteLater();
            done = true;
        });
        hand->start();
    }
#else
    void perform(QWidget *window, const QList<Step> &steps, bool &done)
    {
        for (int i = 0; i < steps.size(); ++i)
            QTimer::singleShot(20 * i, window, [window, step = steps[i]] {
                const QPoint at = window->mapFromGlobal(step.screen);
                if (step.what == Step::Move)
                    person::move(window, at);
                else if (step.what == Step::Press)
                    person::press(window, at);
                else
                    person::release(window, at);
            });
        QTimer::singleShot(20 * int(steps.size()) + 20, window, [&done] { done = true; });
    }
#endif

    // The window system follows the mouse of a drag in a loop of its own, so a person's hand goes on beside it.
    void drag(QWidget *source, const QPoint &from, QWidget *target, const QPoint &to)
    {
        const QPoint start = source->mapToGlobal(from);
        const QPoint end = target->mapToGlobal(to);
        QList<Step> steps{{Step::Move, start}, {Step::Press, start}};
        for (const int way : {6, 14, 24})
            steps << Step{Step::Move, start + QPoint(way, 0)};
        for (int i = 1; i <= 5; ++i)
            steps << Step{Step::Move, start + (end - start) * i / 5};
        steps << Step{Step::Move, end + QPoint(1, 0)} << Step{Step::Move, end} << Step{Step::Release, end};

        bool done = false;
        perform(source->window(), steps, done);
        QVERIFY(QTest::qWaitFor([&done] { return done; }));
    }

    QPoint item(QAbstractItemView *view, int row)
    {
        return view->viewport()->mapTo(view, person::cell(view, view->model()->index(row, 0)));
    }

    QListWidget *list(QLayout *layout, const char *name, const QStringList &texts)
    {
        auto *list = add(layout, name, new QListWidget);
        list->addItems(texts);
        list->setDragDropMode(QAbstractItemView::DragDrop);
        list->setDefaultDropAction(Qt::MoveAction);
        return list;
    }

    Make twoLists()
    {
        return window([](QWidget *, QLayout *l) {
            list(l, "available", {"Apple", "Pear", "Plum"});
            list(l, "chosen", {"Reports", "Letters"});
        });
    }

    // Drags a text out of itself, as an application's own widget does.
    class Palette : public QLabel
    {
    public:
        using QLabel::QLabel;

    protected:
        void mousePressEvent(QMouseEvent *e) override { m_start = e->pos(); }
        void mouseMoveEvent(QMouseEvent *e) override
        {
            if ((e->pos() - m_start).manhattanLength() < QApplication::startDragDistance())
                return;
            auto *drag = new QDrag(this);
            auto *data = new QMimeData;
            data->setText(text());
            drag->setMimeData(data);
            setProperty("result", int(drag->exec(Qt::CopyAction | Qt::MoveAction)));
        }

    private:
        QPoint m_start;
    };

    class Canvas : public QFrame
    {
        Q_OBJECT

    public:
        bool accepts = true;
        std::function<void()> then;

        Canvas()
        {
            setAcceptDrops(true);
            setMinimumHeight(80);
        }

    protected:
        void dragEnterEvent(QDragEnterEvent *e) override { e->setAccepted(accepts); }
        void dropEvent(QDropEvent *e) override
        {
            e->acceptProposedAction();
            note(window(), QString("%1 at %2,%3 %4")
                               .arg(e->mimeData()->text())
                               .arg(e->position().toPoint().x())
                               .arg(e->position().toPoint().y())
                               .arg(e->dropAction() == Qt::CopyAction ? "copied" : "moved"));
            if (then)
                then();
        }
    };

    Make drawing(const std::function<void(Canvas *)> &setUp = [](Canvas *) {})
    {
        return window([setUp](QWidget *, QLayout *l) {
            add(l, "palette", new Palette("circle"));
            setUp(add(l, "canvas", new Canvas));
        });
    }
} // namespace

class DragTests : public QObject
{
    Q_OBJECT

    struct Answer
    {
        int count = 0;
        QString error;
        bool dialogOpen = false;
    };

    // dragDrop from `source` to `target` in a window of its own, as the client asks for it.
    Answer perform(QWidget *window, const char *source, const char *target, QVariantMap args)
    {
        const auto searcher = fixture::makeSearcher();
        Replayer replayer;
        replayer.setFindObject([&](const QString &id) { return searcher->getObject(ObjectId::fromString(id)); });
        if (target)
            args["target"] = searcher->getId(get<QWidget>(window, target)).toString();
        Answer answer;
        dispatchReplay(replayer, get<QWidget>(window, source), actions::DragDrop, args, [&](const ReplayOutcome &o) {
            ++answer.count;
            answer.error = o.error;
            answer.dialogOpen = QApplication::activeModalWidget();
            if (answer.dialogOpen)
                QTimer::singleShot(50, QApplication::activeModalWidget(), &QWidget::close);
        });
        if (!QTest::qWaitFor([&] { return answer.count > 0; }, 10000))
            answer.error = "no answer";
        QTest::qWait(50);
        return answer;
    }

private Q_SLOTS:
    void initTestCase()
    {
        if (QGuiApplication::platformName() == "offscreen")
            QSKIP("this platform has no drag and drop");
    }

    void item_toAnotherList()
    {
        ROUND_TRIP(twoLists(),
                   [](QWidget *w) {
                       auto *from = get<QListWidget>(w, "available");
                       auto *to = get<QListWidget>(w, "chosen");
                       drag(from, item(from, 1), to, {to->width() / 2, to->height() - 10});
                       QCOMPARE(to->count(), 3);
                   },
                   {.differs = {"available.item", "available.clicked", "available.pressed"}});
    }

    void item_ontoAnItem_isRecordedByItsText()
    {
        const auto make = window([](QWidget *, QLayout *l) {
            list(l, "available", {"Apple", "Pear"});
            auto *tree = add(l, "tree", new QTreeWidget);
            for (const char *text : {"Fruit", "Roots"})
                (new QTreeWidgetItem(tree, {text}))->setExpanded(true);
            tree->setDragDropMode(QAbstractItemView::DropOnly);
        });
        const auto hand = [](QWidget *w) {
            auto *from = get<QListWidget>(w, "available");
            auto *to = get<QTreeWidget>(w, "tree");
            drag(from, item(from, 1), to, item(to, 1));
            QCOMPARE(to->topLevelItem(1)->childCount(), 1);
        };
        const auto first = record(make, hand);
        QCOMPARE(first.events.size(), 1);
        QCOMPARE(first.events[0].action, QString(actions::DragDrop));
        QCOMPARE(first.events[0].args["item"].toString(), "Pear");
        QCOMPARE(first.events[0].args["target_item"].toString(), "Roots");
        QVERIFY(first.events[0].args["target"].toString().contains("tree"));
        ROUND_TRIP(make, hand, {.differs = {"available.item", "available.clicked", "available.pressed"}});
    }

    void item_insideItsList()
    {
        ROUND_TRIP(window([](QWidget *, QLayout *l) {
                       list(l, "order", {"One", "Two", "Three", "Four"})
                           ->setDragDropMode(QAbstractItemView::InternalMove);
                   }),
                   [](QWidget *w) {
                       auto *view = get<QListWidget>(w, "order");
                       drag(view, item(view, 0), view, {view->width() / 2, view->height() - 8});
                       QCOMPARE(view->item(3)->text(), "One");
                   });
    }

    void ownWidgets()
    {
        ROUND_TRIP(drawing(), [](QWidget *w) {
            drag(get<QWidget>(w, "palette"), {30, 8}, get<QWidget>(w, "canvas"), {70, 40});
            QCOMPARE(w->property("log").toStringList().size(), 1);
        });
    }

    void drop_opensADialog()
    {
        const auto window = drawing([](Canvas *canvas) {
            canvas->then = [canvas] {
                QDialog dialog(canvas);
                dialog.exec();
            };
        })();
        window->show();
        QVERIFY(QTest::qWaitForWindowExposed(window.get()));
        const auto answer = perform(window.get(), "palette", "canvas", {});
        QCOMPARE(answer.error, QString());
        QCOMPARE(answer.count, 1);
        QVERIFY(answer.dialogOpen);
    }

    void ctrl_copies()
    {
        const auto window = drawing()();
        window->show();
        QVERIFY(QTest::qWaitForWindowExposed(window.get()));
        QCOMPARE(perform(window.get(), "palette", "canvas", {{"modifiers", "ctrl"}, {"target_x", 70}, {"target_y", 40}})
                     .error,
                 QString());
        QCOMPARE(window->property("log").toStringList(), QStringList{"circle at 70,40 copied"});
    }

    void farItem_isScrolledTo()
    {
        QStringList texts;
        for (int i = 1; i <= 200; ++i)
            texts << QString("Entry %1").arg(i);
        const auto window = roundtrip::window([&](QWidget *, QLayout *l) {
            auto *view = list(l, "from", texts);
            view->setDragDropMode(QAbstractItemView::DragOnly);
            auto *tree = add(l, "to", new QTreeWidget);
            for (const auto &text : texts)
                new QTreeWidgetItem(tree, {text});
            tree->setDragDropMode(QAbstractItemView::DropOnly);
        })();
        window->show();
        QVERIFY(QTest::qWaitForWindowExposed(window.get()));
        QCOMPARE(perform(window.get(), "from", "to", {{"item", "Entry 150"}, {"target_item", "Entry 170"}}).error,
                 QString());
        auto *entry = get<QTreeWidget>(window.get(), "to")->topLevelItem(169);
        QCOMPARE(entry->childCount(), 1);
        QCOMPARE(entry->child(0)->text(0), "Entry 150");
    }

    void refusals()
    {
        const auto window = drawing([](Canvas *canvas) { canvas->accepts = false; })();
        auto *plain = add(window->layout(), "plain", new QLabel("nothing to drag"));
        auto *hidden = add(window->layout(), "hidden", new Canvas);
        window->show();
        hidden->hide();
        plain->setMinimumHeight(20);
        list(window->layout(), "list", {"One"});
        QVERIFY(QTest::qWaitForWindowExposed(window.get()));
        auto *w = window.get();
        QCOMPARE(perform(w, "palette", "canvas", {}).error, "the target did not take the drop");
        QCOMPARE(perform(w, "plain", "canvas", {}).error,
                 "no drag and drop began there: is this something that can be dragged?");
        QCOMPARE(perform(w, "palette", "hidden", {}).error, "target: widget is hidden");
        QCOMPARE(perform(w, "palette", nullptr, {}).error,
                 "dragDrop needs a target: the id of the object to drop on");
        QCOMPARE(perform(w, "palette", nullptr, {{"target", "999999"}}).error, "target not found");
        QVERIFY(perform(w, "list", "canvas", {{"item", "Nine"}}).error.contains("Nine"));
        QVERIFY(perform(w, "palette", "list", {{"target_item", "Nine"}}).error.startsWith("target: "));
        // Nothing is left of them: the next one works.
        get<Canvas>(w, "canvas")->accepts = true;
        QCOMPARE(perform(w, "palette", "canvas", {}).error, QString());
        QCOMPARE(QApplication::mouseButtons(), Qt::NoButton);
    }
};

QTEST_MAIN(DragTests)
#include "drag_tests.moc"
