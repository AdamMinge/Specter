/* ----------------------------------- Local -------------------------------- */
#include "specter/mark/marker.h"
#include "specter/search/id.h"
#include "specter/search/query.h"
#include "specter/search/searcher.h"
#include "specter/search/register.h"
#include "specter/search/strategy.h"
#include "specter/search/utils.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QApplication>
#include <QDateEdit>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QLineEdit>
#include <QPushButton>
#include <QThread>
#include <QVBoxLayout>
#include <QtTest>
/* -------------------------------------------------------------------------- */

using namespace specter;

namespace
{

    std::unique_ptr<Searcher> makeSearcher()
    {
        auto searcher = std::make_unique<Searcher>();
        searcher->addStrategy(std::make_unique<TypeSearch>());
        searcher->addStrategy(std::make_unique<PropertiesSearch>());
        searcher->addStrategy(std::make_unique<PathSearch>());
        searcher->addStrategy(std::make_unique<OrderIndexSearch>());
        return searcher;
    }

} // namespace

class OfAPlugin : public QWidget
{
    Q_OBJECT

public:
    using QWidget::QWidget;
};

// Without ==.
class Place
{
    Q_GADGET
    Q_PROPERTY(int row MEMBER row)
    Q_PROPERTY(bool taken MEMBER taken)
    Q_PROPERTY(QStringList names MEMBER names)
    Q_PROPERTY(QRect area MEMBER area)

public:
    int row = 3;
    bool taken = true;
    QStringList names{"a", "b"};
    QRect area{1, 2, 3, 4};
};

class Seat : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(Place place READ place)

public:
    using QWidget::QWidget;
    [[nodiscard]] Place place() const { return {}; }
};

class SearchTests : public QObject
{
    Q_OBJECT

private:
    // window -> { ok button, cancel button, line edit }
    QWidget *m_window = nullptr;
    QPushButton *m_ok = nullptr;
    QPushButton *m_cancel = nullptr;
    QLineEdit *m_edit = nullptr;

private slots:
    void init()
    {
        m_window = new QWidget;
        m_window->setObjectName("window");
        auto layout = new QVBoxLayout(m_window);
        m_ok = new QPushButton("OK", m_window);
        m_ok->setObjectName("okButton");
        m_cancel = new QPushButton("Cancel", m_window);
        m_cancel->setObjectName("cancelButton");
        m_edit = new QLineEdit(m_window);
        m_edit->setObjectName("nameEdit");
        layout->addWidget(m_ok);
        layout->addWidget(m_cancel);
        layout->addWidget(m_edit);
        m_window->show();
    }

    void cleanup()
    {
        delete m_window;
        m_window = nullptr;
    }

    /* ------------------------------ ObjectQuery ----------------------------- */
    void query_roundTrip()
    {
        const auto text = QStringLiteral(R"({"type":"QPushButton"})");
        const auto query = ObjectQuery::fromString(text);
        QCOMPARE(query.toString(), text);
        QVERIFY(ObjectQuery::fromString(query.toString()) == query);
    }

    void query_invalidJsonGivesEmptyQuery()
    {
        QVERIFY(ObjectQuery::fromString("not json") == ObjectQuery{});
        QCOMPARE(ObjectQuery{}.toString(), QStringLiteral("{}"));
    }

    void query_equality()
    {
        const auto a = ObjectQuery::fromString(R"({"type":"A"})");
        const auto b = ObjectQuery::fromString(R"({"type":"B"})");
        QVERIFY(a != b);
        QVERIFY(a == ObjectQuery::fromString(R"({"type":"A"})"));
    }

    /* ------------------------------- ObjectId ------------------------------- */
    void id_roundTrip()
    {
        auto searcher = makeSearcher();
        const auto id = searcher->getId(m_ok);
        QVERIFY(id != ObjectId{});
        QVERIFY(ObjectId::fromString(id.toString()) == id);
    }

    void id_nullObjectIsDefaultId()
    {
        auto searcher = makeSearcher();
        QVERIFY(searcher->getId(nullptr) == ObjectId{});
    }

    void id_distinctObjectsHaveDistinctIds()
    {
        auto searcher = makeSearcher();
        QVERIFY(searcher->getId(m_ok) != searcher->getId(m_cancel));
    }

    /* ------------------------------- Strategies ----------------------------- */
    void typeSearch_createsClassName()
    {
        const auto query = TypeSearch{}.createObjectQuery(m_ok);
        QCOMPARE(
            query[TypeSearch::type_query].toString(), QStringLiteral("QPushButton"));
    }

