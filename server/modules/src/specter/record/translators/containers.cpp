/* ----------------------------------- Local -------------------------------- */
#include "specter/record/translator.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractButton>
#include <QSplitter>
#include <QTabBar>
#include <QToolBox>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        QStringList tabTexts(const QTabBar *bar)
        {
            QStringList out;
            for (int i = 0; i < bar->count(); ++i)
                out << bar->tabText(i);
            return out;
        }

        // The single move that turns `before` into `after`, or nothing.
        std::optional<QPair<int, int>> moveBetween(const QStringList &before, const QStringList &after)
        {
            if (before.size() != after.size())
                return std::nullopt;
            int first = 0;
            while (first < before.size() && before[first] == after[first])
                ++first;
            if (first == before.size())
                return std::nullopt;
            int last = before.size() - 1;
            while (before[last] == after[last])
                --last;
            QStringList forward = before;
            forward.move(first, last);
            if (forward == after)
                return QPair<int, int>(first, last);
            QStringList backward = before;
            backward.move(last, first);
            if (backward == after)
                return QPair<int, int>(last, first);
            return std::nullopt;
        }

        // Tab click -> selectItem, close button -> closeTab, drag -> moveTab.
        class TabBarTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *) override
            {
                auto *bar = qobject_cast<QTabBar *>(g.owner);
                if (!bar)
                    return Outcome::proceed();
                g.pre["index"] = bar->currentIndex();
                g.pre["texts"] = tabTexts(bar);
                g.pre["close"] = closeIndexOf(bar, g.receiver);
                // The application may write something else on the tab as soon as it is chosen.
                const int pressed = g.kind == Gesture::Kind::Mouse ? bar->tabAt(g.pos) : -1;
                g.pre["pressed"] = pressed;
                g.pre["entry"] = entryText(bar, pressed);
                return Outcome::proceed();
            }

            Outcome end(Gesture &g, QEvent *closing) override
            {
                const int close = g.pre.value("close", -1).toInt();
                if (close < 0)
                    return Outcome::deferred();
                auto *button = qobject_cast<QAbstractButton *>(g.receiver);
                if (!closing || !button || !button->isDown())
                    return Outcome::unhandled();
                return Outcome::ready({makeAction(actions::CloseTab, {{"index", close}})});
            }

            std::optional<QList<Action>> resolve(Gesture &g) override
            {
                auto *bar = qobject_cast<QTabBar *>(g.owner);
                if (!bar)
                    return std::nullopt;
                if (const auto move = moveBetween(g.pre.value("texts").toStringList(), tabTexts(bar)))
                    return QList<Action>{
                        makeAction(actions::MoveTab, {{"from", move->first}, {"to", move->second}})};
                const int now = bar->currentIndex();
                if (now == g.pre.value("index").toInt())
                    return std::nullopt;
                return QList<Action>{
                    chooseAction(now, now == g.pre.value("pressed").toInt() ? g.pre.value("entry").toString()
                                                                            : entryText(bar, now))};
            }

        private:
            static int closeIndexOf(const QTabBar *bar, const QWidget *receiver)
            {
                if (!receiver || receiver == bar || !qobject_cast<const QAbstractButton *>(receiver))
                    return -1;
                for (int i = 0; i < bar->count(); ++i)
                    if (bar->tabButton(i, QTabBar::RightSide) == receiver
                        || bar->tabButton(i, QTabBar::LeftSide) == receiver)
                        return i;
                return -1;
            }
        };

        class ToolBoxTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *) override
            {
                if (auto *tb = qobject_cast<QToolBox *>(g.owner))
                    g.pre["index"] = tb->currentIndex();
                return Outcome::proceed();
            }

            Outcome end(Gesture &, QEvent *) override { return Outcome::deferred(); }

            std::optional<QList<Action>> resolve(Gesture &g) override
            {
                auto *tb = qobject_cast<QToolBox *>(g.owner);
                if (!tb || tb->currentIndex() == g.pre.value("index").toInt())
                    return std::nullopt;
                return QList<Action>{
                    makeAction(actions::SetCurrentIndex, {{"index", tb->currentIndex()}})};
            }
        };

        // Dragging a splitter handle: moveSplitter{index, position}.
        class SplitterTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *) override
            {
                auto *sp = qobject_cast<QSplitter *>(g.owner);
                if (!sp)
                    return Outcome::proceed();
                g.pre["sizes"] = QVariant::fromValue(sp->sizes());
                g.pre["handle"] = handleIndex(sp, g.receiver);
                return Outcome::proceed();
            }

            Outcome end(Gesture &, QEvent *) override { return Outcome::deferred(); }

            std::optional<QList<Action>> resolve(Gesture &g) override
            {
                auto *sp = qobject_cast<QSplitter *>(g.owner);
                const int index = g.pre.value("handle", -1).toInt();
                if (!sp || index < 1 || sp->sizes() == g.pre.value("sizes").value<QList<int>>())
                    return std::nullopt;
                const QPoint at = sp->handle(index)->pos();
                const int position = sp->orientation() == Qt::Horizontal ? at.x() : at.y();
                return QList<Action>{
                    makeAction(actions::MoveSplitter, {{"index", index}, {"position", position}})};
            }

        private:
            static int handleIndex(const QSplitter *sp, const QWidget *receiver)
            {
                for (int i = 1; i < sp->count(); ++i)
                    if (sp->handle(i) == receiver)
                        return i;
                return -1;
            }
        };
    } // namespace

    void registerContainerTranslators(TranslatorRegistry &registry)
    {
        registry.add("QTabBar", std::make_unique<TabBarTranslator>());
        registry.add("QToolBox", std::make_unique<ToolBoxTranslator>());
        registry.add("QSplitter", std::make_unique<SplitterTranslator>());
    }

} // namespace specter
