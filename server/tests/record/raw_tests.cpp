#include "record/fixture.h"
#include "specter/input/injected.h"
#include <cmath>
#include <limits>
using namespace specter; using namespace fixture;

namespace
{
    // Counts input events reaching a widget and whether each was tagged as injected.
    struct Counter : QObject
    {
        int press = 0, release = 0, move = 0, wheel = 0, untagged = 0;
        QPoint lastPos;
        bool eventFilter(QObject *, QEvent *e) override
        {
            switch (e->type())
            {
            case QEvent::MouseButtonPress: ++press; break;
            case QEvent::MouseButtonRelease: ++release; break;
            case QEvent::MouseMove: ++move; break;
            case QEvent::Wheel: ++wheel; break;
            default: return false;
            }
            if (!injected::isInjected(e)) ++untagged;
            return false;
        }
    };

    struct ScrollCanvas : QAbstractScrollArea
    {
        ScrollCanvas() { setObjectName("scrollCanvas"); resize(200, 120); show();
            (void)QTest::qWaitForWindowExposed(this); }
    };
}

// Raw mouse/wheel recording and replay (RawFallback).
class RawTests : public QObject
{
    Q_OBJECT
private slots:
    void click_onUnclaimedWidget_recordsRawPressAndRelease()
    {
        FixtureWindow w; RecorderHarness h; h.start();
        QTest::mouseClick(w.canvas, Qt::LeftButton, Qt::NoModifier, QPoint(10, 20));
        const auto ev = h.drain();
        QCOMPARE(ev.size(), 2);
        QCOMPARE(ev[0].action, QString(actions::MousePress));
        QCOMPARE(ev[1].action, QString(actions::MouseRelease));
        QVERIFY(ev[0].raw && ev[1].raw);
        QCOMPARE(ev[0].args.value("x").toInt(), 10);
        QCOMPARE(ev[0].args.value("y").toInt(), 20);
        QCOMPARE(ev[0].args.value("button").toString(), QString("left"));
    }

    void click_onClaimedWidget_recordsNoRawEvents()
    {
        FixtureWindow w; RecorderHarness h; h.start();
        QTest::mouseClick(w.okButton, Qt::LeftButton);
        const auto ev = h.drain();
        QCOMPARE(ev.size(), 1);
        QCOMPARE(ev[0].action, QString(actions::Click));
        QVERIFY(!ev[0].raw);
    }

    void drag_recordsPressMovesRelease_withSampling()
    {
        FixtureWindow w; RecorderHarness h; h.start();
        QTest::mousePress(w.canvas, Qt::LeftButton, Qt::NoModifier, QPoint(5, 5));
        for (int i = 1; i <= 5; ++i) { QTest::qWait(40); QTest::mouseMove(w.canvas, QPoint(5 + i * 10, 5)); }
        QTest::mouseRelease(w.canvas, Qt::LeftButton, Qt::NoModifier, QPoint(55, 5));
        const auto ev = h.drain();
        QVERIFY(!ev.isEmpty());
        QCOMPARE(ev.first().action, QString(actions::MousePress));
        QCOMPARE(ev.last().action, QString(actions::MouseRelease));
        QVERIFY(ev.size() >= 4);
    }

    void drag_burstOfMoves_isSampled()
    {
        FixtureWindow w; RecorderHarness h; h.start();
        QTest::mousePress(w.canvas, Qt::LeftButton, Qt::NoModifier, QPoint(5, 5));
        for (int i = 1; i <= 10; ++i) QTest::mouseMove(w.canvas, QPoint(5 + i * 5, 5));
        QTest::mouseRelease(w.canvas, Qt::LeftButton, Qt::NoModifier, QPoint(55, 5));
        int moves = 0;
        for (const auto &e : h.drain()) if (e.action == actions::MouseMove) ++moves;
        QVERIFY(moves >= 1);
        QVERIFY2(moves < 10, qPrintable(QString::number(moves)));
    }

