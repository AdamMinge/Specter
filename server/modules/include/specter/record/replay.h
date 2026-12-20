#ifndef SPECTER_RECORD_REPLAY_H
#define SPECTER_RECORD_REPLAY_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QByteArray>
#include <QList>
#include <QObject>
#include <QString>
#include <QVariantMap>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <map>
#include <memory>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/record/event.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    struct ReplayOutcome
    {
        bool handled = false;
        QString error;

        static ReplayOutcome unsupported() { return {}; }
        static ReplayOutcome ok() { return {true, {}}; }
        static ReplayOutcome fail(QString message) { return {true, std::move(message)}; }
    };

    // Performs a semantic action (setText, selectItem, ...) on a widget family.
    // Independent of recording.
    class LIB_SPECTER_API ReplayHandler
    {
    public:
        virtual ~ReplayHandler() = default;
        [[nodiscard]] virtual ReplayOutcome replay(
            QWidget *widget, const QString &action, const QVariantMap &args) const = 0;
    };

    // Handlers by Qt class name; handlersFor() lists the most specific first.
    class LIB_SPECTER_API ReplayRegistry
    {
    public:
        ReplayRegistry() = default;
        ReplayRegistry(const ReplayRegistry &) = delete;
        ReplayRegistry &operator=(const ReplayRegistry &) = delete;

        void add(const QByteArray &className, std::unique_ptr<ReplayHandler> handler);
        [[nodiscard]] QList<ReplayHandler *> handlersFor(const QObject *object) const;

        [[nodiscard]] static std::unique_ptr<ReplayRegistry> createDefault();

    private:
        std::map<QByteArray, std::unique_ptr<ReplayHandler>> m_handlers;
    };

    // Registration, one per file in replays/. A handler is only called for widgets of the class it is registered for.
    void registerWidgetReplays(ReplayRegistry &registry);
    void registerButtonReplays(ReplayRegistry &registry);
    void registerCalendarReplays(ReplayRegistry &registry);
    void registerValueReplays(ReplayRegistry &registry);
    void registerTextReplays(ReplayRegistry &registry);
    void registerContainerReplays(ReplayRegistry &registry);
    void registerMenuReplays(ReplayRegistry &registry);
    void registerItemViewReplays(ReplayRegistry &registry);
    void registerGraphicsViewReplays(ReplayRegistry &registry);

} // namespace specter

#endif // SPECTER_RECORD_REPLAY_H
