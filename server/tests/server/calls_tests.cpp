/* ----------------------------------- Local -------------------------------- */
#include "server/fixture.h"

#include "specter/log/log.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QApplication>
#include <QComboBox>
#include <QLabel>
#include <QLineEdit>
#include <QListWidget>
#include <QMainWindow>
#include <QMenuBar>
#include <QPainter>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QSlider>
#include <QTableView>
#include <QTemporaryDir>
#include <QTextEdit>
#include <QToolBar>
/* -------------------------------------------------------------------------- */

using namespace server_fixture;
using Objects = proto::ObjectService::Stub;
using Pictures = proto::PreviewerService::Stub;
using App = proto::ApplicationService::Stub;

Q_LOGGING_CATEGORY(lcTheirs, "their.part") // a part of the application

// A result that cannot be made without a value: there is no place to put it.
struct NoDefault
{
    explicit NoDefault(int) {}
    NoDefault(const NoDefault &) = default;
    NoDefault(NoDefault &&) = default;
    NoDefault &operator=(const NoDefault &) { return ++assigned, *this; }
    NoDefault &operator=(NoDefault &&) { return ++assigned, *this; }
    static inline int assigned = 0;
};

class Subject : public QLabel
{
    Q_OBJECT
    Q_PROPERTY(QVariant free MEMBER free)

public:
    using QLabel::QLabel;

    Q_INVOKABLE int add(int a, int b) { return a + b; }
    Q_INVOKABLE QString join(const QString &a, const QStringList &b) { return a + b.join(","); }
    Q_INVOKABLE QObject *self() { return this; }
    Q_INVOKABLE QVariant anything(const QVariant &value) { return value; }
    Q_INVOKABLE void nothing() { ++calls; }
    Q_INVOKABLE NoDefault odd() { return ++calls, NoDefault(1); }
    Q_INVOKABLE int upTo(int a, int b = 0, int c = 0) { return a + b + c; }
    Q_INVOKABLE QString which(int) { return "int"; }
    Q_INVOKABLE QString which(double) { return "double"; }
    Q_INVOKABLE QString which(const QString &) { return "text"; }
    Q_INVOKABLE QString which(bool) { return "bool"; }
    Q_INVOKABLE QString which(const QVariantMap &) { return "map"; }
    Q_INVOKABLE Qt::Alignment turned(Qt::Alignment value) { return value ^ Qt::AlignHorizontal_Mask; }
    Q_INVOKABLE int lengthOf(QLabel *label) { return label ? int(label->text().size()) : -1; }
    int calls = 0;
    QVariant free;
};

// Counts how often it is painted.
class Canvas : public QWidget
{
    Q_OBJECT

public:
    using QWidget::QWidget;
    QColor color = Qt::blue;
    int paints = 0;

protected:
    void paintEvent(QPaintEvent *) override
    {
        ++paints;
        QPainter(this).fillRect(rect(), color);
    }
};

// 256 rows at a time, as QSqlTableModel gives those of a data base that does not say how many there are.
class LikeADataBase : public QAbstractTableModel
{
public:
    int rowCount(const QModelIndex &parent = {}) const override { return parent.isValid() ? 0 : m_loaded; }
    int columnCount(const QModelIndex &parent = {}) const override { return parent.isValid() ? 0 : 1; }
    QVariant data(const QModelIndex &index, int role) const override
    {
        return role == Qt::DisplayRole ? QVariant(index.row()) : QVariant{};
    }
    bool canFetchMore(const QModelIndex &) const override { return m_loaded < 2500; }
    void fetchMore(const QModelIndex &) override
    {
        const int now = qMin(2500, m_loaded + 256);
        beginInsertRows({}, m_loaded, now - 1);
        m_loaded = now;
        endInsertRows();
    }

private:
    int m_loaded = 256;
};

class CallsTests : public QObject
{
    Q_OBJECT

    Result<proto::MethodResult> callMethod(const QObject *object, const char *name, std::vector<google::protobuf::Value> arguments = {})
    {
        proto::MethodCall request;
        *request.mutable_object_id() = idOf(object);
        request.set_method_name(name);
        for (auto &argument : arguments)
            *request.add_arguments() = std::move(argument);
        return call(*app->client->objects, &Objects::CallMethod, request);
    }