    void wheel_onUnclaimedWidget_recordsRawWheel()
    {
        FixtureWindow w; RecorderHarness h; h.start();
        QWheelEvent we(QPointF(30, 40), QPointF(w.canvas->mapToGlobal(QPoint(30, 40))), QPoint(),
                       QPoint(0, 120), Qt::NoButton, Qt::NoModifier, Qt::NoScrollPhase, false);
        sendSpontaneous(w.canvas, &we); // a user's wheel, not the app's
        const auto ev = h.drain();
        QCOMPARE(ev.size(), 1);
        QCOMPARE(ev[0].action, QString(actions::Wheel));
        QVERIFY(ev[0].raw);
        QCOMPARE(ev[0].args.value("x").toInt(), 30);
        QCOMPARE(ev[0].args.value("y").toInt(), 40);
        QCOMPARE(ev[0].args.value("dx").toInt(), 0);
        QCOMPARE(ev[0].args.value("dy").toInt(), 120);
    }

    // The application's own sendEvent/postEvent input is not what the user did.
    void applicationSynthesisedInput_isNotRecorded()
    {
        FixtureWindow w; RecorderHarness h; h.start();
        QWheelEvent we(QPointF(30, 40), QPointF(w.canvas->mapToGlobal(QPoint(30, 40))), QPoint(),
                       QPoint(0, 120), Qt::NoButton, Qt::NoModifier, Qt::NoScrollPhase, false);
        QApplication::sendEvent(w.canvas, &we);
        QMouseEvent press(QEvent::MouseButtonPress, QPointF(5, 5),
                          QPointF(w.canvas->mapToGlobal(QPoint(5, 5))), Qt::LeftButton,
                          Qt::LeftButton, Qt::NoModifier);
        QApplication::sendEvent(w.canvas, &press);
        QMouseEvent release(QEvent::MouseButtonRelease, QPointF(5, 5),
                            QPointF(w.canvas->mapToGlobal(QPoint(5, 5))), Qt::LeftButton,
                            Qt::NoButton, Qt::NoModifier);
        QApplication::sendEvent(w.canvas, &release);
        QKeyEvent key(QEvent::KeyPress, Qt::Key_X, Qt::NoModifier, "x");
        QApplication::sendEvent(w.canvas, &key);
        QApplication::postEvent(w.canvas, new QKeyEvent(QEvent::KeyRelease, Qt::Key_X, Qt::NoModifier, "x"));
        QCOMPARE(h.drain().size(), 0);
    }

    void replay_wheel_deliversTaggedWheelEvent()
    {
        FixtureWindow w; RecorderHarness h; h.start(); Replayer r;
        Counter c; w.canvas->installEventFilter(&c);
        const auto out = r.perform(w.canvas, actions::Wheel,
            {{"x", 30}, {"y", 40}, {"dx", 0}, {"dy", 120}, {"modifiers", ""}});
        QVERIFY(out.error.isEmpty());
        QTest::qWait(0);
        QCOMPARE(c.wheel, 1);
        QCOMPARE(c.untagged, 0);
        QCOMPARE(h.drain().size(), 0);
    }

