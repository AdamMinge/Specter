#ifndef SPECTER_TEST_RECORD_ROUNDTRIP_H
#define SPECTER_TEST_RECORD_ROUNDTRIP_H

/* ----------------------------------- Local -------------------------------- */
#include "record/fixture.h"
/* --------------------------------- Standard ------------------------------- */
#include <functional>
#include <memory>
/* -------------------------------------------------------------------------- */

// Records what a person does in a window, replays it in a new one, and compares: the signals the application got, and
// what the window looks like in the end.
namespace roundtrip
{

    using namespace specter;

    /* ---------------------------------- signals ------------------------------- */

    inline QString valueText(const QVariant &value)
    {
        if (value.canConvert<QModelIndex>() && value.metaType() == QMetaType::fromType<QModelIndex>())
        {
            const auto index = value.value<QModelIndex>();
            return QStringLiteral("%1:%2").arg(index.row()).arg(index.column());
        }
        if (value.canConvert<QObject *>())
        {
            const auto *object = value.value<QObject *>();
            return object ? object->objectName() : QStringLiteral("null");
        }
        if (value.canConvert<QString>())
            return value.toString();
        return QString::fromLatin1(value.typeName());
    }

    // Notes every signal of the objects it is given. A receiver without a slot for each: Qt only needs a number.
    class SignalLog : public QObject
    {
    public:
        struct Entry
        {
            QString name; // "button.clicked"
            QString args;
        };

        QList<Entry> entries;

        void watch(QObject *object, const QString &name)
        {
            const auto *meta = object->metaObject();
            for (int i = QObject::staticMetaObject.methodCount(); i < meta->methodCount(); ++i)
            {
                const auto method = meta->method(i);
                // The notifiers of layout, mouse and look, and the copies of other signals, say nothing about the input.
                static const QStringList left_out{
                    "windowTitleChanged",   "windowIconChanged",     "windowIconTextChanged", "iconSizeChanged",
                    "cursorPositionChanged", "copyAvailable",        "undoAvailable",         "redoAvailable",
                    "blockCountChanged",    "updateRequest",         "entered",               "viewportEntered",
                    "hovered",              "highlighted",           "textHighlighted",       "headerDataChanged",
                    "layoutAboutToBeChanged", "layoutChanged",       "geometriesChanged",     "sectionEntered",
                    "sectionResized",       "sectionCountChanged",   "changed",               "modificationChanged",
                    "itemEntered",          "cellEntered",           "rangeChanged",          "linkHovered",
                    "enabledChanged",       "visibleChanged",        "sectionHandleDoubleClicked",
                    // Of a text: it is replaced as a whole here. What is selected in a view is part of the state.
                    "selectionChanged"};
                if (method.methodType() != QMetaMethod::Signal || left_out.contains(QString(method.name())))
                    continue;
                m_sources.append({name, method});
                QMetaObject::connect(object, i, this, QObject::staticMetaObject.methodCount() + m_sources.size() - 1,
                                     Qt::DirectConnection);
            }
        }

        int qt_metacall(QMetaObject::Call call, int id, void **args) override
        {
            id = QObject::qt_metacall(call, id, args);
            if (id < 0 || call != QMetaObject::InvokeMetaMethod)
                return id;
            const auto &source = m_sources[id];
            QStringList texts;
            for (int i = 0; i < source.method.parameterCount(); ++i)
            {
                const auto type = source.method.parameterMetaType(i);
                if (type.isValid())
                    texts << valueText(QVariant(type, args[i + 1]));
            }
            entries.append({source.name + '.' + source.method.name(), texts.join(", ")});
            return -1;
        }

        // Where a person types or drags, a signal comes many times with values in between; the last one counts.
        [[nodiscard]] QStringList told() const
        {
            static const QStringList steady{
                ".textChanged", ".textEdited",      ".valueChanged",    ".dateTimeChanged", ".dateChanged",
                ".timeChanged", ".sliderMoved",     ".actionTriggered", ".currentTextChanged", ".editTextChanged",
                ".splitterMoved", ".contentsChange", ".contentsChanged", ".documentLayoutChanged"};
            const auto isSteady = [](const Entry &entry) {
                return std::any_of(steady.begin(), steady.end(), [&](auto &s) { return entry.name.endsWith(s); });
            };
            QStringList out;
            QMap<QString, QString> pending;
            const auto flush = [&] {
                for (auto it = pending.begin(); it != pending.end(); ++it)
                    out << QStringLiteral("%1(%2)").arg(it.key(), it.value());
                pending.clear();
            };
            for (const auto &entry : entries)
            {
                if (isSteady(entry))
                {
                    pending[entry.name] = entry.args;
                    continue;
                }
                flush();
                out << QStringLiteral("%1(%2)").arg(entry.name, entry.args);
            }
            flush();
            return out;
        }

