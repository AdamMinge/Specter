"""The fake application: a form to collect people, with a menu and a dialog, and what its widgets do."""
from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from typing import Any

from specter_fake.items import (
    ITEM_ACTIONS,
    MENUS,
    VIEWS,
    ColumnMissing,
    ItemMissing,
    ItemNotUnique,
    Row,
    Way,
    bounds,
    entry_of,
    row_at,
    shown,
    text_path,
    walk,
)
from specter_fake.model import (
    CONDITIONS,
    OPTIONAL,
    FakeObject,
    Refused,
    Unfit,
    fitting,
    matches,
    place,
    query_of,
    read_query,
    recorded_query,
)

BACKSPACE = 0x01000003  # Qt.Key
DRAGS = ("QListWidget",)  # what one can drag an entry out of, and into


def _rect(x: int, y: int, width: int, height: int) -> dict[str, Any]:
    return {"type": "QRect", "x": x, "y": y, "width": width, "height": height}


def end_soon(code: int) -> None:
    """End this process, a moment later: what made it end is still answered, as by an event loop that runs out."""
    timer = threading.Timer(0.05, os._exit, (code,))
    timer.daemon = True
    timer.start()


class FakeApp:
    """Every public method takes the lock, so that the gRPC threads see one state.

    `quit` is called with the exit code when the application ends. `reuse_ids`: a new object gets the id of one that was
    removed, as it happens in the real server, whose ids are addresses in memory.
    """

    def __init__(self, extra_objects: int = 0, quit: Callable[[int], None] = end_soon, reuse_ids: bool = False):
        self.lock = threading.RLock()
        self._quit = quit
        self._reuse_ids, self._freed = reuse_ids, list[str]()
        self.focus: FakeObject | None = None  # what the keyboard goes to
        self.messages: list[tuple[int, str, int]] = []  # (level, text, ms since 1970), as `ListenMessages` tells them
        self.roots: list[FakeObject] = []
        self.performed: list[tuple[str, str, dict[str, Any]]] = []  # (object name, action, args), for tests
        self._build(extra_objects)

    # ---- the widgets --------------------------------------------------------

    def _build(self, extra_objects: int) -> None:
        window = self.window = FakeObject("QMainWindow", "personForm", windowTitle="Person form",
                                          geometry=_rect(120, 90, 560, 420))
        self.roots.append(window)
        bar = FakeObject("QMenuBar", "menubar", window, geometry=_rect(0, 0, 560, 24))
        menu = FakeObject("QMenu", "fileMenu", bar, title="File", visible=False, geometry=_rect(0, 24, 140, 60))
        FakeObject("QAction", "actionAbout", menu, text="About")
        FakeObject("QAction", "actionQuit", menu, text="Quit")
        central = FakeObject("QWidget", "centralwidget", window, geometry=_rect(0, 24, 560, 372))

        def add(kind: str, name: str, x: int, y: int, width: int, height: int, **properties: Any) -> FakeObject:
            return FakeObject(kind, name, central, geometry=_rect(x, y, width, height), **properties)

        add("QLabel", "nameLabel", 16, 16, 80, 26, text="Name")
        add("QLineEdit", "nameEdit", 104, 16, 180, 26, placeholderText="Full name")
        add("QLabel", "ageLabel", 16, 52, 80, 26, text="Age")
        add("QSpinBox", "ageSpin", 104, 52, 80, 26, maximum=120)
        add("QLabel", "roleLabel", 16, 88, 80, 26, text="Role")
        role = add("QComboBox", "roleCombo", 104, 88, 180, 26, currentText="Engineer", count=3)
        role.items = ["Engineer", "Designer", "Manager"]
        add("QLabel", "birthLabel", 16, 124, 80, 26, text="Born")
        add("QDateEdit", "birthEdit", 104, 124, 120, 26)
        add("QCheckBox", "newsletterCheck", 104, 160, 180, 26, text="Send the newsletter")
        add("QLineEdit", "emailEdit", 104, 192, 180, 26, placeholderText="E-mail", enabled=False)
        add("ColorSwatch", "colorSwatch", 16, 160, 60, 58)
        add("QPushButton", "addButton", 104, 232, 86, 30, text="Add")
        add("QPushButton", "clearButton", 198, 232, 86, 30, text="Clear")
        add("QPlainTextEdit", "notesEdit", 16, 276, 268, 80, placeholderText="Notes")
        table = add("QTableWidget", "peopleTable", 304, 16, 240, 340, columnCount=3)
        FakeObject("QWidget", "qt_scrollarea_viewport", table, geometry=_rect(1, 25, 238, 314))
        status = FakeObject("QStatusBar", "statusbar", window, geometry=_rect(0, 396, 560, 24))
        FakeObject("QLabel", "statusLabel", status, text="Ready", geometry=_rect(8, 2, 400, 20))
        self._build_teams()
        if extra_objects:
            many = FakeObject("QWidget", "manyObjects", window, visible=False)
            for i in range(extra_objects):
                FakeObject("QLabel", f"extra{i}", many, text=f"Label {i}")

    def _build_teams(self) -> None:
        """A second window, so that the first one stays as it is: a tree, and two lists to drag entries between."""
        window = FakeObject("QWidget", "teamWindow", windowTitle="Teams", geometry=_rect(700, 90, 460, 300))
        self.roots.append(window)
        tree = FakeObject("QTreeWidget", "teamTree", window, geometry=_rect(16, 16, 428, 140))
        tree.items = [
            Row(["Development", ""], [Row(["Ada", "Engineer"], checked=False), Row(["Grace", "Manager"], checked=False)],
                expanded=True),
            Row(["Research/Design", ""], [Row(["Alan", "Designer"], checked=True)]), Row(["Sales", ""])]
        for x, title, name, entries in ((16, "Available", "availableList", ("Backup", "Newsletter", "Reports")),
                                        (238, "Chosen", "chosenList", ("Calendar",))):
            FakeObject("QLabel", "", window, text=title, geometry=_rect(x, 164, 206, 20))
            view = FakeObject("QListWidget", name, window, geometry=_rect(x, 188, 206, 96), count=len(entries))
            view.items = [Row([text]) for text in entries]

    # ---- looking at it ----------------------------------------------------------

    def objects(self) -> list[FakeObject]:
        """Every object, parents before their children."""
        with self.lock:
            found, queue = [], list(self.roots)
            while queue:
                obj = queue.pop(0)
                found.append(obj)
                queue.extend(obj.children)
            return found

    def by_id(self, object_id: str) -> FakeObject | None:
        return next((o for o in self.objects() if o.id == object_id), None)

    def named(self, name: str) -> FakeObject:
        return next(o for o in self.objects() if o.name == name)

    def find(self, query: str, old: bool = False) -> list[FakeObject]:
        """Refused when the query can never match. An `old` server does not know `occurrence`."""
        with self.lock:  # also for a query that is refused: an application that hangs does not answer at all
            data = read_query(query)
            if not data.keys() & set(CONDITIONS):
                return []  # it asks for nothing
            found = [o for o in self.objects() if matches(o, data, self.roots)]
        if "occurrence" in data and not old:
            return found[data["occurrence"] - 1:data["occurrence"]]
        return found

    def query(self, obj: FakeObject) -> str:
        with self.lock:
            return json.dumps(query_of(obj, self.roots), separators=(",", ":"), ensure_ascii=False)

    def recorded(self, obj: FakeObject) -> str:
        with self.lock:
            return recorded_query(obj, self.roots)

    def at(self, x: int, y: int) -> FakeObject | None:
        """The innermost visible widget at a place of the screen."""
        with self.lock:
            windows = [o for o in self.objects() if o.is_widget and o.is_window and o.get("visible")]
            for window in sorted(windows, key=lambda w: w.kind != "QDialog"):  # a dialog is on top
                found = window if _inside(window, x, y) else None
                inner = found
                while inner is not None:
                    found = inner
                    inner = next((c for c in reversed(found.children)
                                  if c.is_widget and not c.is_window and c.get("visible") and _inside(c, x, y)), None)
                if found is not None:
                    return found
            return None

    def described(self, obj: FakeObject, action: str, args: dict[str, Any]) -> dict[str, Any]:
        """The arguments of an action as the recorder writes them: an entry also by its texts, when they are its alone."""
        with self.lock:
            if action not in ITEM_ACTIONS or "item" in args or obj.kind not in VIEWS:
                return args
            path = text_path(obj, entry_of(obj, args)[0])
            alone = [text_path(obj, way) for way in walk(obj)].count(path) == 1
            return {**args, "item": path} if alone else args

    # ---- changing it ----------------------------------------------------------------

    def _add(self, kind: str, name: str, parent: FakeObject, **properties: Any) -> FakeObject:
        obj = FakeObject(kind, name, parent, **properties)
        if self._freed:
            obj.id = self._freed.pop()
        return obj

    def _remove(self, obj: FakeObject) -> None:
        assert obj.parent is not None
        obj.parent.children.remove(obj)
        if self._reuse_ids:
            self._freed += [o.id for o in obj.walk()]

    def warn(self, text: str, level: int = 0) -> None:
        """What an application reports with qWarning (0), qCritical (1) or qFatal (2)."""
        with self.lock:
            self.messages.append((level, text, round(time.time() * 1000)))

    def quit(self, code: int = 0) -> None:
        self._quit(code)

    def offer_update(self) -> None:
        """A dialog nobody asked for."""
        with self.lock:
            if any(o.name == "updateDialog" for o in self.window.children):
                return
            dialog = self._add("QDialog", "updateDialog", self.window, windowTitle="Update", modal=True,
                               geometry=_rect(180, 160, 280, 120))
            self._add("QLabel", "updateLabel", dialog, text="A new version is there", geometry=_rect(20, 20, 240, 30))
            self._add("QPushButton", "laterButton", dialog, text="Later", geometry=_rect(174, 74, 86, 30))

    def add_person(self, name: str, age: int, role: str) -> None:
        with self.lock:
            table = self.named("peopleTable")
            table.items.append([name, str(age), role])
            table.properties["rowCount"] = len(table.items)

    def set_property(self, obj: FakeObject, name: str, value: Any) -> None:
        with self.lock:
            if name not in obj.properties:
                raise Refused(f"Property '{name}' type is unknown.")
            try:
                value = fitting(value, obj.properties[name])
            except Unfit:
                raise Refused(f"Property '{name}' value is incorrect.") from None
            if name in obj.read_only:
                raise Refused(f"Property '{name}' could not be set. The property may not exist or is not writable.")
            obj.properties[name] = value
            self._react(obj, name)

    def _react(self, obj: FakeObject, name: str) -> None:
        """What the application's own slots do when a value changes."""
        p = obj.properties
        if obj.kind == "QSpinBox" and name == "value":
            p["value"] = max(p["minimum"], min(p["maximum"], p["value"]))
        if obj.kind == "QLineEdit" and name == "text":
            p["displayText"] = p["text"] if p["echoMode"]["value"] == 0 else "●" * len(p["text"])
        if obj.kind == "QComboBox" and name == "currentIndex":
            p["currentText"] = obj.items[p["currentIndex"]] if 0 <= p["currentIndex"] < len(obj.items) else ""
        if obj.name == "newsletterCheck" and name == "checked":
            self.named("emailEdit").properties["enabled"] = p["checked"]

    @staticmethod
    def arguments(obj: FakeObject, method: str, args: list[Any]) -> list[Any]:
        """Those that a client sent, as what the method takes."""
        if method not in obj.methods:
            raise Refused(f"Method '{method}' is unknown.")
        wanted = [default for _, default in obj.methods[method]]
        counts = range(len(wanted) - OPTIONAL.get(method, 0), len(wanted) + 1)
        if len(args) not in counts:
            raise Refused(f"Method '{method}' takes {' or '.join(str(n) if n else 'no' for n in counts)} "
                          f"argument{'' if counts[-1] == 1 else 's'}, not {len(args)}.")
        found = []
        for n, (value, default) in enumerate(zip(args, wanted, strict=False)):
            try:
                found.append(fitting(value, default))
            except Unfit:
                raise Refused(f"Failed to convert parameter {n} for method {method}") from None
        return found

    def call(self, obj: FakeObject, method: str, args: list[Any]) -> Any:
        """Call a method; what it returns (most return nothing)."""
        with self.lock:
            if method == "rowsWith":
                return sum(str(args[0]) in cells for cells in obj.items)
            if method in ("click", "animateClick"):
                self._click(obj)
            elif method == "trigger":
                self._trigger(obj)
            elif method == "toggle":
                self.set_property(obj, "checked", not obj.properties["checked"])
            elif method in ("show", "hide"):
                obj.properties["visible"] = method == "show"
            elif method in ("close", "accept", "reject", "done"):
                self._close(obj)
            elif method == "clear":
                for name in ("text", "plainText"):
                    if name in obj.properties:
                        self.set_property(obj, name, "")
            elif method in ("stepUp", "stepDown"):
                step = obj.properties["singleStep"] * (1 if method == "stepUp" else -1)
                self.set_property(obj, "value", obj.properties["value"] + step)
            elif method == "appendPlainText":
                self.set_property(obj, "plainText", "\n".join(filter(None, [obj.properties["plainText"], str(args[0])])))
            elif method == "showMessage":
                self._say(str(args[0]))
            elif method.startswith("set") and args:
                name = method[3].lower() + method[4:]
                if name in obj.properties:
                    self.set_property(obj, name, args[0])
            elif method == "selectRow":
                obj.selection, obj.current = {(int(args[0]),)}, (int(args[0]),)
            elif method == "clearSelection":
                obj.selection = set()
            elif method in ("expandAll", "collapseAll"):
                for way in walk(obj):
                    row_at(obj, way).expanded = method == "expandAll"
            return None

    def click_at(self, x: int, y: int) -> None:
        """What a press and a release of the left button do at a place of the screen."""
        with self.lock:
            obj = self.at(x, y)
            if obj is not None and obj.name == "qt_scrollarea_viewport":
                obj = obj.parent
            self.focus = obj
            if obj is None or not obj.get("enabled"):
                return
            if obj.kind in VIEWS:
                _, top, _, _ = place(obj) or (0, 0, 0, 0)
                hit = next((way for way in shown(obj) if (at := bounds(obj, way, 0)) and at[1] <= y - top < at[1] + at[3]), None)
                if hit is not None:
                    self._select(obj, hit, "select")
            else:
                self._click(obj)

    def type_text(self, text: str) -> None:
        """What the keyboard writes, into the widget that has the focus."""
        with self.lock:
            if self.focus is not None and self.focus.kind in ("QLineEdit", "QPlainTextEdit") and self.focus.get("enabled"):
                self._do(self.focus, "typeText", {"text": text})

    def press_key(self, code: int, shift: bool) -> None:
        with self.lock:
            if code == BACKSPACE and self.focus is not None:
                for name in ("text", "plainText"):
                    if name in self.focus.properties:
                        self.set_property(self.focus, name, self.focus.properties[name][:-1])
            elif 0x20 <= code < 0x7F:
                self.type_text(chr(code) if shift else chr(code).lower())

    def _say(self, text: str) -> None:
        self.named("statusLabel").properties["text"] = text

    def _click(self, obj: FakeObject) -> None:
        if obj.properties.get("checkable"):
            self.set_property(obj, "checked", not obj.properties["checked"])
        elif obj.name == "addButton":
            name = self.named("nameEdit").properties["text"].strip()
            if not name:
                self._say("Enter a name first")
                return
            self.add_person(name, self.named("ageSpin").properties["value"], self.named("roleCombo").properties["currentText"])
            self._say(f"Added {name}")
        elif obj.name == "clearButton":
            for name, prop, value in (("nameEdit", "text", ""), ("ageSpin", "value", 0), ("notesEdit", "plainText", "")):
                self.set_property(self.named(name), prop, value)
            self._say("Cleared")
        elif obj.name in ("closeButton", "laterButton") and obj.parent:
            self._close(obj.parent)

    def _trigger(self, obj: FakeObject) -> None:
        if obj.name == "actionQuit":
            self._quit(0)
        elif obj.name == "actionAbout" and not any(o.name == "aboutDialog" for o in self.window.children):
            dialog = self._add("QDialog", "aboutDialog", self.window, windowTitle="About", modal=True,
                               geometry=_rect(150, 130, 260, 130))
            self._add("QLabel", "aboutLabel", dialog, text="Person form 1.0", geometry=_rect(20, 20, 220, 30))
            self._add("QPushButton", "closeButton", dialog, text="Close", geometry=_rect(154, 84, 86, 30))

    def _close(self, obj: FakeObject) -> None:
        if obj is self.window:
            self._quit(0)
        elif obj.kind == "QDialog":
            self._remove(obj)
        else:
            obj.properties["visible"] = False

    def perform(self, obj: FakeObject | None, action: str, args: dict[str, Any]) -> None:
        """Replay one action; raises Refused with the server's words."""
        with self.lock:
            if obj is None:
                raise Refused("object not found")
            if obj.kind == "QAction":
                if action != "trigger":
                    raise Refused("QAction only supports 'trigger'")
            elif not obj.is_widget:
                raise Refused("object is not a widget")
            if not obj.get("enabled"):
                raise Refused("action is disabled" if obj.kind == "QAction" else "widget is disabled")
            if (dialog := self._in_the_way_of(obj)) is not None:
                kind = "action" if obj.kind == "QAction" else "widget"
                raise Refused(f"{kind} is blocked by the dialog '{dialog.get('windowTitle')}'")
            self.performed.append((obj.name, action, dict(args)))
            self._do(obj, action, args)

    def _in_the_way_of(self, obj: FakeObject) -> FakeObject | None:
        """The modal dialog that is open, unless the object is a part of it."""
        around = obj
        while around.parent is not None and around.kind != "QDialog":
            around = around.parent
        open_ones = [o for o in self.objects() if o.kind == "QDialog" and o.get("modal") and o.get("visible")]
        return open_ones[-1] if open_ones and open_ones[-1] is not around else None

    def _do(self, obj: FakeObject, action: str, args: dict[str, Any]) -> None:
        p = obj.properties
        is_button = "QAbstractButton" in obj.lineage
        if action == "click" and is_button or action == "mouseClick" and is_button:
            for _ in range(int(args.get("times", 1))):
                self._click(obj)
        elif action == "trigger" and obj.kind == "QAction":
            self._trigger(obj)
        elif action == "setChecked" and p.get("checkable"):
            self.set_property(obj, "checked", bool(args["checked"]))
        elif action == "setValue" and "value" in p:
            try:
                value = fitting(args.get("value", ""), 0.0)
            except Unfit:
                raise Refused(f"'{args.get('value', '')}' is not a number") from None
            if value != round(value):
                raise Refused(f"{value:g} is not a whole number")
            if not p["minimum"] <= value <= p["maximum"]:
                raise Refused(f"{value:g} is not within {p['minimum']:g} and {p['maximum']:g}")
            self.set_property(obj, "value", int(value))
        elif action == "setText" and ("text" in p or "plainText" in p) and not is_button and obj.kind != "QLabel":
            self.set_property(obj, "text" if "text" in p else "plainText", args.get("text", ""))
        elif action == "typeText" and obj.kind in ("QLineEdit", "QPlainTextEdit"):
            name = "text" if "text" in p else "plainText"
            self.set_property(obj, name, p[name] + str(args.get("text", "")))
        elif action == "setCurrentIndex" and obj.kind == "QComboBox":
            if not 0 <= (index := args.get("index", -1)) < len(obj.items):
                raise Refused("index out of range")
            self.set_property(obj, "currentIndex", index)
        elif action == "setDateTime" and obj.kind == "QDateEdit":
            self.set_property(obj, "date", {"type": "QDate", "iso": str(args["value"])[:10]})
        elif (action in ITEM_ACTIONS or action == "openContextMenu" and "item" in args) and (obj.kind in VIEWS or action == "selectItem" and obj.kind in ("QComboBox", *MENUS)):
            try:
                way, column = entry_of(obj, args)
            except ItemMissing:
                raise Refused(f"There is no item {_named(args)}.") from None
            except ItemNotUnique:
                raise Refused(f"Several items are called {_named(args)}.") from None
            except ColumnMissing as e:
                raise Refused(str(e)) from None
            self._do_with_item(obj, action, args, way, column)
        elif action in ("clickHeader", "doubleClickHeader") and obj.kind == "QTableWidget":
            obj.items.sort(key=lambda cells: cells[args["section"]])
        elif action == "dragDrop" and obj.kind in DRAGS:
            self._drag(obj, args)
        elif action == "closeWindow" and (obj.parent is None or obj.kind == "QDialog"):
            self._close(obj)
        elif action not in ("pressReturn", "setSelection", "resizeSection", "moveSection", "mouseClick", "mousePress", "mouseRelease",
                            "mouseMove", "mouseDoubleClick", "drag", "wheel", "keyPress", "keyRelease", "keyClick", "openContextMenu",
                            "setWindowState"):
            raise Refused(f"action '{action}' is not supported by {obj.kind}")

    def _do_with_item(self, obj: FakeObject, action: str, args: dict[str, Any], way: Way, column: int) -> None:
        row = row_at(obj, way)
        if action == "selectItem" and obj.kind == "QComboBox":
            self.set_property(obj, "currentIndex", way[0])
        elif action == "selectItem" and obj.kind in MENUS:
            entry = obj
            for n in way:
                entry = entry.children[n]
            if entry.kind == "QAction":
                self._trigger(entry)
        elif action == "selectItem":
            self._select(obj, way, args.get("mode") or ("toggle" if args.get("extend") else "select"))
        elif action == "editItem":
            row.texts[column] = str(args["text"])
        elif action == "checkItem":
            row.checked = bool(args["checked"])
        elif action in ("expandItem", "collapseItem"):
            if obj.kind != "QTreeWidget":
                raise Refused("not a tree view")
            row.expanded = action == "expandItem"
        else:  # a double click
            obj.selection, obj.current = {way}, way

    @staticmethod
    def _select(obj: FakeObject, way: Way, mode: str) -> None:
        if mode == "toggle":
            obj.selection ^= {way}
        elif mode == "range":
            order = list(shown(obj))
            start, end = sorted((order.index(obj.current) if obj.current in order else 0, order.index(way)))
            obj.selection = set(order[start:end + 1])
        elif mode == "select":
            obj.selection = {way}
        else:
            raise Refused(f"mode '{mode}' is not known")
        if mode != "range":
            obj.current = way
        if "currentRow" in obj.properties:
            obj.properties["currentRow"] = way[0]

    def _drag(self, source: FakeObject, args: dict[str, Any]) -> None:
        """An entry leaves its list and lies in the other one: before `target_item`, or at the end."""
        target = self.by_id(str(args.get("target")))
        if target is None:
            raise Refused("the target object not found")
        if target.kind not in DRAGS:
            raise Refused(f"{target.kind} takes nothing that is dropped")
        try:
            way = entry_of(source, args)[0] if args.get("item") else (source.current or (0,))
            place = entry_of(target, {"item": args["target_item"]})[0][0] if args.get("target_item") else len(target.items)
            row_at(source, way)
        except (ItemMissing, ItemNotUnique):
            raise Refused(f"there is no item {args.get('item') or args.get('target_item')!r}") from None
        target.items.insert(place, source.items.pop(way[0]))
        for view in (source, target):
            view.selection, view.current = set(), None
            view.properties["count"] = len(view.items)


def _inside(obj: FakeObject, x: int, y: int) -> bool:
    where = place(obj)
    return where is not None and where[0] <= x < where[0] + where[2] and where[1] <= y < where[1] + where[3]


def _named(args: dict[str, Any]) -> str:
    if "item" in args:
        return f"'{args['item']}'"
    return f"in row {args.get('row', -1)}, column {args.get('column', 0)}" + (f" below {below}" if (below := args.get("parent")) else "")
