"""Widgets without Qt: objects with a class, a name, properties, methods and children, and the query language over them."""
from __future__ import annotations

import itertools
import json
import re
from datetime import date
from typing import Any

# What a class adds to its base: (base, {property: default}, read-only properties, {method: [(parameter, default)]}).
_RECT: dict[str, Any] = {"type": "QRect", "x": 0, "y": 0, "width": 100, "height": 30}
CLASSES: dict[str, tuple[str | None, dict[str, Any], set[str], dict[str, list[tuple[str, Any]]]]] = {
    "QObject": (None, {"objectName": ""}, set(), {"deleteLater": []}),
    "QWidget": ("QObject", {
        "enabled": True, "visible": True, "geometry": _RECT, "toolTip": "", "windowTitle": "", "styleSheet": "",
        "accessibleName": "", "windowOpacity": 1.0, "modal": False, "focus": False, "isActiveWindow": True,
        "minimumSize": {"type": "QSize", "width": 0, "height": 0}, "font": None,
    }, {"modal", "focus", "isActiveWindow"}, {
        "setFocus": [], "show": [], "hide": [], "close": [], "update": [], "setEnabled": [("arg0", False)],
        "setVisible": [("visible", False)], "setStyleSheet": [("styleSheet", "")], "setWindowTitle": [("arg0", "")]}),
    "QMainWindow": ("QWidget", {"dockNestingEnabled": False}, set(), {}),
    "QDialog": ("QWidget", {"sizeGripEnabled": False}, set(), {"accept": [], "reject": [], "done": [("arg0", 0)]}),
    "QLabel": ("QWidget", {"text": "", "wordWrap": False}, set(), {"setText": [("arg0", "")], "clear": []}),
    "QAbstractButton": ("QWidget", {"text": "", "checkable": False, "checked": False, "shortcut": None}, set(), {
        "click": [], "toggle": [], "animateClick": [], "setChecked": [("arg0", False)]}),
    "QPushButton": ("QAbstractButton", {"default": False, "flat": False}, set(), {"showMenu": []}),
    "QCheckBox": ("QAbstractButton", {"checkable": True, "tristate": False}, set(), {}),
    "QLineEdit": ("QWidget", {"text": "", "placeholderText": "", "maxLength": 32767, "readOnly": False,
                              "echoMode": {"type": "QLineEdit::EchoMode", "keys": "Normal", "value": 0},
                              "hasSelectedText": False, "displayText": ""}, {"hasSelectedText", "displayText"}, {
        "setText": [("arg0", "")], "clear": [], "selectAll": [], "undo": [], "redo": []}),
    "QPlainTextEdit": ("QWidget", {"plainText": "", "placeholderText": "", "readOnly": False}, set(), {
        "setPlainText": [("text", "")], "clear": [], "appendPlainText": [("text", "")]}),
    "QSpinBox": ("QWidget", {"value": 0, "minimum": 0, "maximum": 99, "singleStep": 1, "suffix": ""}, set(), {
        "setValue": [("val", 0)], "stepUp": [], "stepDown": []}),
    "QDateEdit": ("QWidget", {"date": {"type": "QDate", "iso": "2000-01-01"}, "displayFormat": "yyyy-MM-dd"}, set(), {
        "setDate": [("date", {"type": "QDate", "iso": ""})]}),
    "QComboBox": ("QWidget", {"currentIndex": 0, "currentText": "", "count": 0, "editable": False}, {"count"}, {
        "setCurrentIndex": [("index", 0)], "clear": []}),
    "QTableWidget": ("QWidget", {"rowCount": 0, "columnCount": 0, "alternatingRowColors": False}, set(), {
        "selectRow": [("row", 0)], "clearSelection": [], "rowsWith": [("text", "")]}),
    "QTreeWidget": ("QWidget", {"columnCount": 2, "alternatingRowColors": False}, set(), {
        "expandAll": [], "collapseAll": [], "clearSelection": []}),
    "QListWidget": ("QWidget", {"count": 0, "currentRow": -1, "dragEnabled": True}, {"count"}, {"clearSelection": []}),
    "ColorSwatch": ("QWidget", {"color": {"type": "QColor", "rgba": "#ff4f8df7"}}, set(), {}),
    "QMenuBar": ("QWidget", {"nativeMenuBar": False}, set(), {}),
    "QMenu": ("QWidget", {"title": ""}, set(), {}),
    "QStatusBar": ("QWidget", {}, set(), {"showMessage": [("text", ""), ("timeout", 0)], "clearMessage": []}),
    "QAction": ("QObject", {"text": "", "enabled": True, "visible": True, "checkable": False, "shortcut": None}, set(), {
        "trigger": [], "setEnabled": [("arg0", False)]}),
}
CONDITIONS = ("type", "properties", "path", "order_index")  # of a query: what an object has to be
# The properties a query holds, by class, as in the server's PropertiesSearch.
QUERY_PROPERTIES = {
    "QWidget": ("objectName", "visible", "enabled"), "QPushButton": ("text",), "QLineEdit": ("placeholderText",),
    "QPlainTextEdit": ("placeholderText",), "QLabel": ("text",), "QMenu": ("title",), "QAction": ("text",),
    "QCheckBox": ("text",), "QComboBox": ("editable",),
}


