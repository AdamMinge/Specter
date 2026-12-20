"""How many objects every name of the object map finds in the application.

With many names and many objects this takes minutes, and the application answers one question after the other: so there is
one search at a time, it tells how far it is, it can be stopped, and it does not ask again what it knows.
"""
from __future__ import annotations

import logging
import threading
import time

import grpc

from specter.client.client import rpc_message
from specter_app.errors import AppError
from specter_app.events import EventHub, Send, Service
from specter_app.services.activity import SCRIPT, TESTS, Activity
from specter_app.services.connection import ConnectionService
from specter_app.services.objects import ObjectService
from specter_app.services.suites import SuiteService

log = logging.getLogger(__name__)

TELL_S = 0.2  # how often it is told how far it is


class NamesSearch(Service):
    def __init__(self, hub: EventHub, connection: ConnectionService, objects: ObjectService, suites: SuiteService,
                 activity: Activity):
        super().__init__(hub)
        self._connection, self._objects, self._suites, self._activity = connection, objects, suites, activity
        self._one = threading.Lock()  # held by the search that asks the application
        self._newest = 0  # the number of the search that counts; an older one ends
        self._looking = False
        self._problem = ""
        self._queries: dict[str, str] = {}  # {name: query}, those of the last search
        self._counts: dict[str, int] = {}  # {query: objects}, as long as the objects are those of `_objects_of`
        self._objects_of = 0.0
        self._found: dict[str, int] = {}  # {name: objects}, what was found last, also when that may be old
        self._folder = suites.folder
        connection.on_lost.append(lambda reason: self._forget())
        suites.on_changed.append(self._suite_changed)

    def snapshot(self, send: Send) -> None:
        with self._lock:
            send({"type": "names_search", "names_search": {
                "looking": self._looking, "done": sum(query in self._counts for query in self._queries.values()),
                "total": len(self._queries), "found": dict(self._found), "problem": self._problem}})

    def _publish(self) -> None:
        with self._lock:
            self.snapshot(self._hub.publish)

    def _suite_changed(self) -> None:
        if self._suites.folder != self._folder:
            self._folder = self._suites.folder
            self._forget()

    def _forget(self) -> None:
        with self._lock:
            self._newest += 1
            self._looking, self._problem = False, ""
            self._queries, self._counts, self._found = {}, {}, {}
            self._publish()

    def start(self, again: bool = False) -> None:
        """Look for every name, in the background. Without `again` only for those of which it is not known: the others were
        looked for already, and since then no object came, went or changed."""
        self._activity.must_not_run(SCRIPT, TESTS)
        _ = self._connection.client  # there has to be an application
        queries = self._suites.queries()
        with self._lock:
            if self._looking and not again and queries == self._queries:
                return
            changed = self._objects.changed_at
            if again or changed != self._objects_of:
                self._counts = {}
            self._objects_of = changed
            self._found = {name: self._found[name] for name, query in queries.items()
                           if name in self._found and self._queries.get(name) == query}
            self._found |= {name: self._counts[query] for name, query in queries.items() if query in self._counts}
            self._queries = queries
            left = [query for query in dict.fromkeys(queries.values()) if query not in self._counts]
            self._newest += 1
            self._looking, self._problem = bool(left), ""
            self._publish()
            if left:
                threading.Thread(target=self._work, args=(self._newest, left), name="specter-names", daemon=True).start()

    def stop(self) -> None:
        with self._lock:
            if self._looking:
                self._newest += 1
                self._looking = False
                self._publish()

    def close(self) -> None:
        self._newest += 1

    def _work(self, mine: int, left: list[str]) -> None:
        problem, told = "", 0.0
        with self._one:
            try:
                for query in left:
                    if mine != self._newest or self._activity.current in (SCRIPT, TESTS):
                        break
                    count = self._suites.count(query)
                    with self._lock:
                        if mine != self._newest:
                            return
                        self._counts[query] = count
                        self._found |= {name: count for name, asked in self._queries.items() if asked == query}
                        if time.monotonic() - told >= TELL_S:
                            told = time.monotonic()
                            self._publish()
            except grpc.RpcError as e:
                problem = rpc_message(e)
            except AppError as e:
                problem = str(e)
            except Exception as e:
                log.exception("looking for the names failed")
                problem = f"{type(e).__name__}: {e}"
            with self._lock:
                if mine == self._newest:
                    self._looking, self._problem = False, problem
                    self._publish()
