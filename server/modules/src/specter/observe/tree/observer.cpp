/* ----------------------------------- Local -------------------------------- */
#include "specter/observe/tree/observer.h"

#include "specter/log/log.h"
#include "specter/search/utils.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QActionEvent>
#include <QCoreApplication>
#include <QElapsedTimer>
#include <QHash>
#include <QMenu>
#include <QSet>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        constexpr int kGatherMs = 50;    // one change seldom comes alone
        constexpr int kSliceMs = 8;      // of work, before the application gets its turn
        constexpr int kRoundEveryMs = 250;
        constexpr qint64 kRoundNs = 2'000'000; // of every kRoundEveryMs
        constexpr int kRootsEvery = 4;   // rounds

        // What the query of an object says, as a number: reading it is cheap, writing the query is not.
        size_t fingerprintOf(const QObject *object, const ObjectPlace &place)
        {
            size_t print = qHashMulti(
                0, QByteArrayView(object->metaObject()->className()), place.path, place.order_index);
            // The set's order is not the same for every set, but always for the same one, and every type has its own.
            for (const auto &name : PropertiesSearch::getUsedProperties(object))
            {
                const auto value = object->property(name.toUtf8().constData());
                switch (value.typeId())
                {
                case QMetaType::QString:
                    print = qHashMulti(print, value.toString());
                    break;
                case QMetaType::Bool:
                case QMetaType::Int:
                    print = qHashMulti(print, value.toInt());
                    break;
                default:
                    print = qHashMulti(print, value.isValid(), value.toString());
                    break;
                }
            }
            return print;
        }
    } // namespace

    /* -------------------------------- TreeObserver ---------------------------- */

    TreeObserver::TreeObserver(const Searcher &searcher) : m_searcher(searcher)
    {
        m_work_timer.setSingleShot(true);
        connect(&m_work_timer, &QTimer::timeout, this, &TreeObserver::work);
        m_round_timer.setInterval(kRoundEveryMs);
        connect(&m_round_timer, &QTimer::timeout, this, &TreeObserver::lookAround);
    }

    TreeObserver::~TreeObserver() { stop(); }

    void TreeObserver::start()
    {
        if (m_observing)
            return;
        m_observing = true;
        qCDebug(log::lcObserve, "tree observer started");
        QCoreApplication::instance()->installEventFilter(this);
        m_round_timer.start();
        m_look_at_roots = true;
        lookSoon(0);
    }

    void TreeObserver::stop()
    {
        if (!m_observing)
            return;
        m_observing = false;
        qCDebug(log::lcObserve, "tree observer stopped");
        if (auto *app = QCoreApplication::instance())
            app->removeEventFilter(this);
        m_work_timer.stop();
        m_round_timer.stop();
        m_known.clear();
        m_roots.clear();
        m_untold.clear();
        m_children_to_look_at.clear();
        m_queries_to_look_at.clear();
        m_adrift.clear();
        m_round.clear();
    }

    void TreeObserver::pause()
    {
        m_paused = true;
        m_work_timer.stop();
    }

    void TreeObserver::resume()
    {
        if (!std::exchange(m_paused, false))
            return;
        if (m_observing && !isSettled())
            lookSoon(0);
    }

    bool TreeObserver::isSettled() const
    {
        return !m_look_at_roots && m_untold.empty() && m_children_to_look_at.empty() &&
               m_queries_to_look_at.empty() && m_adrift.empty();
    }

    /* ----------------------------------- Marking ------------------------------ */

    // Sees every event of the GUI thread. It may be about an object that is being built or deleted: only its address counts.
    bool TreeObserver::eventFilter(QObject *object, QEvent *event)
    {
        switch (event->type())
        {
        case QEvent::ChildAdded:
        case QEvent::ChildRemoved:
            markChildren(m_searcher.findId(object).number());
            break;
        case QEvent::ZOrderChange: // raise() and lower() change the order of the children
            if (object->parent())
                markChildren(m_searcher.findId(object->parent()).number());
            break;
        case QEvent::ParentChange:
            if (object->parent())
                markChildren(m_searcher.findId(object->parent()).number());
            else
                markRoots();
            break;
        case QEvent::Polish:
        case QEvent::Show:
            if (object->isWidgetType() && !object->parent() && m_searcher.findId(object).isNull())
                markRoots();
            markQuery(m_searcher.findId(object).number());
            break;
        // The texts have no event of their own, but a widget that shows another one is painted.
        case QEvent::Paint:
        case QEvent::Hide:
        case QEvent::ShowToParent:
        case QEvent::HideToParent:
        case QEvent::EnabledChange:
        case QEvent::WindowTitleChange:
            markQuery(m_searcher.findId(object).number());
            break;
        case QEvent::ActionAdded:
        case QEvent::ActionChanged:
        {
            auto *action = static_cast<QActionEvent *>(event)->action();
            markQuery(m_searcher.findId(action).number());
            if (const auto *menu = action->menu()) // its title is the text of its action
                markQuery(m_searcher.findId(menu).number());
            break;
        }
        default:
            break;
        }
        return false;
    }

    void TreeObserver::lookSoon(int ms)
    {
        if (m_paused || !m_observing)
            return;
        if (!m_work_timer.isActive() || m_work_timer.remainingTime() > ms)
            m_work_timer.start(ms);
    }

    void TreeObserver::markRoots()
    {
        m_look_at_roots = true;
        lookSoon(kGatherMs);
    }

    void TreeObserver::markChildren(Number number)
    {
        auto *entry = known(number);
        if (!entry || std::exchange(entry->look_at_children, true))
            return;
        m_children_to_look_at.push_back(number);
        lookSoon(kGatherMs);
    }

    void TreeObserver::markQuery(Number number)
    {
        auto *entry = known(number);
        if (!entry || std::exchange(entry->look_at_query, true))
            return;
        m_queries_to_look_at.push_back(number);
        lookSoon(kGatherMs);
    }

    /* ----------------------------------- Looking ------------------------------ */

    void TreeObserver::work()
    {
        const auto next = [](std::deque<Number> &queue)
        {
            const auto number = queue.front();
            queue.pop_front();
            return number;
        };

        QElapsedTimer timer;
        timer.start();
        // `actionReported` may pause or stop it.
        while (m_observing && !m_paused && !isSettled())
        {
            if (timer.elapsed() >= kSliceMs)
            {
                lookSoon(0);
                return;
            }
            // New objects first: what is told about others may name them.
            if (std::exchange(m_look_at_roots, false))
                compareRoots();
            else if (!m_untold.empty())
                tell(next(m_untold));
            else if (!m_children_to_look_at.empty())
                compareChildren(next(m_children_to_look_at));
            else if (!m_adrift.empty())
                settleAdrift();
            else
                describe(next(m_queries_to_look_at));
        }
    }

    // The safety net. It only marks what it finds.
    void TreeObserver::lookAround()
    {
        if (m_paused || !isSettled())
            return;
        if (++m_rests >= kRootsEvery)
        {
            m_rests = 0;
            m_look_at_roots = true;
        }
        if (m_round.empty())
        {
            m_round.reserve(m_known.size());
            for (const auto &[number, entry] : m_known)
                m_round.push_back(number);
        }

        QElapsedTimer timer;
        timer.start();
        while (!m_round.empty() && timer.nsecsElapsed() < kRoundNs)
        {
            const auto number = m_round.back();
            m_round.pop_back();
            auto *entry = known(number);
            if (!entry)
                continue;
            const auto *object = objectOf(number);
            if (!object)
            {
                if (entry->parent)
                    markChildren(entry->parent);
                else
                    markRoots();
                continue;
            }
            if (!hasSameChildren(object, *entry))
                markChildren(number);
            if (fingerprintOf(object, placeOf(*entry, object)) != entry->fingerprint)
                markQuery(number);
        }
        if (!isSettled())
            lookSoon(0);
    }

    bool TreeObserver::hasSameChildren(const QObject *object, const Known &entry) const
    {
        const auto &children = object->children();
        return size_t(children.size()) == entry.children.size() &&
               std::equal(
                   children.begin(), children.end(), entry.children.begin(),
                   [this](const QObject *child, Number number)
                   { return m_searcher.findId(child).number() == number; });
    }

    void TreeObserver::compareRoots()
    {
        const auto windows = getTopLevelObjects();
        // As OrderIndexSearch does: a window is counted among those its path cannot tell apart.
        QHash<std::pair<QString, QByteArray>, uint> counts;
        std::vector<uint> order;
        order.reserve(size_t(windows.size()));
        for (const auto *window : windows)
            order.push_back(
                counts[{window->objectName(), QByteArray(window->metaObject()->className())}]++);

        for (auto *window : windows)
            if (!known(m_searcher.findId(window).number()))
                connect(
                    window, &QObject::destroyed, this, &TreeObserver::markRoots,
                    Qt::UniqueConnection);
        take(0, windows, order);
    }

    void TreeObserver::compareChildren(Number number)
    {
        auto *entry = known(number);
        if (!entry)
            return;
        entry->look_at_children = false;
        const auto *object = objectOf(number);
        if (!object)
        {
            // Its parent does not have it any more either.
            if (entry->parent)
                markChildren(entry->parent);
            else
                markRoots();
            return;
        }

        const auto now = object->children();
        std::vector<uint> order(static_cast<size_t>(now.size()));
        for (size_t i = 0; i < order.size(); ++i)
            order[i] = uint(i);
        take(number, now, order);
    }

    void TreeObserver::take(
        Number parent, const QObjectList &now, const std::vector<uint> &order)
    {
        std::vector<Number> children;
        children.reserve(size_t(now.size()));
        for (qsizetype i = 0; i < now.size(); ++i)
        {
            const auto number = m_searcher.getId(now[i]).number();
            if (!number)
                continue;
            children.push_back(number);

            const auto [it, is_new] = m_known.try_emplace(number);
            auto &child = it->second;
            child.adrift = false;
            if (is_new)
                m_untold.push_back(number);
            if (!child.told)
            {
                child.parent = parent;
                child.order_index = order[size_t(i)];
                continue;
            }
            if (child.parent != parent)
            {
                auto *from = known(child.parent);
                auto &siblings = from ? from->children : m_roots;
                std::erase(siblings, number);
                child.parent = parent;
                child.order_index = order[size_t(i)];
                Q_EMIT actionReported(
                    TreeObservedAction::ObjectReparented{ObjectId(number), ObjectId(parent)});
                markQuery(number);
            }
            else if (child.order_index != order[size_t(i)])
            {
                child.order_index = order[size_t(i)];
                markQuery(number);
            }
        }

        auto *entry = known(parent);
        if (parent && !entry)
            return;
        auto before = std::exchange(entry ? entry->children : m_roots, std::move(children));
        for (const auto number : before)
        {
            auto *child = known(number);
            if (!child || child->parent != parent)
                continue;
            const auto &after = entry ? entry->children : m_roots;
            // Most children stay where they were, so the place to look first is the old one.
            const size_t place = child->order_index;
            if (place < after.size() && after[place] == number)
                continue;
            if (std::find(after.begin(), after.end(), number) != after.end())
                continue;

            child->adrift = true;
            m_adrift.push_back(number);
            // Its new place gives an event too, but not when the parent blocks them.
            if (const auto *object = objectOf(number))
            {
                if (object->parent())
                    markChildren(m_searcher.findId(object->parent()).number());
                else if (object->isWidgetType())
                    markRoots();
            }
        }
    }

    void TreeObserver::tell(Number number)
    {
        auto *entry = known(number);
        if (!entry || entry->told)
            return;
        const auto *object = objectOf(number);
        if (!object)
        {
            // It came and went: nobody has to know.
            if (auto *parent = known(entry->parent))
                std::erase(parent->children, number);
            else
                std::erase(m_roots, number);
            remove(number);
            return;
        }
        entry->told = true;
        const auto has_children = !object->children().isEmpty();
        Q_EMIT actionReported(
            TreeObservedAction::ObjectAdded{ObjectId(number), ObjectId(entry->parent)});
        describe(number);
        if (has_children)
            markChildren(number);
    }

    void TreeObserver::describe(Number number)
    {
        auto *entry = known(number);
        if (!entry)
            return;
        entry->look_at_query = false;
        const auto *object = objectOf(number);
        if (!object || !entry->told)
            return;

        const auto place = placeOf(*entry, object);
        const auto fingerprint = fingerprintOf(object, place);
        if (fingerprint == entry->fingerprint)
            return;
        entry->fingerprint = fingerprint;
        if (entry->path != place.path)
        {
            entry->path = place.path;
            for (const auto child : entry->children)
                markQuery(child);
        }
        Q_EMIT actionReported(
            TreeObservedAction::ObjectRenamed{ObjectId(number), m_searcher.getQuery(object, place)});
    }

    ObjectPlace TreeObserver::placeOf(const Known &entry, const QObject *object)
    {
        const auto *parent = known(entry.parent);
        const auto name = PathSearch::nameInPath(object);
        return {parent ? parent->path + QLatin1Char('/') + name : name, entry.order_index};
    }

    // All places that were marked have been looked at: what no one has taken by now is gone.
    void TreeObserver::settleAdrift()
    {
        for (const auto number : std::exchange(m_adrift, {}))
            if (const auto *entry = known(number); entry && entry->adrift)
                remove(number);
    }

    void TreeObserver::remove(Number number)
    {
        // Children before their parents, without recursion: a tree may be deep.
        std::vector<Number> order{number};
        for (size_t i = 0; i < order.size(); ++i)
            if (const auto *entry = known(order[i]))
                for (const auto child : entry->children)
                    if (const auto *below = known(child); below && below->parent == order[i])
                        order.push_back(child);
        for (auto it = order.rbegin(); it != order.rend(); ++it)
        {
            const auto *entry = known(*it);
            if (!entry)
                continue;
            const auto told = entry->told;
            m_known.erase(*it);
            if (told)
                Q_EMIT actionReported(TreeObservedAction::ObjectRemoved{ObjectId(*it)});
        }
    }

    TreeObserver::Known *TreeObserver::known(Number number)
    {
        const auto it = m_known.find(number);
        return it == m_known.end() ? nullptr : &it->second;
    }

    QObject *TreeObserver::objectOf(Number number) const
    {
        return m_searcher.getObject(ObjectId(number));
    }

} // namespace specter
