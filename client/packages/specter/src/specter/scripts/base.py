"""What everything in a script's `m` is built on: finding objects, and waiting for them."""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import grpc

from specter.client.client import CALL_DEADLINE_S, Client
from specter.client.utils import convert_from_value
from specter.proto.specter_pb2 import ObjectId, ObjectSearchQuery, PropertyRequest
from specter.scripts import report
from specter.scripts.errors import how_many, not_found, symbol_of

if TYPE_CHECKING:
    from specter.scripts.module import ScriptModule

TIMEOUT_S = 10.0  # how long everything that waits does so, unless the script says otherwise
POLL_S = 0.2
# A dialog that comes back every time it is closed must not keep one wait going for ever.
MAX_HANDLED = 20


class Missing:
    """Instead of a value that could not be read: why. `query`: the one that did not lead to an object, if that is it."""

    def __init__(self, why: str, query: str = ""):
        self.why, self.query = why, query


@dataclass
class _Expected:
    """An object that may come by itself, and what is to be done then."""

    handler: Callable[[ScriptModule], Any]
    seen: set[str] = field(default_factory=set)  # those that are there and were handled already


class ScriptBase:
    timeout: float
    """How many seconds actions, checks and waits take at most, unless a call has a `timeout` of its own."""

    def __init__(self, client: Client, timeout: float = TIMEOUT_S):
        self._client = client
        self.timeout = timeout
        self._last_object: str | None = None
        self._expected: dict[str, _Expected] = {}
        self._handling = False
        self._until = 0.0  # when the wait that is under way ends

    def _patience(self) -> float:
        """How long one question to the application may take: as long as the script wants to wait for the answer, also when
        the application is busy all the while, and never less than usual."""
        return max(CALL_DEADLINE_S, self._until - time.monotonic())

    def _seconds(self, timeout: float | None) -> float:
        return float(self.timeout if timeout is None else timeout)

    def _failure_picture(self) -> bytes | None:
        raise NotImplementedError

    # ---- objects -------------------------------------------------------------

    def _find(self, query: str, timeout: float | None = None) -> list[str]:
        # A script may use several applications: the picture of a failure is one of the application used last.
        report.current().camera = self._failure_picture
        return [found.id for found in self._client.object_stub.Find(
            ObjectSearchQuery(query=query), timeout=self._patience() if timeout is None else timeout).ids]

    def _find_one(self, query: str) -> str | Missing:
        ids = self._find(query)
        if len(ids) != 1:
            return Missing(how_many(len(ids)), query)
        self._last_object = ids[0]
        return ids[0]

    def _not_found(self, query: str, found: int, timeout: float) -> TimeoutError:
        why = f"no object matches {query}" if not found else f"{found} objects match {query}, and it must match exactly one"
        return not_found(f"{symbol_of(query)} was not found within {timeout:g} seconds: {why}", query)

    def _wait_for_id(self, query: str, timeout: float) -> str:
        found: list[str] = []

        def one() -> bool:
            found[:] = self._find(query)
            return len(found) == 1

        if not self._wait_until(one, timeout):
            raise self._not_found(query, len(found), timeout)
        self._last_object = found[0]
        return found[0]

    def _read_property(self, object_id: str, name: str) -> Any:
        """The value of a property now, or `Missing`."""
        stub, gone = self._client.object_stub, Missing("the object was not found")
        try:
            if self._client.has("get-property") and "." not in name:
                found = stub.GetProperty(PropertyRequest(object_id=ObjectId(id=object_id), property_name=name),
                                         timeout=self._patience())
                return convert_from_value(found.value)
            response = stub.GetProperties(ObjectId(id=object_id), timeout=self._patience())
        except grpc.RpcError as e:
            if e.code() is grpc.StatusCode.NOT_FOUND:
                return Missing(f"the property {name!r} was not found")
            if e.code() is grpc.StatusCode.INVALID_ARGUMENT:  # the object is gone again
                return gone
            raise
        properties = {p.property_name: p.value for p in response.properties}
        first, *rest = [name] if name in properties else name.split(".")
        if first not in properties:
            return Missing(f"the property {first!r} was not found")
        value = convert_from_value(properties[first])
        for part in rest:
            if not isinstance(value, dict) or part not in value:
                return Missing(f"{part!r} was not found in the property {first!r}")
            value = value[part]
        return value

    # ---- waiting -------------------------------------------------------------

    def _wait_until(self, condition: Callable[[], bool], timeout: float) -> bool:
        """Ask until `condition` holds; at least once, also with a timeout of 0."""
        before, self._until = self._until, time.monotonic() + timeout
        handled = 0
        try:
            while True:
                report.current().checkpoint()
                if condition():
                    return True
                began = time.monotonic()
                if handled < MAX_HANDLED and self._handle_what_came():
                    handled += 1
                    self._until += time.monotonic() - began  # that time was the handler's
                    continue
                if time.monotonic() >= self._until:
                    return False
                time.sleep(POLL_S)
        finally:
            self._until = before

    def whenAppears(self, query: str, handler: Callable[[ScriptModule], Any] | None) -> None:
        """For dialogs that come now and then: whenever an action or a check has to wait, and before it gives up,
        `handler(m)` is called if the query finds a visible object. It is called once for every time the object comes.
        With None for the handler the object is not looked for any more.

            m.whenAppears(names.updateDialog, lambda m: m.click(names.laterButton))
        """
        try:
            readable = isinstance(json.loads(query), dict)
        except (TypeError, ValueError):
            readable = False
        if not readable:
            raise ValueError(f"{query!r} is not a query. Take a name of the object map: names.updateDialog")
        self._expected.pop(query, None)
        if handler is not None:
            self._expected[query] = _Expected(handler)

    def _handle_what_came(self) -> bool:
        """Call the handlers of what has appeared; whether there was something to do."""
        if self._handling:  # the handler itself is waiting for something
            return False
        for query, expected in list(self._expected.items()):
            visible = self._visible(query)
            new = visible - expected.seen
            expected.seen &= visible
            if not new:
                continue
            report.current().add("log", f"{symbol_of(query)} appeared, and its handler is called")
            before = self._last_object
            self._handling = True
            try:
                expected.handler(self._as_module())
            finally:
                self._handling = False
                self._last_object = before
            # An id may be used again for the next object, so look whether this one has gone already.
            expected.seen = (expected.seen | new) & self._visible(query)
            return True
        return False

    def _visible(self, query: str) -> set[str]:
        return {found for found in self._find(query) if self._read_property(found, "visible") is True}

    def _as_module(self) -> ScriptModule:
        from specter.scripts.module import ScriptModule
        assert isinstance(self, ScriptModule)
        return self
