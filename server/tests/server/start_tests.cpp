/* ----------------------------------- Local -------------------------------- */
#include "server/fixture.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QProcess>
#include <QTcpServer>
#include <QTemporaryDir>
/* -------------------------------------------------------------------------- */

using namespace server_fixture;

// The library in an application of another process: how the server starts, and that the application ends as it always did.
class StartTests : public QObject
{
    Q_OBJECT

    static int freePort()
    {
        QTcpServer server;
        server.listen(QHostAddress::LocalHost);
        return server.serverPort();
    }

    using Variables = std::map<QString, QString>;

    // The application, with a client.
    struct App
    {
        explicit App(
            const QString &when, const QString &how = "quit", const QString &port_text = {}, const Variables &variables = {})
            : port(freePort())
        {
            auto environment = QProcessEnvironment::systemEnvironment();
            environment.remove("SPECTER_NATIVE_DIALOGS");
            environment.insert("SPECTER_SERVER_PORT", port_text.isEmpty() ? QString::number(port) : port_text);
            environment.insert("SPECTER_LOG_FILE", folder.filePath("log"));
            for (const auto &[name, value] : variables)
                environment.insert(name, value);
            const auto library = qEnvironmentVariable("SPECTER_TEST_LIBRARY");
#if defined(Q_OS_LINUX)
            if (when == "preload")
                environment.insert("LD_PRELOAD", library);
#endif
            process.setProcessEnvironment(environment);
            process.setProcessChannelMode(QProcess::MergedChannels);
            process.start(qEnvironmentVariable("SPECTER_TEST_APP"), {library, when, how});
            client = std::make_unique<Connection>(port);
        }

        ~App()
        {
            client.reset();
            if (process.state() != QProcess::NotRunning)
            {
                process.kill();
                process.waitForFinished();
            }
        }

        QString label(int deadline_ms = 8000)
        {
            proto::ObjectSearchQuery query;
            query.set_query(R"({"type": "QLabel", "properties": {"text": "hello"}})");
            const auto found = call(*client->objects, &proto::ObjectService::Stub::Find, query, deadline_ms);
            return found.status.ok() && found.message.ids_size() == 1 ? "found" : textOf(found.status);
        }

        proto::ObjectId find(const char *type)
        {
            proto::ObjectSearchQuery query;
            query.set_query(QByteArray(R"({"type": "^%$"})").replace('%', type).toStdString());
            const auto found = call(*client->objects, &proto::ObjectService::Stub::Find, query).message;
            return found.ids_size() == 1 ? found.ids(0) : proto::ObjectId();
        }

        Result<proto::MethodResult> click(const char *type)
        {
            proto::MethodCall request;
            *request.mutable_object_id() = find(type);
            request.set_method_name("click");
            return call(*client->objects, &proto::ObjectService::Stub::CallMethod, request);
        }

        QString log()
        {
            QFile file(folder.filePath("log"));
            return file.open(QIODevice::ReadOnly) ? QString::fromUtf8(file.readAll()) : QString();
        }

        // Ends as it was told to, and says how that went.
        QString end()
        {
            if (!process.waitForStarted())
                return "not started";
            process.write("\n");
            if (!process.waitForFinished(10000))
                return "does not end";
            if (process.exitStatus() != QProcess::NormalExit)
                return "crashed: " + process.readAll();
            return process.exitCode() == 0 ? "fine" : "code " + QString::number(process.exitCode()) + ": " + process.readAll();
        }

        QTemporaryDir folder;
        int port;
        QProcess process;
        std::unique_ptr<Connection> client;
    };

private Q_SLOTS:
    void initTestCase()
    {
        if (!qEnvironmentVariableIsSet("SPECTER_TEST_APP"))
            QSKIP("ctest says where the application is");
    }

    void starts_data()
    {
        QTest::addColumn<QString>("when");
        QTest::newRow("loaded before main()'s QApplication") << "before";
        QTest::newRow("loaded by a thread of a running application") << "running";
        QTest::newRow("a QCoreApplication comes first") << "core-first";
#if defined(Q_OS_LINUX) && !defined(SPECTER_NO_PRELOAD)
        QTest::newRow("LD_PRELOAD") << "preload";
#endif
    }