    Result<proto::Property> getProperty(const QObject *object, const char *name)
    {
        proto::PropertyRequest request;
        *request.mutable_object_id() = idOf(object);
        request.set_property_name(name);
        return call(*app->client->objects, &Objects::GetProperty, request);
    }

    grpc::Status setProperty(const QObject *object, const char *name, google::protobuf::Value value)
    {
        proto::PropertyUpdate request;
        *request.mutable_object_id() = idOf(object);
        request.set_property_name(name);
        *request.mutable_value() = std::move(value);
        return call(*app->client->objects, &Objects::UpdateProperty, request).status;
    }

    static google::protobuf::Value field(const char *name, google::protobuf::Value value)
    {
        google::protobuf::Value out;
        (*out.mutable_struct_value()->mutable_fields())[name] = std::move(value);
        return out;
    }

private Q_SLOTS:
    void init()
    {
        // As in an application: the log comes first, and goes with the server.
        QVERIFY(specter::log::init({specter::log::Level::Info, folder.filePath("log")}));
        window = std::make_unique<QMainWindow>();
        window->setObjectName("window");
        window->setGeometry(40, 50, 400, 300);
        subject = new Subject("hello", window.get());
        subject->setObjectName("subject");
        subject->setGeometry(10, 80, 100, 20);
        canvas = new Canvas(window.get());
        canvas->setGeometry(150, 80, 100, 60);
        window->show();
        QVERIFY(QTest::qWaitForWindowExposed(window.get()));
        app = std::make_unique<Running>();
    }

    void cleanup()
    {
        app.reset();
        window.reset();
    }

    /* -------------------------------- Application --------------------------- */

    void getInfo()
    {
        const auto info = call(*app->client->application, &App::GetInfo, Empty{});
        QVERIFY2(info.status.ok(), textOf(info.status));
        QVERIFY(!info.message.version().empty());
        QCOMPARE(QString::fromStdString(info.message.qt_version()), QString(qVersion()));
        QCOMPARE(info.message.pid(), QCoreApplication::applicationPid());
        QCOMPARE(QString::fromStdString(info.message.application()), QCoreApplication::applicationName());
        QStringList capabilities;
        for (const auto &capability : info.message.capabilities())
            capabilities << QString::fromStdString(capability);
        for (const auto *capability : {"items", "method-results", "grab", "object-at", "bounds", "get-property", "occurrence", "quit", "messages",
                                       "item-text", "drag-drop", "real-input"})
            QVERIFY2(capabilities.contains(capability), capability);
    }

    void listenMessages()
    {
        Listener<proto::AppMessage> messages(*app->client->application, &App::ListenMessages, Empty{});
        QTRY_VERIFY(messages.isOpen());
        QTest::qWait(50);
        qDebug("not this");
        QTest::ignoreMessage(QtWarningMsg, "something is odd");
        qWarning("something is odd");
        QTest::ignoreMessage(QtCriticalMsg, "something is broken");
        std::thread([] { qCCritical(lcTheirs, "something is broken"); }).join();
        // Specter's own are no business of the application.
        QTest::ignoreMessage(QtWarningMsg, "ours");
        qCWarning(specter::log::lcServer, "ours");
        QTRY_COMPARE(messages.count(), size_t(2));
        const auto got = messages.messages();
        QCOMPARE(got[0].level(), proto::AppMessage::WARNING);
        QCOMPARE(got[0].text(), std::string("something is odd"));
        QCOMPARE(got[0].category(), std::string("default"));
        QVERIFY(qAbs(got[0].t_ms() - QDateTime::currentMSecsSinceEpoch()) < 10000);
        QCOMPARE(got[1].level(), proto::AppMessage::CRITICAL);
        QCOMPARE(got[1].category(), std::string("their.part"));
    }

