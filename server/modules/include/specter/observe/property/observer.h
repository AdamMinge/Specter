#ifndef SPECTER_OBSERVE_PROPERTY_OBSERVER_H
#define SPECTER_OBSERVE_PROPERTY_OBSERVER_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QObject>
#include <QPointer>
#include <QTimer>
#include <QVariant>
/* ---------------------------------- Standard ------------------------------ */
#include <map>
#include <set>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/observe/property/action.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // The names of an object's properties, without those that would stop the application for long while it writes them down: a
    // large document as HTML and as Markdown.
    [[nodiscard]] LIB_SPECTER_API std::set<QByteArray> propertiesToLookAt(const QObject *object);

    /* ------------------------------ PropertyObserver -------------------------- */

    // Tells which properties of one object change after start(). It looks soon after the object got an event, and every
    // half second, because many properties change without one. Where reading takes long it looks less often: it is the
    // application's own thread that reads.
    class LIB_SPECTER_API PropertyObserver : public QObject
    {
        Q_OBJECT

    public:
        explicit PropertyObserver(QObject *object);
        ~PropertyObserver() override;

        void start();
        void stop();
        [[nodiscard]] bool isObserving() const { return m_observing; }

        // Nothing is looked at and told until resume(); what has changed in the meantime is told then.
        void pause();
        void resume();

        bool eventFilter(QObject *object, QEvent *event) override;

    Q_SIGNALS:
        void actionReported(const PropertyObservedAction &action);

    private:
        using Properties = std::map<QByteArray, QVariant>;

        void look();
        [[nodiscard]] Properties read();
        [[nodiscard]] int pauseOf(int ms) const;

    private:
        QPointer<QObject> m_object;
        bool m_observing = false;
        bool m_looking = false;
        qint64 m_took_ms = 0; // to read all properties, the last time
        QTimer m_look_timer;
        Properties m_properties;
    };

} // namespace specter

#endif // SPECTER_OBSERVE_PROPERTY_OBSERVER_H
