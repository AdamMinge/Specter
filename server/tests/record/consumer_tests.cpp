/* ----------------------------------- Local -------------------------------- */
#include "record/fixture.h"

#include "specter/record/consumer.h"
#include "specter/service/recorder_wire.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QJsonDocument>
#include <QJsonObject>
/* -------------------------------------------------------------------------- */

using namespace specter;
using namespace fixture;

namespace
{
    RecordedEvent semantic(const QString &action)
    {
        RecordedEvent e;
        e.action = action;
        return e;
    }
} // namespace

// The ListenEvents consumer (RecordingConsumer) and recorder session control.
class ConsumerTests : public QObject
{
    Q_OBJECT

private slots:
    // ListenEvents answers FAILED_PRECONDITION exactly when attach() fails.
    void consumer_attach_failsWhenNotRecording()
    {
        RecorderHarness h;
        RecordingConsumer c;
        QVERIFY(!c.attach(h.recorder));
        QVERIFY(!c.isAttached());
    }

    void consumer_idleWhileRecording_pollsAgain()
    {
        RecorderHarness h;
        h.start();
        RecordingConsumer c;
        QVERIFY(c.attach(h.recorder));
        const auto n = c.next();
        QVERIFY(!n.event);
        QVERIFY(!n.finished);
    }

    void consumer_afterStop_drainsQueueThenFinishes()
    {
        RecorderHarness h;
        h.start();
        RecordingConsumer c;
        QVERIFY(c.attach(h.recorder));
        h.recorder.bus().push(semantic("first"));
        h.recorder.bus().push(semantic("second"));
        h.recorder.stop();

        auto n = c.next();
        QVERIFY(n.event);
        QCOMPARE(n.event->action, QString("first"));
        n = c.next();
        QVERIFY(n.event);
        QCOMPARE(n.event->action, QString("second"));
        n = c.next();
        QVERIFY(!n.event);
        QVERIFY(n.finished);
        QVERIFY(!c.isAttached());
    }

    // Stop + Start between two polls: the old stream must not read the new session.
    void consumer_staleAfterRestart_neitherPopsNorStopsNewSession()
    {
        RecorderHarness h;
        h.start();
        RecordingConsumer old;
        QVERIFY(old.attach(h.recorder));
        h.recorder.stop();
        h.start();
        h.recorder.bus().push(semantic("new-session"));

        const auto n = old.next();
        QVERIFY(!n.event);
        QVERIFY(n.finished);
        old.abandon();
        QTest::qWait(10);
        QVERIFY(h.recorder.isRecording());

        RecordingConsumer fresh;
        QVERIFY(fresh.attach(h.recorder));
        const auto m = fresh.next();
        QVERIFY(m.event);
        QCOMPARE(m.event->action, QString("new-session"));
    }

    // A dropped (zombie) stream is superseded by a new listener on the same session:
    // it must not steal the new listener's events or stop its recording.
    void consumer_supersededByNewListener_neitherPopsNorStops()
    {
        RecorderHarness h;
        h.start();
        RecordingConsumer zombie;
        QVERIFY(zombie.attach(h.recorder));
        RecordingConsumer current;
        QVERIFY(current.attach(h.recorder));
        h.recorder.bus().push(semantic("for-current"));

        const auto n = zombie.next();
        QVERIFY(!n.event);
        QVERIFY(n.finished);
        zombie.abandon();
        QTest::qWait(10);
        QVERIFY(h.recorder.isRecording());

        const auto m = current.next();
        QVERIFY(m.event);
        QCOMPARE(m.event->action, QString("for-current"));
    }

    // Even before its next poll, an abandoned superseded stream stops nothing.
    void consumer_supersededAbandonBeforePoll_doesNotStop()
    {
        RecorderHarness h;
        h.start();
        RecordingConsumer zombie;
        QVERIFY(zombie.attach(h.recorder));
        RecordingConsumer current;
        QVERIFY(current.attach(h.recorder));
        zombie.abandon();
        QTest::qWait(10);
        QVERIFY(h.recorder.isRecording());
    }

    void consumer_abandonCurrent_stopsRecording()
    {
        RecorderHarness h;
        h.start();
        RecordingConsumer c;
        QVERIFY(c.attach(h.recorder));
        c.abandon();
        QTRY_VERIFY(!h.recorder.isRecording());
    }