    void listenMessages_tooManyAreCounted()
    {
        grpc::ClientContext context;
        auto reader = app->client->application->ListenMessages(&context, Empty{});
        reader->WaitForInitialMetadata();
        QTest::qWait(100);
        const std::string text(3000, 'x');
        for (int i = 0; i < 5000; ++i)
        {
            QTest::ignoreMessage(QtWarningMsg, text.c_str());
            qWarning("%s", text.c_str());
        }
        auto reading = std::async(std::launch::async, [&] {
            int came = 0, left_out = 0, notices = 0;
            proto::AppMessage message;
            while (reader->Read(&message) && message.text() != "last")
            {
                if (message.category() == "specter")
                    ++notices, left_out += QString::fromStdString(message.text()).section(' ', 0, 0).toInt();
                else
                    ++came;
            }
            return std::array{came, left_out, notices};
        });
        QTest::qWait(300);
        QTest::ignoreMessage(QtWarningMsg, "last");
        qWarning("last");
        const auto [came, left_out, notices] = resultOf(reading);
        QCOMPARE(came + left_out, 5000); // nothing is lost without a word
        QVERIFY(came >= 1000 && left_out > 0);
        QVERIFY2(notices >= 1 && notices <= 5, QByteArray::number(notices));
        context.TryCancel();
        reader->Finish();
    }

    /* ---------------------------------- Queries ----------------------------- */

    void find()
    {
        proto::ObjectSearchQuery query;
        query.set_query(R"({"type": "Subject"})");
        const auto found = call(*app->client->objects, &Objects::Find, query);
        QCOMPARE(found.message.ids_size(), 1);
        QCOMPARE(found.message.ids(0).id(), idOf(subject).id());

        query.set_query("{}");
        const auto nothing = call(*app->client->objects, &Objects::Find, query);
        QVERIFY(nothing.status.ok());
        QCOMPARE(nothing.message.ids_size(), 0);

        query.set_query("{\"type\": ");
        QCOMPARE(call(*app->client->objects, &Objects::Find, query).status.error_code(), grpc::StatusCode::INVALID_ARGUMENT);
        // It would find nothing for ever, and a check that something is missing would always be content.
        query.set_query(R"({"type": "Subject", "propertys": {"text": "x"}})");
        const auto refused = call(*app->client->objects, &Objects::Find, query).status;
        QCOMPARE(refused.error_code(), grpc::StatusCode::INVALID_ARGUMENT);
        QVERIFY2(refused.error_message().find("'propertys'") != std::string::npos, textOf(refused));
    }

    void anObjectThatIsGone()
    {
        const auto id = idOf(subject);
        delete subject;
        const auto answer = call(*app->client->objects, &Objects::GetObjectQuery, id);
        QCOMPARE(answer.status.error_code(), grpc::StatusCode::INVALID_ARGUMENT);
        QCOMPARE(answer.status.error_message(), std::string("There is not object for passed id")); // the client knows it
        proto::ObjectId none;
        QCOMPARE(call(*app->client->objects, &Objects::GetObjectQuery, none).status.error_code(), grpc::StatusCode::INVALID_ARGUMENT);
    }

    void getParentAndChildren()
    {
        QCOMPARE(call(*app->client->objects, &Objects::GetParent, idOf(subject)).message.id(), idOf(window.get()).id());
        QCOMPARE(call(*app->client->objects, &Objects::GetParent, idOf(window.get())).message.id(), std::string("0"));
        const auto children = call(*app->client->objects, &Objects::GetChildren, idOf(window.get()));
        QCOMPARE(children.message.ids_size(), int(window->children().size()));
    }

    /* ---------------------------------- Methods ----------------------------- */

    void callMethod_givesItsResult()
    {
        auto answer = callMethod(subject, "add", {numberValue(2), numberValue(3)});
        QVERIFY2(answer.status.ok(), textOf(answer.status));
        QVERIFY(answer.message.finished());
        QCOMPARE(answer.message.value().number_value(), 5.0);

        google::protobuf::Value list;
        *list.mutable_list_value()->add_values() = textValue("b");
        *list.mutable_list_value()->add_values() = textValue("c");
        QCOMPARE(callMethod(subject, "join", {textValue("a"), list}).message.value().string_value(), std::string("ab,c"));

        answer = callMethod(subject, "self");
        QCOMPARE(answer.message.value().struct_value().fields().at("id").string_value(), idOf(subject).id());
        QCOMPARE(callMethod(subject, "lengthOf", {answer.message.value()}).message.value().number_value(), 5.0);
        QCOMPARE(callMethod(subject, "lengthOf", {{}}).message.value().number_value(), -1.0);

        QCOMPARE(callMethod(subject, "anything", {textValue("x")}).message.value().string_value(), std::string("x"));
        answer = callMethod(subject, "turned", {textValue("AlignTop")});
        QCOMPARE(answer.message.value().struct_value().fields().at("type").string_value(), std::string("Qt::Alignment"));

        answer = callMethod(subject, "nothing");
        QVERIFY(answer.message.finished());
        QCOMPARE(answer.message.value().kind_case(), google::protobuf::Value::KIND_NOT_SET);
        QCOMPARE(subject->calls, 1); // it has run by now
        QVERIFY(callMethod(subject, "setText", {textValue("new")}).status.ok()); // a slot of Qt
        QCOMPARE(subject->text(), "new");
    }

