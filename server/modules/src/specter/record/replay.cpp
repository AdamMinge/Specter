/* ----------------------------------- Local -------------------------------- */
#include "specter/record/replay.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    void ReplayRegistry::add(const QByteArray &className, std::unique_ptr<ReplayHandler> handler)
    {
        m_handlers[className] = std::move(handler);
    }

    QList<ReplayHandler *> ReplayRegistry::handlersFor(const QObject *object) const
    {
        QList<ReplayHandler *> chain;
        for (auto *mo = object->metaObject(); mo; mo = mo->superClass())
            if (auto it = m_handlers.find(mo->className()); it != m_handlers.end())
                chain << it->second.get();
        return chain;
    }

    std::unique_ptr<ReplayRegistry> ReplayRegistry::createDefault()
    {
        auto registry = std::make_unique<ReplayRegistry>();
        registerWidgetReplays(*registry);
        registerButtonReplays(*registry);
        registerCalendarReplays(*registry);
        registerValueReplays(*registry);
        registerTextReplays(*registry);
        registerContainerReplays(*registry);
        registerMenuReplays(*registry);
        registerItemViewReplays(*registry);
        registerGraphicsViewReplays(*registry);
        return registry;
    }

} // namespace specter
