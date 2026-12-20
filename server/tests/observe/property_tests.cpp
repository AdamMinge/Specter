/* ----------------------------------- Local -------------------------------- */
#include "specter/observe/property/observer.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QLabel>
#include <QTextEdit>
#include <QThread>
#include <QTimer>
#include <QtTest>
/* -------------------------------------------------------------------------- */

using namespace specter;

// An object with a property that takes long to read, like a large document as HTML.
class Document : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString html READ html)

public:
    int reads = 0;

    [[nodiscard]] QString html()
    {
        ++reads;
        QThread::msleep(60);
        return "text";
    }
};

class Measure : public QObject
{
    Q_OBJECT
    Q_PROPERTY(double ratio MEMBER ratio)
    Q_PROPERTY(float part MEMBER part)

public:
    double ratio = qQNaN();
    float part = float(qQNaN());
};

class PropertyTests : public QObject
{
    Q_OBJECT

    // The texts of a label that were told, as they come.
    static void listen(PropertyObserver &observer, QStringList &texts)
    {
        QObject::connect(&observer, &PropertyObserver::actionReported, [&texts](const PropertyObservedAction &action) {
            const auto *updated = action.getIf<PropertyObservedAction::PropertyUpdated>();
            if (updated && updated->property == "text")
                texts << updated->new_value.toString();
        });
    }

private Q_SLOTS:
    void changesAreTold()
    {
        QLabel label("a");
        QStringList texts;
        PropertyObserver observer(&label);
        listen(observer, texts);
        observer.start();
        label.setText("b");
        QTRY_COMPARE(texts, QStringList{"b"});
        observer.stop();
        label.setText("c");
        QTest::qWait(700);
        QCOMPARE(texts, QStringList{"b"});
    }

    void aPauseLosesNothing()
    {
        QLabel label("a");
        QStringList texts;
        PropertyObserver observer(&label);
        listen(observer, texts);
        observer.start();
        observer.pause();
        label.show(); // an event must not end the pause
        label.setText("b");
        QTest::qWait(700);
        QCOMPARE(texts, QStringList());
        label.setText("c");
        observer.resume();
        QTRY_COMPARE(texts, QStringList{"c"});
    }

    // NaN is not equal to itself.
    void notANumberIsNoChange()
    {
        Measure measure;
        int told = 0;
        PropertyObserver observer(&measure);
        connect(&observer, &PropertyObserver::actionReported, [&told] { ++told; });
        observer.start();
        QTest::qWait(700);
        QCOMPARE(told, 0);
        measure.ratio = 1;
        QTRY_COMPARE(told, 1);
        measure.ratio = qQNaN();
        QTRY_COMPARE(told, 2);
    }

    // Its text as HTML and Markdown takes a third of a second for two megabytes.
    void aLargeDocumentIsReadAsPlainTextOnly()
    {
        QTextEdit document;
        document.setPlainText(QString(200'000, 'x'));
        QStringList told;
        PropertyObserver observer(&document);
        connect(&observer, &PropertyObserver::actionReported, [&told](const PropertyObservedAction &action) {
            if (const auto *updated = action.getIf<PropertyObservedAction::PropertyUpdated>())
                told << updated->property;
            if (const auto *added = action.getIf<PropertyObservedAction::PropertyAdded>())
                told << "+" + added->property;
        });
        observer.start();
        document.setPlainText(QString(200'000, 'y'));
        QTRY_COMPARE(told, QStringList{"plainText"});
        told.clear();
        document.setPlainText("short");
        QTRY_VERIFY(!told.isEmpty());
        QVERIFY(told.contains("+html") && told.contains("+markdown") && told.contains("plainText"));
    }

    // Reading happens on the application's own thread, which has other things to do.
    void whatTakesLongIsReadLessOften()
    {
        Document document;
        PropertyObserver observer(&document);
        observer.start();
        document.reads = 0;
        QTimer events; // each of them asks for a look soon
        QObject::connect(&events, &QTimer::timeout, &document,
                         [&document] { QCoreApplication::postEvent(&document, new QEvent(QEvent::User)); });
        events.start(10);
        QTest::qWait(1500);
        QVERIFY2(document.reads >= 1 && document.reads <= 3, qPrintable(QString::number(document.reads)));
    }
};

QTEST_MAIN(PropertyTests)
#include "property_tests.moc"