# How many arguments at the end of a method may be left out.
OPTIONAL = {"showMessage": 1}
ENUMS = {"QLineEdit::EchoMode": ("Normal", "NoEcho", "Password", "PasswordEchoOnEdit")}


class Refused(Exception):
    """Something that cannot be done; the text is the server's."""


class Unfit(Exception):
    """A value that cannot be what it is wanted for."""


def fitting(value: Any, before: Any) -> Any:
    """The value as what `before` is, the way the server converts it: tables of test data have numbers and truth values as texts."""
    if isinstance(before, bool):
        word = value.strip().lower() if isinstance(value, str) else value
        if word in (1, "1", "true", "yes"):
            return True
        if word in (0, "0", "false", "no"):
            return False
    elif isinstance(before, (int, float)) and isinstance(value, (int, float, str)):
        try:
            if isinstance(before, float):
                return float(value)
            if isinstance(value, str) or value == int(value):
                return int(value)
        except (ValueError, OverflowError):
            pass
    elif isinstance(before, str):
        if isinstance(value, list) and len(value) == 1:
            value = value[0]
        if isinstance(value, (bool, int, float, str)):
            return _text(value)
    elif isinstance(before, dict) and value is not None:
        return _fitting_struct(value, before)
    raise Unfit


def _text(value: bool | int | float | str) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    return str(int(value) if isinstance(value, float) and value == int(value) else value)


def _fitting_struct(value: Any, before: dict[str, Any]) -> dict[str, Any]:
    kind = before["type"]
    if isinstance(value, dict) and value.get("type", kind) != kind:
        raise Unfit
    if (keys := ENUMS.get(kind)) is not None:
        given = (value.get("keys") or value.get("value")) if isinstance(value, dict) else value
        number = next((n for n, key in enumerate(keys) if given in (n, key)), None)
        if number is None:
            raise Unfit
        return {"type": kind, "keys": keys[number], "value": number}
    if kind == "QDate":
        text = value.get("iso") if isinstance(value, dict) else value
        try:
            return {"type": kind, "iso": text and date.fromisoformat(text).isoformat()}
        except (TypeError, ValueError):
            raise Unfit from None
    if not isinstance(value, dict):
        raise Unfit
    return {**before, **value}


class FakeObject:
    _ids = itertools.count(94_101_000_000_016, 16)

    def __init__(self, kind: str, name: str = "", parent: FakeObject | None = None, **properties: Any):
        self.id = str(next(self._ids))  # pointers in the real server: large numbers
        self.kind = kind
        self.parent = parent
        self.children: list[FakeObject] = []
        self.properties: dict[str, Any] = {}
        self.read_only: set[str] = set()
        self.methods: dict[str, list[tuple[str, Any]]] = {}
        for cls in reversed(self.lineage):
            _, defaults, read_only, methods = CLASSES[cls]
            self.properties.update(defaults)
            self.read_only |= read_only
            self.methods.update(methods)
        self.properties.update({"objectName": name, **properties})
        # The texts of a combo box, the rows of a table (lists of texts), the entries of a list or tree (`items.Row`).
        self.items: list[Any] = []
        self.selection: set[tuple[int, ...]] = set()  # the selected entries of a table, list or tree (`items.Way`)
        self.current: tuple[int, ...] | None = None
        if parent is not None:
            parent.children.append(self)

    @property
    def lineage(self) -> list[str]:
        found, cls = [], self.kind
        while cls:
            found.append(cls)
            cls = CLASSES[cls][0] or ""
        return found

    @property
    def is_widget(self) -> bool:
        return "QWidget" in self.lineage

    @property
    def is_window(self) -> bool:
        """It has a place of its own on the screen, and is not part of its parent's picture."""
        return self.parent is None or self.kind == "QDialog"

    @property
    def name(self) -> str:
        return str(self.properties["objectName"])

    @property
    def path(self) -> str:
        own = self.name or self.kind
        return f"{self.parent.path}/{own}" if self.parent else own

    def get(self, name: str) -> Any:
        """A property as Qt computes it: a widget is visible or enabled only when everything around it is."""
        value = self.properties.get(name)
        if name in ("visible", "enabled") and value and self.parent is not None and self.parent.is_widget \
                and self.is_widget and self.kind != "QDialog":
            return self.parent.get(name)
        return value

    def walk(self) -> list[FakeObject]:
        return [self, *(found for child in self.children for found in child.walk())]

    def rect(self) -> tuple[int, int, int, int]:
        g = self.properties.get("geometry") or _RECT
        return int(g["x"]), int(g["y"]), int(g["width"]), int(g["height"])


