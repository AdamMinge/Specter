"""Tools that look at the application: its objects, what is in them, and pictures."""
from __future__ import annotations

import concurrent.futures
import itertools
import re
import struct
import threading
from typing import Any

import grpc
from mcp.server.mcpserver.utilities.types import Image

from specter.client import convert_from_value
from specter.record.queries import canonical
from specter_app.errors import AppError, Missing
from specter_app.mcp.lookup import plain
from specter_app.mcp.session import Group, tool
from specter_app.mcp.values import content, inside, shown, without_secrets
from specter_app.mcp.waiting import until
from specter_app.services.objects import Node, jsonable

MAX_LINES = 300
MAX_VALUES = 150  # how many widgets are asked for their content in one outline
MAX_FOUND = 40
ROWS_AT_ONCE = 100
MAX_ROWS = 500  # in one answer
PICTURE_TIMEOUT_S = 5.0
# Widgets that have nothing to tell beside their label.
_PLAIN = {"QWidget", "QFrame", "QMainWindow", "QDialog", "QLabel", "QMenu", "QMenuBar", "QStatusBar", "QToolBar", "QAction",
          "QScrollArea", "QSplitter", "QSplitterHandle", "QStackedWidget", "QDockWidget", "QScrollBar", "QSizeGrip",
          "QDialogButtonBox", "QHeaderView", "QMessageBox"}
# Properties that say most about an object; the others follow by name.
_FIRST = ("objectName", "text", "plainText", "title", "windowTitle", "value", "checked", "currentText", "currentIndex",
          "enabled", "visible", "readOnly", "geometry")


