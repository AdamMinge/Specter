"""The application's objects: a live copy of their tree, and the properties and methods of one."""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any

import grpc
from google.protobuf.empty_pb2 import Empty

from specter.client import Client, StreamReader, convert_from_value, convert_to_value
from specter.proto.specter_pb2 import MethodCall, ObjectId, ObjectSearchQuery, PropertyUpdate
from specter.record.queries import dump, exact_query
from specter.record.smallest import TEXTS, description, smallest_query
from specter_app.errors import AppError
from specter_app.events import Batcher, EventHub, Send, Service
from specter_app.services.connection import ConnectionService

log = logging.getLogger(__name__)

CALL_TIMEOUT_S = 10.0
TREE_INTERVAL_S = 0.1
# The pauses before a stream of the tree that ended is opened again; the last one is kept to while it goes on ending.
LISTEN_AGAIN_S = (0.5, 1.0, 2.0, 5.0)
NOT_TOLD = ("The application has stopped telling what is in its object tree, so what is shown here may be old. "
            "Specter keeps asking; connect again if this stays.")
GONE_S = 5.0
OWN_TYPES = "specter::"  # the marker's overlay and tooltip, which Specter puts into the application


@dataclass
class Node:
    id: str
    parent: str | None
    type: str = ""  # empty until the first query of the object arrives, right after the object
    name: str = ""
    label: str = ""
    visible: bool = True
    enabled: bool = True
    order: int = 0  # among its siblings
    widget: bool = False  # it has a place on the screen; an action has none

    @property
    def shown(self) -> bool:
        """A widget or an action that is not hidden."""
        return self.visible and (self.widget or self.type.endswith("Action"))

    def describe_as(self, query: dict[str, Any]) -> None:
        properties = query.get("properties") or {}
        self.type = str(query.get("type") or "QObject")
        self.name = str(properties.get("objectName") or "")
        self.label = str(properties.get("text") or properties.get("title") or "").replace("&", "")
        self.visible = properties.get("visible") is not False
        self.enabled = properties.get("enabled") is not False
        self.widget = "visible" in properties and not self.type.endswith("Action")
        self.order = int(query.get("order_index") or 0)


