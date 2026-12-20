/* ----------------------------------- Local -------------------------------- */
#include "specter/service/mouse.h"

#include "specter/module.h"
#include "specter/server/call.h"
#include "specter/service/utils.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        using google::protobuf::Empty;

        Qt::MouseButton buttonOf(specter_proto::MouseButton button)
        {
            switch (button)
            {
            case specter_proto::MouseButton::RIGHT:
                return Qt::RightButton;
            case specter_proto::MouseButton::MIDDLE:
                return Qt::MiddleButton;
            default:
                return Qt::LeftButton;
            }
        }

        // Where a mouse event is, on the screen.
        template <typename REQUEST>
        QPoint pointOf(const REQUEST &request)
        {
            return QPoint(request.offset().x(), request.offset().y());
        }

        template <typename REQUEST>
        QPoint positionIn(QWidget *widget, const REQUEST &request)
        {
            return request.has_anchor() ? resolvePosition(widget, request.anchor())
                                        : resolvePosition(widget, request.offset());
        }

        Answer<Empty> pressButton(const specter_proto::MouseEvent &request)
        {
            return statusOf(
                [&]
                { return mouseController().pressAt(pointOf(request), buttonOf(request.button()), request.double_click()); });
        }

        Answer<Empty> releaseButton(const specter_proto::MouseEvent &request)
        {
            return statusOf([&] { return mouseController().releaseAt(pointOf(request), buttonOf(request.button())); });
        }

        Answer<Empty> clickButton(const specter_proto::MouseEvent &request)
        {
            return statusOf(
                [&]
                { return mouseController().clickAt(pointOf(request), buttonOf(request.button()), request.double_click()); });
        }

        Answer<Empty> moveCursor(const specter_proto::CursorMove &request)
        {
            return statusOf([&] { return mouseController().moveTo(pointOf(request)); });
        }

        Answer<Empty> scrollWheel(const specter_proto::WheelScroll &request)
        {
            return statusOf([&] { return mouseController().scroll(QPoint(request.delta_x(), request.delta_y())); });
        }

        Answer<Empty> clickOnObject(const specter_proto::ObjectClick &request)
        {
            const auto found = tryGetSingleWidget(request.object_id());
            auto *widget = found.second;
            if (!widget)
                return found.first;
            return statusOf(
                [&]
                {
                    return mouseController().clickOn(
                        widget, positionIn(widget, request), buttonOf(request.button()), request.double_click());
                });
        }

        Answer<Empty> hoverOverObject(const specter_proto::ObjectHover &request)
        {
            const auto found = tryGetSingleWidget(request.object_id());
            auto *widget = found.second;
            if (!widget)
                return found.first;
            return statusOf([&] { return mouseController().hoverOver(widget, positionIn(widget, request)); });
        }
    } // namespace

    /* ------------------------------- MouseService ----------------------------- */

    void MouseService::start(Calls &calls)
    {
        calls.input("MouseService.PressButton", this, &Async::RequestPressButton, pressButton);
        calls.input("MouseService.ReleaseButton", this, &Async::RequestReleaseButton, releaseButton);
        calls.input("MouseService.ClickButton", this, &Async::RequestClickButton, clickButton);
        calls.input("MouseService.MoveCursor", this, &Async::RequestMoveCursor, moveCursor);
        calls.input("MouseService.ScrollWheel", this, &Async::RequestScrollWheel, scrollWheel);
        calls.input("MouseService.ClickOnObject", this, &Async::RequestClickOnObject, clickOnObject);
        calls.input("MouseService.HoverOverObject", this, &Async::RequestHoverOverObject, hoverOverObject);
    }

} // namespace specter
