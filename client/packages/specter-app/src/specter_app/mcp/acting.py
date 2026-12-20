"""Tools that act on the application: what a person does with mouse and keyboard, and what only a program can."""
from __future__ import annotations

import inspect
from typing import Any

from specter.record.actions import KNOWN_ACTIONS
from specter.scripts import ScriptModule
from specter.scripts.qt_compat import Key
from specter_app.errors import AppError, Missing
from specter_app.mcp.looking import Looking
from specter_app.mcp.lookup import Target
from specter_app.mcp.session import KEYWORDS, Group, Session, one_of, tool
from specter_app.mcp.values import HIDDEN, SECRETS, how_to_set, is_secret, like, shown
from specter_app.services.objects import jsonable

BUTTONS = ("left", "right", "middle")
ITEM_USES = ("select", "add_to_selection", "double_click", "context_menu", "edit", "check", "uncheck", "expand", "collapse")
WRITING = ("setText", "insert")  # methods that put a text into a field
_MODIFIERS = {"ctrl": "ctrl", "control": "ctrl", "shift": "shift", "alt": "alt", "meta": "meta", "cmd": "meta", "win": "meta"}
_KEY_NAMES = {"esc": "Escape", "del": "Delete", "ins": "Insert", "pgup": "PageUp", "pgdown": "PageDown", "pgdn": "PageDown",
              "+": "Plus", "-": "Minus", ",": "Comma", ".": "Period", "/": "Slash", " ": "Space", "arrowup": "Up",
              "arrowdown": "Down", "arrowleft": "Left", "arrowright": "Right"}
_KEYS = {name.removeprefix("Key_").lower(): int(value) for name, value in Key.__members__.items()}


def modifiers_of(text: str) -> str:
    """"Ctrl+Shift" as the recorder writes it: "ctrl+shift"."""
    words = [w.strip().lower() for w in text.split("+") if w.strip()]
    if wrong := [w for w in words if w not in _MODIFIERS]:
        raise AppError(f"There is no modifier key {wrong[0]!r}. There are ctrl, shift, alt and meta.")
    return "+".join(m for m in ("ctrl", "shift", "alt", "meta") if m in {_MODIFIERS[w] for w in words})


def key_of(text: str) -> dict[str, Any]:
    """The arguments of `keyClick` for "Return", "a" or "Ctrl+Shift+S"."""
    *modifiers, name = [text] if len(text) == 1 else (text[:-1].rstrip("+").split("+") + ["+"] if text.endswith("++") else
                                                      text.split("+"))
    held = modifiers_of("+".join(modifiers))
    name = name if name == " " else name.strip()
    code = _KEYS.get(_KEY_NAMES.get(name.lower(), name).lower())
    letter = name if len(name) == 1 else " " if code == int(Key["Key_Space"]) else ""
    if code is None and len(name) == 1:
        code = ord(name.upper())
    if code is None:
        raise AppError(f"There is no key {name!r}. Examples: a, Return, Escape, Tab, F5, Down, Ctrl+S, Ctrl+Shift+Home.")
    if letter.isupper() and "shift" not in held and not held:
        held = "shift"
    typed = "" if any(m in held for m in ("ctrl", "alt", "meta")) else letter
    return {"key": code, "modifiers": held, "text": typed}


def signatures() -> str:
    """The recorder's actions as `perform` takes them."""
    found = []
    for action in KNOWN_ACTIONS:
        parameters = list(inspect.signature(getattr(ScriptModule, action)).parameters.values())[2:]
        names = [p.name.rstrip("_") + ("" if p.default is p.empty else "?") for p in parameters if p.name != "timeout"]
        found.append(f"{action}({', '.join(names)})")
    return ", ".join(found)


