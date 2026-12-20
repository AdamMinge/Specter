/* ----------------------------------- Local -------------------------------- */
#include "specter/record/bus.h"
#include "specter/record/event.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QtTest>
/* -------------------------------------------------------------------------- */

using namespace specter;

namespace
{
    RecordedEvent make(const QString &action, bool raw = false)
    {
        RecordedEvent e;
        e.action = action;
        e.raw = raw;
        return e;
    }
} // namespace

class RecordBusTests : public QObject
{
    Q_OBJECT

private slots:
    void push_assignsIncreasingSeq()
    {
        EventBus bus;
        bus.restart();
        bus.push(make("click"));
        bus.push(make("setValue"));
        const auto a = bus.tryPop();
        const auto b = bus.tryPop();
        QVERIFY(a && b);
        QVERIFY(b->seq > a->seq);
        QVERIFY(!bus.tryPop());
    }

    void overflow_dropsRawMovesFirst_keepsSemantic()
    {
        EventBus bus(3);
        bus.restart();
        bus.push(make("click"));
        bus.push(make(actions::MouseMove, true));
        bus.push(make(actions::MouseMove, true));
        bus.push(make("setValue")); // overflow: oldest raw move is dropped

        QList<QString> got;
        while (auto e = bus.tryPop())
            got << e->action;

        QVERIFY(got.contains("click"));
        QVERIFY(got.contains("setValue"));
        QCOMPARE(got.count(QString(actions::MouseMove)), 1);
        QCOMPARE(got.first(), QString(actions::Dropped));
    }

    void overflow_neverDropsSemantic()
    {
        EventBus bus(2);
        bus.restart();
        for (int i = 0; i < 5; ++i)
            bus.push(make("click"));
        QCOMPARE(bus.size(), 5);
        QVERIFY(bus.tryPop()->action == "click");
    }

    void droppedMarker_carriesCount_andIsEmittedOnce()
    {
        EventBus bus(1);
        bus.restart();
        bus.push(make(actions::MouseMove, true));
        bus.push(make(actions::MouseMove, true));
        bus.push(make(actions::MouseMove, true));

        const auto marker = bus.tryPop();
        QVERIFY(marker);
        QCOMPARE(marker->action, QString(actions::Dropped));
        QCOMPARE(marker->args.value("count").toInt(), 2);
        QVERIFY(bus.tryPop()->action != QString(actions::Dropped));
    }

    void droppedMarker_isDeliveredFirst_withFreshUniqueSeq()
    {
        EventBus bus(2);
        bus.restart();
        bus.push(make("click"));
        bus.push(make(actions::MouseMove, true));
        bus.push(make("setValue")); // overflow: the raw move is dropped

        QList<RecordedEvent> got;
        while (auto e = bus.tryPop())
            got << *e;

        QCOMPARE(got.size(), 3);
        QCOMPARE(got.first().action, QString(actions::Dropped));

        QSet<quint64> seqs;
        quint64 maxQueuedSeq = 0;
        for (const auto &e : got)
        {
            seqs.insert(e.seq);
            if (e.action != QString(actions::Dropped))
                maxQueuedSeq = qMax(maxQueuedSeq, e.seq);
        }
        QCOMPARE(seqs.size(), got.size());
        QVERIFY(got.first().seq > maxQueuedSeq);
    }

    void overflow_dropsRawNonMove_whenNoMovesPresent()
    {
        EventBus bus(2);
        bus.restart();
        bus.push(make("click"));
        bus.push(make(actions::KeyPress, true));
        bus.push(make("setValue")); // overflow: no raw moves, so raw keyPress goes

        QList<QString> got;
        while (auto e = bus.tryPop())
            got << e->action;

        QCOMPARE(got.size(), 3);
        QCOMPARE(got.first(), QString(actions::Dropped));
        QVERIFY(got.contains("click"));
        QVERIFY(got.contains("setValue"));
        QVERIFY(!got.contains(QString(actions::KeyPress)));
    }

    // Beyond the hard limit, raw events are dropped first; once only semantic events
    // are left, the bus overflows: one `error` event, then nothing more is queued.
    void limit_dropsRawFirst_thenOverflowsWithErrorEvent()
    {
        EventBus bus(2, 3);
        bus.restart();
        QVERIFY(bus.push(make("click")));
        QVERIFY(bus.push(make(actions::KeyPress, true)));
        QVERIFY(bus.push(make(actions::KeyPress, true))); // capacity: a raw one goes
        QVERIFY(bus.push(make("click")));                 // the other raw one goes
        QVERIFY(bus.push(make("click")));                 // semantic: kept (3 queued)
        QVERIFY(!bus.hasOverflowed());
        QVERIFY(!bus.push(make("setValue")));             // limit reached
        QVERIFY(bus.hasOverflowed());
        QVERIFY(!bus.push(make("click")));

        QList<RecordedEvent> got;
        while (auto e = bus.tryPop())
            got << *e;
        QStringList actionsGot;
        for (const auto &e : got)
            actionsGot << e.action;
        QCOMPARE(actionsGot, (QStringList{"dropped", "click", "click", "click", "error"}));
        QCOMPARE(got.first().args.value("count").toInt(), 2);
        QVERIFY(got.last().args.value("message").toString().startsWith("event buffer overflow"));

        bus.restart();
        QVERIFY(!bus.hasOverflowed());
        QVERIFY(bus.push(make("click")));
    }

    void limit_belowCapacity_stillDropsRawBeforeOverflowing()
    {
        EventBus bus(100, 2);
        bus.restart();
        QVERIFY(bus.push(make("click")));
        QVERIFY(bus.push(make(actions::MouseMove, true)));
        QVERIFY(bus.push(make("click"))); // the raw move makes room
        QVERIFY(!bus.hasOverflowed());
        QVERIFY(!bus.push(make("click")));
        QVERIFY(bus.hasOverflowed());
    }

    void restart_clearsQueue()
    {
        EventBus bus;
        bus.push(make("click"));
        bus.restart();
        QVERIFY(!bus.tryPop());
    }
};

QTEST_MAIN(RecordBusTests)
#include "bus_tests.moc"