    void starts()
    {
        QFETCH(QString, when);
        App app(when);
        QCOMPARE(app.label(), "found");
        QCOMPARE(app.end(), "fine");
        QVERIFY2(app.log().count("listening on") == 1, qPrintable(app.log()));
    }

    void startsForEveryApplication()
    {
        App app("others-first");
        QTRY_COMPARE_WITH_TIMEOUT(app.log().count("listening on"), 3, 8000);
        QCOMPARE(app.label(), "found");
        QCOMPARE(app.end(), "fine");
    }

    void waitsForWindows()
    {
        App app("no-windows");
        QTRY_VERIFY(app.log().contains("QApplication"));
        QCOMPARE(app.label(300).left(2), "4 "); // nobody is there
        QCOMPARE(app.end(), "fine");
    }

    void startsNothingWithPort0()
    {
        App app("before", "quit", "0");
        QCOMPARE(app.end(), "fine");
        QVERIFY(app.log().isEmpty());
    }

    // Nothing can be seen or used of a dialog that the system shows.
    void letsQtShowTheDialogs_data()
    {
        QTest::addColumn<QString>("port");
        QTest::addColumn<bool>("native");
        QTest::addColumn<QString>("says");
        QTest::newRow("usually") << QString() << false << "dialogs of Qt";
        QTest::newRow("when asked not to") << QString() << true << "dialogs of the system";
        QTest::newRow("without a server") << "0" << false << "dialogs of the system";
    }

    void letsQtShowTheDialogs()
    {
        QFETCH(QString, port);
        QFETCH(bool, native);
        QFETCH(QString, says);
        Variables variables;
        if (native)
            variables["SPECTER_NATIVE_DIALOGS"] = "1";
        App app("before", "quit", port, variables);
        if (port.isEmpty())
            QCOMPARE(app.label(), "found");
        QCOMPARE(app.end(), "fine");
        const QString output = app.process.readAll();
        QVERIFY2(output.contains(says), qPrintable(output));
    }

    // Nobody sees the application's console. The client reads the log, also when only errors are wanted there.
    void saysWhyItDoesNotStart_data()
    {
        QTest::addColumn<QString>("port");
        QTest::addColumn<QString>("host");
        QTest::addColumn<QString>("reason");
        QTest::newRow("port") << "many" << "127.0.0.1"
                              << "SPECTER_SERVER_PORT is 'many', so the server is not started. It has to be a number from 1 to 65535.";
        QTest::newRow("too large a port") << "70000" << "127.0.0.1" << "SPECTER_SERVER_PORT is '70000'";
        QTest::newRow("host") << "" << "nowhere.example"
                              << "SPECTER_SERVER_HOST is 'nowhere.example', so the server is not started. It has to be an address: "
                                 "127.0.0.1 for this computer only, 0.0.0.0 for all.";
        QTest::newRow("another computer's address") << "" << "192.0.2.1" << "The server could not start on 192.0.2.1:";
    }

    void saysWhyItDoesNotStart()
    {
        QFETCH(QString, port);
        QFETCH(QString, host);
        QFETCH(QString, reason);
        App app("before", "quit", port, {{"SPECTER_SERVER_HOST", host}, {"SPECTER_LOG_LEVEL", "error"}});
        QTRY_VERIFY2(app.log().contains(reason), qPrintable(app.log()));
        QCOMPARE(app.log().count("[ERROR]"), 1);
        QCOMPARE(app.end(), "fine");
    }

    void theHostMayHaveAName()
    {
        App app("before", "quit", {}, {{"SPECTER_SERVER_HOST", "localhost"}});
        QCOMPARE(app.label(), "found");
        QCOMPARE(app.end(), "fine");
    }