    private:
        struct Source
        {
            QString name;
            QMetaMethod method;
        };
        QList<Source> m_sources;
    };

    /* ----------------------------------- state -------------------------------- */

    inline QString pathOf(const QModelIndex &index)
    {
        QString path = QStringLiteral("%1:%2").arg(index.row()).arg(index.column());
        for (auto i = index.parent(); i.isValid(); i = i.parent())
            path.prepend(QStringLiteral("%1/").arg(i.row()));
        return path;
    }

    inline void describeItems(QStringList &out, const QString &name, const QAbstractItemView *view,
                              const QModelIndex &parent = {})
    {
        const auto *model = view->model();
        const auto *tree = qobject_cast<const QTreeView *>(view);
        for (int r = 0; r < model->rowCount(parent); ++r)
            for (int c = 0; c < model->columnCount(parent); ++c)
            {
                const auto index = model->index(r, c, parent);
                const auto data = index.data(Qt::EditRole);
                QString line = QStringLiteral("%1[%2] = %3 %4").arg(name, pathOf(index), data.typeName(), data.toString());
                if (const auto check = index.data(Qt::CheckStateRole); check.isValid())
                    line += QStringLiteral(" check=%1").arg(check.toInt());
                if (view->selectionModel()->isSelected(index))
                    line += " selected";
                if (view->currentIndex() == index)
                    line += " current";
                if (tree && c == 0 && tree->isExpanded(index))
                    line += " expanded";
                out << line;
                if (c == 0)
                    describeItems(out, name, view, index);
            }
    }

    // Everything with a name of its own.
    inline QObjectList named(QWidget *window)
    {
        QObjectList out{window};
        for (auto *object : window->findChildren<QObject *>())
            if (!object->objectName().isEmpty() && !object->objectName().startsWith("qt_")
                && (object->isWidgetType() || qobject_cast<QAction *>(object)))
                out << object;
        return out;
    }

    inline QStringList stateOf(QWidget *window)
    {
        QStringList out;
        for (auto *object : named(window))
        {
            const QString name = object->objectName();
            for (const char *property : {"text", "plainText", "checked", "checkState", "value", "currentIndex", "currentText",
                                         "dateTime", "visible", "enabled"})
            {
                const auto value = object->property(property);
                if (value.isValid())
                    out << QStringLiteral("%1.%2 = %3").arg(name, property, value.toString());
            }
            if (const auto *box = qobject_cast<QComboBox *>(object))
                out << QStringLiteral("%1.count = %2").arg(name).arg(box->count());
            if (const auto *view = qobject_cast<QAbstractItemView *>(object); view && view->model())
                describeItems(out, name, view);
            if (const auto *bar = qobject_cast<QTabBar *>(object))
                for (int i = 0; i < bar->count(); ++i)
                    out << QStringLiteral("%1.tab%2 = %3").arg(name).arg(i).arg(bar->tabText(i));
        }
        // Of the window: which one is active at the end is up to the platform.
        const auto *focus = window->focusWidget();
        out << QStringLiteral("focus = %1").arg(focus ? focus->objectName() : QString("none"));
        const auto *popup = QApplication::activePopupWidget();
        out << QStringLiteral("popup = %1").arg(popup ? popup->metaObject()->className() : "none");
        const auto *dialog = QApplication::activeModalWidget();
        out << QStringLiteral("dialog = %1").arg(dialog ? dialog->windowTitle() : QString("none"));
        // What the application noted itself.
        out << "log = " + window->property("log").toStringList().join("; ");
        return out;
    }

    /* ---------------------------------- client -------------------------------- */

    // As record/normalise.py in the client, which makes one step of what the server tells one by one.
    class Normaliser
    {
    public:
        explicit Normaliser(const QList<RecordedEvent> &events) : m_events(events) {}

        QList<RecordedEvent> run()
        {
            while (m_at < m_events.size())
                take();
            return m_out;
        }