    void typeSearch_matchesRegex()
    {
        TypeSearch strategy;
        const QVariantMap query{{TypeSearch::type_query, "QPush.*"}};
        QVERIFY(strategy.matchesObjectQuery(m_ok, query));
        QVERIFY(!strategy.matchesObjectQuery(m_edit, query));
    }

    void typeSearch_invalidRegexMatchesNothing()
    {
        const QVariantMap query{{TypeSearch::type_query, "("}};
        QVERIFY(!TypeSearch{}.matchesObjectQuery(m_ok, query));
    }

    void typeSearch_missingKeyMatchesEverything()
    {
        QVERIFY(TypeSearch{}.matchesObjectQuery(m_ok, {}));
    }

    void propertiesSearch_capturesKnownProperties()
    {
        const auto query = PropertiesSearch{}.createObjectQuery(m_ok);
        const auto props = query[PropertiesSearch::properties_query].toMap();
        QCOMPARE(props["text"].toString(), QStringLiteral("OK"));
        QCOMPARE(props["objectName"].toString(), QStringLiteral("okButton"));
        QVERIFY(props.contains("enabled"));
    }

    void propertiesSearch_matchesByValue()
    {
        PropertiesSearch strategy;
        const QVariantMap props{{"text", "OK"}};
        const QVariantMap query{{PropertiesSearch::properties_query, props}};
        QVERIFY(strategy.matchesObjectQuery(m_ok, query));
        QVERIFY(!strategy.matchesObjectQuery(m_cancel, query));
    }

    void pathSearch_buildsPathFromObjectNames()
    {
        const auto query = PathSearch{}.createObjectQuery(m_ok);
        QCOMPARE(
            query[PathSearch::path_query].toString(),
            QStringLiteral("window/okButton"));
    }

    void pathSearch_unnamedObjectUsesClassName()
    {
        QPushButton unnamed(m_window);
        const auto query = PathSearch{}.createObjectQuery(&unnamed);
        QCOMPARE(
            query[PathSearch::path_query].toString(),
            QStringLiteral("window/QPushButton"));
    }

    void orderIndexSearch_isIndexInParent()
    {
        OrderIndexSearch strategy;
        const auto expected = m_window->children().indexOf(m_cancel);
        const auto query = strategy.createObjectQuery(m_cancel);
        QCOMPARE(query[OrderIndexSearch::order_index_query].toInt(), expected);
        QVERIFY(strategy.matchesObjectQuery(m_cancel, query));
        QVERIFY(!strategy.matchesObjectQuery(m_ok, query));
    }

    // Top-level windows are counted only among windows with the same objectName and
    // class, in a deterministic order (not the QSet order of topLevelWidgets()).
    void orderIndexSearch_topLevelCountsSameKindOnly()
    {
        OrderIndexSearch strategy;
        QWidget other; // different objectName: never shifts m_window's index
        other.setObjectName("aaa");
        QWidget twinB, twinA;
        twinA.setObjectName("twin");
        twinA.setWindowTitle("A");
        twinB.setObjectName("twin");
        twinB.setWindowTitle("B");
        const auto index = [&](QObject *o) {
            return strategy.createObjectQuery(o)[OrderIndexSearch::order_index_query].toInt();
        };
        QCOMPARE(index(m_window), 0);
        QCOMPARE(index(&other), 0);
        QCOMPARE(index(&twinA), 0); // same kind: ordered by window title
        QCOMPARE(index(&twinB), 1);
    }

    /* -------------------------------- Searcher ------------------------------ */
    void searcher_findsObjectByGeneratedQuery()
    {
        auto searcher = makeSearcher();
        const auto query = searcher->getQuery(m_cancel);
        QCOMPARE(searcher->getObject(query), m_cancel);
    }

    void searcher_findsObjectById()
    {
        auto searcher = makeSearcher();
        QCOMPARE(searcher->getObject(searcher->getId(m_edit)), m_edit);
    }

    void searcher_unknownIdReturnsNull()
    {
        auto searcher = makeSearcher();
        QVERIFY(!searcher->getObject(ObjectId::fromString("12345")));
    }

    void searcher_getObjectsReturnsAllMatches()
    {
        auto searcher = makeSearcher();
        const auto query = ObjectQuery::fromString(R"({"type":"QPushButton"})");
        const auto found = searcher->getObjects(query);
        QCOMPARE(found.size(), 2);
        QVERIFY(found.contains(m_ok));
        QVERIFY(found.contains(m_cancel));
    }