    void scrollArea_recordsAndReplaysThroughViewport()
    {
        ScrollCanvas area; RecorderHarness h; h.start(); Replayer r;
        QTest::mouseClick(area.viewport(), Qt::LeftButton, Qt::NoModifier, QPoint(12, 15));
        const auto ev = h.drain();
        QCOMPARE(ev.size(), 2);
        QCOMPARE(ev[0].action, QString(actions::MousePress));
        QVERIFY(ev[0].raw);
        QCOMPARE(ev[0].object.query.isEmpty(), false);

        Counter c; area.viewport()->installEventFilter(&c);
        QVERIFY(r.perform(&area, actions::MouseClick,
            {{"x", 10}, {"y", 10}, {"button", "left"}, {"modifiers", ""}}).error.isEmpty());
        QTest::qWait(0);
        QCOMPARE(c.press, 1);
        QCOMPARE(c.release, 1);
        QVERIFY(r.perform(&area, actions::Drag,
            {{"x1", 5}, {"y1", 5}, {"x2", 50}, {"y2", 5}, {"button", "left"},
             {"modifiers", ""}, {"steps", 4}}).error.isEmpty());
        QTest::qWait(0);
        QCOMPARE(c.press, 2);
        QCOMPARE(c.move, 4);
        QCOMPARE(c.release, 2);
        QVERIFY(r.perform(&area, actions::Wheel,
            {{"x", 20}, {"y", 20}, {"dx", 0}, {"dy", -120}, {"modifiers", ""}}).error.isEmpty());
        QTest::qWait(0);
        QCOMPARE(c.wheel, 1);
        QCOMPARE(c.untagged, 0);
        QCOMPARE(h.drain().size(), 0); // replayed input is not recorded
    }

    void moveWithoutButton_isNotRecorded()
    {
        FixtureWindow w; RecorderHarness h; h.start();
        QTest::mouseMove(w.canvas, QPoint(30, 30));
        QCOMPARE(h.drain().size(), 0);
    }

    void rawDisabled_recordsNoRawEvents()
    {
        FixtureWindow w; RecorderHarness h; h.start(false);
        QTest::mouseClick(w.canvas, Qt::LeftButton);
        QCOMPARE(h.drain().size(), 0);
    }

    void repeatedClicksAndKeys_areEachRecordedOnce()
    {
        FixtureWindow w; RecorderHarness h; h.start();
        w.canvas->setFocusPolicy(Qt::StrongFocus); w.canvas->setFocus();
        QTest::mouseClick(w.canvas, Qt::LeftButton);
        QTest::mouseClick(w.canvas, Qt::LeftButton);
        QTest::keyClick(w.canvas, Qt::Key_X);
        QTest::keyClick(w.canvas, Qt::Key_X);
        const auto ev = h.drain();
        QCOMPARE(ev.size(), 8);
        const QStringList want{actions::MousePress, actions::MouseRelease, actions::MousePress,
            actions::MouseRelease, actions::KeyPress, actions::KeyRelease, actions::KeyPress,
            actions::KeyRelease};
        for (int i = 0; i < 8; ++i) { QCOMPARE(ev[i].action, want[i]); QVERIFY(ev[i].raw); }
    }

    void replay_mouseClick_deliversPressAndRelease()
    {
        FixtureWindow w; Replayer r;
        struct Counter : QObject { int press = 0, release = 0;
            bool eventFilter(QObject *, QEvent *e) override {
                if (e->type() == QEvent::MouseButtonPress) ++press;
                if (e->type() == QEvent::MouseButtonRelease) ++release;
                return false; } } counter;
        w.canvas->installEventFilter(&counter);
        const auto out = r.perform(w.canvas, actions::MouseClick,
            {{"x", 10}, {"y", 10}, {"button", "left"}, {"modifiers", ""}});
        QVERIFY(out.error.isEmpty());
        QTest::qWait(0);
        QCOMPARE(counter.press, 1);
        QCOMPARE(counter.release, 1);
    }