    private:
        // Whether the event `i` is this raw input on the object of `first`.
        [[nodiscard]] bool is(qsizetype i, QLatin1String action, const RecordedEvent &first) const
        {
            return i < m_events.size() && m_events[i].raw && m_events[i].action == action
                   && m_events[i].object.query == first.object.query;
        }

        static bool isFar(const QVariantMap &a, const QVariantMap &b)
        {
            return qAbs(a["x"].toInt() - b["x"].toInt()) > 3 || qAbs(a["y"].toInt() - b["y"].toInt()) > 3;
        }

        void take()
        {
            const auto event = m_events[m_at];
            if (is(m_at, actions::MousePress, event))
                takeMouse(event);
            else if (is(m_at, actions::KeyPress, event))
                takeKey(event);
            else
            {
                ++m_at;
                add(event);
            }
        }

        // Press, moves and release: a click, a double click or a drag.
        void takeMouse(RecordedEvent event)
        {
            qsizetype end = m_at + 1;
            bool moved = false;
            for (; is(end, actions::MouseMove, event); ++end)
                moved = moved || isFar(event.args, m_events[end].args);
            if (!is(end, actions::MouseRelease, event))
            {
                ++m_at;
                return add(event);
            }
            const auto released = m_events[end].args;
            m_at = end + 1;
            if (moved || isFar(event.args, released))
            {
                event.action = actions::Drag;
                event.args = {{"x1", event.args["x"]}, {"y1", event.args["y"]}, {"x2", released["x"]}, {"y2", released["y"]},
                              {"button", event.args["button"]}, {"modifiers", event.args["modifiers"]}};
                return add(event);
            }
            const bool twice = is(m_at, actions::MouseDoubleClick, event) && is(m_at + 1, actions::MouseRelease, event);
            event.action = twice ? actions::MouseDoubleClick : actions::MouseClick;
            m_at += twice ? 2 : 0;
            add(event);
        }

        // Letters one after the other are one text.
        void takeKey(RecordedEvent event)
        {
            ++m_at;
            event.action = actions::KeyClick;
            if (is(m_at, actions::KeyRelease, event))
                ++m_at;
            const QString text = event.args["text"].toString();
            const QString modifiers = event.args["modifiers"].toString();
            const bool printable = std::all_of(text.begin(), text.end(), [](QChar c) { return c.isPrint(); });
            if (text.isEmpty() || !printable || !(modifiers.isEmpty() || modifiers == "shift"))
                return add(event);
            event.action = actions::TypeText;
            event.args = {{"text", text.repeated(event.args.value("times", 1).toInt())}};
            add(event);
        }

        // Back again is a step of its own.
        static bool goesOn(const QVariantMap &wheel, const QVariantMap &next)
        {
            return wheel["dx"].toLongLong() * next["dx"].toLongLong() >= 0
                   && wheel["dy"].toLongLong() * next["dy"].toLongLong() >= 0;
        }

        void add(const RecordedEvent &event)
        {
            auto *last = m_out.isEmpty() || m_out.last().action != event.action
                                 || m_out.last().object.query != event.object.query || m_out.last().raw != event.raw
                             ? nullptr
                             : &m_out.last();
            if (last && event.action == actions::TypeText)
                last->args["text"] = last->args["text"].toString() + event.args["text"].toString();
            else if (last && event.action == actions::Wheel && last->args["modifiers"] == event.args["modifiers"]
                     && goesOn(last->args, event.args))
                for (const char *way : {"dx", "dy"})
                    last->args[way] = last->args[way].toInt() + event.args[way].toInt();
            else if (last && (event.action == actions::SetValue || event.action == actions::SetText
                              || event.action == actions::SetDateTime))
                *last = event;
            else
                m_out << event;
        }

        const QList<RecordedEvent> m_events;
        QList<RecordedEvent> m_out;
        qsizetype m_at = 0;
    };

    inline QList<RecordedEvent> normalised(const QList<RecordedEvent> &events) { return Normaliser(events).run(); }

    /* ------------------------------------ run --------------------------------- */

    struct Result
    {
        QList<RecordedEvent> events;
        QStringList told;
        QStringList state;
        QString error;
    };

    using Make = std::function<std::unique_ptr<QWidget>()>;
    using Person = std::function<void(QWidget *)>;

    inline QString actionText(const RecordedEvent &event)
    {
        QStringList args;
        for (auto it = event.args.begin(); it != event.args.end(); ++it)
            args << QStringLiteral("%1=%2").arg(it.key(), it.value().toString());
        return QStringLiteral("%1.%2(%3)")
            .arg(event.object.context.value("objectName").toString(), event.action, args.join(", "));
    }