    void consumer_recorderDestroyed_finishes()
    {
        auto searcher = makeSearcher();
        auto recorder = std::make_unique<Recorder>(*searcher);
        recorder->start();
        RecordingConsumer c;
        QVERIFY(c.attach(*recorder));
        recorder.reset();
        QVERIFY(c.next().finished);
        c.abandon(); // must not touch the destroyed recorder
    }

    /* ------------------------------ Recorder control ------------------------ */

    void sessionId_bumpsOnEveryStartOnly()
    {
        RecorderHarness h;
        QCOMPARE(h.recorder.sessionId(), quint64(0));
        h.start();
        const auto first = h.recorder.sessionId();
        QVERIFY(first > 0);
        h.recorder.start(); // already recording: same session
        QCOMPARE(h.recorder.sessionId(), first);
        h.recorder.stop();
        h.start();
        QVERIFY(h.recorder.sessionId() > first);
    }

    void requestStopAsync_forOldSession_isIgnoredAfterRestart()
    {
        RecorderHarness h;
        h.start();
        const auto old = h.recorder.sessionId();
        h.recorder.requestStopAsync(old);
        h.recorder.stop();
        h.start();
        QTest::qWait(10);
        QVERIFY(h.recorder.isRecording());
    }

    void requestStart_whileRecording_keepsSessionOptions()
    {
        FixtureWindow w;
        RecorderHarness h;
        h.start(/*raw=*/false);
        const auto session = h.recorder.sessionId();
        Recorder::Options raw;
        raw.recordRaw = true;
        h.recorder.requestStart(raw);
        QCOMPARE(h.recorder.sessionId(), session);

        QTest::mouseClick(w.canvas, Qt::LeftButton);
        for (const auto &e : h.drain())
            QVERIFY2(!e.raw, qPrintable(QStringLiteral("raw event recorded: %1").arg(e.action)));
    }

    // Start followed by a client crash before ListenEvents must not record forever.
    void noListener_withinGracePeriod_stopsRecording()
    {
        RecorderHarness h;
        // Generous margins: a stalled CI agent must neither stop it early nor time out.
        h.start(true, /*listenGraceMs=*/500);
        QVERIFY(h.recorder.isRecording());
        QTRY_VERIFY_WITH_TIMEOUT(!h.recorder.isRecording(), 10000);
    }

    void listenerAttached_withinGracePeriod_keepsRecording()
    {
        RecorderHarness h;
        h.start(true, 100);
        RecordingConsumer c;
        QVERIFY(c.attach(h.recorder));
        QTest::qWait(250);
        QVERIFY(h.recorder.isRecording());
    }

    void gracePeriod_ofEarlierSession_doesNotStopNewSession()
    {
        RecorderHarness h;
        h.start(true, 100);
        h.recorder.stop();
        h.start(true, 0); // no grace period for this session
        QTest::qWait(250);
        QVERIFY(h.recorder.isRecording());
    }

    void defaultOptions_haveAGracePeriodAndAQueueBound()
    {
        const Recorder::Options o;
        QCOMPARE(o.listenGraceMs, 15000);
        QCOMPARE(o.maxQueuedEvents, 100000);
    }

    // Nobody reads the queue: once it holds maxQueuedEvents (semantic) events, the
    // session stops with an `error` event instead of growing without bound.
    void queueOverflow_stopsRecordingWithErrorEvent()
    {
        FixtureWindow w;
        RecorderHarness h;
        Recorder::Options o;
        o.listenGraceMs = 0;
        o.maxQueuedEvents = 3;
        h.recorder.setOptions(o);
        h.recorder.start();
        for (int i = 0; i < 6; ++i)
            QTest::mouseClick(w.okButton, Qt::LeftButton);
        QTRY_VERIFY(!h.recorder.isRecording());

        QStringList got;
        QString message;
        while (auto e = h.recorder.bus().tryPop())
        {
            got << e->action;
            if (e->action == actions::Error)
                message = e->args.value("message").toString();
        }
        QCOMPARE(got, (QStringList{"click", "click", "click", "error"}));
        QVERIFY2(message.startsWith("event buffer overflow"), qPrintable(message));

        // A new session starts with an empty, working queue.
        h.recorder.start();
        QTest::mouseClick(w.okButton, Qt::LeftButton);
        QCOMPARE(h.recorder.bus().size(), 1);
    }

    /* ------------------------------- Wire format ---------------------------- */
};

QTEST_MAIN(ConsumerTests)
#include "consumer_tests.moc"
