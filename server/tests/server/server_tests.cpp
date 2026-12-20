/* ----------------------------------- Local -------------------------------- */
#include "server/fixture.h"

#include "specter/log/log.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QApplication>
#include <QDialog>
#include <QLabel>
#include <QMenu>
#include <QPointer>
#include <QPushButton>
#include <QTimer>
/* --------------------------------- Standard ------------------------------- */
#include <stdexcept>
/* -------------------------------------------------------------------------- */

using namespace server_fixture;
using Objects = proto::ObjectService::Stub;

// Does in its setters and methods what makes life hard for a server.
class Difficult : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(bool modal READ modal WRITE setModal)
    Q_PROPERTY(int throwing READ throwing WRITE setThrowing)
    Q_PROPERTY(int slow READ slow WRITE setSlow)

public:
    [[nodiscard]] bool modal() const { return false; }
    void setModal(bool)
    {
        QDialog dialog(this);
        dialog.setObjectName("modal");
        dialog.exec();
        ++closed;
    }
    [[nodiscard]] int throwing() const { return 1; }
    void setThrowing(int) { throw std::runtime_error("no such thing"); }
    [[nodiscard]] int slow() const { return slow_ms; }
    void setSlow(int ms)
    {
        QThread::msleep(static_cast<unsigned long>(ms));
        slow_ms = ms;
    }

    int closed = 0;
    int slow_ms = 0;

public Q_SLOTS:
    void throwSomething() { throw std::logic_error("thrown"); }
    void openMenu()
    {
        QMenu menu(this);
        menu.addAction("one");
        menu.exec(QPoint(1, 1));
    }
};

class ServerTests : public QObject
{
    Q_OBJECT

    static proto::PropertyUpdate update(const QObject *object, const char *name, google::protobuf::Value value)
    {
        proto::PropertyUpdate request;
        *request.mutable_object_id() = idOf(object);
        request.set_property_name(name);
        *request.mutable_value() = std::move(value);
        return request;
    }

    // A dialog or a menu runs its event loop on top of the test, which only goes on when that is closed. So what the test
    // does meanwhile has to come from inside: `act` runs as soon as something is open, and then it is closed.
    void whenOpen(std::function<void()> act)
    {
        auto *timer = new QTimer(widget.get());
        connect(timer, &QTimer::timeout, timer, [timer, act = std::move(act)] {
            QPointer<QWidget> open = QApplication::activePopupWidget() ? QApplication::activePopupWidget()
                                                                       : QApplication::activeModalWidget();
            if (!open)
                return;
            timer->stop();
            act();
            if (open)
                open->close();
        });
        timer->start(5);
    }

    template <typename T>
    static bool isReady(std::future<T> &future, int ms = 3000)
    {
        return QTest::qWaitFor([&] { return future.wait_for(std::chrono::seconds(0)) == std::future_status::ready; }, ms);
    }

private Q_SLOTS:
    void init()
    {
        widget = std::make_unique<Difficult>();
        widget->setObjectName("difficult");
        widget->show();
        app = std::make_unique<Running>();
    }

    void cleanup()
    {
        app.reset();
        widget.reset();
    }

    /* --------------------------------- The threads -------------------------- */

    void answersAQuestion()
    {
        const auto tree = call(*app->client->objects, &Objects::GetTree, proto::OptionalObjectId{});
        QVERIFY2(tree.status.ok(), textOf(tree.status));
        QCOMPARE(tree.message.roots_size(), 1);
        QCOMPARE(tree.message.roots(0).object_id().id(), idOf(widget.get()).id());
    }

    void answersWhileADialogIsOpen()
    {
        bool answered = false;
        whenOpen([&] {
            answered = call(*app->client->objects, &Objects::GetTree, proto::OptionalObjectId{}).status.ok();
        });
        QVERIFY(call(*app->client->objects, &Objects::UpdateProperty, update(widget.get(), "modal", boolValue(true))).status.ok());
        QCOMPARE(widget->closed, 1);
        QVERIFY(answered);
    }

