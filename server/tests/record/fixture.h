#ifndef SPECTER_TEST_RECORD_FIXTURE_H
#define SPECTER_TEST_RECORD_FIXTURE_H

/* ----------------------------------- Local -------------------------------- */
#include "person.h"
#include "specter/record/recorder.h"
#include "specter/record/replayer.h"
#include "specter/search/searcher.h"
#include "specter/search/strategy.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QtTest>
#include <QtTest/qtestspontaneevent.h>
#include <QtWidgets>
/* --------------------------------- Standard ------------------------------- */
#include <memory>
/* -------------------------------------------------------------------------- */

namespace fixture
{
    // Delivers an event the way the window system does, i.e. flagged as spontaneous,
    // which QApplication::sendEvent never is.
    inline bool sendSpontaneous(QObject *receiver, QEvent *event)
    {
        QSpontaneKeyEvent::setSpontaneous(event);
        return qApp->notify(receiver, event);
    }

    inline std::unique_ptr<specter::Searcher> makeSearcher()
    {
        auto s = std::make_unique<specter::Searcher>();
        s->addStrategy(std::make_unique<specter::OrderIndexSearch>());
        s->addStrategy(std::make_unique<specter::TypeSearch>());
        s->addStrategy(std::make_unique<specter::PropertiesSearch>());
        s->addStrategy(std::make_unique<specter::PathSearch>());
        return s;
    }

    // Plain QWidget used as a "custom painted" widget: no handler claims it (raw fallback).
    struct Canvas : QWidget
    {
        Canvas()
        {
            setObjectName("canvas");
            setFixedSize(200, 120);
        }
    };

    struct FixtureWindow : QWidget
    {
        QPushButton *okButton = new QPushButton("OK", this);
        QCheckBox *check = new QCheckBox("Enable", this);
        QLineEdit *name = new QLineEdit(this);
        Canvas *canvas = new Canvas;
        QComboBox *combo = new QComboBox(this);
        QSpinBox *spin = new QSpinBox(this);
        QDoubleSpinBox *dspin = new QDoubleSpinBox(this);
        QSlider *slider = new QSlider(Qt::Horizontal, this);
        QDateEdit *dateEdit = new QDateEdit(QDate(2024, 1, 1), this);
        QTextEdit *textEdit = new QTextEdit(this);
        QPlainTextEdit *plainEdit = new QPlainTextEdit(this);
        QTabWidget *tabs = new QTabWidget(this);
        QToolBox *toolBox = new QToolBox(this);
        QSplitter *splitter = new QSplitter(Qt::Horizontal, this);
        QMenuBar *menuBar = new QMenuBar(this);
        QAction *actionNew = new QAction("New", this);
        QAction *actionOpen = new QAction("Open", this);
        QTableView *table = new QTableView(this);
        QTreeView *tree = new QTreeView(this);
        int newTriggered = 0;
        QVBoxLayout *layout = new QVBoxLayout(this);

