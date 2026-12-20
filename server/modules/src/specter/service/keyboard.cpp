/* ----------------------------------- Local -------------------------------- */
#include "specter/service/keyboard.h"

#include "specter/input/utils.h"
#include "specter/module.h"
#include "specter/server/call.h"
#include "specter/service/utils.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        using google::protobuf::Empty;

        Qt::KeyboardModifiers modifiersOf(const specter_proto::KeyEvent &request)
        {
            Qt::KeyboardModifiers modifiers = Qt::NoModifier;
            modifiers.setFlag(Qt::ControlModifier, request.ctrl());
            modifiers.setFlag(Qt::AltModifier, request.alt());
            modifiers.setFlag(Qt::ShiftModifier, request.shift());
            modifiers.setFlag(Qt::MetaModifier, request.meta());
            return modifiers;
        }

        // `key`: the function of the keyboard that does it.
        template <typename KEY>
        Answer<Empty> useKey(const char *action, const specter_proto::KeyEvent &request, KEY key)
        {
            auto *target = getTargetWidget();
            if (!target)
                return badRequest(QStringLiteral("Failed to %1 key: no active or focused widget found")
                                      .arg(QLatin1String(action)));
            return statusOf(
                [&]
                {
                    return (keyboardController().*key)(
                        target, static_cast<Qt::Key>(request.key_code()), modifiersOf(request));
                });
        }

        Answer<Empty> pressKey(const specter_proto::KeyEvent &request)
        {
            return useKey("press", request, &KeyboardController::pressKey);
        }

        Answer<Empty> releaseKey(const specter_proto::KeyEvent &request)
        {
            return useKey("release", request, &KeyboardController::releaseKey);
        }

        Answer<Empty> tapKey(const specter_proto::KeyEvent &request)
        {
            return useKey("tap", request, &KeyboardController::tapKey);
        }

        Answer<Empty> enterText(const specter_proto::TextInput &request)
        {
            auto *target = getTargetWidget();
            if (!target)
                return badRequest("Failed to enter text: no active or focused widget found");
            return statusOf(
                [&] { return keyboardController().enterText(target, QString::fromStdString(request.text())); });
        }

        Answer<Empty> enterTextIntoObject(const specter_proto::ObjectTextInput &request)
        {
            const auto found = tryGetSingleWidget(request.object_id());
            if (!found.second)
                return found.first;
            return statusOf(
                [&] { return keyboardController().enterText(found.second, QString::fromStdString(request.text())); });
        }
    } // namespace

    /* ------------------------------ KeyboardService --------------------------- */

    void KeyboardService::start(Calls &calls)
    {
        calls.input("KeyboardService.PressKey", this, &Async::RequestPressKey, pressKey);
        calls.input("KeyboardService.ReleaseKey", this, &Async::RequestReleaseKey, releaseKey);
        calls.input("KeyboardService.TapKey", this, &Async::RequestTapKey, tapKey);
        calls.input("KeyboardService.EnterText", this, &Async::RequestEnterText, enterText);
        calls.input(
            "KeyboardService.EnterTextIntoObject", this, &Async::RequestEnterTextIntoObject, enterTextIntoObject);
    }

} // namespace specter