    // Everybody who can reach the port controls the application, unless it has a token.
    void aTokenIsAskedFor()
    {
        const QString token = "s3cret token";
        App app("before", "quit", {}, {{"SPECTER_SERVER_TOKEN", token}});
        const auto prepare = [](grpc::ClientContext &context, const char *given)
        {
            context.set_wait_for_ready(true);
            context.set_deadline(std::chrono::system_clock::now() + std::chrono::seconds(8));
            if (given)
                context.AddMetadata("specter-token", given);
        };
        const auto getInfo = [&](const char *given)
        {
            grpc::ClientContext context;
            prepare(context, given);
            proto::ServerInfo info;
            return app.client->application->GetInfo(&context, Empty{}, &info);
        };
        const auto getTree = [&](const char *given)
        {
            grpc::ClientContext context;
            prepare(context, given);
            proto::ObjectTree tree;
            return app.client->objects->GetTree(&context, proto::OptionalObjectId{}, &tree);
        };
        const auto listen = [&](const char *given)
        {
            grpc::ClientContext context;
            prepare(context, given);
            const auto reader = app.client->objects->ListenTreeChanges(&context, Empty{});
            proto::TreeChange change;
            const bool got_one = reader->Read(&change);
            if (got_one)
                context.TryCancel();
            const auto status = reader->Finish();
            return got_one ? grpc::Status::OK : status;
        };

        QVERIFY2(getInfo("s3cret token").ok(), textOf(getInfo("s3cret token")));
        QVERIFY(getTree("s3cret token").ok());
        QVERIFY2(listen("s3cret token").ok(), textOf(listen("s3cret token")));
        for (const char *wrong : {static_cast<const char *>(nullptr), "", "s3cret", "s3cret tokem", "s3cret token and more"})
        {
            for (const auto &status : {getInfo(wrong), getTree(wrong), listen(wrong)})
            {
                QCOMPARE(status.error_code(), grpc::StatusCode::UNAUTHENTICATED);
                QVERIFY2(status.error_message().find("SPECTER_SERVER_TOKEN") != std::string::npos, textOf(status));
            }
        }
        QCOMPARE(app.end(), "fine");
        QVERIFY2(!app.log().contains(token), qPrintable(app.log()));
    }

    void oldLogsAreRemoved()
    {
        QTemporaryDir temp;
        const auto make = [&temp](const QString &name, int days)
        {
            QFile file(temp.filePath(name));
            QVERIFY(file.open(QIODevice::ReadWrite));
            file.write("x");
            file.flush();
            QVERIFY(file.setFileTime(QDateTime::currentDateTime().addDays(-days), QFileDevice::FileModificationTime));
        };
        for (const auto *old : {"specter-12.log", "specter-12.log.1"})
            make(old, 30);
        for (const auto *other : {"specter-notes.log", "specter-12.log.txt", "my-specter-12.log"})
            make(other, 30);
        make("specter-13.log", 1);
        App app("before", "quit", {}, {{"SPECTER_LOG_FILE", ""}, {"TMPDIR", temp.path()}, {"TMP", temp.path()}, {"TEMP", temp.path()}});
        QCOMPARE(app.label(), "found");
        const auto own = QStringLiteral("specter-%1.log").arg(app.process.processId());
        QCOMPARE(app.end(), "fine");
        auto left = QDir(temp.path()).entryList({"*specter*"}, QDir::Files);
        left.sort();
        QStringList expected{own, "my-specter-12.log", "specter-12.log.txt", "specter-13.log", "specter-notes.log"};
        expected.sort();
        QCOMPARE(left, expected);
    }

    void startsAgainWithTheEventLoop_data()
    {
        QTest::addColumn<bool>("in_a_dialog");
        QTest::newRow("ended by a button") << false;
        QTest::newRow("ended by a button in a dialog") << true;
    }

    void startsAgainWithTheEventLoop()
    {
        QFETCH(bool, in_a_dialog);
        App app("before", "again");
        for (int round = 1; round <= 3; ++round)
        {
            QCOMPARE(app.label(), "found");
            if (in_a_dialog)
                QVERIFY(app.click("QCheckBox").status.ok());
            const auto clicked = app.click(in_a_dialog ? "QCommandLinkButton" : "QToolButton");
            QVERIFY2(clicked.status.ok(), textOf(clicked.status));
            QTRY_COMPARE(app.log().count("shutting down"), round);
        }
        QCOMPARE(app.label(), "found");
        QCOMPARE(app.end(), "fine");
        QCOMPARE(app.log().count("listening on"), 4);
    }

