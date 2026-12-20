#ifndef SPECTER_MODULE_H
#define SPECTER_MODULE_H

/* --------------------------------- Standard ------------------------------- */
#include <memory>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
#include "specter/input/keyboard.h"
#include "specter/input/mouse.h"
#include "specter/mark/marker.h"
#include "specter/record/recorder.h"
#include "specter/record/replayer.h"
#include "specter/search/searcher.h"
#include "specter/server/server.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* ------------------------------- SpecterModule ----------------------------- */

    class LIB_SPECTER_API SpecterModule
    {
    public:
        // Made by the first call, in the GUI thread.
        [[nodiscard]] static SpecterModule &getInstance();
        [[nodiscard]] static bool hasInstance() { return m_instance != nullptr; }
        static void deleteInstance();

    public:
        ~SpecterModule();

        // The application ends: no client is served any more, and nothing listens to the application's events. The objects
        // stay, for one of their functions may wait for the end of a dialog further down on the stack.
        void stop();

        [[nodiscard]] Server &getServer() const;
        [[nodiscard]] Marker &getMarker() const;
        [[nodiscard]] Searcher &getSearcher() const;
        [[nodiscard]] MouseController &getMouseController() const;
        [[nodiscard]] KeyboardController &getKeyboardController() const;
        [[nodiscard]] Recorder &getRecorder() const;
        [[nodiscard]] Replayer &getReplayer() const;

    protected:
        explicit SpecterModule();

    private:
        // Deleted by deleteInstance() only. The end of the process must not do it: the GUI and other threads are gone by
        // then, and on Windows the server would wait for one of them forever.
        static SpecterModule *m_instance;

        // Declaration order is construction order (destruction is the reverse):
        // the recorder keeps a reference to the searcher, and the server is torn down
        // first because draining its open calls may still reach the recorder.
        std::unique_ptr<Searcher> m_searcher;
        std::unique_ptr<Recorder> m_recorder;
        std::unique_ptr<Replayer> m_replayer;
        std::unique_ptr<Marker> m_marker;
        std::unique_ptr<MouseController> m_mouse_controller;
        std::unique_ptr<KeyboardController> m_keyboard_controller;
        std::unique_ptr<Server> m_server;
    };

    inline Server &server() { return SpecterModule::getInstance().getServer(); }

    inline Marker &marker() { return SpecterModule::getInstance().getMarker(); }

    inline Searcher &searcher()
    {
        return SpecterModule::getInstance().getSearcher();
    }

    inline MouseController &mouseController()
    {
        return SpecterModule::getInstance().getMouseController();
    }

    inline KeyboardController &keyboardController()
    {
        return SpecterModule::getInstance().getKeyboardController();
    }

} // namespace specter

#endif // SPECTER_MODULE_H