    inline QStringList actionTexts(const QList<RecordedEvent> &events)
    {
        QStringList out;
        for (const auto &event : events)
            out << actionText(event);
        return out;
    }

    class Stage
    {
    public:
        explicit Stage(const Make &make)
        {
            // The mouse is always somewhere; here it is far from every window.
            QCursor::setPos(5000, 5000);
            window = make();
            if (window->pos() == QPoint())
                window->move(60, 40);
            window->show();
            window->activateWindow();
            ready = QTest::qWaitForWindowExposed(window.get()) && QTest::qWaitForWindowActive(window.get());
            for (auto *object : named(window.get()))
            {
                log.watch(object, object->objectName());
                if (const auto *view = qobject_cast<QAbstractItemView *>(object); view && view->model())
                    log.watch(view->model(), object->objectName() + ".model");
            }
        }

        Result finish()
        {
            QTest::qWait(20);
            Result result;
            result.told = log.told();
            result.state = stateOf(window.get());
            for (auto *popup = QApplication::activePopupWidget(); popup; popup = QApplication::activePopupWidget())
                popup->close();
            return result;
        }

        std::unique_ptr<QWidget> window;
        SignalLog log;
        bool ready = false;
    };

    inline Result record(const Make &make, const Person &person)
    {
        Stage stage(make);
        fixture::RecorderHarness harness;
        harness.start();
        person(stage.window.get());
        QTest::qWait(20);
        const auto events = harness.drain();
        harness.recorder.stop();
        auto result = stage.finish();
        result.events = events;
        if (!stage.ready)
            result.error = "the window did not come up";
        return result;
    }

    // Performs one action after the other as the client does: the next one after the answer, which may come from inside
    // a dialog that the action opened.
    class Player : public QObject
    {
    public:
        explicit Player(QList<RecordedEvent> events) : m_events(std::move(events))
        {
            m_replayer.setFindObject(
                [this](const QString &id) { return m_searcher->getObject(ObjectId::fromString(id)); });
        }

        QString run(int timeout_ms = 20000)
        {
            QMetaObject::invokeMethod(this, [this] { next(); }, Qt::QueuedConnection);
            if (!QTest::qWaitFor([this] { return m_done; }, timeout_ms))
                return QStringLiteral("stopped at %1").arg(m_at < m_events.size() ? actionText(m_events[m_at]) : "the end");
            return m_error;
        }

    private:
        void next()
        {
            if (m_at >= m_events.size())
            {
                m_done = true;
                return;
            }
            const auto &event = m_events[m_at];
            const auto found = m_searcher->getObjects(ObjectQuery::fromString(event.object.query));
            if (found.size() != 1)
                return fail(QStringLiteral("%1 objects for %2").arg(found.size()).arg(event.object.query));
            auto args = event.args;
            if (args.contains("target")) // as the client: the id instead of the query
            {
                const auto targets = m_searcher->getObjects(ObjectQuery::fromString(args["target"].toString()));
                if (targets.size() != 1)
                    return fail(QStringLiteral("%1 targets").arg(targets.size()));
                args["target"] = m_searcher->getId(targets[0]).toString();
            }
            dispatchReplay(m_replayer, found[0], event.action, args, [this](const ReplayOutcome &outcome) {
                if (!outcome.error.isEmpty())
                    return fail(outcome.error);
                ++m_at;
                QMetaObject::invokeMethod(this, [this] { next(); }, Qt::QueuedConnection);
            });
        }

        void fail(const QString &why)
        {
            m_error = QStringLiteral("%1: %2").arg(actionText(m_events[m_at]), why);
            m_done = true;
        }

        std::unique_ptr<Searcher> m_searcher = fixture::makeSearcher();
        Replayer m_replayer;
        QList<RecordedEvent> m_events;
        qsizetype m_at = 0;
        bool m_done = false;
        QString m_error;
    };

    inline Result play(const Make &make, const QList<RecordedEvent> &events)
    {
        Stage stage(make);
        Player player(events);
        const QString error = player.run();
        // What is still open would keep the window alive.
        auto result = stage.finish();
        result.error = error;
        for (int i = 0; i < 10 && QApplication::activeModalWidget(); ++i)
        {
            QApplication::activeModalWidget()->close();
            QTest::qWait(10);
        }
        return result;
    }

