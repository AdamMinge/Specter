/* ----------------------------------- Local -------------------------------- */
#include "specter/module.h"

#include "specter/log/log.h"
#include "specter/search/strategy.h"
#include "specter/service/application.h"
#include "specter/service/keyboard.h"
#include "specter/service/marker.h"
#include "specter/service/mouse.h"
#include "specter/service/object.h"
#include "specter/service/previewer.h"
#include "specter/service/recorder.h"
/* --------------------------------- Standard ------------------------------- */
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter
{

    SpecterModule *SpecterModule::m_instance = nullptr;

    SpecterModule &SpecterModule::getInstance()
    {
        if (!m_instance)
            m_instance = new SpecterModule;

        return *m_instance;
    }

    void SpecterModule::deleteInstance()
    {
        delete std::exchange(m_instance, nullptr);
        // After the module is gone, so its destructors can still log.
        log::shutdown();
    }

    SpecterModule::SpecterModule()
        : m_searcher(std::make_unique<Searcher>()),
          m_recorder(std::make_unique<Recorder>(*m_searcher)),
          m_replayer(std::make_unique<Replayer>()),
          m_marker(std::make_unique<Marker>()),
          m_mouse_controller(std::make_unique<MouseController>()),
          m_keyboard_controller(std::make_unique<KeyboardController>()),
          m_server(std::make_unique<Server>())
    {
        m_server->registerService<ApplicationService>();
        m_server->registerService<RecorderService>();
        m_server->registerService<MarkerService>();
        m_server->registerService<ObjectService>();
        m_server->registerService<MouseService>();
        m_server->registerService<KeyboardService>();
        m_server->registerService<PreviewerService>();

        // What is quick to check and true of few objects comes first: the rest is not looked at then.
        m_searcher->addStrategy(std::make_unique<OrderIndexSearch>());
        m_searcher->addStrategy(std::make_unique<TypeSearch>());
        m_searcher->addStrategy(std::make_unique<PropertiesSearch>());
        m_searcher->addStrategy(std::make_unique<PathSearch>());

        m_replayer->setFindObject([this](const QString &id)
                                  { return m_searcher->getObject(ObjectId::fromString(id)); });
    }

    SpecterModule::~SpecterModule() = default;

    void SpecterModule::stop()
    {
        m_server->stop();
        m_server->closeStreams();
        m_marker->stop();
        m_recorder->requestStop();
    }

    Server &SpecterModule::getServer() const { return *m_server; }

    Marker &SpecterModule::getMarker() const { return *m_marker; }

    Searcher &SpecterModule::getSearcher() const { return *m_searcher; }

    MouseController &SpecterModule::getMouseController() const
    {
        return *m_mouse_controller;
    }

    KeyboardController &SpecterModule::getKeyboardController() const
    {
        return *m_keyboard_controller;
    }

    Recorder &SpecterModule::getRecorder() const { return *m_recorder; }

    Replayer &SpecterModule::getReplayer() const { return *m_replayer; }

} // namespace specter