class Looking(Group):
    @tool("Show the objects", reads=True)
    def show_objects(self, object: str = "", all: bool = False) -> str:
        """Show the application's objects as an outline: type, name, "text", ref, = content, (state).

        Use the ref (#12) to name an object in other tools; it stays the same while the object exists.
        object: show only this one with what is in it.
        all: also what is hidden, what has no look (timers, layouts), and the inner parts of Qt's own widgets.
        """
        self.session.client  # noqa: B018 - says so when there is no application
        self.ctx.objects.settle(timeout=1)
        tree = self.ctx.objects.tree()
        tops = [self.lookup.find(object).node] if object else tree.get(None, [])
        rows: list[tuple[int, Node]] = []
        hidden = 0

        def add(node: Node, depth: int) -> None:
            nonlocal hidden
            if not all and depth and not _worth(node):
                hidden += 1
                if not node.shown:
                    return
                depth -= 1  # Qt's own container around a tab page, or in a scroll area: what is in it is the application's
            else:
                rows.append((depth, node))
            for child in tree.get(node.id, []):
                add(child, depth + 1)

        for top in tops:
            if all or object or _worth(top):
                add(top, 0)
            else:
                hidden += 1
        shown_rows = rows[:MAX_LINES]
        values = self._contents([n for _, n in shown_rows])
        lines = ["  " * depth + self.lookup.line(node, values.get(node.id, "")) for depth, node in shown_rows]
        if len(rows) > MAX_LINES:
            lines.append(f"… and {len(rows) - MAX_LINES} more. Ask for one window or panel: object.")
        if hidden:
            lines.append(f"({hidden} hidden or inner objects are left out; all=true shows them)")
        return "\n".join(lines) or "The application has no objects to show yet."

    def _contents(self, nodes: list[Node]) -> dict[str, str]:
        asked = [n for n in nodes if n.widget and n.visible and (n.type not in _PLAIN or n.type == "QMenuBar")][:MAX_VALUES]

        def ask(node: Node) -> tuple[str, str]:
            try:
                if node.type == "QMenuBar":
                    return node.id, self._menus(node)
                return node.id, content(self.ctx.objects.values(node.id))
            except grpc.RpcError:  # it is gone again
                return node.id, ""

        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            return dict(pool.map(ask, asked))

    def _menus(self, bar: Node) -> str:
        """Entries of menus are hidden until somebody opens them, so nothing else in the outline tells of them."""
        if not self.session.client.has("items"):
            return ""
        names = [plain(item.text.replace("&", ""), fold=False) for item in self.ctx.contents.page(bar.id).items if item.text]
        return f"menus {', '.join(names)} (read_items with below=true shows their entries)" if names else ""

    @tool("Find objects", reads=True)
    def find_objects(self, text: str = "", type: str = "", query: str = "") -> str:
        """Find objects by a part of their name or text, by type, or with a query; also hidden ones.

        text: a part of the object's name or of the text on it. type: a part of its class, like Button or QLineEdit.
        query: JSON as in the object map, {"type": "^QPushButton$", "path": "…", "properties": {"text": "Save"}}; type and
        path are regular expressions.
        """
        self.session.client  # noqa: B018 - says so when there is no application
        if query:
            ids = self.ctx.objects.find(query)
            nodes = [n for n in map(self.ctx.objects.node, ids) if n is not None]
        elif text or type:
            nodes = [n for nodes in self.ctx.objects.tree().values() for n in nodes]
        else:
            raise AppError("Say what to look for: text, type or query. show_objects shows everything.")
        part, kind = text.casefold(), type.casefold()
        found = [n for n in nodes if part in f"{n.name}\n{n.label}".casefold() and kind in n.type.casefold()]
        found.sort(key=lambda n: not n.shown)
        lines = [self.lookup.line(n) + (f"  in {place}" if (place := self.lookup.place(n)) else "") for n in found[:MAX_FOUND]]
        if len(found) > MAX_FOUND:
            lines.append(f"… and {len(found) - MAX_FOUND} more")
        return "\n".join(lines) or "Nothing was found. show_objects shows what there is."

    @tool("Describe an object", reads=True)
    def describe_object(self, object: str, properties: list[str] | None = None) -> str:
        """Tell all about one object: where it is, its query, its name in the object map, its properties with their values
        (those marked with * are read-only), and the methods one can call.

        properties: only these, when you know what you want. A property can be followed into its value: geometry.width.
        """
        target = self.lookup.find(object)
        found = self.ctx.objects.properties(target.id)
        values = without_secrets({p["name"]: p["value"] for p in found})
        if properties:
            return "\n".join(f"{name}: {shown(inside(values, name), 4000)}" for name in properties)
        reference = self.session.reference(target)
        known = {q: name for q, name in self.ctx.suites.known_names().items()}
        name = known.get(canonical(reference.query))
        lines = [self.lookup.line(target.node, content(values)),
                 f"in: {self.lookup.place(target.node) or '(outermost)'}",
                 f"query: {reference.query}",
                 f"object map: names.{name}" if name else "object map: not in it (name_object puts it there)",
                 "properties:"]
        order = {n: i for i, n in enumerate(_FIRST)}
        for p in sorted(found, key=lambda p: (order.get(p["name"], len(order)), p["name"])):
            lines.append(f"  {p['name']}{'*' if p['read_only'] else ''}: {shown(values[p['name']])}")
        methods = self.ctx.objects.methods(target.id)
        lines.append("methods: " + ", ".join(f"{m['name']}({', '.join(a['name'] for a in m['parameters'])})" for m in methods))
        return "\n".join(lines)

    @tool("Read a list, table, tree or menu", reads=True)
    def read_items(self, object: str, parent: str = "", first_row: int = 0, rows: int = ROWS_AT_ONCE,
                   below: bool = False) -> str:
        """Read the entries of a list, table, tree, combo box, tab bar or menu, also those that are scrolled out of view.

        parent: in a tree, the entry whose children are wanted, by its texts: Fruit/Apple.
        below: also everything below these entries.
        """
        target = self.lookup.find(object)
        way = ""
        if parent:
            item = self.item(target.id, parent)
            way = f"{item.parent}/{item.row}:0".lstrip("/")
        rows = min(rows, MAX_ROWS)
        page = self.ctx.contents.page(target.id, way, first_row, rows, below)
        grid: dict[tuple[str, int], dict[int, Any]] = {}
        for item in page.items:
            grid.setdefault((item.parent, item.row), {})[item.column] = item
        more = page.more and not below  # the model loads its rows bit by bit
        lines = [f"{'At least ' if more else ''}{page.row_count} rows, {page.column_count} columns"]
        if any(page.columns):
            lines.append("      " + " | ".join(page.columns))
        depth = way.count("/") + 1 if way else 0
        for (above, row), cells in itertools.islice(grid.items(), MAX_ROWS):
            first = cells[min(cells)]
            indent = "  " * ((above.count("/") + 1 if above else 0) - depth)
            lines.append(f"{row:>4}  {indent}" + " | ".join(_cell(cells[c]) for c in sorted(cells)) + _row_state(first))
        if len(grid) > MAX_ROWS:
            lines.append(f"… {len(grid) - MAX_ROWS} more rows. Read what is below one entry: parent.")
        following = max((item.row for item in page.items), default=first_row + rows - 1) + 1  # hidden rows are missing
        if below and page.more:
            lines.append("… There is more below these than fits into one answer. Read what is below one entry: parent.")
        elif not below and following < page.row_count:
            lines.append(f"… {'at least ' if more else ''}{page.row_count - following} more rows: first_row={following}")
        return "\n".join(lines)

    def item(self, object_id: str, path: str, column: Any = None) -> Any:
        """The entry with these texts."""
        try:
            return self.ctx.contents.item(object_id, path, column)
        except Missing as e:
            raise Missing(f"{e} read_items tells what it has.") from e

    @tool("Take a picture", reads=True)
    def take_picture(self, object: str = "") -> list[str | Image]:
        """Take a picture of an object, or without `object` of the window in use (an open dialog, else the main window).

        Positions for click, drag and the like are in points from the object's upper left corner; the answer says how many
        pixels of the picture one point has.
        """
        node = self.lookup.find(object).node if object else self._window_in_use()
        image, scale = self.ctx.contents.picture(node.id)
        if not image:
            raise AppError(f"There is nothing to see of {self.lookup.line(node)}.")
        width, height = struct.unpack(">II", image[16:24])
        size = f"{width / scale:g} × {height / scale:g} points"
        note = "" if scale == 1 else f"; one point is {scale:g} pixels of the picture"
        return [f"{self.lookup.line(node)}: {size}{note}", Image(data=image, format="png")]

    def _window_in_use(self) -> Node:
        self.session.client  # noqa: B018 - says so when there is no application
        self.ctx.objects.settle(timeout=1)
        windows = [n for n in self.lookup.windows() if n.type != "QMenu"]
        if not windows:
            raise Missing("The application shows no window.")
        # The last one opened is on top, as a rule; one that is modal certainly is.
        for node in reversed(windows):
            if len(windows) > 1 and self.ctx.objects.values(node.id).get("modal"):
                return node
        active = [n for n in windows if len(windows) > 1 and self.ctx.objects.values(n.id).get("isActiveWindow")]
        return (active or windows)[0]

    @tool("Let the user point at an object", reads=True)
    def let_user_point(self, seconds: int = 30) -> str:
        """Ask the user to point at something in the application: the widget under the pointer is framed, and the one it
        rests on for a moment is the answer. Tell the user what to point at before you call this."""
        found = threading.Event()
        picked: list[str] = []

        class Listener:
            def send(self, message: dict[str, Any]) -> None:
                if message["type"] == "picked" and message["final"]:
                    picked.append(message["id"])
                    found.set()

        listener = Listener()
        self.ctx.hub.add(listener)
        try:
            self.ctx.inspector.mark(True)
            if not until(found.wait, min(max(seconds, 1), 50)):
                raise AppError("The user did not point at anything in this time.")
        finally:
            self.ctx.hub.discard(listener)
            if not picked:
                self.ctx.inspector.mark(False)
        node = self.ctx.objects.node(picked[0])
        if node is None:
            raise Missing("The object the user pointed at does not exist any more.")
        return f"{self.lookup.line(node)}\nin: {self.lookup.place(node)}"


def _worth(node: Node) -> bool:
    """Whether a person would speak of it."""
    return node.shown and not node.name.startswith("qt_") and node.type != "QScrollBar"


def _cell(item: Any) -> str:
    check = {1: "[ ] ", 2: "[-] ", 3: "[x] "}.get(item.check, "")
    value = jsonable(convert_from_value(item.value)) if item.HasField("value") else None
    extra = f" (= {shown(value)})" if value is not None and str(value) != item.text and not isinstance(value, bool) else ""
    return f"{check}{re.sub(r'\s+', ' ', item.text)}{extra}"


def _row_state(item: Any) -> str:
    words = [word for word, so in (("selected", item.selected), ("disabled", not item.enabled),
                                   (f"{item.children} below{'' if item.expanded else ', collapsed'}", item.children)) if so]
    return f"  ({', '.join(words)})" if words else ""
