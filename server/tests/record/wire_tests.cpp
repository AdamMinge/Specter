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

// Wire conversions used by the RecorderService RPCs.
class WireTests : public QObject
{
    Q_OBJECT

private slots:
    void recordedEventToJson_mapsEveryField()
    {
        RecordedEvent e;
        e.seq = 7;
        e.tMs = 1234;
        e.action = "setValue";
        e.object.query = R"({"path":"w/spin"})";
        e.object.context = {{"type", "QSpinBox"}, {"objectName", "spin"}};
        e.args = {{"value", 42}, {"checked", true}, {"text", "hi"}, {"ratio", 2.5}};
        e.raw = true;

        const auto json = recordedEventToJson(e);
        QVERIFY(!json.isEmpty());
        const auto o = QJsonDocument::fromJson(json).object();
        // Protobuf JSON writes 64-bit integers as strings.
        QCOMPARE(o["seq"].toString(), QString("7"));
        QCOMPARE(o["t_ms"].toString(), QString("1234"));
        QCOMPARE(o["action"].toString(), QString("setValue"));
        QCOMPARE(o["raw"].toBool(), true);
        const auto object = o["object"].toObject();
        QCOMPARE(object["query"].toString(), QString(R"({"path":"w/spin"})"));
        QCOMPARE(object["context"].toObject()["type"].toString(), QString("QSpinBox"));
        QCOMPARE(object["context"].toObject()["objectName"].toString(), QString("spin"));
        const auto args = o["args"].toObject();
        QCOMPARE(args["value"].toDouble(), 42.0);
        QCOMPARE(args["checked"].toBool(), true);
        QCOMPARE(args["text"].toString(), QString("hi"));
        QCOMPARE(args["ratio"].toDouble(), 2.5);
    }

    void recordedEventToJson_metaEventHasNoObjectQuery()
    {
        RecordedEvent e;
        e.seq = 1;
        e.action = "dropped";
        e.args = {{"count", 3}};
        const auto o = QJsonDocument::fromJson(recordedEventToJson(e)).object();
        QCOMPARE(o["action"].toString(), QString("dropped"));
        QCOMPARE(o["args"].toObject()["count"].toDouble(), 3.0);
        QVERIFY(o["object"].toObject()["query"].toString().isEmpty());
    }

    void performRequestFromJson_convertsArgs()
    {
        const auto request = performRequestFromJson(R"({
            "object_id": {"id": "abc"},
            "action": "setDateTime",
            "args": {
                "value": 7,
                "checked": false,
                "text": "x",
                "when": {"type": "QDateTime", "iso": "2024-01-02T03:04:05"}
            }
        })");
        QVERIFY(request);
        QCOMPARE(request->objectId, QString("abc"));
        QCOMPARE(request->action, QString("setDateTime"));
        QCOMPARE(request->args.value("value").toInt(), 7);
        QCOMPARE(request->args.value("checked").typeId(), int(QMetaType::Bool));
        QCOMPARE(request->args.value("checked").toBool(), false);
        QCOMPARE(request->args.value("text").toString(), QString("x"));
        QCOMPARE(request->args.value("when").toDateTime(),
                 QDateTime(QDate(2024, 1, 2), QTime(3, 4, 5)));
    }

    void performRequestFromJson_invalid_isRejected()
    {
        QVERIFY(!performRequestFromJson("{not json"));
        QVERIFY(!performRequestFromJson(R"({"action": 5})"));
    }

    // The replay a Perform with these args runs (wire -> dispatch helper).
    void performRequest_wireArgs_replayThroughDispatch()
    {
        FixtureWindow w;
        Replayer replayer;
        const auto request = performRequestFromJson(
            R"({"object_id": {"id": "x"}, "action": "setValue", "args": {"value": 42}})");
        QVERIFY(request);
        std::optional<ReplayOutcome> out;
        dispatchReplay(replayer, w.spin, request->action, request->args,
                       [&out](const ReplayOutcome &o) { out = o; });
        QTRY_VERIFY(out.has_value());
        QVERIFY2(out->error.isEmpty(), qPrintable(out->error));
        QCOMPARE(w.spin->value(), 42);
    }
};

QTEST_MAIN(WireTests)
#include "wire_tests.moc"