    void getInfoAnswersWhileTheApplicationHangs()
    {
        auto info = start(*app->client->application, &proto::ApplicationService::Stub::GetInfo, Empty{});
        // No event loop runs here: whatever needs the GUI thread would get no answer.
        QCOMPARE(info.wait_for(std::chrono::seconds(5)), std::future_status::ready);
        QVERIFY(info.get().status.ok());
    }

    void aCallThatTheClientGaveUpDoesNothingLater()
    {
        auto setting = start(*app->client->objects, &Objects::UpdateProperty, update(widget.get(), "slow", numberValue(1)), 200);
        // The GUI thread is busy until the client has gone.
        QCOMPARE(setting.wait_for(std::chrono::seconds(5)), std::future_status::ready);
        QCOMPARE(setting.get().status.error_code(), grpc::StatusCode::DEADLINE_EXCEEDED);
        QThread::msleep(100); // the notice travels to the server as well
        QTest::qWait(100);
        QCOMPARE(widget->slow_ms, 0);
    }

    void manyCallsAtOnce()
    {
        std::vector<std::future<Result<proto::ObjectTree>>> calls;
        for (int i = 0; i < 200; ++i)
            calls.push_back(start(*app->client->objects, &Objects::GetTree, proto::OptionalObjectId{}));
        for (auto &one : calls)
            QVERIFY(resultOf(one).status.ok());
    }

    /* -------------------------------- The dispatcher ------------------------ */

    void aPropertyThatOpensADialogIsAnsweredAfterTheWatchdog()
    {
        auto opening = start(*app->client->objects, &Objects::UpdateProperty, update(widget.get(), "modal", boolValue(true)));
        bool answered_before_it_closed = false;
        whenOpen([&] { answered_before_it_closed = isReady(opening) && widget->closed == 0; });
        QTRY_COMPARE(widget->closed, 1);
        QVERIFY(answered_before_it_closed);
        const auto answer = opening.get();
        QVERIFY2(answer.status.ok(), textOf(answer.status));
        QVERIFY2(answer.ms >= 250 && answer.ms < 2000, QByteArray::number(answer.ms));
    }

    void aMethodThatOpensAMenuIsAnsweredAsNotFinished()
    {
        proto::MethodCall request;
        *request.mutable_object_id() = idOf(widget.get());
        request.set_method_name("openMenu");
        auto opening = start(*app->client->objects, &Objects::CallMethod, request);
        bool answered_before_it_closed = false;
        whenOpen([&] { answered_before_it_closed = isReady(opening); });
        QVERIFY(isReady(opening));
        QVERIFY(answered_before_it_closed);
        const auto answer = opening.get();
        QVERIFY2(answer.status.ok(), textOf(answer.status));
        QVERIFY(!answer.message.finished());
    }

    void aSlowPropertyIsAnsweredWhenItIsDone()
    {
        const auto answer = call(*app->client->objects, &Objects::UpdateProperty, update(widget.get(), "slow", numberValue(500)));
        QVERIFY(answer.status.ok());
        QVERIFY(answer.ms >= 490);
        QCOMPARE(widget->slow_ms, 500);
    }

    void aClickThatOpensADialogIsAnswered()
    {
        QPushButton button("open", widget.get());
        connect(&button, &QPushButton::clicked, widget.get(), [this] { widget->setModal(true); });
        button.show();
        proto::ObjectClick request;
        *request.mutable_object_id() = idOf(&button);
        auto clicking = start(*app->client->mouse, &proto::MouseService::Stub::ClickOnObject, request);
        bool answered_before_it_closed = false;
        whenOpen([&] { answered_before_it_closed = isReady(clicking) && widget->closed == 0; });
        QTRY_COMPARE(widget->closed, 1);
        QVERIFY(answered_before_it_closed);
        const auto answer = clicking.get();
        QVERIFY2(answer.status.ok(), textOf(answer.status));
    }

