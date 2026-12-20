/* ----------------------------------- Local -------------------------------- */
#include "server/fixture.h"

#include "specter/service/value.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QBrush>
#include <QColor>
#include <QFont>
#include <QKeySequence>
#include <QLabel>
#include <QLine>
#include <QMargins>
#include <QPalette>
#include <QRegularExpression>
#include <QSizePolicy>
#include <QSplitter>
#include <QUrl>
/* ---------------------------------- Protobuf ------------------------------ */
#include <google/protobuf/util/json_util.h>
/* -------------------------------------------------------------------------- */

using namespace specter;
using server_fixture::numberValue;
using server_fixture::textValue;

// A value that contains itself, as a gadget can.
struct Endless
{
    Q_GADGET
    Q_PROPERTY(QVariant inner READ inner)
    Q_PROPERTY(int depth MEMBER depth)

public:
    [[nodiscard]] QVariant inner() const { return QVariant::fromValue(Endless{depth + 1}); }
    int depth = 0;
};

// A gadget that a client may write.
struct Place
{
    Q_GADGET
    Q_PROPERTY(QString town MEMBER town)
    Q_PROPERTY(int number MEMBER number)
    Q_PROPERTY(Qt::Orientation way MEMBER way)

public:
    QString town;
    int number = 0;
    Qt::Orientation way = Qt::Horizontal;
};

// A gadget that says nothing of itself.
struct Secret
{
    Q_GADGET

public:
    int number = 0;
};

class Owner : public QObject
{
    Q_OBJECT

public:
    enum class Mood : quint8
    {
        Calm = 1,
        Wild = 200
    };
    Q_ENUM(Mood)
    enum Nameless
    {
        One = 1
    };
};
Q_DECLARE_METATYPE(Owner::Nameless)

class ValueTests : public QObject
{
    Q_OBJECT

    // As the client reads it.
    static QJsonValue json(const google::protobuf::Value &value)
    {
        std::string text;
        if (!google::protobuf::util::MessageToJsonString(value, &text).ok())
            return "cannot be written"; // also what an empty value gives
        return QJsonDocument::fromJson("[" + QByteArray::fromStdString(text) + "]").array().at(0);
    }

