"""What a user does with the objects of the application: the actions the recorder writes into a script."""
from __future__ import annotations

from typing import Any

import grpc

from specter.client.client import rpc_message
from specter.client.utils import convert_to_value
from specter.proto.specter_pb2 import ItemRequest, ItemsRequest, ObjectId, RecorderPerformRequest
from specter.scripts import report
from specter.scripts.base import ScriptBase
from specter.scripts.errors import ReplayError, symbol_of
from specter.scripts.items import Item, path_of, place_below, texts_of

# Minimum deadline of one RecorderService.Perform call, in seconds.
PERFORM_DEADLINE_S = 30.0
# What the server says when the same action may well work a moment later. Nothing has happened yet then.
NOT_YET = (" is disabled", " is blocked by the dialog ", "widget is hidden", "item is hidden", "tab is hidden", "object not found",
           "object was destroyed before the replay ran", "index out of range", "There is no item in row ")
NO_BUTTON = ("action 'click' is not supported by ", "QAction only supports 'trigger'")
MAX_TEXTS = 20


class _NotThere(Exception):
    """There is no such item, at least not yet."""


class Actions(ScriptBase):
    """Every action waits for its object, and until that is enabled; `timeout` is how long, else `m.timeout`."""

    def perform(self, query: str, action: str, timeout: float | None = None, **args: Any) -> None:
        """Do one action by its name in the protocol, waiting for the object and until it is enabled.

        Raises TimeoutError when the object is not found in time, and ReplayError when the action does not work. An
        action that opens a dialog or a menu has worked as soon as that is open, and the next line can use it.
        """
        self._perform(query, action, args, timeout)

    def _perform(self, query: str, action: str, args: dict[str, Any], timeout: float | None = None,
                 target: str | None = None, shown: dict[str, Any] | None = None) -> None:
        """`target` is the query of a second object, whose id becomes the argument of that name."""
        seconds = self._seconds(timeout)
        # The server answers when the action has returned, or after a fraction of a second when it goes on in an event
        # loop of its own (it opened a dialog or a menu).
        deadline = max(seconds, PERFORM_DEADLINE_S)
        described = {**({"target": _Symbol(symbol_of(target))} if target is not None else {}), **(shown or args)}
        what = f"{action} {symbol_of(query)}"
        report.current().add("step", what, ", ".join(f"{k}={v!r}" for k, v in described.items()))
        missing: list[tuple[str, int]] = []  # which query found how many, when not exactly one
        refused = ""

        def done() -> bool:
            nonlocal refused
            missing.clear()
            ids = []
            for wanted in (query, *([target] if target is not None else [])):
                found = self._find(wanted)
                if len(found) != 1:
                    missing.append((wanted, len(found)))
                    return False
                ids.append(found[0])
            self._last_object = ids[0]
            values = {**args, **({"target": ids[1]} if target is not None else {})}
            try:
                if values.get("item"):
                    self._look_for(ids[0], query, values["item"], values.get("column"))
                if values.get("target_item") and target is not None:
                    self._look_for(ids[1], target, values["target_item"])
            except _NotThere as e:
                refused = str(e)
                return False
            refused = self._ask_for(ids[0], action, values, deadline)
            if action == "click" and refused.startswith(NO_BUTTON):
                for _ in range(int(args.get("times", 1))):
                    refused = self._ask_for(ids[0], *self._click_on(ids[0], args.get("modifiers", "")), deadline)
                    if refused:
                        break
            if refused and not any(words in refused for words in NOT_YET):
                raise ReplayError(f"{what} failed: {refused}")
            return not refused

        try:
            in_time = self._wait_until(done, seconds)
        except grpc.RpcError as e:
            if e.code() is grpc.StatusCode.DEADLINE_EXCEEDED:
                raise ReplayError(f"{what} failed: the application does not answer within {deadline:g} s. It may be busy, or "
                                  "stopped in a debugger.") from None
            raise ReplayError(f"{what} failed: {rpc_message(e)}") from None
        if missing:
            raise self._not_found(*missing[0], seconds)
        if not in_time:
            raise ReplayError(f"{what} failed: {refused}" + (f", also after {seconds:g} seconds" if seconds else ""))

    def _ask_for(self, object_id: str, action: str, values: dict[str, Any], deadline: float) -> str:
        """Have the application do it; why it did not, or ""."""
        request = RecorderPerformRequest(object_id=ObjectId(id=object_id), action=action)
        for key, value in values.items():
            request.args[key].CopyFrom(convert_to_value(value))
        ack = self._client.recorder_stub.Perform(request, timeout=deadline)
        return "" if ack.ok else ack.error or "the application did not say why"

    def _click_on(self, object_id: str, modifiers: str) -> tuple[str, dict[str, Any]]:
        """What a click is for an object that is no button: the choice of a menu's entry, or the mouse in its middle."""
        size = self._read_property(object_id, "geometry")
        if not isinstance(size, dict):
            return "trigger", {}
        return "mouseClick", {"x": int(size["width"]) // 2, "y": int(size["height"]) // 2, "button": "left", "modifiers": modifiers}

    def _look_for(self, object_id: str, query: str, path: str, column: int | str | None = None) -> None:
        """Raise `_NotThere` unless the object has the item; the text then says what it has instead."""
        if not self._client.has("items"):
            return
        stub, owner = self._client.object_stub, ObjectId(id=object_id)
        try:
            stub.FindItem(ItemRequest(object_id=owner, path=path,
                                      column=None if column is None else convert_to_value(column)))
            return
        except grpc.RpcError as e:
            if e.code() is grpc.StatusCode.FAILED_PRECONDITION:
                raise ReplayError(f"several items are called {path!r} in {symbol_of(query)}: say which one with row= and "
                                  "parent=") from None
            if e.code() is not grpc.StatusCode.NOT_FOUND:
                return  # no item of a kind that can be looked for: the action knows better
        parent, way = "", texts_of(path)
        try:
            for n in range(1, len(way)):  # the last one that is there tells what is below it
                parent = place_below(stub.FindItem(ItemRequest(object_id=owner, path=path_of(way[:n]))))
        except grpc.RpcError as e:
            if e.code() not in (grpc.StatusCode.NOT_FOUND, grpc.StatusCode.FAILED_PRECONDITION):
                raise
        try:
            page = stub.GetItems(ItemsRequest(object_id=owner, parent=parent, rows=MAX_TEXTS))
        except grpc.RpcError as e:
            if e.code() not in (grpc.StatusCode.NOT_FOUND, grpc.StatusCode.INVALID_ARGUMENT):
                raise
            raise _NotThere(f"there is no item {path!r} in {symbol_of(query)}") from None
        texts = [texts_of(item.path)[-1] if item.path else item.text
                 for item in page.items if item.column == min(i.column for i in page.items)]
        there = ", ".join(map(repr, texts)) + (", …" if page.more or page.row_count > len(texts) else "")
        raise _NotThere(f"there is no item {path!r} in {symbol_of(query)}, which has {there or 'none'}")

    # ---- buttons, fields and what else has a value ---------------------------------

    def click(self, query: str, *, times: int = 1, modifiers: str = "", timeout: float | None = None) -> None:
        """Click a button, a check box, the entry of a menu, or any other object in its middle. `times` is for a button
        that repeats while it is held down, as the one of a zoom, and `modifiers` for the keys held down: "ctrl"."""
        self._perform(query, "click", {**_unless(times, 1, "times"), **_unless(modifiers, "", "modifiers")}, timeout)

    def setChecked(self, query: str, checked: bool, *, timeout: float | None = None) -> None:
        """Check or uncheck a check box, a radio button or a button that stays down."""
        self._perform(query, "setChecked", {"checked": checked}, timeout)

    def setCurrentIndex(self, query: str, index: int, *, timeout: float | None = None) -> None:
        """Choose an entry of a combo box, or a tab, by its number from 0. `selectItem` chooses it by its text."""
        self._perform(query, "setCurrentIndex", {"index": index}, timeout)

    def setValue(self, query: str, value: Any, *, timeout: float | None = None) -> None:
        """Set the value of a spin box, a slider or a dial."""
        self._perform(query, "setValue", {"value": value}, timeout)

    def setText(self, query: str, text: str, *, timeout: float | None = None) -> None:
        """Replace the text of a field."""
        self._perform(query, "setText", {"text": text}, timeout)

    def setSelection(self, query: str, start: int, length: int = 0, *, timeout: float | None = None) -> None:
        """Select `length` characters of a field from the character `start` on, counted from 0; without a length the
        cursor goes there."""
        self._perform(query, "setSelection", {"start": start, "length": length}, timeout)

    def setDateTime(self, query: str, value: Any, *, timeout: float | None = None) -> None:
        """Set a date, a time or both, as ISO text: "2026-12-19", "2026-12-19T08:30:00"."""
        self._perform(query, "setDateTime", {"value": value}, timeout)

    def pressReturn(self, query: str, *, timeout: float | None = None) -> None:
        """Press the return key in a field."""
        self._perform(query, "pressReturn", {}, timeout)

    def trigger(self, query: str, *, checked: bool | None = None, timeout: float | None = None) -> None:
        """Trigger a QAction: the entry of a menu or of a tool bar. With `checked` one that can be checked is triggered only
        when it is not in that state yet."""
        self._perform(query, "trigger", _unless(checked, None, "checked"), timeout)

    # ---- entries of lists, tables, trees, combo boxes, tab bars and menus -------------

    def _with_item(self, query: str, action: str, item: str | Item, row: int | None, column: int | str | None, parent: str,
                   timeout: float | None, **args: Any) -> None:
        place: dict[str, Any]
        if item:
            if row is not None or parent:
                raise TypeError(f"{action}: an item is named by its text or by row, column and parent, not both")
            self._client.need("item-text")
            if isinstance(item, Item):
                column = column if column is not None else item.column or None
            place = {"item": item.path if isinstance(item, Item) else item}
            if column is not None:
                place["column"] = column
        elif row is not None:
            if isinstance(column, str):
                self._client.need("item-text")
            place = {"row": row, "column": 0 if column is None else column, "parent": parent}
        else:
            raise TypeError(f'{action}: which item? Name it by its text, item="Alice", or by row= and column=')
        self._perform(query, action, {**place, **args}, timeout)

    def selectItem(self, query: str, item: str | Item = "", *, row: int | None = None, column: int | str | None = None,
                   parent: str = "", extend: bool = False, mode: str = "", x: float | None = None, y: float | None = None,
                   timeout: float | None = None) -> None:
        """Select an entry of a list, a table, a tree, a combo box, a tab bar or a menu.

            m.selectItem(names.peopleTable, "Alice")
            m.selectItem(names.teamTree, "Development/Ada")      # a slash inside a text is written "\\/"
            m.selectItem(names.menubar, "File/Open…")
            m.selectItem(names.calendar, "2026-12-19")           # a day of a QCalendarWidget

        `column` is a number or the text of a header. An entry without a text of its own is named by `row`, `column` and
        `parent` ("row:column/row:column" from the top). `mode`: "select" it alone, "toggle" it beside the others that are
        selected, or select the "range" from the current entry to this one. `extend=True` is the older word for "toggle".
        `x` and `y`: where in the cell to click, from its corner, when the application paints a button of its own there.
        """
        args: dict[str, Any] = {}
        if mode:
            if mode not in ("select", "toggle", "range"):
                raise ValueError(f'selectItem: mode is "select", "toggle" or "range", not {mode!r}')
            self._client.need("item-text")
            args["mode"] = mode
        elif extend or not item:
            args["extend"] = extend
        self._with_item(query, "selectItem", item, row, column, parent, timeout, **args, **_unless(x, None, "x"), **_unless(y, None, "y"))

    def editItem(self, query: str, item: str | Item = "", *, text: str, row: int | None = None,
                 column: int | str | None = None, parent: str = "", timeout: float | None = None) -> None:
        """Write a text into an entry: `m.editItem(names.peopleTable, "Alice", column="Age", text="43")`."""
        self._with_item(query, "editItem", item, row, column, parent, timeout, text=text)

    def setItemChecked(self, query: str, item: str | Item = "", checked: bool = True, *, row: int | None = None,
                       column: int | str | None = None, parent: str = "", timeout: float | None = None) -> None:
        """Check or uncheck the box of an entry: `m.setItemChecked(names.teamTree, "Development/Ada")`."""
        self._with_item(query, "checkItem", item, row, column, parent, timeout, checked=checked)

    def checkItem(self, query: str, item: str | Item = "", checked: bool = True, *, row: int | None = None,
                  column: int | str | None = None, parent: str = "", timeout: float | None = None) -> None:
        """The older name of `setItemChecked`. It is an action and checks nothing in the sense of a test."""
        self.setItemChecked(query, item, checked, row=row, column=column, parent=parent, timeout=timeout)

    def expandItem(self, query: str, item: str | Item = "", *, row: int | None = None, column: int | str | None = None,
                   parent: str = "", timeout: float | None = None) -> None:
        """Open a branch of a tree: `m.expandItem(names.teamTree, "Development")`."""
        self._with_item(query, "expandItem", item, row, column, parent, timeout)

    def collapseItem(self, query: str, item: str | Item = "", *, row: int | None = None, column: int | str | None = None,
                     parent: str = "", timeout: float | None = None) -> None:
        """Close a branch of a tree."""
        self._with_item(query, "collapseItem", item, row, column, parent, timeout)

    def doubleClickItem(self, query: str, item: str | Item = "", *, row: int | None = None,
                        column: int | str | None = None, parent: str = "", x: float | None = None, y: float | None = None,
                        timeout: float | None = None) -> None:
        """Double-click an entry of a list, a table or a tree; `x` and `y` are as in `selectItem`."""
        self._with_item(query, "doubleClickItem", item, row, column, parent, timeout, **_unless(x, None, "x"), **_unless(y, None, "y"))

    def dragDrop(self, source: str, target: str, item: str | Item = "", target_item: str | Item = "", *,
                 x: float | None = None, y: float | None = None, target_x: float | None = None,
                 target_y: float | None = None, timeout: float | None = None) -> None:
        """Drag something from one object and drop it on another (or on the same one).

            m.dragDrop(names.availableList, names.chosenList, item="Reports")

        `item` and `target_item` name entries by their texts. Without them the drag starts at `x`, `y` and ends at
        `target_x`, `target_y`, counted from the corners of the two objects; without those, in their middle.
        """
        self._client.need("drag-drop")
        args: dict[str, Any] = {"item": item.path if isinstance(item, Item) else item, "x": x, "y": y,
                                "target_item": target_item.path if isinstance(target_item, Item) else target_item,
                                "target_x": target_x, "target_y": target_y}
        self._perform(source, "dragDrop", {k: v for k, v in args.items() if v not in (None, "")}, timeout, target=target)

    def clickHeader(self, query: str, *, orientation: str, section: int, modifiers: str = "",
                    timeout: float | None = None) -> None:
        """Click the header of a table or a tree; `orientation` is "horizontal" or "vertical", `section` counts from 0.
        `modifiers="ctrl"` selects one more column."""
        self._header(query, "clickHeader", orientation, section, modifiers, timeout)

    def doubleClickHeader(self, query: str, *, orientation: str, section: int, modifiers: str = "",
                          timeout: float | None = None) -> None:
        """Double-click the header; right after a `clickHeader` of the same section, that was the first of the two clicks."""
        self._header(query, "doubleClickHeader", orientation, section, modifiers, timeout)

    def resizeSection(self, query: str, *, orientation: str, section: int, size: int, timeout: float | None = None) -> None:
        """Make a column or a row as wide or high as `size` pixels, as with the edge in its header."""
        self._perform(query, "resizeSection", {"orientation": orientation, "section": section, "size": size}, timeout)

    def moveSection(self, query: str, *, orientation: str, section: int, to: int, timeout: float | None = None) -> None:
        """Move a column or a row to another place by its header; `to` counts the places from 0."""
        self._perform(query, "moveSection", {"orientation": orientation, "section": section, "to": to}, timeout)

    def _header(self, query: str, action: str, orientation: str, section: int, modifiers: str, timeout: float | None) -> None:
        self._perform(query, action, {"orientation": orientation, "section": section, **_unless(modifiers, "", "modifiers")}, timeout)

    # ---- items of a QGraphicsView ------------------------------------------------------

    def clickGraphicsItem(self, query: str, *, type: Any, name: str, index: int, x: Any, y: Any, button: str = "left",
                          modifiers: str = "", timeout: float | None = None) -> None:
        """Click an item of a graphics view, at a place inside the item. `index` counts the items of this type and name."""
        self._perform(query, "clickGraphicsItem", {"type": type, "name": name, "index": index, "x": x, "y": y,
                                                   "button": button, "modifiers": modifiers}, timeout)

    def doubleClickGraphicsItem(self, query: str, *, type: Any, name: str, index: int, x: Any, y: Any, button: str = "left",
                                modifiers: str = "", timeout: float | None = None) -> None:
        """Double-click an item of a graphics view."""
        self._perform(query, "doubleClickGraphicsItem", {"type": type, "name": name, "index": index, "x": x, "y": y,
                                                         "button": button, "modifiers": modifiers}, timeout)

    def dragGraphicsItem(self, query: str, *, type: Any, name: str, index: int, x: Any, y: Any, dx: Any, dy: Any,
                         button: str = "left", modifiers: str = "", timeout: float | None = None) -> None:
        """Drag an item of a graphics view by `dx` and `dy`."""
        self._perform(query, "dragGraphicsItem", {"type": type, "name": name, "index": index, "x": x, "y": y, "dx": dx,
                                                  "dy": dy, "button": button, "modifiers": modifiers}, timeout)

    # ---- tabs, splitters, windows ---------------------------------------------------------

    def closeTab(self, query: str, index: int, *, timeout: float | None = None) -> None:
        """Click the cross of a tab; `index` counts from 0."""
        self._perform(query, "closeTab", {"index": index}, timeout)

    def moveTab(self, query: str, *, from_: int, to: int, timeout: float | None = None) -> None:
        """Move a tab to another place in its bar."""
        self._perform(query, "moveTab", {"from": from_, "to": to}, timeout)

    def moveSplitter(self, query: str, *, index: int, position: int, timeout: float | None = None) -> None:
        """Move the handle of a QSplitter."""
        self._perform(query, "moveSplitter", {"index": index, "position": position}, timeout)

    def openContextMenu(self, query: str, item: str | Item = "", *, x: Any = None, y: Any = None,
                        column: int | str | None = None, timeout: float | None = None) -> None:
        """Open the context menu of an entry, or at a place inside the object.

            m.openContextMenu(names.peopleTable, "Alice")
        """
        if item:
            if x is not None or y is not None:
                raise TypeError("openContextMenu: at an entry, or at x and y, not both")
            self._with_item(query, "openContextMenu", item, None, column, "", timeout)
        elif x is None or y is None:
            raise TypeError('openContextMenu: where? Name an entry, item="Alice", or say x= and y=')
        else:
            self._perform(query, "openContextMenu", {"x": x, "y": y}, timeout)

    def setWindowState(self, query: str, state: str, *, timeout: float | None = None) -> None:
        """Make a window "normal", "minimized", "maximized" or "fullscreen"."""
        self._perform(query, "setWindowState", {"state": state}, timeout)

    def closeWindow(self, query: str, *, timeout: float | None = None) -> None:
        """Close a window or a dialog, as with the cross in its title."""
        self._perform(query, "closeWindow", {}, timeout)

    # ---- mouse and keyboard, at places inside an object -----------------------------------------

    def _mouse(self, query: str, action: str, x: Any, y: Any, button: str, modifiers: str, timeout: float | None) -> None:
        self._perform(query, action, {"x": x, "y": y, "button": button, "modifiers": modifiers}, timeout)

    def mousePress(self, query: str, *, x: Any, y: Any, button: str = "left", modifiers: str = "",
                   timeout: float | None = None) -> None:
        """Press a mouse button at a place inside the object. `modifiers`: "ctrl", "ctrl+shift"."""
        self._mouse(query, "mousePress", x, y, button, modifiers, timeout)

    def mouseRelease(self, query: str, *, x: Any, y: Any, button: str = "left", modifiers: str = "",
                     timeout: float | None = None) -> None:
        """Release a mouse button at a place inside the object."""
        self._mouse(query, "mouseRelease", x, y, button, modifiers, timeout)

    def mouseMove(self, query: str, *, x: Any, y: Any, button: str = "left", modifiers: str = "",
                  timeout: float | None = None) -> None:
        """Move the mouse to a place inside the object; `button` is the one that is down, or "none"."""
        self._mouse(query, "mouseMove", x, y, button, modifiers, timeout)

    def mouseDoubleClick(self, query: str, *, x: Any, y: Any, button: str = "left", modifiers: str = "",
                         timeout: float | None = None) -> None:
        """Double-click a place inside the object."""
        self._mouse(query, "mouseDoubleClick", x, y, button, modifiers, timeout)

    def mouseClick(self, query: str, *, x: Any, y: Any, button: str = "left", modifiers: str = "",
                   timeout: float | None = None) -> None:
        """Click a place inside the object."""
        self._mouse(query, "mouseClick", x, y, button, modifiers, timeout)

    def drag(self, query: str, *, x1: Any, y1: Any, x2: Any, y2: Any, button: str = "left", modifiers: str = "",
             steps: int = 10, timeout: float | None = None) -> None:
        """Move the mouse with a button down from one place inside the object to another. To drop something on another
        object, see `dragDrop`."""
        self._perform(query, "drag", {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "button": button, "modifiers": modifiers,
                                      "steps": steps}, timeout)

    def wheel(self, query: str, *, x: Any, y: Any, dx: Any, dy: Any, modifiers: str = "",
              timeout: float | None = None) -> None:
        """Turn the mouse wheel over a place inside the object; 120 is one notch."""
        self._perform(query, "wheel", {"x": x, "y": y, "dx": dx, "dy": dy, "modifiers": modifiers}, timeout)

    def _key(self, query: str, action: str, key: int, modifiers: str, text: str, timeout: float | None, times: int = 1) -> None:
        self._perform(query, action, {"key": key, "modifiers": modifiers, "text": text, **_unless(times, 1, "times")}, timeout)

    def keyPress(self, query: str, *, key: int, modifiers: str = "", text: str = "", timeout: float | None = None) -> None:
        """Press a key in the object; `key` is a number of Qt.Key."""
        self._key(query, "keyPress", key, modifiers, text, timeout)

    def keyRelease(self, query: str, *, key: int, modifiers: str = "", text: str = "", timeout: float | None = None) -> None:
        """Release a key in the object."""
        self._key(query, "keyRelease", key, modifiers, text, timeout)

    def keyClick(self, query: str, *, key: int, modifiers: str = "", text: str = "", times: int = 1,
                 timeout: float | None = None) -> None:
        """Press and release a key in the object, `times` after each other."""
        self._key(query, "keyClick", key, modifiers, text, timeout, times)

    def typeText(self, query: str, text: str, *, timeout: float | None = None) -> None:
        """Type a text into the object, after what is there already."""
        self._perform(query, "typeText", {"text": text}, timeout)


def _unless(value: Any, usual: Any, name: str) -> dict[str, Any]:
    """The argument only when it is needed: applications with an older Specter do not know it."""
    return {} if value == usual else {name: value}


class _Symbol(str):
    """Shown without quotes."""

    def __repr__(self) -> str:
        return str(self)