    void callMethod_whoseResultHasNoPlace()
    {
        const auto answer = callMethod(subject, "odd");
        QVERIFY2(answer.status.ok(), textOf(answer.status));
        QVERIFY(answer.message.finished());
        QCOMPARE(answer.message.value().kind_case(), google::protobuf::Value::KIND_NOT_SET);
        QCOMPARE(subject->calls, 1);
        QCOMPARE(NoDefault::assigned, 0); // it would have been written somewhere
    }

    void callMethod_wrongNumberOfArguments()
    {
        QCOMPARE(callMethod(subject, "add", {numberValue(1)}).status.error_message(),
                 std::string("Method 'add' takes 2 arguments, not 1."));
        QCOMPARE(callMethod(subject, "lengthOf", {numberValue(1), numberValue(2)}).status.error_message(),
                 std::string("Method 'lengthOf' takes 1 argument, not 2."));
        QCOMPARE(callMethod(subject, "nothing", {numberValue(1)}).status.error_message(),
                 std::string("Method 'nothing' takes no arguments, not 1."));
        QCOMPARE(callMethod(subject, "upTo").status.error_message(),
                 std::string("Method 'upTo' takes 1, 2 or 3 arguments, not 0."));
        QCOMPARE(callMethod(subject, "fly", {numberValue(1)}).status.error_message(), std::string("Method 'fly' is unknown."));
    }

    // As the text of a log view, which is a step of a recording as soon as somebody types a letter into it.
    void perform_takesALongText()
    {
        QPlainTextEdit log(window.get());
        log.show();
        QVERIFY(QTest::qWaitForWindowExposed(&log));
        std::string text;
        while (text.size() < 6 * 1024 * 1024)
            text += "12:00:00 a line of a log as it is written all day long\n";
        proto::RecorderPerformRequest request;
        *request.mutable_object_id() = idOf(&log);
        request.set_action("setText");
        (*request.mutable_args())["text"] = textValue(text);
        const auto answer = call(*app->client->recorder, &proto::RecorderService::Stub::Perform, request, 20000);
        QVERIFY2(answer.status.ok(), textOf(answer.status));
        QCOMPARE(answer.message.error(), std::string());
        QCOMPARE(log.toPlainText().size(), qsizetype(text.size()));
    }

    void callMethod_choosesTheOneThatFits()
    {
        google::protobuf::Value truth;
        truth.set_bool_value(true);
        QCOMPARE(callMethod(subject, "which", {numberValue(1)}).message.value().string_value(), std::string("int"));
        QCOMPARE(callMethod(subject, "which", {numberValue(1.5)}).message.value().string_value(), std::string("double"));
        QCOMPARE(callMethod(subject, "which", {textValue("1")}).message.value().string_value(), std::string("text"));
        QCOMPARE(callMethod(subject, "which", {truth}).message.value().string_value(), std::string("bool"));
        QCOMPARE(callMethod(subject, "which", {field("a", numberValue(1))}).message.value().string_value(), std::string("map"));
    }

    void callMethod_saysWhatIsWrong()
    {
        for (const auto &[name, arguments] : std::vector<std::pair<const char *, std::vector<google::protobuf::Value>>>{
                 {"fly", {}}, {"add", {}}, {"add", {textValue("x"), numberValue(1)}}, {"linkActivated", {textValue("x")}}})
        {
            const auto answer = callMethod(subject, name, arguments);
            QCOMPARE(answer.status.error_code(), grpc::StatusCode::INVALID_ARGUMENT);
            QVERIFY2(answer.status.error_message().find("ethod") != std::string::npos, textOf(answer.status));
        }
    }