    static google::protobuf::Value value(const QByteArray &text)
    {
        google::protobuf::Value out;
        if (!google::protobuf::util::JsonStringToMessage(text.toStdString(), &out).ok())
            qFatal("no JSON: %s", text.constData());
        return out;
    }

private Q_SLOTS:
    void intoValue_data()
    {
        QTest::addColumn<QVariant>("variant");
        QTest::addColumn<QByteArray>("expected");

        // No raw strings with # or // in this file: moc takes them for the start of something and skips the class.
        QTest::newRow("text") << QVariant("Zoë") << QByteArray("\"Zoë\"");
        QTest::newRow("bytes") << QVariant(QByteArray("abc")) << QByteArray("\"abc\"");
        QTest::newRow("char") << QVariant(QChar('x')) << QByteArray("\"x\"");
        QTest::newRow("bool") << QVariant(true) << QByteArray("true");
        QTest::newRow("int") << QVariant(-7) << QByteArray("-7");
        QTest::newRow("long") << QVariant::fromValue(5L) << QByteArray("5");
        QTest::newRow("short") << QVariant::fromValue(short(5)) << QByteArray("5");
        QTest::newRow("double") << QVariant(2.5) << QByteArray("2.5");

        // The forms that scripts read.
        QTest::newRow("QRect") << QVariant(QRect(1, 2, 3, 4)) << QByteArray(R"({"type":"QRect","x":1,"y":2,"width":3,"height":4})");
        QTest::newRow("QPoint") << QVariant(QPoint(1, 2)) << QByteArray(R"({"type":"QPoint","x":1,"y":2})");
        QTest::newRow("QSize") << QVariant(QSize(1, 2)) << QByteArray(R"({"type":"QSize","width":1,"height":2})");
        QTest::newRow("QColor") << QVariant(QColor(1, 2, 3)) << QByteArray("{\"type\":\"QColor\",\"rgba\":\"#ff010203\"}");
        QTest::newRow("no color") << QVariant(QColor()) << QByteArray(R"({"type":"QColor","rgba":""})");
        QTest::newRow("QDateTime") << QVariant(QDateTime({2024, 1, 2}, {3, 4, 5})) << QByteArray(R"({"type":"QDateTime","iso":"2024-01-02T03:04:05"})");
        QTest::newRow("QDateTime ms") << QVariant(QDateTime({2024, 1, 2}, {3, 4, 5, 60})) << QByteArray(R"({"type":"QDateTime","iso":"2024-01-02T03:04:05.060"})");
        QTest::newRow("QDate") << QVariant(QDate(2024, 1, 2)) << QByteArray(R"({"type":"QDate","iso":"2024-01-02"})");
        QTest::newRow("QTime") << QVariant(QTime(3, 4, 5)) << QByteArray(R"({"type":"QTime","iso":"03:04:05"})");

        QTest::newRow("QRectF") << QVariant(QRectF(1.5, 2, 3, 4)) << QByteArray(R"({"type":"QRectF","x":1.5,"y":2,"width":3,"height":4})");
        QTest::newRow("QPointF") << QVariant(QPointF(1.5, 2)) << QByteArray(R"({"type":"QPointF","x":1.5,"y":2})");
        QTest::newRow("QSizeF") << QVariant(QSizeF(1.5, 2)) << QByteArray(R"({"type":"QSizeF","width":1.5,"height":2})");
        QTest::newRow("QLine") << QVariant(QLine(1, 2, 3, 4)) << QByteArray(R"({"type":"QLine","x1":1,"y1":2,"x2":3,"y2":4})");
        QTest::newRow("QMargins") << QVariant::fromValue(QMargins(1, 2, 3, 4)) << QByteArray(R"({"type":"QMargins","left":1,"top":2,"right":3,"bottom":4})");

        QTest::newRow("QKeySequence") << QVariant(QKeySequence("Ctrl+S")) << QByteArray(R"({"type":"QKeySequence","text":"Ctrl+S"})");
        QSizePolicy policy(QSizePolicy::Expanding, QSizePolicy::Fixed);
        policy.setHorizontalStretch(2);
        QTest::newRow("QSizePolicy") << QVariant(policy)
                                     << QByteArray(R"({"type":"QSizePolicy","horizontal":"Expanding","vertical":"Fixed","horizontal_stretch":2,"vertical_stretch":0})");
        QTest::newRow("QUrl") << QVariant(QUrl("http://x/y")) << QByteArray("{\"type\":\"QUrl\",\"text\":\"http://x/y\"}");
        QTest::newRow("QRegularExpression") << QVariant(QRegularExpression("a.c", QRegularExpression::CaseInsensitiveOption))
                                            << QByteArray(R"({"type":"QRegularExpression","text":"a.c","options":1})");
        QTest::newRow("QStringList") << QVariant(QStringList{"a", "b"}) << QByteArray(R"(["a","b"])");
        QTest::newRow("no strings") << QVariant(QStringList{}) << QByteArray("[]");
        QTest::newRow("ints") << QVariant::fromValue(QList<int>{1, 2}) << QByteArray("[1,2]");
        QTest::newRow("list") << QVariant(QVariantList{1, "x", QPoint(1, 2)}) << QByteArray(R"([1,"x",{"type":"QPoint","x":1,"y":2}])");
        QTest::newRow("map") << QVariant(QVariantMap{{"a", 1}}) << QByteArray(R"({"a":1})");
        QTest::newRow("map with a type") << QVariant(QVariantMap{{"type", "circle"}, {"r", 3}}) << QByteArray(R"({"type":"circle","r":3})");
        QTest::newRow("hash with a type") << QVariant(QVariantHash{{"type", "circle"}, {"r", 3}}) << QByteArray(R"({"type":"circle","r":3})");
        QTest::newRow("map like an object") << QVariant(QVariantMap{{"type", "order"}, {"name", "x"}, {"id", "17"}})
                                            << QByteArray(R"({"type":"order","name":"x","id":"17"})");

        // A double holds whole numbers up to 2^53, and the last digits of an id count.
        QTest::newRow("long id") << QVariant(qint64(9007199254740993)) << QByteArray(R"("9007199254740993")");
        QTest::newRow("negative id") << QVariant(qint64(-9007199254740993)) << QByteArray(R"("-9007199254740993")");
        QTest::newRow("longest id") << QVariant(quint64(18446744073709551615ULL)) << QByteArray(R"("18446744073709551615")");
        QTest::newRow("long and exact") << QVariant(qint64(1) << 60) << QByteArray("1152921504606846976");

        QTest::newRow("enum") << QVariant::fromValue(Qt::Vertical) << QByteArray(R"({"type":"Qt::Orientation","keys":"Vertical","value":2})");
        QTest::newRow("small enum") << QVariant::fromValue(Owner::Mood::Wild) << QByteArray(R"({"type":"Owner::Mood","keys":"Wild","value":200})");
        QTest::newRow("no key") << QVariant::fromValue(Owner::Mood(7)) << QByteArray(R"({"type":"Owner::Mood","keys":"","value":7})");
        QTest::newRow("flags") << QVariant::fromValue(Qt::Alignment(Qt::AlignRight | Qt::AlignBottom))
                               << QByteArray(R"({"type":"Qt::Alignment","keys":"AlignRight|AlignBottom","value":66})");
        QTest::newRow("nameless") << QVariant::fromValue(Owner::One) << QByteArray(R"({"type":"Owner::Nameless","keys":"","value":1})");
        QTest::newRow("gadget") << QVariant::fromValue(Place{"Rome", 3, Qt::Vertical})
                                << QByteArray(R"({"type":"Place","town":"Rome","number":3,"way":{"type":"Qt::Orientation","keys":"Vertical","value":2}})");
    }

