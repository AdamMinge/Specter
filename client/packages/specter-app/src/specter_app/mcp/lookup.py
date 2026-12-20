"""How an assistant and Specter speak of the application's objects."""
from __future__ import annotations

import difflib
import itertools
import json
import re
import threading
import time
from dataclasses import dataclass

from specter.record.model import ObjectRef
from specter_app.context import AppContext
from specter_app.errors import AppError, Missing
from specter_app.mcp.waiting import go_on
from specter_app.services.objects import Node

TIMEOUT_S = 5.0
# A name that nothing in the application has is most likely a mistake: the assistant hears of it soon.
NAME_TIMEOUT_S = 1.0
POLL_S = 0.1
MAX_LISTED = 12
_WINDOWS = re.compile(r"(Dialog|Window|Wizard|MessageBox)$")
_TRIMMED = " …:."


@dataclass(frozen=True)
class Target:
    id: str
    node: Node
    query: str = ""  # the one it was found with, when the assistant gave one or the object map has it


def plain(text: str, fold: bool = True) -> str:
    """A label as one says it: "Save as…" is "save as" (or, without `fold`, "Save as")."""
    return text.strip(_TRIMMED).casefold() if fold else text.strip(_TRIMMED)


def is_window(node: Node) -> bool:
    return node.widget and (
        node.parent is None or _WINDOWS.search(node.type) is not None or node.type == "QMenu")


def _context(query: str) -> dict[str, str]:
    """What a query says that a name can be made of."""
    try:
        data = json.loads(query)
        properties = data.get("properties") or {}
        return {"objectName": str(properties.get("objectName") or ""), "text": str(properties.get("text") or ""),
                "type": re.sub(r"\W", "", str(data.get("type") or ""))}
    except (ValueError, AttributeError):
        return {}