    void theEffectOfAClickIsThereWhenItIsAnswered()
    {
        QPushButton button("count", widget.get());
        int clicks = 0;
        connect(&button, &QPushButton::clicked, &button, [&] { ++clicks; });
        button.show();
        proto::ObjectClick request;
        *request.mutable_object_id() = idOf(&button);
        for (int i = 1; i <= 5; ++i)
        {
            auto clicking = start(*app->client->mouse, &proto::MouseService::Stub::ClickOnObject, request);
            while (clicking.wait_for(std::chrono::seconds(0)) != std::future_status::ready)
                QCoreApplication::processEvents(QEventLoop::WaitForMoreEvents, 5);
            QVERIFY(clicking.get().status.ok());
            QCOMPARE(clicks, i);
        }
    }

    void anExceptionBecomesAnError()
    {
        const auto set = call(*app->client->objects, &Objects::UpdateProperty, update(widget.get(), "throwing", numberValue(2)));
        QCOMPARE(set.status.error_code(), grpc::StatusCode::INTERNAL);
        QVERIFY2(QByteArray(set.status.error_message().c_str()).contains("no such thing"), textOf(set.status));

        proto::MethodCall request;
        *request.mutable_object_id() = idOf(widget.get());
        request.set_method_name("throwSomething");
        const auto called = call(*app->client->objects, &Objects::CallMethod, request);
        QCOMPARE(called.status.error_code(), grpc::StatusCode::INTERNAL);

        QVERIFY(call(*app->client->objects, &Objects::GetTree, proto::OptionalObjectId{}).status.ok());
    }

    /* ---------------------------------- The end ----------------------------- */

    void endsWithOpenStreams()
    {
        Listener<proto::TreeChange> tree(*app->client->objects, &Objects::ListenTreeChanges, Empty{});
        Listener<proto::PreviewImage> preview(*app->client->pictures, &proto::PreviewerService::Stub::ListenPreview, idOf(widget.get()));
        Listener<proto::ObjectId> selection(*app->client->marker, &proto::MarkerService::Stub::ListenSelectionChanges, Empty{});
        QTRY_VERIFY(tree.count() > 0 && preview.count() > 0 && selection.isOpen());

        QElapsedTimer timer;
        timer.start();
        specter::SpecterModule::deleteInstance();
        QVERIFY2(timer.elapsed() < 1500, QByteArray::number(timer.elapsed()));
        QTRY_VERIFY(tree.isOver() && preview.isOver() && selection.isOver());
        for (const auto &status : {tree.status(), preview.status(), selection.status()})
            QVERIFY2(status.error_code() == grpc::StatusCode::UNAVAILABLE, textOf(status));
    }

    void endsWithACallInADialog()
    {
        auto opening = start(*app->client->objects, &Objects::UpdateProperty, update(widget.get(), "modal", boolValue(true)));
        whenOpen([] { specter::server().stop(); });
        QTRY_COMPARE(widget->closed, 1);
        const auto answer = resultOf(opening);
        QVERIFY2(answer.status.error_code() == grpc::StatusCode::UNAVAILABLE, textOf(answer.status));
    }

    // exit() in a GUI thread that never comes back to its event loop.
    void endsWhileCallsWaitForTheGuiThread()
    {
        std::vector<std::future<Result<proto::ObjectTree>>> calls;
        for (int i = 0; i < 20; ++i)
            calls.push_back(start(*app->client->objects, &Objects::GetTree, proto::OptionalObjectId{}));
        QThread::msleep(200);
        QElapsedTimer timer;
        timer.start();
        specter::server().stop();
        QVERIFY2(timer.elapsed() < 1500, QByteArray::number(timer.elapsed()));
        for (auto &one : calls)
        {
            QCOMPARE(one.wait_for(std::chrono::seconds(5)), std::future_status::ready);
            QVERIFY(!one.get().status.ok());
        }
    }

    void stoppingTwiceIsFine()
    {
        specter::server().stop();
        specter::server().stop();
    }

    void aPortThatIsTakenIsRefused()
    {
        specter::Server second;
        QTest::ignoreMessage(QtCriticalMsg, QRegularExpression("could not start on 127.0.0.1"));
        QVERIFY(!second.listen(QHostAddress::LocalHost, quint16(app->port)));
        QVERIFY(call(*app->client->objects, &Objects::GetTree, proto::OptionalObjectId{}).status.ok());
    }

    /* ---------------------------------- Streams ----------------------------- */