    void replay_mouseMove_buttonNone_holdsNoButton_left_holdsLeft()
    {
        FixtureWindow w; Replayer r;
        struct Probe : QObject { QList<Qt::MouseButtons> moves;
            bool eventFilter(QObject *, QEvent *e) override {
                if (e->type() == QEvent::MouseMove)
                    moves << static_cast<QMouseEvent *>(e)->buttons();
                return false; } } probe;
        w.canvas->setMouseTracking(true); // Qt drops button-less moves otherwise, as for real hover
        w.canvas->installEventFilter(&probe);
        QVERIFY(r.perform(w.canvas, actions::MouseMove,
            {{"x", 10}, {"y", 10}, {"button", "none"}, {"modifiers", ""}}).error.isEmpty());
        QTest::qWait(0);
        QVERIFY(!probe.moves.isEmpty());
        QCOMPARE(probe.moves.last(), Qt::MouseButtons(Qt::NoButton));
        // A recording has the press before the moves that hold the button.
        QVERIFY(r.perform(w.canvas, actions::MousePress,
            {{"x", 10}, {"y", 10}, {"button", "left"}, {"modifiers", ""}}).error.isEmpty());
        QVERIFY(r.perform(w.canvas, actions::MouseMove,
            {{"x", 12}, {"y", 12}, {"button", "left"}, {"modifiers", ""}}).error.isEmpty());
        QTest::qWait(0);
        QVERIFY(probe.moves.last() & Qt::LeftButton);
        QVERIFY(r.perform(w.canvas, actions::MouseRelease,
            {{"x", 12}, {"y", 12}, {"button", "left"}, {"modifiers", ""}}).error.isEmpty());
    }

    void replay_click_buttonNone_isRejected()
    {
        FixtureWindow w; Replayer r;
        const auto out = r.perform(w.canvas, actions::MouseClick,
            {{"x", 10}, {"y", 10}, {"button", "none"}, {"modifiers", ""}});
        QVERIFY(!out.error.isEmpty());
    }

    void replay_isNotRecorded()
    {
        FixtureWindow w; RecorderHarness h; h.start(); Replayer r;
        const auto out = r.perform(w.canvas, actions::MouseClick, {{"x", 5}, {"y", 5}, {"button", "left"}, {"modifiers", ""}});
        QVERIFY2(out.error.isEmpty(), qPrintable(out.error));
        QCOMPARE(h.drain().size(), 0); // injected input is ignored
    }

    // Perform requests are untrusted: loops driven by an argument are bounded.
    void replay_drag_stepsOutOfRange_isRejectedWithoutInput()
    {
        FixtureWindow w; Replayer r; Counter c; w.canvas->installEventFilter(&c);
        for (const QVariant &steps : {QVariant(0), QVariant(-5), QVariant(1001),
                                     QVariant(2000000000), QVariant("lots"), QVariant(1e20),
                                     QVariant(-1e20), QVariant(std::nan("")),
                                     QVariant(std::numeric_limits<double>::infinity()),
                                     QVariant(4294967297.0) /* 2^32 + 1: 1 as a truncated int */})
        {
            const auto out = r.perform(w.canvas, actions::Drag,
                {{"x1", 1}, {"y1", 1}, {"x2", 50}, {"y2", 50}, {"button", "left"},
                 {"modifiers", ""}, {"steps", steps}});
            QCOMPARE(out.error, QString("drag steps must be between 1 and 1000"));
        }
        QTest::qWait(0);
        QCOMPARE(c.press + c.move + c.release, 0);
    }

    void replay_drag_stepsInRange_areAccepted()
    {
        FixtureWindow w; Replayer r; Counter c; w.canvas->installEventFilter(&c);
        for (const int steps : {1, 1000})
        {
            const auto out = r.perform(w.canvas, actions::Drag,
                {{"x1", 1}, {"y1", 1}, {"x2", 50}, {"y2", 50}, {"button", "left"},
                 {"modifiers", ""}, {"steps", steps}});
            QVERIFY2(out.error.isEmpty(), qPrintable(out.error));
        }
        // Without `steps`: the default (10).
        QVERIFY(r.perform(w.canvas, actions::Drag,
            {{"x1", 1}, {"y1", 1}, {"x2", 50}, {"y2", 50}, {"button", "left"}}).error.isEmpty());
        QTest::qWait(0);
        QCOMPARE(c.press, 3);
        QCOMPARE(c.release, 3);
        // Qt tells of a move only when the point is another one: 1000 steps are at most the 49 pixels of the way.
        QVERIFY(c.move >= 1 + 49 + 10 - 3);
    }
};

QTEST_MAIN(RawTests)
#include "raw_tests.moc"