class Lookup:
    def __init__(self, ctx: AppContext):
        self._ctx = ctx
        self._lock = threading.Lock()
        self._numbers = itertools.count(1)
        self._refs: dict[int, Node] = {}
        self._given: dict[str, tuple[int, Node]] = {}  # by the object's id
        # Queries of objects that were used, for when they are gone: by ref, name and text.
        self._references: dict[str, ObjectRef] = {}

    # ---- from objects to words ---------------------------------------------------

    def ref(self, node: Node) -> str:
        """A short name that is the object's alone for as long as it exists."""
        with self._lock:
            number, known = self._given.get(node.id, (0, None))
            if known is not node:  # an id can be that of another object later
                number = next(self._numbers)
                self._given[node.id] = number, node
                self._refs[number] = node
            return f"#{number}"

    def line(self, node: Node, value: str = "") -> str:
        label = json.dumps(node.label, ensure_ascii=False) if node.label else ""
        state = ", ".join(word for word, so in (("hidden", not node.visible), ("disabled", not node.enabled)) if so)
        return " ".join(filter(None, [node.type, node.name, label, self.ref(node), f"= {value}" if value else "",
                                      f"({state})" if state else ""]))

    def place(self, node: Node) -> str:
        """What the object is in, from the outside in."""
        around = self._ctx.objects.ancestors(node.id)[1:]
        return " > ".join(n.name or n.type for n in reversed(around))

    def windows(self) -> list[Node]:
        """What is open: windows, dialogs and menus that can be seen."""
        return [n for nodes in self._ctx.objects.tree().values() for n in nodes if is_window(n) and n.visible]

    # ---- from words to objects -----------------------------------------------------

    def find(self, given: str, timeout: float = TIMEOUT_S) -> Target:
        """The one object that is meant: by its ref, a query, a name of the object map, or its own name or text."""
        self._ctx.connection.client  # noqa: B018 - says so when there is no application
        given = given.strip()
        if not given:
            raise AppError("Say which object: a ref like #12 from show_objects, a name of the object map, the object's "
                           "name or text, or a query.")
        if given.startswith("#") and given[1:].isdecimal():
            return self._by_ref(given)
        if given.isdecimal():
            return self._by_number(given)
        if given.startswith("{"):
            return self._by_query(given, given, timeout)
        known = {name: query for query, name in self._ctx.suites.known_names().items()}
        name = given.removeprefix("names.")
        if name in known:
            return self._by_query(known[name], f"{name} of the object map", timeout)
        return self._by_name(given, min(timeout, NAME_TIMEOUT_S))

    def _by_number(self, given: str) -> Target:
        """A ref without its #, unless an object is called like this: a key of a calculator, a page of a list."""
        called = self.named(given)
        if not called:
            return self._by_ref(given)
        with self._lock:
            other = self._refs.get(int(given))
        if other is not None and other not in called and self._ctx.objects.node(other.id) is other:
            raise AppError(f"{given} can mean several objects. Say which one by its ref, with the #:\n{self.listing([*called, other])}")
        return self._by_name(given, 0)

    def _by_ref(self, given: str) -> Target:
        with self._lock:
            node = self._refs.get(int(given.lstrip("#")))
        if node is None:
            raise Missing(f"There is no {given}. show_objects tells which objects there are.")
        if self._ctx.objects.node(node.id) is not node:
            raise Missing(f"{given} ({node.type} {node.name or node.label}) does not exist any more. "
                          "show_objects tells what there is now.")
        return Target(node.id, node)

    def _by_query(self, query: str, shown: str, timeout: float) -> Target:
        objects = self._ctx.objects
        if query == shown:
            try:
                if not isinstance(json.loads(query), dict):
                    raise ValueError
            except ValueError:
                raise AppError('This is not a query. A query looks like {"type": "^QPushButton$", '
                               '"properties": {"objectName": "save"}}.') from None
        deadline = time.monotonic() + timeout
        while True:
            found = objects.find(query)
            if len(found) == 1 and (node := objects.node(found[0])) is not None:  # else the tree will have it soon
                return Target(found[0], node, query)
            if time.monotonic() >= deadline:
                break
            go_on()
            time.sleep(POLL_S)
        if len(found) > 1:
            nodes = [n for n in map(objects.node, found) if n is not None]
            raise AppError(f"{len(found)} objects match {shown}, and it must be one:\n{self.listing(nodes)}")
        raise Missing(f"Nothing matches {shown} now. show_objects tells what there is; name_object gives a name of the "
                      "object map another object.")

    def _by_name(self, given: str, timeout: float) -> Target:
        deadline = time.monotonic() + timeout
        while not (found := self.named(given)) and time.monotonic() < deadline:
            go_on()
            time.sleep(POLL_S)
        if len(found) == 1:
            return Target(found[0].id, found[0])
        if found:
            raise AppError(f"{len(found)} objects are called {given}. Say which one by its ref:\n{self.listing(found)}")
        words = {word: n for nodes in self._ctx.objects.tree().values() for n in nodes for word in (n.name, n.label) if word}
        close = difflib.get_close_matches(given, words, 5, 0.6)
        similar = f" These are similar:\n{self.listing([words[w] for w in close])}" if close else \
            " show_objects and find_objects tell what there is."
        raise Missing(f"No object is called {given}.{similar}")

    def named(self, given: str) -> list[Node]:
        """The objects with this name or text; of several, those that can be seen."""
        nodes = [n for nodes in self._ctx.objects.tree().values() for n in nodes]
        for matches in (lambda n: n.name == given, lambda n: n.label == given,
                        lambda n: plain(given) in (plain(n.name), plain(n.label))):
            if found := [n for n in nodes if matches(n)]:
                seen = [n for n in found if n.shown]
                return seen or found
        return []

    def listing(self, nodes: list[Node]) -> str:
        lines = [f"  {self.line(n)}" + (f"  in {place}" if (place := self.place(n)) else "") for n in nodes[:MAX_LISTED]]
        return "\n".join(lines + ([f"  … and {len(nodes) - MAX_LISTED} more"] if len(nodes) > MAX_LISTED else []))

    # ---- for a script ---------------------------------------------------------------

    def reference(self, target: Target, without: tuple[str, ...] = ()) -> ObjectRef:
        """A query that finds exactly this object, also in a test; it does not say anything about `without`."""
        node = target.node
        if target.query and not set(without) & set(json.loads(target.query).get("properties") or {}):
            found = ObjectRef(target.query, {"objectName": node.name, "text": node.label, "type": node.type})
        else:
            found = self._ctx.recorder.reference(target.id, without)
        if not without:
            for word in filter(None, (self.ref(node), node.name, node.label)):
                self._references[word] = found
        return found

    def remembered(self, given: str) -> ObjectRef | None:
        """The query of an object that need not exist any more."""
        given = given.strip()
        if given.startswith("{"):
            return ObjectRef(given, _context(given))
        name = given.removeprefix("names.")
        for query, known in self._ctx.suites.known_names().items():
            if known == name:
                return ObjectRef(query, _context(query))
        return self._references.get(given) or (self._references.get(f"#{given}") if given.isdecimal() else None)