    void intoValue()
    {
        QFETCH(QVariant, variant);
        QFETCH(QByteArray, expected);
        const auto got = json(convertIntoValue(variant));
        const auto want = QJsonDocument::fromJson("[" + expected + "]").array().at(0);
        QVERIFY2(got == want, QJsonDocument(QJsonArray{got}).toJson(QJsonDocument::Compact));
    }

    // Everything that a client reads it can also send back.
    void andBack_data() { intoValue_data(); }
    void andBack()
    {
        QFETCH(QVariant, variant);
        const auto back = convertIntoVariant(convertIntoValue(variant), variant.metaType());
        QCOMPARE(back.metaType(), variant.metaType());
        if (variant.metaType() == QMetaType::fromType<Place>())
            QCOMPARE(back.value<Place>().town + QString::number(back.value<Place>().way), "Rome2");
        else
            QVERIFY2(back == variant, qPrintable(back.toString()));
    }

    void flagsMayHaveSeveralNames()
    {
        const auto read = json(convertIntoValue(QVariant::fromValue(Qt::Alignment(Qt::AlignLeft | Qt::AlignVCenter)))).toObject();
        QCOMPARE(read["value"].toInt(), 0x81);
        QVERIFY2(read["keys"].toString().contains("AlignVCenter"), qPrintable(read["keys"].toString()));
    }

    void enumsTakeKeysOrNumbers()
    {
        const auto type = QMetaType::fromType<Qt::Alignment>();
        const auto wanted = QVariant::fromValue(Qt::Alignment(Qt::AlignRight | Qt::AlignTop));
        QCOMPARE(convertIntoVariant(numberValue(0x22), type), wanted);
        QCOMPARE(convertIntoVariant(textValue("AlignRight|AlignTop"), type), wanted);
        QCOMPARE(convertIntoVariant(textValue("Qt::AlignRight|Qt::AlignTop"), type), wanted);
        // Who changes what was read changes the keys; the old number is still beside them.
        QCOMPARE(convertIntoVariant(value(R"({"type":"Qt::Alignment","keys":"AlignRight|AlignTop","value":1})"), type), wanted);
        QCOMPARE(convertIntoVariant(value(R"({"type":"Qt::Alignment","value":34})"), type), wanted);
        QVERIFY(!convertIntoVariant(textValue("AlignNowhere"), type).isValid());
        QVERIFY(!convertIntoVariant(value("true"), type).isValid());
    }