    void callMethod_thatDeletesTheObject()
    {
        const auto answer = callMethod(subject, "deleteLater");
        QVERIFY2(answer.status.ok(), textOf(answer.status));
        QTRY_COMPARE(window->findChild<Subject *>(), nullptr);
    }

    void getMethods()
    {
        const auto methods = call(*app->client->objects, &Objects::GetMethods, idOf(subject));
        bool found = false;
        for (const auto &method : methods.message.methods())
        {
            QVERIFY(method.method_name() != "linkActivated"); // a signal
            if (method.method_name() == "add")
            {
                found = true;
                QCOMPARE(method.parameters_size(), 2);
                QCOMPARE(method.parameters(0).parameter_name(), std::string("a"));
                QCOMPARE(method.parameters(0).default_value().number_value(), 0.0);
            }
        }
        QVERIFY(found);
    }

    /* --------------------------------- Properties --------------------------- */

    void getProperty()
    {
        auto answer = getProperty(subject, "text");
        QVERIFY2(answer.status.ok(), textOf(answer.status));
        QCOMPARE(answer.message.value().string_value(), std::string("hello"));
        QVERIFY(!answer.message.read_only());
        QVERIFY(getProperty(subject, "visible").message.value().bool_value());
        QVERIFY(getProperty(subject, "width").message.read_only());

        subject->setProperty("their_own", 5);
        QCOMPARE(getProperty(subject, "their_own").message.value().number_value(), 5.0);

        answer = getProperty(subject, "txet");
        QCOMPARE(answer.status.error_code(), grpc::StatusCode::NOT_FOUND);
        QCOMPARE(answer.status.error_message(), std::string("Property 'txet' was not found."));
    }

    void setProperty()
    {
        QVERIFY(setProperty(subject, "text", textValue("x")).ok());
        QCOMPARE(subject->text(), "x");
        // What is read can be written: enums and fonts too.
        QVERIFY(setProperty(subject, "alignment", textValue("AlignRight|AlignBottom")).ok());
        QCOMPARE(subject->alignment(), Qt::AlignRight | Qt::AlignBottom);
        QVERIFY(setProperty(subject, "alignment", getProperty(subject, "alignment").message.value()).ok());
        QCOMPARE(subject->alignment(), Qt::AlignRight | Qt::AlignBottom);
        const auto family = subject->font().family();
        QVERIFY(setProperty(subject, "font", field("bold", [] { google::protobuf::Value v; v.set_bool_value(true); return v; }())).ok());
        QVERIFY(subject->font().bold());
        QCOMPARE(subject->font().family(), family);
        subject->setProperty("their_own", 5);
        QVERIFY(setProperty(subject, "their_own", numberValue(6)).ok());
        QCOMPARE(subject->property("their_own").toInt(), 6);

        QCOMPARE(setProperty(subject, "txet", textValue("x")).error_message(), std::string("Property 'txet' type is unknown."));
        QCOMPARE(setProperty(subject, "minimumWidth", textValue("x")).error_message(), std::string("Property 'minimumWidth' value is incorrect."));
        QVERIFY(setProperty(subject, "width", numberValue(1)).error_message().find("not writable") != std::string::npos);
    }

    // A property of the type QVariant takes anything, whatever is in it now.
    void setProperty_thatHasNoTypeOfItsOwn()
    {
        QVERIFY(setProperty(subject, "free", textValue("x")).ok());
        QCOMPARE(subject->free, QVariant("x"));
        subject->free = 5;
        QVERIFY(setProperty(subject, "free", numberValue(6)).ok());
        QCOMPARE(subject->free.metaType(), QMetaType::fromType<int>()); // it stays what it is as long as that fits
        QCOMPARE(subject->free.toInt(), 6);
        QVERIFY(setProperty(subject, "free", textValue("six")).ok());
        QCOMPARE(subject->free, QVariant("six"));
        QVERIFY(setProperty(subject, "free", {}).ok());
        QVERIFY(!subject->free.isValid());
    }

