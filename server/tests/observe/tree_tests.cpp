/* ----------------------------------- Local -------------------------------- */
#include "specter/observe/tree/observer.h"
#include "specter/search/searcher.h"
#include "specter/search/utils.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QApplication>
#include <QDialog>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QMenu>
#include <QPointer>
#include <QPushButton>
#include <QRandomGenerator>
#include <QSignalBlocker>
#include <QVBoxLayout>
#include <QtTest>
/* --------------------------------- Standard ------------------------------- */
#include <map>
/* -------------------------------------------------------------------------- */

using namespace specter;

// What a client makes of the changes, with the rules of specter_app/services/objects.py, and what must never happen.
class Mirror
{
public:
    struct Node
    {
        qulonglong parent = 0;
        QJsonObject query;
    };

    explicit Mirror(TreeObserver &observer)
    {
        QObject::connect(&observer, &TreeObserver::actionReported, [this](const TreeObservedAction &action) {
            ++count;
            if (const auto *added = action.getIf<TreeObservedAction::ObjectAdded>())
            {
                const auto id = added->object_id.number();
                if (nodes.contains(id))
                    wrong << "added twice";
                if (added->parent_id.number() && !nodes.contains(added->parent_id.number()))
                    wrong << "added before its parent";
                nodes[id] = {added->parent_id.number(), {}};
            }
            else if (const auto *renamed = action.getIf<TreeObservedAction::ObjectRenamed>())
            {
                if (!nodes.contains(renamed->object_id.number()))
                    wrong << "renamed, but unknown";
                nodes[renamed->object_id.number()].query =
                    QJsonDocument::fromJson(renamed->object_query.toString().toUtf8()).object();
                ++renames;
            }
            else if (const auto *moved = action.getIf<TreeObservedAction::ObjectReparented>())
            {
                if (!nodes.contains(moved->object_id.number()))
                    wrong << "moved, but unknown";
                nodes[moved->object_id.number()].parent = moved->parent_id.number();
                ++moves;
            }
            else if (const auto *removed = action.getIf<TreeObservedAction::ObjectRemoved>())
            {
                const auto id = removed->object_id.number();
                if (!nodes.erase(id))
                    wrong << "removed, but unknown";
                for (const auto &[other, node] : nodes)
                    if (node.parent == id)
                        wrong << "removed before its children";
            }
        });
    }

    std::map<qulonglong, Node> nodes;
    QStringList wrong;
    int count = 0;
    int renames = 0;
    int moves = 0;
};

class TreeTests : public QObject
{
    Q_OBJECT

    // Empty when the mirror shows exactly what is there.
    QString difference(const Mirror &mirror) const
    {
        if (!mirror.wrong.isEmpty())
            return mirror.wrong.join(", ");
        size_t count = 0;
        QObjectList to_do = getTopLevelObjects();
        while (!to_do.isEmpty())
        {
            const auto *object = to_do.takeLast();
            ++count;
            to_do += object->children();
            const auto node = mirror.nodes.find(searcher->findId(object).number());
            if (node == mirror.nodes.end())
                return QString("%1 '%2' is missing").arg(object->metaObject()->className(), object->objectName());
            if (node->second.parent != searcher->findId(object->parent()).number())
                return QString("%1 has another parent").arg(object->objectName());
            const auto query = QJsonDocument::fromJson(searcher->getQuery(object).toString().toUtf8()).object();
            if (node->second.query != query)
                return QString("%1 is described as %2, not %3")
                    .arg(object->objectName(), QJsonDocument(node->second.query).toJson(QJsonDocument::Compact),
                         QJsonDocument(query).toJson(QJsonDocument::Compact));
        }
        return count == mirror.nodes.size() ? QString() : QString("%1 nodes for %2 objects").arg(mirror.nodes.size()).arg(count);
    }

#define SHOWS_WHAT_IS_THERE(mirror, ms) \
    QTRY_VERIFY2_WITH_TIMEOUT(difference(mirror).isEmpty(), qPrintable(difference(mirror)), ms)

    // Before the slow round could have come by.
    static constexpr int kByEvent = 230;

private Q_SLOTS:
    void init()
    {
        searcher = std::make_unique<Searcher>();
        searcher->addStrategy(std::make_unique<TypeSearch>());
        searcher->addStrategy(std::make_unique<PropertiesSearch>());
        searcher->addStrategy(std::make_unique<PathSearch>());
        searcher->addStrategy(std::make_unique<OrderIndexSearch>());

        window = std::make_unique<QWidget>();
        window->setObjectName("window");
        layout = new QVBoxLayout(window.get());
        label = new QLabel("hello");
        label->setObjectName("label");
        button = new QPushButton("press");
        button->setObjectName("button");
        layout->addWidget(label);
        layout->addWidget(button);
        window->show();
        QVERIFY(QTest::qWaitForWindowExposed(window.get()));

        observer = std::make_unique<TreeObserver>(*searcher);
        mirror = std::make_unique<Mirror>(*observer);
        observer->start();
        SHOWS_WHAT_IS_THERE(*mirror, 2000);
    }

    void cleanup()
    {
        observer.reset();
        mirror.reset();
        window.reset();
        searcher.reset();
    }

    void tellsNothingWhenNothingHappens()
    {
        QTest::qWait(100);
        const int before = mirror->count;
        QTest::qWait(1500); // the slow round as well
        QCOMPARE(mirror->count, before);
    }

    void newObjects()
    {
        auto *box = new QWidget(window.get());
        box->setObjectName("box");
        for (int i = 0; i < 5; ++i)
            (new QPushButton(QString::number(i), box))->setObjectName("inner");
        new QObject(label);
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
    }