class ObjectService(Service):
    def __init__(self, hub: EventHub, connection: ConnectionService):
        super().__init__(hub)
        self._connection = connection
        self._nodes: dict[str, Node] = {}
        self._changed: dict[str, None] = {}  # ids since the last message, in order
        self._removed: set[str] = set()  # of those, the ones that were another object before
        self._reset = False
        self._reader: StreamReader | None = None
        self._changed_at = 0.0
        self._said: dict[str, dict[str, Any]] = {}  # what the application says of every object, by id
        # Objects that have just been deleted, with what was said of them: a click on OK is told after its dialog is gone.
        self._gone: dict[str, tuple[float, Node, dict[str, Any]]] = {}
        self._generation = 0  # of the connection: what an earlier one still sends is dropped
        self._problem = ""
        self._batcher = Batcher(TREE_INTERVAL_S, self._flush, "specter-tree")
        connection.on_connected.append(self._connected)
        connection.on_lost.append(self._lost)

    # ---- the tree ---------------------------------------------------------------

    def _connected(self, client: Client) -> None:
        with self._lock:
            self._clear()
            generation = self._generation
        self._listen(client, generation, 0)

    def _listen(self, client: Client, generation: int, failed: int) -> None:
        """`failed`: so many streams in a row ended without a word."""
        told = False

        def tell(change: Any) -> None:
            nonlocal told
            if not told:  # it begins with the whole tree
                told = True
                with self._lock:
                    if generation == self._generation:
                        self._clear()
                        self._say("")
            self._apply(generation, change)

        def broken(*_: object) -> None:
            again = 1 if told else failed + 1
            with self._lock:
                if generation != self._generation:
                    return
                if again > 1:  # an application that ends is not worth a word, and neither is one slip
                    self._say(NOT_TOLD)
            timer = threading.Timer(LISTEN_AGAIN_S[min(again, len(LISTEN_AGAIN_S)) - 1], self._listen,
                                    (client, generation, again))
            timer.daemon = True
            timer.start()

        with self._lock:
            if generation != self._generation:
                return
            try:
                self._reader = StreamReader(client.object_stub.ListenTreeChanges(Empty()), tell, broken, broken)
            except Exception:  # the connection is being closed
                log.warning("the object tree could not be listened to", exc_info=True)

    def _say(self, problem: str) -> None:
        if problem != self._problem:
            self._problem = problem
            self._hub.publish({"type": "objects", "problem": problem})

    def _lost(self, reason: str) -> None:
        with self._lock:
            reader, self._reader = self._reader, None
            self._generation += 1
            self._clear()
            self._say("")
        if reader is not None:
            reader.stop()

    def _clear(self) -> None:
        self._nodes.clear()
        self._said.clear()
        self._gone.clear()
        self._changed.clear()
        self._removed.clear()
        self._reset = True
        self._batcher.poke()

    def _apply(self, generation: int, change: Any) -> None:
        with self._lock:
            if generation != self._generation:
                return
            self._changed_at = time.monotonic()
            kind = change.WhichOneof("change_type")
            data = getattr(change, kind)
            object_id = data.object_id.id
            if kind == "removed":
                if (gone := self._nodes.pop(object_id, None)) is not None:
                    self._removed.add(object_id)
                    self._gone[object_id] = self._changed_at, gone, self._said.pop(object_id, {})
            elif kind == "added":
                self._nodes[object_id] = Node(object_id, _parent(data.parent_id.id))
            elif object_id in self._nodes:
                node = self._nodes[object_id]
                if kind == "reparented":
                    node.parent = _parent(data.parent_id.id)
                else:
                    try:
                        said = json.loads(data.object_query.query)
                        node.describe_as(said)
                        self._said[object_id] = said
                    except (ValueError, AttributeError, TypeError):
                        log.warning("an object's query could not be read")
            self._changed.pop(object_id, None)
            self._changed[object_id] = None
        self._batcher.poke()

    def _flush(self) -> None:
        with self._lock:
            changes = [self._change(object_id) for object_id in self._changed]
            # An id is an address in the application: a new object can have the id of one that has just been deleted.
            # It is told as gone first, so that nobody takes the new one for the old one.
            again = [c["node"]["id"] for c in changes if c["op"] == "set" and c["node"]["id"] in self._removed]
            changes = [{"op": "remove", "id": object_id} for object_id in again] + changes
            reset, self._reset = self._reset, False
            self._changed.clear()
            self._removed.clear()
            if changes or reset:
                self._hub.publish({"type": "tree", "reset": reset, "changes": changes})

    def _change(self, object_id: str) -> dict[str, Any]:
        node = self._nodes.get(object_id)
        if node is None or not node.type or self._is_own(node):
            return {"op": "remove", "id": object_id}
        return {"op": "set", "node": asdict(node)}

    def _is_own(self, node: Node | None) -> bool:
        while node is not None:
            if node.type.startswith(OWN_TYPES):
                return True
            node = self._nodes.get(node.parent or "")
        return False

    def snapshot(self, send: Send) -> None:
        with self._lock:
            changes = [c for c in map(self._change, self._nodes) if c["op"] == "set"]
            send({"type": "tree", "reset": True, "changes": changes})
            send({"type": "objects", "problem": self._problem})

    def descriptions(self) -> dict[str, dict[str, Any]]:
        """What tells the objects from one another (see `specter.record.smallest`), by id, parents before their children;
        also of those that were deleted a moment ago."""
        with self._lock:
            self._gone = {i: gone for i, gone in self._gone.items() if time.monotonic() - gone[0] < GONE_S}
            nodes = {**{i: node for i, (_, node, _) in self._gone.items()}, **self._nodes}
            said = {**{i: said for i, (_, _, said) in self._gone.items()}, **self._said}
        children: dict[str | None, list[Node]] = {}
        for node in nodes.values():
            children.setdefault(node.parent, []).append(node)
        found: dict[str, dict[str, Any]] = {}
        level = children.get(None, [])
        while level:
            level.sort(key=lambda n: n.order)
            found.update((n.id, said[n.id]) for n in level if n.id in said and not n.type.startswith(OWN_TYPES))
            level = [child for n in level for child in children.pop(n.id, [])]
        return found

    def lasting_query(self, object_id: str, without: tuple[str, ...] = ()) -> str:
        """The smallest query that finds this object and no other. It says nothing about the properties in `without`, nor
        about what changes while the application is used. The application itself is asked whether that is so."""
        exact = self.query(object_id)
        wanted, others = description(exact), self.descriptions()
        if object_id in others:
            others[object_id] = wanted
        for occurrence in (True, False) if self._connection.client.has("occurrence") else (False,):
            data = json.loads(smallest_query(wanted, others.values(), occurrence, without))
            data.pop("occurrence", None)
            found = self.find(query := dump(data))
            if found == [object_id]:
                return query
            if occurrence and object_id in found:
                return dump({**data, "occurrence": found.index(object_id) + 1})
        for left_out in ((*without, *TEXTS), without):
            if self.find(query := exact_query(exact, left_out)) == [object_id]:
                return query
        return exact_query(exact, without)

    @property
    def changed_at(self) -> float:
        """When an object came, went or changed the last time, by `time.monotonic`."""
        return self._changed_at

    def node(self, object_id: str) -> Node | None:
        with self._lock:
            return self._nodes.get(object_id)

    def tree(self) -> dict[str | None, list[Node]]:
        """The objects by what they are in (None: the outermost), in their order; without Specter's own."""
        found: dict[str | None, list[Node]] = {}
        with self._lock:
            for node in self._nodes.values():
                if node.type and not node.type.startswith(OWN_TYPES):
                    found.setdefault(node.parent, []).append(node)
        for nodes in found.values():
            nodes.sort(key=lambda n: n.order)
        return found

    def settle(self, quiet: float = 0.12, timeout: float = 2.0) -> None:
        """Wait until nothing has changed in the tree for a moment: what an action did to it comes a little later."""
        began = time.monotonic()
        while (now := time.monotonic()) - began < timeout:
            left = max(began, self._changed_at) + quiet - now
            if left <= 0:
                return
            time.sleep(left)

    def children(self, object_id: str) -> list[Node]:
        with self._lock:
            return sorted((n for n in self._nodes.values() if n.parent == object_id), key=lambda n: n.order)

    def ancestors(self, object_id: str) -> list[Node]:
        """The object and what it is in, from the inside out; empty for an unknown object."""
        with self._lock:
            found, node = [], self._nodes.get(object_id)
            while node is not None and node not in found:
                found.append(node)
                node = self._nodes.get(node.parent or "")
            return found

    # ---- one object -----------------------------------------------------------------

    @property
    def _stub(self) -> Any:
        return self._connection.client.object_stub

    def query(self, object_id: str) -> str:
        return str(self._stub.GetObjectQuery(ObjectId(id=object_id), timeout=CALL_TIMEOUT_S).query)

    def describe(self, object_id: str) -> dict[str, Any]:
        """`exact` is the query with everything that can be said of the object."""
        query = self.query(object_id)
        data = json.loads(query)
        return {"id": object_id, "type": data.get("type", ""), "path": data.get("path", ""),
                "name": (data.get("properties") or {}).get("objectName", ""), "exact": exact_query(query)}

    def find(self, query: str) -> list[str]:
        return [i.id for i in self._stub.Find(ObjectSearchQuery(query=query), timeout=CALL_TIMEOUT_S).ids]

    def _properties(self, object_id: str) -> Any:
        return self._stub.GetProperties(ObjectId(id=object_id), timeout=CALL_TIMEOUT_S).properties

    def properties(self, object_id: str) -> list[dict[str, Any]]:
        """For the page."""
        return [{"name": p.property_name, "value": jsonable(convert_from_value(p.value)), "read_only": p.read_only}
                for p in self._properties(object_id)]

    def values(self, object_id: str) -> dict[str, Any]:
        """As they are, also those JSON has no word for."""
        return {p.property_name: convert_from_value(p.value) for p in self._properties(object_id)}

    def set_property(self, object_id: str, name: str, value: Any) -> None:
        self._stub.UpdateProperty(PropertyUpdate(object_id=ObjectId(id=object_id), property_name=name,
                                                 value=convert_to_value(value)), timeout=CALL_TIMEOUT_S)

    def methods(self, object_id: str) -> list[dict[str, Any]]:
        response = self._stub.GetMethods(ObjectId(id=object_id), timeout=CALL_TIMEOUT_S)
        return [{"name": m.method_name, "parameters": [
            {"name": p.parameter_name, "default": jsonable(convert_from_value(p.default_value))} for p in m.parameters]}
            for m in response.methods]

    def call(self, object_id: str, name: str, args: list[Any]) -> None:
        """Call a method. What it returns is for scripts (`scripts/wrappers.py`); here only a refusal matters."""
        try:
            self._stub.CallMethod(MethodCall(object_id=ObjectId(id=object_id), method_name=name,
                                             arguments=[convert_to_value(a) for a in args]), timeout=CALL_TIMEOUT_S)
        except grpc.RpcError as e:
            if e.code() is grpc.StatusCode.INVALID_ARGUMENT and "ethod" in (e.details() or ""):
                raise AppError(e.details() or "") from e
            raise

    def close(self) -> None:
        self._batcher.close()


def _parent(object_id: str) -> str | None:
    return object_id if object_id not in ("", "0") else None


def jsonable(value: Any) -> Any:
    """JSON has no word for infinity and not-a-number; as text they can at least be read."""
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return str(value)
    if isinstance(value, list):
        return [jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    return value