    void numbersHaveToFit_data()
    {
        QTest::addColumn<QMetaType>("type");
        QTest::addColumn<QByteArray>("given");
        QTest::addColumn<QVariant>("expected"); // invalid: refused
        const auto row = [](const char *name, QMetaType type, const char *given, const QVariant &expected = {})
        { QTest::newRow(name) << type << QByteArray(given) << expected; };

        const auto whole = QMetaType::fromType<int>();
        row("int", whole, "3.0", 3);
        row("int from a text", whole, "\"-12\"", -12);
        row("int from a truth value", whole, "true", 1);
        row("the largest int", whole, "2147483647", 2147483647);
        row("the smallest int", whole, "-2147483648", int(-2147483648));
        row("too large", whole, "2147483648");
        row("much too large", whole, "1e10");
        row("not whole", whole, "3.7");
        row("not a number", whole, "\"NaN\"");
        row("too large as a text", whole, "\"2147483648\"");
        row("not whole as a text", whole, "\"3.7\"");
        row("short", QMetaType::fromType<short>(), "-32768", QVariant::fromValue(short(-32768)));
        row("too large for a short", QMetaType::fromType<short>(), "32768");
        row("uchar", QMetaType::fromType<uchar>(), "255", QVariant::fromValue(uchar(255)));
        row("too large for a uchar", QMetaType::fromType<uchar>(), "256");
        row("negative for a uint", QMetaType::fromType<uint>(), "-1");
        row("qint64", QMetaType::fromType<qint64>(), "\"9007199254740993\"", qint64(9007199254740993));
        row("too large for a qint64", QMetaType::fromType<qint64>(), "9223372036854775808");
        row("quint64", QMetaType::fromType<quint64>(), "9223372036854775808", quint64(9223372036854775808ULL));
        row("double", QMetaType::fromType<double>(), "\"2.5\"", 2.5);

        const auto truth = QMetaType::fromType<bool>();
        for (const auto *yes : {"true", "1", "\"true\"", "\"True\"", "\"yes\"", "\"1\""})
            row(yes, truth, yes, true);
        for (const auto *no : {"false", "0", "\"false\"", "\"No\"", "\"0\""})
            row(no, truth, no, false);
        for (const auto *neither : {"2", "0.5", "\"maybe\"", "\"\"", "[]"})
            row(neither, truth, neither);

        const auto mood = QMetaType::fromType<Owner::Mood>();
        row("enum", mood, "200", QVariant::fromValue(Owner::Mood::Wild));
        row("too large for an enum", mood, "456"); // 200 and once more around
        row("enum, not whole", mood, "1.5");

        row("QRect", {}, R"({"type":"QRect","x":1.5,"y":2,"width":3,"height":4})", QRect(2, 2, 3, 4)); // half a pixel
        row("too large for a QRect", {}, R"({"type":"QRect","x":1e10,"y":2,"width":3,"height":4})");
        row("QDate", {}, R"({"type":"QDate","iso":"2024-13-45"})");
        row("QColor", {}, R"({"type":"QColor","rgba":"redd"})");
    }

    void numbersHaveToFit()
    {
        QFETCH(QMetaType, type);
        QFETCH(QByteArray, given);
        QFETCH(QVariant, expected);
        const auto got = convertIntoVariant(value(given), type);
        QCOMPARE(got.isValid(), expected.isValid());
        QCOMPARE(got, expected);
    }

    void numbersThatAreNone()
    {
        for (const double number : {qQNaN(), qInf(), -qInf()})
        {
            QVERIFY(!convertIntoVariant(numberValue(number), QMetaType::fromType<int>()).isValid());
            QVERIFY(!convertIntoVariant(numberValue(number), QMetaType::fromType<quint64>()).isValid());
            QVERIFY(!convertIntoVariant(numberValue(number), QMetaType::fromType<bool>()).isValid());
            QVERIFY(!convertIntoVariant(numberValue(number), QMetaType::fromType<Qt::Orientation>()).isValid());
        }
    }

    // Without a type that is wanted a struct is what it says, and a map when it says nothing that is known.
    void mapsKeepTheirType()
    {
        const auto circle = convertIntoVariant(value(R"({"type":"circle","r":3})"));
        QCOMPARE(circle, QVariant(QVariantMap{{"type", "circle"}, {"r", 3.0}}));
        const auto order = convertIntoVariant(value(R"({"type":"order","id":"17","sum":3})"));
        QCOMPARE(order, QVariant(QVariantMap{{"type", "order"}, {"id", "17"}, {"sum", 3.0}}));
        QCOMPARE(convertIntoVariant(value(R"({"type":"QPoint","x":1,"y":2})")), QVariant(QPoint(1, 2)));
        // Who wants a map gets one, whatever it says.
        const auto point = convertIntoVariant(value(R"({"type":"QPoint","x":1})"), QMetaType::fromType<QVariantMap>());
        QCOMPARE(point, QVariant(QVariantMap{{"type", "QPoint"}, {"x", 1.0}}));
        // An object's number may be a number in a map of the application, too.
        QLabel label("text");
        const auto id = searcher().getId(&label).toString();
        const auto bob = value(QStringLiteral(R"({"type":"user","name":"Bob","id":"%1"})").arg(id).toUtf8());
        QCOMPARE(convertIntoVariant(bob).toMap().value("name"), QVariant("Bob"));
    }