    // What differs, with a little of what is the same around it.
    inline QString difference(const QString &what, const QStringList &person, const QStringList &replay)
    {
        if (person == replay)
            return {};
        QStringList out{what + " differ (- person, + replay):"};
        qsizetype i = 0;
        qsizetype j = 0;
        while (i < person.size() || j < replay.size())
        {
            if (i < person.size() && j < replay.size() && person[i] == replay[j])
            {
                ++i;
                ++j;
            }
            else if (i < person.size() && !replay.mid(j).contains(person[i]))
                out << "  - " + person[i++];
            else if (j < replay.size())
                out << "  + " + replay[j++];
            else
                out << "  - " + person[i++];
        }
        return out.join('\n');
    }

    struct Expect
    {
        // The actions, "object.action(arg=value, ...)", when they matter; else every recording is fine that replays.
        QStringList actions = {};
        // Lines of signals and state that begin like this may differ; the test says why.
        QStringList differs = {};
        bool raw = false; // raw input is what is expected here
    };

    // A click that only puts the focus somewhere has no name of its own.
    inline bool isFocusClick(const RecordedEvent &event)
    {
        static const QStringList fields{"QLineEdit", "QTextEdit", "QPlainTextEdit", "QSpinBox",
                                        "QDoubleSpinBox", "QDateEdit", "QTimeEdit", "QDateTimeEdit"};
        return event.action == actions::MouseClick && fields.contains(event.object.context.value("type").toString());
    }

    // What is wrong, or nothing.
    inline QString check(const Make &make, const Person &person, const Expect &expect = {})
    {
        const auto first = record(make, person);
        if (!first.error.isEmpty())
            return first.error;
        QStringList problems;
        const auto events = normalised(first.events);
        const auto actions = actionTexts(events);
        auto named = events;
        named.removeIf(isFocusClick);
        if (!expect.actions.isEmpty())
            problems << difference("recorded actions", expect.actions, actionTexts(named));
        for (const auto &event : named)
            if (event.raw && !expect.raw)
                problems << "recorded as raw input: " + actionText(event);

        const auto second = play(make, events);
        if (!second.error.isEmpty())
            problems << "replay: " + second.error;
        const auto comparable = [&](QStringList lines) {
            lines.removeIf([&](const QString &line) {
                return std::any_of(expect.differs.begin(), expect.differs.end(),
                                   [&](const QString &start) { return line.startsWith(start); });
            });
            return lines;
        };
        problems << difference("signals", comparable(first.told), comparable(second.told))
                 << difference("state", comparable(first.state), comparable(second.state));
        problems.removeAll(QString());
        if (problems.isEmpty())
            return {};
        return "\nactions:\n  " + actions.join("\n  ") + '\n' + problems.join('\n');
    }

    /* ------------------------------- applications ----------------------------- */

    template <typename Build>
    Make window(Build build)
    {
        return [build] {
            auto window = std::make_unique<QWidget>();
            window->setObjectName("window");
            window->setWindowTitle("Window");
            auto *layout = new QVBoxLayout(window.get());
            build(window.get(), layout);
            // Somewhere else for the focus to go.
            auto *other = new QLineEdit;
            other->setObjectName("other");
            layout->addWidget(other);
            window->resize(480, 360);
            return window;
        };
    }

    template <typename Widget>
    Widget *add(QLayout *layout, const char *name, Widget *widget)
    {
        widget->setObjectName(name);
        layout->addWidget(widget);
        return widget;
    }

    inline void note(QWidget *window, const QString &line)
    {
        window->setProperty("log", window->property("log").toStringList() << line);
    }

    template <typename Widget>
    Widget *get(QWidget *window, const char *name)
    {
        auto *found = window->findChild<Widget *>(name);
        Q_ASSERT(found);
        return found;
    }

    inline void later(int ms, std::function<void()> step) { QTimer::singleShot(ms, qApp, std::move(step)); }

    inline void leave(QWidget *window) { person::click(get<QLineEdit>(window, "other")); }

} // namespace roundtrip

#define ROUND_TRIP(...)                                                                                                \
    do                                                                                                                 \
    {                                                                                                                  \
        const QString problem = roundtrip::check(__VA_ARGS__);                                                         \
        QVERIFY2(problem.isEmpty(), qPrintable(problem));                                                              \
    } while (false)

#endif // SPECTER_TEST_RECORD_ROUNDTRIP_H