    void searcher_noMatchReturnsNull()
    {
        auto searcher = makeSearcher();
        const auto query = ObjectQuery::fromString(R"({"type":"NoSuchWidget"})");
        QVERIFY(!searcher->getObject(query));
        QVERIFY(searcher->getObjects(query).isEmpty());
    }

    void searcher_nullObjectGivesEmptyQuery()
    {
        auto searcher = makeSearcher();
        QVERIFY(searcher->getQuery(nullptr) == ObjectQuery{});
    }

    void searcher_getQueryUsingKindsLimitsKeys()
    {
        auto searcher = makeSearcher();
        const auto query =
            searcher->getQueryUsingKinds(m_ok, {SearchStrategy::Kind::Type});
        QCOMPARE(query.toString(), QStringLiteral(R"({"type":"QPushButton"})"));
    }

    void searcher_getQueryFilteredExcludesKinds()
    {
        auto searcher = makeSearcher();
        const auto filtered = searcher->getQueryFiltered(
            m_ok, {SearchStrategy::Kind::Properties, SearchStrategy::Kind::OrderIndex,
                   SearchStrategy::Kind::Path});
        QVERIFY(
            filtered ==
            searcher->getQueryUsingKinds(m_ok, {SearchStrategy::Kind::Type}));
    }

    void searcher_emptyQueryFindsNothing()
    {
        auto searcher = makeSearcher();
        QVERIFY(searcher->getObjects(ObjectQuery{}).isEmpty());
        QVERIFY(searcher->getObjects(ObjectQuery::fromString("{}")).isEmpty());
        // Neither does one that says nothing this server knows.
        QVERIFY(searcher->getObjects(ObjectQuery::fromString(R"({"colour": "red"})")).isEmpty());
        QVERIFY(searcher->getObjects(ObjectQuery::fromString(R"({"occurrence": 1})")).isEmpty());
        QVERIFY(Searcher().getObjects(ObjectQuery::fromString(R"({"type": "."})")).isEmpty());
    }

    void searcher_occurrencePicksOneOfTheMatches()
    {
        auto searcher = makeSearcher();
        QWidget inner(m_window);
        auto *deep = new QPushButton("deep", &inner);
        auto *last = new QPushButton("last", m_window);
        const auto all = searcher->getObjects(ObjectQuery::fromString(R"({"type": "QPushButton"})"));
        QVERIFY(all.size() >= 3);
        QVERIFY(all.indexOf(last) < all.indexOf(deep)); // parents before children, whenever they were made

        const auto nth = [&searcher](const QString &occurrence)
        {
            return searcher->getObjects(
                ObjectQuery::fromString(QString(R"({"type": "QPushButton", "occurrence": %1})").arg(occurrence)));
        };
        for (qsizetype i = 0; i < all.size(); ++i)
            QCOMPARE(nth(QString::number(i + 1)), QObjectList{all[i]});
        QVERIFY(nth(QString::number(all.size() + 1)).isEmpty());
        for (const auto *nonsense : {"0", "-1", "1.5", "\"first\"", "null", "true && false"})
            QVERIFY2(nth(nonsense).isEmpty(), nonsense);
        // The first that is asked for, not the first of all.
        QCOMPARE(searcher->getObject(ObjectQuery::fromString(R"({"type": "QPushButton", "occurrence": 2})")), all[1]);
    }

    void searcher_generatedQueriesKeepTheirForm()
    {
        auto searcher = makeSearcher();
        const auto query = QJsonDocument::fromJson(searcher->getQuery(m_ok).toString().toUtf8()).object();
        QCOMPARE(query.keys(), QStringList({"order_index", "path", "properties", "type"}));
        // The same when the place is known already.
        QCOMPARE(searcher->getQuery(m_ok, {PathSearch::getPath(m_ok), OrderIndexSearch::getOrderIndex(m_ok)}),
                 searcher->getQuery(m_ok));
    }

    void searcher_leavesOutSpectersOwnWindows()
    {
        auto searcher = makeSearcher();
        Marker marker;
        marker.start();
        for (auto *object : searcher->getObjects(ObjectQuery::fromString(R"({"type": "."})")))
            QVERIFY2(!isOwn(object), object->metaObject()->className());
        const auto windows = QApplication::topLevelWidgets();
        QVERIFY(std::any_of(windows.cbegin(), windows.cend(), [](QWidget *widget) { return isOwn(widget); }));
    }