    void palettesAreTheirColors()
    {
        QPalette palette;
        palette.setColor(QPalette::Window, Qt::red);
        palette.setColor(QPalette::Disabled, QPalette::Text, Qt::blue);
        auto read = json(convertIntoValue(palette)).toObject();
        QCOMPARE(read["type"].toString(), "QPalette");
        QCOMPARE(read["active"].toObject()["Window"].toString(), "#ffff0000");
        QCOMPARE(read["disabled"].toObject()["Text"].toString(), "#ff0000ff");
        QVERIFY(!read["active"].toObject().contains("NoRole"));

        const auto type = QMetaType::fromType<QPalette>();
        QCOMPARE(convertIntoVariant(convertIntoValue(palette), type, palette), QVariant(palette));
        const auto changed =
            convertIntoVariant(value("{\"type\":\"QPalette\",\"active\":{\"Window\":\"#00ff00\"}}"), type, palette).value<QPalette>();
        QCOMPARE(changed.color(QPalette::Active, QPalette::Window), QColor(Qt::green));
        QCOMPARE(changed.color(QPalette::Inactive, QPalette::Window), QColor(Qt::red));
        QCOMPARE(changed.color(QPalette::Disabled, QPalette::Text), QColor(Qt::blue));
        // Only what was changed stops to follow the application's colors.
        QVERIFY(!changed.isBrushSet(QPalette::Active, QPalette::Button));
        QVERIFY(!convertIntoVariant(value("{\"type\":\"QPalette\",\"active\":{\"Widnow\":\"#00ff00\"}}"), type, palette).isValid());
        QVERIFY(!convertIntoVariant(value(R"({"type":"QPalette","active":{"Window":"grean"}})"), type, palette).isValid());

        // A desktop without a color for links or an accent, as Windows may be one.
        QVERIFY(!convertIntoVariant(value(R"({"type":"QPalette","active":{"Window":""}})"), type, palette).isValid());
        palette.setColor(QPalette::Link, QColor());
        QCOMPARE(json(convertIntoValue(palette)).toObject()["active"].toObject()["Link"].toString(), "");
        QCOMPARE(convertIntoVariant(convertIntoValue(palette), type, palette), QVariant(palette));
    }

    void gadgetsKeepWhatIsNotSaid()
    {
        const auto type = QMetaType::fromType<Place>();
        const auto before = QVariant::fromValue(Place{"Rome", 3, Qt::Vertical});
        const auto after = convertIntoVariant(value(R"({"type":"Place","number":4})"), type, before).value<Place>();
        QCOMPARE(after.town, "Rome");
        QCOMPARE(after.number, 4);
        QCOMPARE(after.way, Qt::Vertical);
        QVERIFY(!convertIntoVariant(value(R"({"type":"Place","number":"many"})"), type, before).isValid());

        QSizePolicy policy(QSizePolicy::Expanding, QSizePolicy::Fixed);
        policy.setHeightForWidth(true);
        const auto wider = convertIntoVariant(value(R"({"type":"QSizePolicy","vertical":"Minimum"})"), QMetaType::fromType<QSizePolicy>(), policy)
                               .value<QSizePolicy>();
        QCOMPARE(wider.horizontalPolicy(), QSizePolicy::Expanding);
        QCOMPARE(wider.verticalPolicy(), QSizePolicy::Minimum);
        QVERIFY(wider.hasHeightForWidth());
    }

    // It would come back as one with nothing in it.
    void gadgetsWithoutPropertiesHaveNoForm()
    {
        const auto secret = QVariant::fromValue(Secret{7});
        QVERIFY(convertIntoValue(secret).kind_case() == google::protobuf::Value::KIND_NOT_SET);
        QVERIFY(!convertIntoVariant(value(R"({"type":"Secret"})"), QMetaType::fromType<Secret>(), secret).isValid());
    }