    void aStreamThatCannotBeginSaysWhy()
    {
        proto::ObjectId nothing;
        nothing.set_id("12");
        Listener<proto::PreviewImage> preview(*app->client->pictures, &proto::PreviewerService::Stub::ListenPreview, nothing);
        QTRY_VERIFY(preview.isOver());
        QCOMPARE(preview.status().error_code(), grpc::StatusCode::INVALID_ARGUMENT);

        Listener<proto::RecordedEvent> events(*app->client->recorder, &proto::RecorderService::Stub::ListenEvents, Empty{});
        QTRY_VERIFY(events.isOver());
        QCOMPARE(events.status().error_code(), grpc::StatusCode::FAILED_PRECONDITION);
    }

    void aClientThatGoesAwayLeavesNothingBehind()
    {
        {
            Listener<proto::ObjectId> selection(*app->client->marker, &proto::MarkerService::Stub::ListenSelectionChanges, Empty{});
            QTRY_VERIFY(selection.isOpen());
            QVERIFY(call(*app->client->marker, &proto::MarkerService::Stub::Start, Empty{}).status.ok());
            QVERIFY(specter::marker().isMarking());
        }
        QTRY_VERIFY(!specter::marker().isMarking());
    }

    void aSlowReaderDoesNotHoldUpTheApplication()
    {
        // Nobody reads: the messages must not all pile up in the memory, and everything else goes on.
        for (int i = 0; i < 15000; ++i)
            (new QObject(widget.get()))->setObjectName(QString(200, 'x'));
        grpc::ClientContext context;
        auto reader = app->client->objects->ListenTreeChanges(&context, Empty{});
        QTest::qWait(1500);
        QVERIFY(call(*app->client->objects, &Objects::GetObjectQuery, idOf(widget.get())).status.ok());

        // Read now: everything comes after all.
        auto reading = std::async(std::launch::async, [&] {
            int added = 0;
            proto::TreeChange change;
            while (added < 15001 && reader->Read(&change))
                added += change.has_added();
            return added;
        });
        QCOMPARE(resultOf(reading, 20000), 15001);
        context.TryCancel();
        reader->Finish();
    }

    void recordedEventsComeWithoutPolling()
    {
        proto::RecorderStartRequest request;
        QVERIFY(call(*app->client->recorder, &proto::RecorderService::Stub::Start, request).status.ok());
        auto events = std::make_unique<Listener<proto::RecordedEvent>>(
            *app->client->recorder, &proto::RecorderService::Stub::ListenEvents, Empty{});
        QTRY_VERIFY(events->isOpen());
        auto &recorder = specter::SpecterModule::getInstance().getRecorder();
        QTRY_VERIFY(recorder.consumerId() > 0);

        Listener<proto::RecordedEvent> newer(*app->client->recorder, &proto::RecorderService::Stub::ListenEvents, Empty{});
        QTRY_VERIFY(events->isOver()); // another one listens
        QVERIFY(events->status().ok());

        QVERIFY(call(*app->client->recorder, &proto::RecorderService::Stub::Stop, Empty{}).status.ok());
        QTRY_VERIFY(newer.isOver());
        QVERIFY(newer.status().ok());
    }

    void aClientThatGoesAwayStopsItsRecording()
    {
        QVERIFY(call(*app->client->recorder, &proto::RecorderService::Stub::Start, proto::RecorderStartRequest{}).status.ok());
        auto &recorder = specter::SpecterModule::getInstance().getRecorder();
        {
            Listener<proto::RecordedEvent> events(*app->client->recorder, &proto::RecorderService::Stub::ListenEvents, Empty{});
            QTRY_VERIFY(recorder.consumerId() > 0);
            QVERIFY(recorder.isRecording());
        }
        QTRY_VERIFY(!recorder.isRecording());
    }

private:
    static google::protobuf::Value boolValue(bool truth)
    {
        google::protobuf::Value value;
        value.set_bool_value(truth);
        return value;
    }

    std::unique_ptr<Difficult> widget;
    std::unique_ptr<Running> app;
};

QTEST_MAIN(ServerTests)
#include "server_tests.moc"
