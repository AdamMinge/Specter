"""`m` of a test script: the application's objects, what a user does with them, and checks."""
from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from typing import Any

import grpc
from google.protobuf.empty_pb2 import Empty

from specter.client.application import CLOSE_GRACE_S, WHILE_CLOSING, StartedApplication
from specter.client.client import Client, ConnectionLost, rpc_message
from specter.client.process import tells_crash
from specter.proto.specter_pb2 import (
    CursorMove,
    MouseEvent,
    ObjectClick,
    ObjectHover,
    ObjectId,
    ObjectTextInput,
    Offset,
    TextInput,
    WheelScroll,
)
from specter.proto.utils import create_key_event, create_mouse_button, create_position, xy
from specter.scripts import applications, report
from specter.scripts.actions import Actions
from specter.scripts.base import POLL_S, TIMEOUT_S
from specter.scripts.checks import Checks, equal
from specter.scripts.errors import ReplayError, symbol_of
from specter.scripts.items import Item
from specter.scripts.wrappers import ObjectWrapper

__all__ = ["Item", "ReplayError", "ScriptModule", "equal", "symbol_of"]


class ScriptModule(Actions, Checks):
    """The application a script works with. `main(m)` gets one; `ScriptModule(client)` makes one for a connection.

    Objects are named by queries, which `names.py`, the object map, gives names to: `m.click(names.addButton)`.
    """

    def __init__(self, client: Client, timeout: float = TIMEOUT_S):
        super().__init__(client, timeout)
        client.find_process()  # so that its end can be explained
        report.current().camera = self._failure_picture
        self._started: StartedApplication | None = None  # by a script, with `startApplication`
        self._started_by: ScriptModule | None = None

    # ---- applications ---------------------------------------------------------

    def startApplication(self, path: str = "", args: str | Sequence[str] | None = None, folder: str = "",
                         environment: Mapping[str, str] | None = None) -> ScriptModule:
        """Start another application, or the suite's once more without `path`, and return an `m` for it.

            other = m.startApplication()
            other.setText(names.nameEdit, "Bob")
            other.close()

        `args`: a list, or one text as on a command line; None: those of the suite, for the suite's application. A path
        that is not absolute starts beside the test. `folder`: where it runs (where it is, when you say nothing).
        `environment`: variables it gets beside your own. What a test has started ends with it.
        """
        started = applications.start(path, args, folder, environment)
        report.current().add("step", f"startApplication {started.name}", f"PID {started.pid}")
        module = ScriptModule(started.client, self.timeout)
        module._started, module._started_by = started, self
        # Every runner closes the connection at the end of a test, whatever happened in it.
        self._client.closing.connect(lambda: applications.end(started))
        return module

    def close(self, timeout: float | None = None) -> str:
        """Ask the application to quit, and wait until it has ended. Returns "" when all went well, else what did not.
        `timeout`: how many seconds it may take; as many as the suite says when you say nothing.

        An application from `startApplication` that does not end in time is ended. The one under test is left as it is,
        because it may be asking something, such as whether to save.
        """
        report.current().add("step", "close")
        if self._started is not None and self._started_by is not None:
            reason = applications.end(self._started, timeout)
            report.current().camera = self._started_by._failure_picture
        else:
            reason = self._quit(CLOSE_GRACE_S if timeout is None else timeout)
        if tells_crash(reason) and not reason.endswith(WHILE_CLOSING):
            report.current().add("fail", "The application had ended before it was closed", reason)
        elif reason:
            report.current().add("log", "The application did not end cleanly", reason)
        return reason

    def _quit(self, timeout: float) -> str:
        client = self._client
        try:
            client.need("quit")
            client.application_stub.Quit(Empty(), timeout=max(timeout, 1.0))
        except ConnectionLost:
            return ""  # it has ended already
        except grpc.RpcError as e:
            return rpc_message(e)
        deadline = time.monotonic() + timeout
        while client.is_connected():
            report.current().checkpoint()
            if time.monotonic() >= deadline:
                return f"It was asked to quit and still runs after {timeout:g} seconds. It may have asked something, such as " \
                       "whether to save."
            time.sleep(min(POLL_S, 0.05))
        return ""

    # ---- objects ------------------------------------------------------------

    def waitForObject(self, object_query: str, timeout: float | None = None) -> ObjectWrapper:
        """Wait until exactly one object matches the query, and return it. Its properties and methods are attributes:
        `m.waitForObject(names.ageSpin).value`. Raises TimeoutError when there is none, or when there are several."""
        found = ObjectWrapper.create_wrapper_object(self._client, self._wait_for_id(object_query, self._seconds(timeout)))
        found._symbol = symbol_of(object_query)
        return found

    def exists(self, query: str) -> bool:
        """Whether an object matches the query right now."""
        return bool(self._find(query))

    def _id_of(self, object: ObjectWrapper | str) -> ObjectId:
        return ObjectId(id=self._wait_for_id(object, self._seconds(None)) if isinstance(object, str) else object.id)

    # ---- mouse and keyboard, at positions of the screen -----------------------

    def pressMouseButton(self, pos: Any, button: Any, double_click: bool = False) -> None:
        """Press a mouse button at a place of the screen: `m.pressMouseButton((100, 80), "left")`."""
        self._client.mouse_stub.PressButton(self._mouse_event(pos, button, double_click))

    def releaseMouseButton(self, pos: Any, button: Any) -> None:
        """Release a mouse button at a place of the screen."""
        self._client.mouse_stub.ReleaseButton(self._mouse_event(pos, button))

    def clickMouseButton(self, pos: Any, button: Any, double_click: bool = False) -> None:
        """Click a place of the screen."""
        self._client.mouse_stub.ClickButton(self._mouse_event(pos, button, double_click))

    @staticmethod
    def _mouse_event(pos: Any, button: Any, double_click: bool | None = None) -> MouseEvent:
        x, y = xy(pos)
        return MouseEvent(offset=Offset(x=x, y=y), button=create_mouse_button(button), double_click=double_click)

    def moveCursor(self, pos: Any) -> None:
        """Move the mouse to a place of the screen."""
        x, y = xy(pos)
        self._client.mouse_stub.MoveCursor(CursorMove(offset=Offset(x=x, y=y)))

    def scrollWheel(self, delta: Any) -> None:
        """Turn the mouse wheel where the mouse is: (0, -120) is one notch down."""
        x, y = xy(delta)
        self._client.mouse_stub.ScrollWheel(WheelScroll(delta_x=x, delta_y=y))

    def pressKey(self, key: Any, mods: Any = 0) -> None:
        """Press a key: `m.pressKey(Qt.Key_A, Qt.ControlModifier)`."""
        self._client.keyboard_stub.PressKey(create_key_event(key, mods))

    def releaseKey(self, key: Any, mods: Any = 0) -> None:
        """Release a key."""
        self._client.keyboard_stub.ReleaseKey(create_key_event(key, mods))

    def tapKey(self, key: Any, mods: Any = 0) -> None:
        """Press and release a key."""
        self._client.keyboard_stub.TapKey(create_key_event(key, mods))

    def enterText(self, text: str) -> None:
        """Type a text, into whatever has the keyboard."""
        self._client.keyboard_stub.EnterText(TextInput(text=text))

    def clickObject(self, object: ObjectWrapper | str, pos_or_anchor: Any = None, button: Any = "left",
                    double_click: bool = False) -> None:
        """Click an object (or the one a query finds) with the mouse: in its middle, at a place in it, or at an `Anchor`."""
        self._client.mouse_stub.ClickOnObject(ObjectClick(
            object_id=self._id_of(object), button=create_mouse_button(button), double_click=double_click,
            **create_position(pos_or_anchor)))

    def hoverObject(self, object: ObjectWrapper | str, pos_or_anchor: Any = None) -> None:
        """Move the mouse over an object (or the one a query finds)."""
        self._client.mouse_stub.HoverOverObject(
            ObjectHover(object_id=self._id_of(object), **create_position(pos_or_anchor)))

    def enterTextIntoObject(self, object: ObjectWrapper | str, text: str) -> None:
        """Click an object (or the one a query finds) and type a text."""
        self._client.keyboard_stub.EnterTextIntoObject(ObjectTextInput(object_id=self._id_of(object), text=text))