    void fontsKeepWhatIsNotSaid()
    {
        QFont font("Serif", 13);
        font.setItalic(true);
        const auto type = QMetaType::fromType<QFont>();
        auto changed = convertIntoVariant(value(R"({"type":"QFont","bold":true})"), type, font).value<QFont>();
        QVERIFY(changed.bold() && changed.italic());
        QCOMPARE(changed.pointSize(), 13);
        QCOMPARE(changed.family(), font.family());

        // Read, changed in one place, sent back.
        auto read = json(convertIntoValue(font)).toObject();
        QCOMPARE(read["size"].toInt(), 13);
        QCOMPARE(read["family"].toString(), font.family());
        read["bold"] = true;
        changed = convertIntoVariant(value(QJsonDocument(read).toJson()), type, font).value<QFont>();
        QVERIFY(changed.bold());
        read["bold"] = false;
        read["weight"] = 900;
        changed = convertIntoVariant(value(QJsonDocument(read).toJson()), type, font).value<QFont>();
        QCOMPARE(changed.weight(), QFont::Black);
    }

    void objectsAreATypeANameAndAnId()
    {
        QLabel label("text");
        label.setObjectName("label");
        const auto read = json(convertIntoValue(QVariant::fromValue(&label))).toObject();
        QCOMPARE(read.keys(), QStringList({"id", "name", "type"}));
        QCOMPARE(read["type"].toString(), "QLabel");
        QCOMPARE(read["name"].toString(), "label");
        QCOMPARE(searcher().getObject(ObjectId::fromString(read["id"].toString())), &label);

        // As an argument, and only where the type fits.
        const auto sent = value(QJsonDocument(read).toJson());
        QCOMPARE(convertIntoVariant(sent, QMetaType::fromType<QWidget *>()).value<QWidget *>(), &label);
        QVERIFY(!convertIntoVariant(sent, QMetaType::fromType<QSplitter *>()).isValid());
        QCOMPARE(convertIntoVariant(sent).value<QObject *>(), &label);

        QLabel *none = nullptr;
        QVERIFY(convertIntoValue(QVariant::fromValue(none)).kind_case() == google::protobuf::Value::KIND_NOT_SET);
        const auto nothing = convertIntoVariant({}, QMetaType::fromType<QWidget *>());
        QVERIFY(nothing.isValid() && !nothing.value<QWidget *>());
    }

    void aValueThatContainsItselfHasAnEnd()
    {
        QVERIFY(convertIntoValue(QVariant::fromValue(Endless{})).ByteSizeLong() < 10000);
        QVariantList list{1};
        for (int i = 0; i < 1000; ++i)
            list = {QVariant(list)};
        QVERIFY(convertIntoValue(list).ByteSizeLong() < 10000);
    }

    void whatHasNoFormIsEmpty()
    {
        QVERIFY(convertIntoValue({}).kind_case() == google::protobuf::Value::KIND_NOT_SET);
        QVERIFY(convertIntoValue(QVariant::fromValue(static_cast<void *>(this))).kind_case() == google::protobuf::Value::KIND_NOT_SET);
        QVERIFY(!convertIntoVariant(textValue("many"), QMetaType::fromType<int>()).isValid());
        QVERIFY(!convertIntoVariant(textValue("xy"), QMetaType::fromType<QChar>()).isValid());
        QVERIFY(!convertIntoVariant(value(R"([1,"many"])"), QMetaType::fromType<QList<int>>()).isValid());
    }

    void oldScriptsMaySendWhatTheyDid()
    {
        // A date was read as a QDateTime, an F type without its F.
        QCOMPARE(convertIntoVariant(value(R"({"type":"QDateTime","iso":"2024-01-02T00:00:00"})"), QMetaType::fromType<QDate>()).toDate(), QDate(2024, 1, 2));
        QCOMPARE(convertIntoVariant(value(R"({"type":"QPoint","x":1,"y":2})"), QMetaType::fromType<QPointF>()).toPointF(), QPointF(1, 2));
        QCOMPARE(convertIntoVariant(value(R"({"type":"QRect","x":1,"y":2,"width":3,"height":4})"), QMetaType::fromType<QRectF>()).toRectF(), QRectF(1, 2, 3, 4));
        QCOMPARE(convertIntoVariant(textValue("#ff0000"), QMetaType::fromType<QColor>()).value<QColor>(), QColor(Qt::red));
        QCOMPARE(convertIntoVariant(textValue("Ctrl+Q"), QMetaType::fromType<QKeySequence>()).value<QKeySequence>(), QKeySequence("Ctrl+Q"));
        QCOMPARE(convertIntoVariant(value(R"(["a","b"])"), QMetaType::fromType<QStringList>()).toStringList(), QStringList({"a", "b"}));
        QCOMPARE(convertIntoVariant(numberValue(3), QMetaType::fromType<int>()).toInt(), 3);
    }
};

QTEST_MAIN(ValueTests)
#include "value_tests.moc"