    void setProperty_keepsWhatWasRead()
    {
        subject->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Minimum);
        QPalette palette;
        palette.setColor(QPalette::Window, Qt::red);
        subject->setPalette(palette);
        for (const auto *name : {"sizePolicy", "palette", "font", "cursor", "geometry"})
        {
            const auto before = subject->property(name);
            const auto read = getProperty(subject, name).message.value();
            if (read.kind_case() != google::protobuf::Value::KIND_NOT_SET)
                QVERIFY2(setProperty(subject, name, read).ok(), name);
            QVERIFY2(before.toString() == subject->property(name).toString() && before == subject->property(name), name);
        }
    }

    // As HTML and as Markdown it takes long to write down, and the application stands still meanwhile.
    void getProperties_ofALargeDocument()
    {
        QTextEdit document;
        document.setPlainText("short");
        const auto has = [&](const std::string &name) {
            const auto properties = call(*app->client->objects, &Objects::GetProperties, idOf(&document)).message.properties();
            return std::any_of(properties.begin(), properties.end(),
                               [&](const auto &property) { return property.property_name() == name; });
        };
        QVERIFY(has("plainText") && has("html") && has("markdown"));
        document.setPlainText(QString(200'000, 'x'));
        QVERIFY(has("plainText") && !has("html") && !has("markdown"));
        QCOMPARE(getProperty(&document, "html").status.error_code(), grpc::StatusCode::OK); // who asks for it gets it
    }

    void getProperties()
    {
        const auto properties = call(*app->client->objects, &Objects::GetProperties, idOf(subject));
        std::map<std::string, proto::Property> by_name;
        for (const auto &property : properties.message.properties())
            by_name[property.property_name()] = property;
        QCOMPARE(by_name.at("text").value().string_value(), std::string("hello"));
        QCOMPARE(by_name.at("geometry").value().struct_value().fields().at("type").string_value(), std::string("QRect"));
        QVERIFY(by_name.at("width").read_only());
    }

    void listenPropertyChanges()
    {
        QSlider slider(window.get());
        slider.show();
        Listener<proto::PropertyChange> changes(*app->client->objects, &Objects::ListenPropertiesChanges, idOf(&slider));
        QTRY_VERIFY(changes.isOpen());
        QTest::qWait(700);
        QCOMPARE(changes.count(), size_t(0)); // a look that finds nothing new tells nothing
        slider.setValue(7);
        const auto value = [&] {
            for (const auto &change : changes.messages())
                if (change.has_updated() && change.updated().property_name() == "value")
                    return change.updated().new_value().number_value();
            return -1.0;
        };
        QTRY_COMPARE_WITH_TIMEOUT(value(), 7.0, 400);
    }

    /* ----------------------------------- Items ------------------------------ */

    void items()
    {
        auto *list = new QListWidget(window.get());
        list->addItems({"Apple", "Pear", "Pear"});
        list->show();

        proto::ItemsRequest request;
        *request.mutable_object_id() = idOf(list);
        const auto page = call(*app->client->objects, &Objects::GetItems, request);
        QVERIFY2(page.status.ok(), textOf(page.status));
        QCOMPARE(page.message.row_count(), 3);
        QCOMPARE(page.message.items(1).text(), std::string("Pear"));
        QVERIFY(page.message.items(0).has_bounds());

        proto::ItemRequest one;
        *one.mutable_object_id() = idOf(list);
        one.set_path("Apple");
        const auto apple = call(*app->client->objects, &Objects::FindItem, one);
        QVERIFY2(apple.status.ok(), textOf(apple.status));
        QCOMPARE(apple.message.row(), 0);
        one.set_path("Plum");
        QCOMPARE(call(*app->client->objects, &Objects::FindItem, one).status.error_code(), grpc::StatusCode::NOT_FOUND);
        one.set_path("Pear");
        QCOMPARE(call(*app->client->objects, &Objects::FindItem, one).status.error_code(), grpc::StatusCode::FAILED_PRECONDITION);
        *one.mutable_object_id() = idOf(subject);
        QCOMPARE(call(*app->client->objects, &Objects::FindItem, one).status.error_code(), grpc::StatusCode::INVALID_ARGUMENT);
    }

    // As clients read a whole table: page after page, while there are rows behind the last one.
    void items_ofAModelThatLoadsBitByBit()
    {
        LikeADataBase model;
        auto *table = new QTableView(window.get());
        table->setModel(&model);
        table->show();
        proto::ItemsRequest request;
        *request.mutable_object_id() = idOf(table);
        int read = 0;
        for (int pages = 1;; ++pages)
        {
            request.set_first_row(read);
            const auto page = call(*app->client->objects, &Objects::GetItems, request);
            QVERIFY2(page.status.ok(), textOf(page.status));
            read += page.message.items_size();
            if (read >= page.message.row_count())
            {
                QVERIFY(!page.message.more());
                QCOMPARE(pages, 3);
                break;
            }
            QVERIFY(page.message.more());
        }
        QCOMPARE(read, 2500);
    }

    /* ---------------------------------- Places ------------------------------ */

    void objectAtAndBounds()
    {
        const auto bounds = call(*app->client->objects, &Objects::GetBounds, idOf(subject));
        QVERIFY(bounds.message.visible());
        const auto origin = subject->mapToGlobal(QPoint(0, 0));
        QCOMPARE(QRect(bounds.message.rect().x(), bounds.message.rect().y(), bounds.message.rect().width(), bounds.message.rect().height()),
                 QRect(origin, subject->size()));

        proto::Offset point;
        point.set_x(origin.x() + 5);
        point.set_y(origin.y() + 5);
        QCOMPARE(call(*app->client->objects, &Objects::ObjectAt, point).message.id(), idOf(subject).id());
        // The marker's own windows are in the way, but nobody means them.
        QVERIFY(call(*app->client->marker, &proto::MarkerService::Stub::Start, Empty{}).status.ok());
        QTest::mouseMove(subject, QPoint(5, 5));
        QTest::qWait(50);
        QCOMPARE(call(*app->client->objects, &Objects::ObjectAt, point).message.id(), idOf(subject).id());
        point.set_x(-5000);
        QCOMPARE(call(*app->client->objects, &Objects::ObjectAt, point).message.id(), std::string());

        subject->hide();
        QVERIFY(!call(*app->client->objects, &Objects::GetBounds, idOf(subject)).message.visible());
        QObject thing(window.get());
        const auto no_widget = call(*app->client->objects, &Objects::GetBounds, idOf(&thing));
        QCOMPARE(no_widget.status.error_message(), std::string("There is not widget for passed id"));
    }

    void boundsOfAnAction()
    {
        auto *bar = window->addToolBar("tools");
        auto *action = bar->addAction("go");
        QTest::qWait(50);
        auto bounds = call(*app->client->objects, &Objects::GetBounds, idOf(action));
        QVERIFY(bounds.message.visible());
        QVERIFY(bounds.message.rect().width() > 0);
        auto *hidden = window->menuBar()->addMenu("File")->addAction("Open");
        bounds = call(*app->client->objects, &Objects::GetBounds, idOf(hidden));
        QVERIFY(bounds.status.ok() && !bounds.message.visible());
    }

    /* --------------------------------- Pictures ----------------------------- */

    void grab()
    {
        proto::GrabRequest request;
        *request.mutable_object_id() = idOf(canvas);
        auto picture = call(*app->client->pictures, &Pictures::Grab, request);
        QVERIFY2(picture.status.ok(), textOf(picture.status));
        auto image = QImage::fromData(QByteArray::fromStdString(picture.message.image()), "PNG");
        QCOMPARE(image.size(), canvas->size() * picture.message.scale());
        QCOMPARE(image.pixelColor(5, 5), QColor(Qt::blue));

        request.mutable_part()->set_x(90);
        request.mutable_part()->set_y(10);
        request.mutable_part()->set_width(50); // only 10 of them are inside
        request.mutable_part()->set_height(20);
        picture = call(*app->client->pictures, &Pictures::Grab, request);
        image = QImage::fromData(QByteArray::fromStdString(picture.message.image()), "PNG");
        QCOMPARE(image.size(), QSize(10, 20) * picture.message.scale());

        request.mutable_part()->set_x(1000);
        picture = call(*app->client->pictures, &Pictures::Grab, request);
        QVERIFY(picture.status.ok() && picture.message.image().empty() && picture.message.scale() > 0);
        request.clear_part();
        canvas->hide();
        QVERIFY(call(*app->client->pictures, &Pictures::Grab, request).message.image().empty());
        QObject thing(window.get());
        *request.mutable_object_id() = idOf(&thing);
        QCOMPARE(call(*app->client->pictures, &Pictures::Grab, request).status.error_code(), grpc::StatusCode::INVALID_ARGUMENT);
    }

    void preview_onlyWhenSomethingWasPainted()
    {
        Listener<proto::PreviewImage> preview(*app->client->pictures, &Pictures::ListenPreview, idOf(canvas));
        QTRY_COMPARE(preview.count(), size_t(1));
        QVERIFY(!preview.messages()[0].image().empty());
        const int paints = canvas->paints;
        QTest::qWait(600);
        QCOMPARE(canvas->paints, paints); // nobody has taken a picture
        canvas->update();
        QTest::qWait(300);
        QCOMPARE(preview.count(), size_t(1)); // painted, but it looks the same

        canvas->color = Qt::red;
        canvas->update();
        QTRY_COMPARE(preview.count(), size_t(2));
        canvas->hide();
        QTRY_COMPARE(preview.count(), size_t(3));
        QVERIFY(preview.messages()[2].image().empty());
        canvas->show();
        QTRY_COMPARE(preview.count(), size_t(4));
        delete canvas;
        QTRY_COMPARE(preview.count(), size_t(5));
        QVERIFY(preview.messages()[4].image().empty());
    }

    void preview_ofWhatIsNoWidget()
    {
        QObject thing(window.get());
        Listener<proto::PreviewImage> preview(*app->client->pictures, &Pictures::ListenPreview, idOf(&thing));
        QTRY_COMPARE(preview.count(), size_t(1));
        QVERIFY(preview.messages()[0].image().empty());
        QVERIFY(!preview.isOver());
    }

    /* ----------------------------------- Input ------------------------------ */

    // The place of these calls is on the screen, and the window does not lie in its corner.
    void mouse_atAPointOfTheScreen()
    {
        using Mouse = proto::MouseService::Stub;
        auto *button = new QPushButton("Press", window.get());
        button->setGeometry(20, 200, 100, 30);
        button->show();
        QSignalSpy clicked(button, &QPushButton::clicked);
        QSignalSpy pressed(button, &QPushButton::pressed);
        const QPoint at = button->mapToGlobal(button->rect().center());
        proto::MouseEvent request;
        request.mutable_offset()->set_x(at.x());
        request.mutable_offset()->set_y(at.y());

        auto answer = call(*app->client->mouse, &Mouse::ClickButton, request);
        QVERIFY2(answer.status.ok(), textOf(answer.status));
        QTRY_COMPARE(clicked.size(), 1);
        answer = call(*app->client->mouse, &Mouse::PressButton, request);
        QVERIFY2(answer.status.ok(), textOf(answer.status));
        QTRY_COMPARE(pressed.size(), 2);
        QCOMPARE(clicked.size(), 1);
        answer = call(*app->client->mouse, &Mouse::ReleaseButton, request);
        QVERIFY2(answer.status.ok(), textOf(answer.status));
        QTRY_COMPARE(clicked.size(), 2);

        button->setEnabled(false);
        answer = call(*app->client->mouse, &Mouse::ClickButton, request);
        QCOMPARE(answer.status.error_code(), grpc::StatusCode::FAILED_PRECONDITION);
        QCOMPARE(answer.status.error_message(), std::string("widget is disabled"));
        request.mutable_offset()->set_x(-5000);
        answer = call(*app->client->mouse, &Mouse::ClickButton, request);
        QVERIFY(QByteArray(answer.status.error_message().c_str()).contains("no window of the application at -5000"));
    }

    void keysAndText()
    {
        auto *edit = new QLineEdit(window.get());
        edit->show();
        proto::ObjectTextInput request;
        *request.mutable_object_id() = idOf(edit);
        request.set_text("Zoë");
        const auto answer = call(*app->client->keyboard, &proto::KeyboardService::Stub::EnterTextIntoObject, request);
        QVERIFY2(answer.status.ok(), textOf(answer.status));
        QTRY_COMPARE(edit->text(), "Zoë");
    }

private:
    QTemporaryDir folder;
    std::unique_ptr<QMainWindow> window;
    Subject *subject = nullptr;
    Canvas *canvas = nullptr;
    std::unique_ptr<Running> app;
};

QTEST_MAIN(CallsTests)
#include "calls_tests.moc"