def place(obj: FakeObject) -> tuple[int, int, int, int] | None:
    """Where a widget is on the screen; None for what is not a widget."""
    if not obj.is_widget:
        return None
    x, y, width, height = obj.rect()
    while obj.parent is not None and not obj.is_window:
        obj = obj.parent
        dx, dy, _, _ = obj.rect()
        x, y = x + dx, y + dy
    return x, y, width, height


def query_of(obj: FakeObject, roots: list[FakeObject]) -> dict[str, Any]:
    used: tuple[str, ...] = ()
    if obj.is_widget or obj.kind == "QAction":
        used = QUERY_PROPERTIES["QWidget"] + next((QUERY_PROPERTIES[c] for c in obj.lineage if c in QUERY_PROPERTIES
                                                   and c != "QWidget"), ())
    siblings = obj.parent.children if obj.parent else [r for r in roots if (r.name, r.kind) == (obj.name, obj.kind)]
    return {"type": obj.kind, "path": obj.path, "order_index": siblings.index(obj),
            "properties": {name: obj.get(name) for name in used}}


def recorded_query(obj: FakeObject, roots: list[FakeObject]) -> str:
    """The query the recorder writes: escaped and anchored, as the server's resolver does."""
    query = query_of(obj, roots)
    for key in ("type", "path"):
        query[key] = "^" + re.sub(r"([\\^$.|?*+()\[\]{}])", r"\\\1", query[key]) + "$"
    return json.dumps(query, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def read_query(text: str) -> dict[str, Any]:
    """What a query asks for; Refused when it can never match."""
    try:
        query = json.loads(text)
    except ValueError:
        query = None
    if not isinstance(query, dict):
        raise Refused(f"the query is not a JSON object: {'it is another JSON value' if isinstance(query, list) else 'illegal value'}")
    for key in ("type", "path"):
        if not isinstance(pattern := query.get(key, ""), str):
            raise Refused(f"'{key}' has to be a text.")
        try:
            re.compile(pattern)
        except re.error as e:
            raise Refused(f"'{key}' is not a regular expression: {e.msg} at character {e.pos or 0} of {pattern}") from None
    if not isinstance(query.get("properties", {}), dict):
        raise Refused("'properties' has to be an object with names and values: {\"text\": \"OK\"}.")
    for key, least in (("order_index", 0), ("occurrence", 1)):
        if key in query:
            query[key] = _whole(key, query[key], least)
    if unknown := sorted(query.keys() - {*CONDITIONS, "occurrence"}):
        raise Refused(f"The query has a key that is unknown: '{unknown[0]}'. There are: {', '.join(sorted((*CONDITIONS, 'occurrence')))}.")
    return query


def _whole(key: str, value: Any, least: int) -> int:
    try:
        number = float(value)
        if number >= least and number == int(number):
            return int(number)
    except (TypeError, ValueError, OverflowError):
        pass
    raise Refused(f"'{key}' has to be a whole number from {least}.")


def matches(obj: FakeObject, query: dict[str, Any], roots: list[FakeObject]) -> bool:
    own = query_of(obj, roots)
    for key in ("type", "path"):
        if key in query:
            try:
                if not re.search(str(query[key]), own[key]):
                    return False
            except re.error:
                return False
    if any(name not in obj.properties or not _same(obj.get(name), value)
           for name, value in (query.get("properties") or {}).items()):
        return False
    return "order_index" not in query or query["order_index"] == own["order_index"]


def _same(value: Any, wanted: Any) -> bool:
    """A date, an enum and the like can be asked for in the form in which they are read, or by their text."""
    if not isinstance(value, dict):
        if value is None or wanted is None or isinstance(value, (list, dict)) or isinstance(wanted, (list, dict)):
            return False
        if isinstance(value, str) == isinstance(wanted, str):
            return bool(value == wanted)
        return _text(value) == _text(wanted) or value is True and wanted == "1" or value is False and wanted == "0"
    try:
        return bool(fitting(wanted, value) == value)
    except Unfit:
        return False
