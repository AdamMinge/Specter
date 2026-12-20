#ifndef SPECTER_OBSERVE_TREE_OBSERVER_H
#define SPECTER_OBSERVE_TREE_OBSERVER_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QObject>
#include <QTimer>
/* ---------------------------------- Standard ------------------------------ */
#include <deque>
#include <unordered_map>
#include <vector>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/observe/tree/action.h"
#include "specter/search/searcher.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* -------------------------------- TreeObserver ---------------------------- */

    // Tells what happens to the tree of objects, starting with all that is there.
    //
    // For a new object: added, then renamed with its query; parents before children. For one that is gone: removed, and
    // before it everything that was in it. renamed also follows whenever the query of an object says something else.
    //
    // It learns of changes from the events of the application. An event only marks a place, and the place is looked at a
    // little later, because an object is announced while it is still being built. Not everything gives an event (a name, a
    // text of a hidden widget, a window that was never shown, a child whose parent blocks its events), so a slow round
    // through all objects finds what was missed. All work is done in small slices, the application goes on in between.
    class LIB_SPECTER_API TreeObserver : public QObject
    {
        Q_OBJECT

    public:
        explicit TreeObserver(const Searcher &searcher);
        ~TreeObserver() override;

        void start();
        void stop();
        [[nodiscard]] bool isObserving() const { return m_observing; }

        // While nobody can take what it tells: it goes on marking, and looks when it is resumed.
        void pause();
        void resume();

        // Whether all that was marked has been told; the slow round may still find something.
        [[nodiscard]] bool isSettled() const;

        bool eventFilter(QObject *object, QEvent *event) override;

    Q_SIGNALS:
        // Whoever listens must not stop it from in there.
        void actionReported(const TreeObservedAction &action);

    private:
        using Number = qulonglong;

        struct Known
        {
            Number parent = 0;
            std::vector<Number> children;
            QString path;
            uint order_index = 0;
            size_t fingerprint = 0; // of the query that was told last
            bool told = false;
            bool adrift = false; // its parent has it no longer, and nobody else has shown up yet
            bool look_at_children = false;
            bool look_at_query = false;
        };

        void lookSoon(int ms);
        void work();
        void lookAround();

        void markChildren(Number number);
        void markQuery(Number number);
        void markRoots();

        void compareRoots();
        void compareChildren(Number number);
        // `now`: the objects that are really there, in their order.
        void take(Number parent, const QObjectList &now, const std::vector<uint> &order);
        void tell(Number number);
        void describe(Number number);
        void settleAdrift();
        void remove(Number number);

        [[nodiscard]] Known *known(Number number);
        [[nodiscard]] QObject *objectOf(Number number) const;
        [[nodiscard]] ObjectPlace placeOf(const Known &known, const QObject *object);
        [[nodiscard]] bool hasSameChildren(const QObject *object, const Known &known) const;

    private:
        const Searcher &m_searcher;
        bool m_observing = false;
        bool m_paused = false;
        QTimer m_work_timer;
        QTimer m_round_timer;

        std::unordered_map<Number, Known> m_known;
        std::vector<Number> m_roots;

        bool m_look_at_roots = false;
        std::deque<Number> m_untold;
        std::deque<Number> m_children_to_look_at;
        std::deque<Number> m_queries_to_look_at;
        std::vector<Number> m_adrift;

        std::vector<Number> m_round; // what is left of the slow round
        int m_rests = 0;
    };

} // namespace specter

#endif // SPECTER_OBSERVE_TREE_OBSERVER_H