        FixtureWindow()
        {
            setObjectName("fixtureWindow");
            setWindowTitle("Fixture");
            okButton->setObjectName("okButton");
            check->setObjectName("check");
            name->setObjectName("name");
            layout->addWidget(okButton);
            // Keep the size-hint width: QCheckBox only hit-tests indicator + label, so a
            // centred QTest click on a stretched checkbox would miss it.
            layout->addWidget(check, 0, Qt::AlignLeft);
            layout->addWidget(name);
            layout->addWidget(canvas);
            combo->setObjectName("combo");
            combo->addItems({"a", "b", "c"});
            spin->setObjectName("spin");
            spin->setRange(0, 100);
            dspin->setObjectName("dspin");
            dspin->setRange(0, 10);
            dspin->setDecimals(2);
            slider->setObjectName("slider");
            slider->setRange(0, 100);
            dateEdit->setObjectName("dateEdit");
            layout->addWidget(combo);
            layout->addWidget(spin);
            layout->addWidget(dspin);
            layout->addWidget(slider);
            layout->addWidget(dateEdit);
            textEdit->setObjectName("textEdit");
            plainEdit->setObjectName("plainEdit");
            layout->addWidget(textEdit);
            layout->addWidget(plainEdit);
            tabs->setObjectName("tabs");
            for (const char *t : {"One", "Two", "Three"})
                tabs->addTab(new QWidget, t);
            tabs->setTabsClosable(true);
            tabs->setMovable(true);
            layout->addWidget(tabs);
            toolBox->setObjectName("toolBox");
            for (const char *t : {"Page 1", "Page 2", "Page 3"})
                toolBox->addItem(new QWidget, t);
            layout->addWidget(toolBox);
            splitter->setObjectName("splitter");
            for (const char *t : {"Left", "Right"})
            {
                auto *label = new QLabel(t);
                label->setMinimumWidth(1); // let the handle move freely (no text clamping)
                splitter->addWidget(label);
            }
            layout->addWidget(splitter);
            menuBar->setObjectName("menuBar");
            actionNew->setObjectName("actionNew");
            actionNew->setShortcut(QKeySequence(Qt::CTRL | Qt::Key_N));
            actionOpen->setObjectName("actionOpen");
            QObject::connect(actionNew, &QAction::triggered, this, [this] { ++newTriggered; });
            QMenu *file = menuBar->addMenu("File");
            file->setObjectName("fileMenu");
            file->addAction(actionNew);
            file->addAction(actionOpen);
            layout->setMenuBar(menuBar);
            // 3x3 table, all items editable, column 2 checkable. Fixed size so every cell
            // is visible (QTest clicks at visualRect centres) whatever the rest of the layout.
            table->setObjectName("table");
            auto *tableModel = new QStandardItemModel(3, 3, table);
            for (int r = 0; r < 3; ++r)
            {
                for (int c = 0; c < 3; ++c)
                {
                    auto *item = new QStandardItem(QStringLiteral("r%1c%2").arg(r).arg(c));
                    item->setEditable(true);
                    if (c == 2)
                    {
                        item->setCheckable(true);
                        item->setCheckState(Qt::Unchecked);
                    }
                    tableModel->setItem(r, c, item);
                }
            }
            table->setModel(tableModel);
            table->setFixedSize(360, 140);
            layout->addWidget(table, 0, Qt::AlignLeft);
            // Two-level tree: two top-level items with two children each.
            tree->setObjectName("tree");
            auto *treeModel = new QStandardItemModel(tree);
            for (int r = 0; r < 2; ++r)
            {
                auto *top = new QStandardItem(QStringLiteral("top%1").arg(r));
                for (int c = 0; c < 2; ++c)
                    top->appendRow(new QStandardItem(QStringLiteral("child%1.%2").arg(r).arg(c)));
                treeModel->appendRow(top);
            }
            tree->setModel(treeModel);
            tree->setFixedSize(360, 140);
            layout->addWidget(tree, 0, Qt::AlignLeft);
            show();
            // QVERIFY2 cannot be used in a constructor (it returns).
            if (!QTest::qWaitForWindowExposed(this))
                qWarning("fixture window was not exposed");
        }
    };

    struct RecorderHarness
    {
        std::unique_ptr<specter::Searcher> searcher = makeSearcher();
        specter::Recorder recorder{*searcher};

        // The listener grace period is off by default: tests read the bus directly.
        void start(bool raw = true, int listenGraceMs = 0)
        {
            specter::Recorder::Options o;
            o.recordRaw = raw;
            o.listenGraceMs = listenGraceMs;
            recorder.setOptions(o);
            recorder.start();
        }

        // Reads what the recorded gestures await, then returns every queued event.
        QList<specter::RecordedEvent> drain()
        {
            QTest::qWait(10);
            recorder.flush();
            QList<specter::RecordedEvent> out;
            while (auto e = recorder.bus().tryPop())
                out << *e;
            return out;
        }
    };
} // namespace fixture

#endif // SPECTER_TEST_RECORD_FIXTURE_H