    void anObjectThatCameAndWentIsNotMentioned()
    {
        const int before = mirror->count;
        delete new QObject(label);
        QTest::qWait(150);
        QCOMPARE(mirror->count, before);
        QVERIFY(mirror->wrong.isEmpty());
    }

    void removedObjects()
    {
        auto *box = new QWidget(window.get());
        for (int i = 0; i < 5; ++i)
            new QWidget(new QWidget(box));
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        delete box;
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
    }

    // At the address of the one before, with another parent in mind.
    void aNewObjectIsNotTakenForAnOldOne()
    {
        for (int i = 0; i < 20; ++i)
        {
            auto *object = new QObject(label);
            SHOWS_WHAT_IS_THERE(*mirror, 2000);
            delete object;
            new QObject(button);
            SHOWS_WHAT_IS_THERE(*mirror, 2000);
        }
    }

    void movedObjects()
    {
        auto *box = new QWidget(window.get());
        box->setObjectName("box");
        new QWidget(box);
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        const int renames = mirror->renames;
        box->setParent(button);
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        QCOMPARE(mirror->moves, 1);
        QVERIFY(mirror->renames >= renames + 2); // their paths say something else

        // Out of a parent that is deleted, into one that is new.
        auto *next = new QWidget(window.get());
        box->setParent(next);
        delete button;
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        QCOMPARE(mirror->moves, 2);
    }

    void aWidgetBecomesAWindowAndBack()
    {
        label->setParent(nullptr);
        label->show();
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        label->setParent(window.get());
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        QCOMPARE(mirror->moves, 2);
    }

    void windowsComeAndGo()
    {
        auto dialog = std::make_unique<QDialog>();
        dialog->setObjectName("dialog");
        new QLabel("text", dialog.get());
        dialog->show();
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        dialog.reset();
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
    }

    void raiseChangesTheOrder()
    {
        const auto before = window->children();
        label->raise();
        QVERIFY(window->children() != before);
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        button->lower();
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
    }

    void textsAndStates()
    {
        label->setText("good bye");
        button->setEnabled(false);
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        button->hide();
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        window->hide();
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        window->show();
        window->setEnabled(false);
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
    }

    void menus()
    {
        QMenu menu("File", window.get());
        auto *open = menu.addAction("Open");
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
        open->setText("Close");
        open->setEnabled(false);
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
    }

    // What gives no event is found by the slow round.
    void silentChanges()
    {
        button->hide();
        auto hidden = std::make_unique<QWidget>(); // a window that nobody shows
        hidden->setObjectName("hidden");
        SHOWS_WHAT_IS_THERE(*mirror, 3000);

        button->setText("secret");
        label->setObjectName("renamed");
        layout->setObjectName("layout");
        {
            const QSignalBlocker quiet(label);
            auto *child = new QObject;
            child->setParent(label);
        }
        SHOWS_WHAT_IS_THERE(*mirror, 3000);
        hidden.reset();
        SHOWS_WHAT_IS_THERE(*mirror, 3000);
    }

    void pauseAndResume()
    {
        observer->pause();
        const int before = mirror->count;
        auto *box = new QWidget(window.get());
        new QWidget(box);
        label->setText("other");
        delete button;
        QTest::qWait(600);
        QCOMPARE(mirror->count, before);
        observer->resume();
        SHOWS_WHAT_IS_THERE(*mirror, kByEvent);
    }

    void anApplicationThatDoesAllOfItAtOnce()
    {
        QRandomGenerator random(7);
        std::vector<QPointer<QWidget>> widgets{window.get()};
        const auto any = [&]() -> QWidget * {
            std::erase_if(widgets, [](const auto &widget) { return widget.isNull(); });
            return widgets[random.bounded(quint32(widgets.size()))];
        };
        for (int step = 0; step < 3000; ++step)
        {
            auto *widget = any();
            auto *other = any();
            switch (random.bounded(7))
            {
            case 0:
            case 1:
            case 2:
                widgets.emplace_back(new QLabel(QString::number(step), widget));
                widgets.back()->setObjectName(QString("w%1").arg(step));
                break;
            case 3:
                if (widget != window.get() && widget != other && !widget->isAncestorOf(other))
                    widget->setParent(other);
                break;
            case 4:
                if (widget != window.get())
                    delete widget;
                break;
            case 5:
                random.bounded(2) ? widget->raise() : widget->lower();
                break;
            case 6:
                widget->setVisible(random.bounded(2));
                break;
            }
            if (random.bounded(50) == 0)
                QTest::qWait(int(random.bounded(80)));
        }
        SHOWS_WHAT_IS_THERE(*mirror, 5000);
    }

    void manyObjectsDoNotHoldUpTheApplication()
    {
        auto *box = new QWidget(window.get());
        for (int i = 0; i < 20000; ++i)
            new QObject(box);
        // The application gets its turn all the time.
        qint64 longest = 0;
        QElapsedTimer since_last, all;
        all.start();
        since_last.start();
        while (mirror->nodes.size() < 20000 && all.elapsed() < 20000)
        {
            QCoreApplication::processEvents(QEventLoop::AllEvents, 1);
            longest = qMax(longest, since_last.restart());
        }
        SHOWS_WHAT_IS_THERE(*mirror, 5000);
        QVERIFY2(longest < 250, QByteArray::number(longest));
    }

private:
    std::unique_ptr<Searcher> searcher;
    std::unique_ptr<QWidget> window;
    std::unique_ptr<TreeObserver> observer;
    std::unique_ptr<Mirror> mirror;
    QVBoxLayout *layout = nullptr;
    QLabel *label = nullptr;
    QPushButton *button = nullptr;
};

QTEST_MAIN(TreeTests)
#include "tree_tests.moc"