    void refusesAPortThatIsTaken()
    {
        App first("before");
        QCOMPARE(first.label(), "found");
        App second("before", "quit", QString::number(first.port));
        QTRY_VERIFY2(second.log().contains("ERROR"), qPrintable(second.log()));
        QVERIFY2(second.log().contains(QString::number(first.port)), qPrintable(second.log()));
        QVERIFY2(second.log().contains("already in use"), qPrintable(second.log()));
        QVERIFY2(second.log().contains("SPECTER_SERVER_PORT"), qPrintable(second.log())); // what to do about it
        QCOMPARE(second.end(), "fine"); // the application itself is not disturbed
        QCOMPARE(first.label(), "found");
        QCOMPARE(first.end(), "fine");
    }

    void ends_data()
    {
        QTest::addColumn<QString>("how");
        QTest::newRow("quit") << "quit";
        QTest::newRow("exit()") << "exit";
        QTest::newRow("no exec()") << "no-exec";
        QTest::newRow("nothing is deleted") << "leave";
    }

    void ends()
    {
        QFETCH(QString, how);
        App app("before", how);
        QCOMPARE(app.label(), "found");
        Listener<proto::TreeChange> tree(*app.client->objects, &proto::ObjectService::Stub::ListenTreeChanges, Empty{});
        Listener<proto::AppMessage> messages(*app.client->application, &proto::ApplicationService::Stub::ListenMessages, Empty{});
        Listener<proto::PreviewImage> preview(*app.client->pictures, &proto::PreviewerService::Stub::ListenPreview, proto::ObjectId());
        QTRY_VERIFY(tree.count() > 0 && messages.isOpen());
        QElapsedTimer timer;
        timer.start();
        QCOMPARE(app.end(), "fine");
        QVERIFY2(timer.elapsed() < 2000, QByteArray::number(timer.elapsed()));
        QTRY_VERIFY(tree.isOver() && messages.isOver() && preview.isOver());
        QVERIFY(!tree.status().ok());
    }

    // A test that clicks on "Quit" has done what it wanted: the call must not fail because the application did as told.
    void answersTheCallThatEndsIt_data()
    {
        QTest::addColumn<QString>("way");
        QTest::newRow("perform") << "perform";
        QTest::newRow("method") << "method";
        QTest::newRow("method, in a dialog of another call") << "dialog";
        QTest::newRow("Quit") << "Quit";
    }

    void answersTheCallThatEndsIt()
    {
        QFETCH(QString, way);
        App app("before", "leave");
        QCOMPARE(app.label(), "found");
        grpc::Status status;
        if (way == "perform")
        {
            proto::RecorderPerformRequest request;
            *request.mutable_object_id() = app.find("QPushButton");
            request.set_action("click");
            const auto answer = call(*app.client->recorder, &proto::RecorderService::Stub::Perform, request);
            status = answer.status;
            QVERIFY2(answer.message.ok(), textOf(status) + answer.message.error().c_str());
        }
        else if (way == "method")
        {
            status = app.click("QPushButton").status;
        }
        else if (way == "dialog")
        {
            const auto opened = app.click("QCheckBox");
            QVERIFY2(opened.status.ok() && !opened.message.finished(), textOf(opened.status));
            status = app.click("QRadioButton").status;
        }
        else
        {
            status = call(*app.client->application, &proto::ApplicationService::Stub::Quit, Empty{}).status;
        }
        QVERIFY2(status.ok(), textOf(status));
        QTRY_COMPARE(app.process.state(), QProcess::NotRunning);
        QCOMPARE(app.process.exitStatus(), QProcess::NormalExit);
        QCOMPARE(app.process.exitCode(), 0);
    }
};

QTEST_MAIN(StartTests)
#include "start_tests.moc"