    // The way a property is read is also the way to ask for it.
    void searcher_findsByValuesThatAreNoTexts_data()
    {
        QTest::addColumn<QByteArray>("property");
        QTest::addColumn<bool>("found");
        QTest::newRow("date") << QByteArray(R"("date": {"type": "QDate", "iso": "2024-01-02"})") << true;
        QTest::newRow("another date") << QByteArray(R"("date": {"type": "QDate", "iso": "2024-01-03"})") << false;
        QTest::newRow("enum") << QByteArray(R"("echoMode": {"type": "QLineEdit::EchoMode", "keys": "Password", "value": 2})") << true;
        QTest::newRow("enum by its key") << QByteArray(R"("echoMode": "Password")") << true;
        QTest::newRow("enum by its number") << QByteArray(R"("echoMode": 2)") << true;
        QTest::newRow("another enum") << QByteArray(R"("echoMode": "NoEcho")") << false;
        QTest::newRow("shortcut") << QByteArray(R"("shortcut": {"type": "QKeySequence", "text": "Ctrl+O"})") << true;
        QTest::newRow("another shortcut") << QByteArray(R"("shortcut": {"type": "QKeySequence", "text": "Ctrl+P"})") << false;
        QTest::newRow("rectangle") << QByteArray(R"("geometry": {"type": "QRect", "x": 5, "y": 6, "width": 70, "height": 80})") << true;
        QTest::newRow("a part of a font") << QByteArray(R"("objectName": "fat", "font": {"type": "QFont", "bold": true})") << true;
        QTest::newRow("another font") << QByteArray(R"("objectName": "fat", "font": {"type": "QFont", "bold": false})") << false;
        QTest::newRow("all of a gadget") << QByteArray(R"("place": {"type": "Place", "row": 3, "taken": true, "names": ["a", "b"],
            "area": {"type": "QRect", "x": 1, "y": 2, "width": 3, "height": 4}})") << true;
        QTest::newRow("a part of a gadget") << QByteArray(R"("place": {"row": 3})") << true;
        QTest::newRow("another number in a gadget") << QByteArray(R"("place": {"row": 4, "taken": true})") << false;
        QTest::newRow("another truth in a gadget") << QByteArray(R"("place": {"taken": false})") << false;
        QTest::newRow("another text in a gadget") << QByteArray(R"("place": {"names": ["a", "c"]})") << false;
        QTest::newRow("a longer list in a gadget") << QByteArray(R"("place": {"names": ["a", "b", "c"]})") << false;
        QTest::newRow("another struct in a gadget")
            << QByteArray(R"("place": {"area": {"type": "QRect", "x": 1, "y": 2, "width": 3, "height": 5}})") << false;
        QTest::newRow("nonsense") << QByteArray(R"("date": {"type": "QDate"})") << false;
        QTest::newRow("number for a text") << QByteArray(R"("text": 5)") << true;
    }

    void searcher_findsByValuesThatAreNoTexts()
    {
        QDateEdit date(QDate(2024, 1, 2), m_window);
        Seat seat(m_window);
        m_edit->setEchoMode(QLineEdit::Password);
        m_ok->setShortcut(QKeySequence("Ctrl+O"));
        m_cancel->setText("5");
        auto *fat = new QLabel("x", m_window);
        fat->setObjectName("fat");
        fat->setGeometry(5, 6, 70, 80);
        auto font = fat->font();
        font.setBold(true);
        fat->setFont(font);

        QFETCH(QByteArray, property);
        QFETCH(bool, found);
        const auto query = ObjectQuery::fromString(QString::fromUtf8("{\"properties\": {" + property + "}}"));
        QCOMPARE(makeSearcher()->getObjects(query).size(), found ? 1 : 0);
    }

    void searcher_saysWhyAQueryCannotWork_data()
    {
        QTest::addColumn<QString>("query");
        QTest::addColumn<QString>("problem"); // a part of it; empty: the query is fine
        // No raw strings with a bracket that stays open: moc loses its way and skips the class.
        QTest::newRow("all that there is") << R"({"type": "^QLabel$", "path": "a/b", "properties": {"text": "x"}, "order_index": 3, "occurrence": 2})" << "";
        QTest::newRow("nothing") << "{}" << "";
        QTest::newRow("no properties") << R"({"type": "QLabel", "properties": {}})" << "";
        QTest::newRow("a property that nobody has") << R"({"properties": {"txet": "x"}})" << "";
        QTest::newRow("type is no pattern") << "{\"type\": \"QPush(\"}" << "'type' is not a regular expression: ";
        QTest::newRow("path is no pattern") << "{\"path\": \"a/[b\"}" << "'path' is not a regular expression: ";
        QTest::newRow("type is no text") << R"({"type": 5})" << "'type' has to be a text.";
        QTest::newRow("path is nothing") << R"({"path": null})" << "'path' has to be a text.";
        QTest::newRow("properties are no names") << R"({"properties": "text"})" << "'properties' has to be an object";
        QTest::newRow("order_index is a text") << R"({"order_index": "third"})" << "'order_index' has to be a whole number from 0.";
        QTest::newRow("occurrence is 0") << R"({"type": "QLabel", "occurrence": 0})" << "'occurrence' has to be a whole number from 1.";
        QTest::newRow("occurrence is a text") << R"({"type": "QLabel", "occurrence": "first"})" << "'occurrence' has to be";
        QTest::newRow("another key") << R"({"type": "QLabel", "propertys": {}})"
                                     << "The query has a key that is unknown: 'propertys'. There are: occurrence, order_index, path, properties, type.";
    }

    void searcher_saysWhyAQueryCannotWork()
    {
        QFETCH(QString, query);
        QFETCH(QString, problem);
        const auto got = makeSearcher()->problemOf(ObjectQuery::fromString(query));
        QCOMPARE(got.isEmpty(), problem.isEmpty());
        QVERIFY2(got.contains(problem), qPrintable(got));
    }

    // Whatever Specter writes itself is a query that works.
    void searcher_hasNothingAgainstItsOwnQueries()
    {
        auto searcher = makeSearcher();
        for (auto *object : searcher->getObjects(ObjectQuery::fromString(R"({"type": "."})")))
            QCOMPARE(searcher->problemOf(searcher->getQuery(object)), QString());
    }

    // Qt's list of types would keep a pointer into a plugin, also when the plugin is gone.
    void searcher_doesNotTellQtOfClasses()
    {
        OfAPlugin widget(m_window);
        QVERIFY(!OfAPlugin::staticMetaObject.metaType().isRegistered());
        auto searcher = makeSearcher();
        QVERIFY(!searcher->getQuery(&widget).toString().isEmpty());
        QCOMPARE(searcher->getObjects(ObjectQuery::fromString(R"({"type": "OfAPlugin", "properties": {"text": "x"}})")).size(), 0);
        QVERIFY(!OfAPlugin::staticMetaObject.metaType().isRegistered());
    }

    /* ------------------------------- ObjectRegister ------------------------- */

    void register_findsWhatItHasNumbered()
    {
        ObjectRegister objects;
        QObject one, two;
        QVERIFY(objects.find(&one).isNull()); // nobody has asked for it
        const auto id = objects.idOf(&one);
        QVERIFY(!id.isNull());
        QCOMPARE(objects.idOf(&one), id);
        QCOMPARE(objects.find(&one), id);
        QVERIFY(objects.idOf(&two) != id);
        QCOMPARE(objects.objectOf(id), &one);
        QCOMPARE(objects.objectOf(ObjectId::fromString(id.toString())), &one);
        QVERIFY(objects.idOf(nullptr).isNull());
        QVERIFY(!objects.objectOf(ObjectId()));
        QVERIFY(id.number() < (1ULL << 53)); // a double can hold it
    }

    void register_neverUsesANumberTwice()
    {
        ObjectRegister objects;
        alignas(QObject) unsigned char place[sizeof(QObject)];
        QSet<qulonglong> numbers;
        ObjectId before;
        for (int i = 0; i < 10000; ++i) // also past the point where it forgets those that are gone
        {
            auto *object = new (place) QObject; // always at the same address
            QVERIFY(objects.find(object).isNull());
            QVERIFY(!objects.objectOf(before));
            before = objects.idOf(object);
            QCOMPARE(objects.objectOf(before), object);
            QVERIFY(!numbers.contains(before.number()));
            numbers.insert(before.number());
            object->~QObject();
            QVERIFY(!objects.objectOf(before));
        }
        QVERIFY(objects.size() < 5000);
    }

    void register_refusesObjectsOfOtherThreads()
    {
        ObjectRegister objects;
        QThread thread;
        QObject elsewhere;
        elsewhere.moveToThread(&thread);
        QVERIFY(objects.idOf(&elsewhere).isNull());
    }
};

int main(int argc, char **argv)
{
    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM"))
        qputenv("QT_QPA_PLATFORM", "offscreen");
    QApplication app(argc, argv);
    SearchTests tests;
    return QTest::qExec(&tests, argc, argv);
}

#include "search_tests.moc"