class Acting(Group):
    def __init__(self, session: Session, looking: Looking):
        super().__init__(session)
        self._looking = looking

    @tool("Click")
    def click(self, object: str, x: float | None = None, y: float | None = None, button: str = "left", double: bool = False,
              modifiers: str = "", timeout: float = 5) -> str:
        """Click an object: a button, a check box, a tab, anything. An entry of a menu (a QAction) can be clicked directly,
        without opening the menu.

        x, y: where, in points from the object's upper left corner; without them in its middle.
        button: left, middle, or right, which opens the context menu. modifiers: keys held meanwhile, like ctrl+shift.
        timeout: how many seconds to wait for the object.
        For an entry of a list, table or tree there is use_item.
        """
        one_of(button, BUTTONS, "mouse button")
        target = self.lookup.find(object, timeout)
        held = modifiers_of(modifiers)
        if x is None and y is None and button == "left" and not double and not held:
            methods = {m["name"] for m in self.ctx.objects.methods(target.id)}
            for method in ("trigger", "click"):  # of an action, of a button
                if method in methods:
                    return self.session.act(target, method, timeout=timeout)
        if x is None or y is None:
            middle = self._middle(target)
            x, y = middle[0] if x is None else x, middle[1] if y is None else y
        x, y = (int(v) if float(v).is_integer() else v for v in (x, y))
        if button == "right" and not double:
            return self.session.act(target, "openContextMenu", {"x": x, "y": y}, timeout)
        args: dict[str, Any] = {"x": x, "y": y}
        if button != "left":
            args["button"] = button
        if held:
            args["modifiers"] = held
        return self.session.act(target, "mouseDoubleClick" if double else "mouseClick", args, timeout)

    def _middle(self, target: Target) -> tuple[int, int]:
        geometry = self.ctx.objects.values(target.id).get("geometry")
        if not isinstance(geometry, dict):
            raise AppError(f"{self.lookup.line(target.node)} is nothing one can click.")
        return geometry["width"] // 2, geometry["height"] // 2

    @tool("Set a value")
    def set_value(self, object: str, value: str | int | float | bool, timeout: float = 5) -> str:
        """Give an input widget a value, as a person would: the text of a field (it replaces what is there), the number in a
        spin box or on a slider, the entry of a combo box or a tab (its text, or its number from 0), true or false for a
        check box, a date as 2026-12-31.

        To type at the cursor there is type_text.
        """
        target = self.lookup.find(object, timeout)
        properties = self.ctx.objects.values(target.id)
        items = self._entries(target) if "currentIndex" in properties and isinstance(value, str) else None
        action, args = how_to_set(properties, value, items)
        return self.session.act(target, action, args, timeout)

    def _entries(self, target: Target) -> list[str] | None:
        if not self.session.client.has("items"):
            return None
        return [item.text for item in self.ctx.contents.page(target.id).items if item.column == 0]

    @tool("Type text")
    def type_text(self, object: str, text: str, press_return: bool = False, timeout: float = 5) -> str:
        """Type text into an object at its cursor, key by key. press_return: press Return afterwards.

        To replace what is in a field there is set_value.
        """
        target = self.lookup.find(object, timeout)
        done = self.session.act(target, "typeText", {"text": text}, timeout)
        return "\n".join([done, self.session.act(target, "pressReturn", timeout=timeout)]) if press_return else done

    @tool("Press a key")
    def press_key(self, key: str, object: str = "", timeout: float = 5) -> str:
        """Press a key or a combination in an object, or without `object` in the one that has the keyboard focus.

        key: like Return, Escape, Tab, F5, Down, a, Ctrl+S, Ctrl+Shift+Home.
        """
        args = {name: value for name, value in key_of(key).items() if value != "" or name == "key"}
        target = self.lookup.find(object, timeout) if object else self._focused()
        return self.session.act(target, "keyClick", args, timeout)

    def _focused(self) -> Target:
        for object_id in self.ctx.objects.find('{"properties":{"focus":true}}'):
            if (node := self.ctx.objects.node(object_id)) is not None:
                return Target(object_id, node)
        raise AppError("No object has the keyboard focus. Say where to press the key: object.")

    @tool("Use an entry of a list, table or tree")
    def use_item(self, object: str, do: str = "select", item: str = "", row: int | None = None,
                 column: int | str | None = None, parent: str = "", text: str = "", timeout: float = 5) -> str:
        """Do something with an entry of a list, a table or a tree.

        do: select, add_to_selection, double_click, context_menu, edit, check, uncheck, expand or collapse.
        item: the entry by its text; in a tree by the texts on the way to it: Fruit/Apple. Or say `row` (from 0), in a tree
        with `parent` as read_items shows it.
        column: the cell in this row, by the header's text or its number from 0; without it the first one.
        text: what to write, for edit.
        """
        one_of(do, ITEM_USES, "use of an entry")
        if not item and row is None:
            raise AppError("Say which entry: item (its text), or row.")
        target = self.lookup.find(object, timeout)
        args: dict[str, Any] = {}
        if item:
            found = self._looking.item(target.id, item, column)  # says so when there is none, or several
            if self.session.client.has("item-text"):
                args["item"] = item
                if column is not None:
                    args["column"] = column
            else:
                args.update(row=found.row, column=found.column, **({"parent": found.parent} if found.parent else {}))
        else:
            if isinstance(column, str):
                raise AppError("With `row`, say the column by its number from 0.")
            args.update(row=row, column=column or 0, **({"parent": parent} if parent else {}))
        if do == "context_menu" and "item" not in args:
            raise AppError("For a context menu name the entry by its text: item. Or click with the right button at x and y.")
        action = {"context_menu": "openContextMenu", "select": "selectItem", "add_to_selection": "selectItem", "double_click": "doubleClickItem",
                  "edit": "editItem", "expand": "expandItem", "collapse": "collapseItem"}.get(do, "setItemChecked")
        if do == "add_to_selection":
            args["extend"] = True
        if do == "edit":
            args["text"] = text
        if do in ("check", "uncheck"):
            args["checked"] = do == "check"
        return self.session.act(target, action, args, timeout)

    @tool("Perform any recorded action")
    def perform(self, object: str, action: str, arguments: dict[str, Any] | None = None, timeout: float = 5) -> str:
        """Perform one of the recorder's actions, for what the other tools do not have: dragging, the wheel, moving a tab or
        a splitter, the header of a table, items of a graphics view, the state of a window, closing it.

        The target of dragDrop is named like any object.

        ACTIONS
        """
        one_of(action, tuple(KNOWN_ACTIONS), "action")
        args = {k.rstrip("_"): v for k, v in (arguments or {}).items()}
        try:
            inspect.signature(getattr(ScriptModule, action)).bind(None, "", **{KEYWORDS.get(k, k): v for k, v in args.items()})
        except TypeError as e:
            raise AppError(f"The arguments of {action} are wrong: {e}.") from None
        if isinstance(args.get("target"), str):
            args["target"] = self.session.reference(self.lookup.find(args["target"], timeout)).query
        return self.session.act(self.lookup.find(object, timeout), action, args, timeout)

    perform.__doc__ = (perform.__doc__ or "").replace("ACTIONS", f"Actions with their arguments (? may be left out): {signatures()}.")

    @tool("Set a property")
    def set_property(self, object: str, name: str, value: Any) -> str:
        """Set a property of an object directly, which a person could not do: the size of a window, a colour, the text of a
        label. For input widgets use set_value, which does it like a person and so tells the application."""
        target = self.lookup.find(object)
        values = self.ctx.objects.values(target.id)
        if name not in values:
            raise Missing(f"The object has no property {name}. describe_object tells which it has.")
        value = like(value, values[name])
        with self.session.script():
            before = self.session.look()
            event = self.session.steps.event("setProperty", self.session.reference(target, (name,)), {"name": name, "value": value})
            if secret := name in SECRETS and is_secret(values):
                event = self.session.steps.masked(event)
            self.ctx.objects.set_property(target.id, name, value)
            number = self.session.steps.keep(event)
            self.ctx.assistant.did(self.session.steps.line(event))
            now = HIDDEN if secret else self.ctx.objects.values(target.id).get(name)
            return "\n".join([f"Done (step {number}): {name} is {shown(now)} now", *self.session.consequences(before)])

    @tool("Call a method")
    def call_method(self, object: str, method: str, arguments: list[Any] | None = None) -> str:
        """Call a method (a slot, or one marked Q_INVOKABLE) of an object, and tell what it answers. describe_object lists an
        object's methods."""
        target = self.lookup.find(object)
        args = arguments or []
        with self.session.script() as (m, _):
            before = self.session.look()
            reference = self.session.reference(target)
            event = self.session.steps.event("callMethod", reference, {"name": method, "arguments": args})
            if method in WRITING and is_secret(self.ctx.objects.values(target.id)):
                event = self.session.steps.masked(event)
            if method not in {found["name"] for found in self.ctx.objects.methods(target.id)}:
                raise Missing(f"The object has no method {method}. describe_object tells which it has.")
            result = getattr(m.waitForObject(reference.query), method)(*args)
            number = self.session.steps.keep(event)
            self.ctx.assistant.did(self.session.steps.line(event))
            answer = f"\nIt answered: {shown(jsonable(result), 2000)}" if result is not None else ""
            return "\n".join([f"Done (step {number}): {self.session.steps.line(event)}{answer}",
                              *self.session.consequences(before)])
