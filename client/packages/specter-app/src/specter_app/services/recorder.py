"""The recording: events as they come, checks put between them, and the script they make."""
from __future__ import annotations

import inspect
import itertools
import logging
import queue
import re
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

import grpc

from specter.record import names_file
from specter.record.actions import CHECK_ACTIONS, META_ACTIONS, NOTE_ACTIONS, PROGRAM_ACTIONS
from specter.record.emit import PY_KEYWORD_ARGS, WRITTEN_AS, generate, line_of, symbols_of
from specter.record.ingest import RecordingError, RecordingSession
from specter.record.model import Event, ObjectRef
from specter.record.naming import symbol_problem
from specter.record.normalise import normalise
from specter.record.queries import canonical, dump, exact_query
from specter.record.smallest import description, is_recorded, lasting_query, matches, name_for, same_object
from specter.scripts import ScriptModule
from specter.scripts.checks import COMPARISONS
from specter_app.errors import AppError, Exists, Missing, NotNow
from specter_app.events import Batcher, EventHub, Send, Service
from specter_app.services.activity import RECORDING, Activity
from specter_app.services.connection import ConnectionService
from specter_app.services.contents import Contents
from specter_app.services.objects import ObjectService, jsonable
from specter_app.services.suites import SuiteService

log = logging.getLogger(__name__)

INTERVAL_S = 0.1
# The server tells what was typed into a field only once the typing has paused for 700 ms, or the field was left. A
# check that is added meanwhile waits for that, to come after the typing.
HOLD_S = 0.8
# Actions that arrive late for that reason.
_LATE = {"setText", "setValue", "setDateTime"}
# What is told when nothing comes any more. A crash is noticed a moment later than the end of its events, and says more.
CUT_OFF_S = 3.0
CUT_OFF = "The application stopped telling what is done in it, so the recording has ended."

MAX_UNDO = 100


@dataclass(frozen=True)
class _Edit:
    """What was done to the recording, in words for the user, and how it was before (or after, to do it again)."""
    what: str
    state: str
    events: list[Event]
    names: dict[str, str]
    truncated: bool
    problem: str
    saved: str


class RecorderService(Service):
    def __init__(self, hub: EventHub, connection: ConnectionService, objects: ObjectService, contents: Contents, suites: SuiteService,
                 activity: Activity, hold: float = HOLD_S, cut_off_after: float = CUT_OFF_S):
        super().__init__(hub)
        self._connection, self._objects, self._contents = connection, objects, contents
        self._suites, self._activity = suites, activity
        self._hold, self._cut_off_after = hold, cut_off_after
        self._state = "idle"  # recording, stopped
        self._session: RecordingSession | None = None
        self._run = 0  # grows with every start: what an earlier recording still sends is dropped
        self._began = 0.0
        self._events: list[Event] = []  # raw while recording, normalised afterwards
        self._held: list[Event] = []
        self._names: dict[str, str] = {}  # names given by the user: {query: name}
        self._truncated = False
        self._problem = ""
        self._saved = ""
        self._undo: list[_Edit] = []
        self._redo: list[_Edit] = []
        self._replay: dict[str, Any] | None = None  # what became of the steps when they were replayed the last time
        self._replayed: list[int] = []  # the seqs of its steps
        self._first_line = 0  # of those, in the script
        # The server counts from 1 again in every recording; the page needs a number for every event that is its alone.
        self._seq = itertools.count(1)
        # Objects of the recording that the suite's object map may have under a query of its own.
        self._unknown: queue.Queue[tuple[int, ObjectRef] | None] = queue.Queue()  # None: there will be no more
        self._asked: set[str] = set()
        threading.Thread(target=self._recognise, name="specter-recorder-names", daemon=True).start()
        self._rows: list[dict[str, Any]] = []  # as the page has them
        self._shown: dict[str, Any] | None = None
        self._batcher = Batcher(INTERVAL_S, self._flush, "specter-recorder")
        connection.on_lost.append(self._lost)
        suites.on_changed.append(self._batcher.poke)

    # ---- state ------------------------------------------------------------------------

    def _slice(self) -> dict[str, Any]:
        return {"state": self._state, "truncated": self._truncated, "problem": self._problem, "count": len(self._rows),
                "saved": self._saved, "held": len(self._held), "undo": self._undo[-1].what if self._undo else "",
                "redo": self._redo[-1].what if self._redo else "", "replay": self._replay}

    def _publish(self) -> None:
        """Tell what has changed since the last time: the events from the first one that is different."""
        with self._lock:
            events = self._normalised()
            known = self._suites.known_names()
            symbols = symbols_of(events, self._names, known)
            rows = [self._row(e, symbols, known) for e in events]
            same = 0
            for old, new in zip(self._rows, rows, strict=False):
                if old != new:
                    break
                same += 1
            if same != len(rows) or len(rows) != len(self._rows):
                self._hub.publish({"type": "recorder_events", "start": same, "events": rows[same:]})
            self._rows = rows
            if (shown := self._slice()) != self._shown:
                self._shown = shown
                self._hub.publish({"type": "recorder", "recorder": shown})

    _flush = _publish

    @staticmethod
    def _row(event: Event, symbols: dict[str, str], known: dict[str, str]) -> dict[str, Any]:
        query = event.object.query
        return {"seq": event.seq, "t_ms": event.t_ms, "action": event.action, "object": symbols.get(query, ""),
                "query": query, "known": canonical(query) in known, "args": jsonable(event.args), "raw": event.raw,
                "line": line_of(event, symbols)}

    def snapshot(self, send: Send) -> None:
        with self._lock:
            send({"type": "recorder", "recorder": self._shown or self._slice()})
            send({"type": "recorder_events", "start": 0, "events": self._rows})

    def _normalised(self) -> list[Event]:
        return _normal(self._events) if self._state == "recording" else self._events

    @property
    def recording(self) -> bool:
        return self._state == "recording"

    def __len__(self) -> int:
        """How many steps there are."""
        with self._lock:
            return len(self._events)

    @property
    def unsaved(self) -> int:
        """How many steps a new recording would lose."""
        with self._lock:
            return 0 if self._saved else len(self._events)

    # ---- recording -----------------------------------------------------------------------

    def start(self, keep: bool = False) -> None:
        """Begin a new recording, or (`keep`) go on with the one that is there."""
        client = self._connection.client
        self._activity.claim(RECORDING)
        with self._lock:
            before = (self._state, self._events, self._names, self._truncated, self._saved, self._undo, self._redo,
                      self._replay)
        try:
            with self._lock:
                self._run += 1
                run = self._run
                self._events = list(self._events) if keep else []  # `before` stays as it is
                if not keep:
                    self._names, self._truncated = {}, False
                self._held, self._problem, self._saved = [], "", ""
                self._undo, self._redo, self._replay = [], [], None
                self._asked = set()
                self._began = time.monotonic() - (self._events[-1].t_ms / 1000 if self._events else 0)
                offset = self._events[-1].t_ms if self._events else 0
                self._state = "recording"
            session = RecordingSession(client, on_event=lambda e: self._received(run, e, offset),
                                       on_error=lambda e: self._broken(run), on_end=lambda: self._broken(run))
            session.start()
        except BaseException as e:
            with self._lock:  # as if it had not been tried
                self._run += 1
                (self._state, self._events, self._names, self._truncated, self._saved, self._undo, self._redo,
                 self._replay) = before
                self._problem = str(e)
            self._activity.release(RECORDING)
            self._publish()
            if isinstance(e, RecordingError):
                raise AppError(str(e)) from e
            raise
        with self._lock:
            goes_on = run == self._run and self._state == "recording"
            if goes_on:
                self._session = session
        if not goes_on:  # the user has left the application meanwhile, or it is gone
            _end(session)
        self._publish()

    def _received(self, run: int, event: Event, offset: int) -> None:
        with self._lock:
            if run != self._run or self._state != "recording":
                return
            event = replace(event, seq=next(self._seq), t_ms=event.t_ms + offset)
            if event.action not in _LATE:  # something new was done, so all the typing before it is known
                self._release_held()
            self._events.append(event)
            if event.object.query and event.object.query not in self._asked:
                self._asked.add(event.object.query)
                self._unknown.put((run, event.object))
        self._batcher.poke()

    def _lasting(self, recorded: str) -> str:
        """The query for an object of the recording: the suite's own, where it has one that finds exactly this object (one
        that was repaired by hand must not be joined by a second one at the next recording), else the smallest."""
        wanted, there = description(recorded), self._objects.descriptions()
        found = self._objects.find(recorded)
        if len(found) != 1:  # it is gone, or looks different now, after what was done with it
            found = [i for i, d in there.items() if same_object(exact_query(dump(d)), recorded)]
        if len(found) != 1 or not matches(recorded, wanted):  # nobody knows, or it is no query of the recorder
            return recorded
        try:
            return self.reference(found[0]).query
        except grpc.RpcError as e:
            if e.code() is not grpc.StatusCode.INVALID_ARGUMENT:
                raise
        known = self._suites.known_names()  # the object is deleted: told from what is remembered
        others = list(there.values())
        name = name_for(wanted, known, others)
        occurrence = self._connection.client.has("occurrence")
        return next((q for q, n in known.items() if n == name), "") or lasting_query(recorded, others, occurrence)

    def _recognise(self) -> None:
        """Asked while the object is there, or has just been."""
        while (next_one := self._unknown.get()) is not None:
            run, recorded = next_one
            try:
                if canonical(recorded.query) in self._suites.known_names():
                    continue
                better = self._lasting(recorded.query)
                if better == recorded.query:
                    continue
                with self._lock:
                    if run == self._run:
                        for event in self._events:
                            if event.object.query == recorded.query:
                                event.object = ObjectRef(better, event.object.context)
                        self._asked.discard(recorded.query)  # later events come with the recorder's query again
                self._batcher.poke()
            except (grpc.RpcError, AppError):  # the application is gone, or does not answer: the recorded query stays
                continue
            except Exception:
                log.exception("looking for a recorded object in the object map failed")
            finally:
                self._unknown.task_done()

    def _wait_for_names(self, timeout: float = 3.0) -> None:
        deadline = time.monotonic() + timeout
        with self._unknown.all_tasks_done:
            while self._unknown.unfinished_tasks and (left := deadline - time.monotonic()) > 0:
                self._unknown.all_tasks_done.wait(left)

    def _broken(self, run: int) -> None:
        """No more events come, and nobody asked for that."""
        with self._lock:
            if run != self._run or self._state != "recording":
                return
            self._truncated = True
        self._batcher.poke()
        timer = threading.Timer(self._cut_off_after, self._cut_off, (run,))
        timer.daemon = True
        timer.start()

    def _cut_off(self, run: int) -> None:
        with self._lock:
            if run != self._run or self._state != "recording":
                return
            session, self._session = self._session, None
        if session is not None:
            _end(session)  # for the server, which may still think that it records
        self._wait_for_names()
        self._finish(CUT_OFF, truncated=True)

    def _release_held(self) -> None:
        self._events.extend(self._held)
        self._held = []

    def stop(self) -> None:
        with self._lock:
            session, self._session = self._session, None
        if session is None:
            raise NotNow("Nothing is being recorded.")
        problem, truncated = "", False
        try:
            truncated = bool(session.stop().meta.get("truncated"))  # waits for the last events
        except RecordingError as e:
            problem = str(e)
        self._wait_for_names()
        self._finish(problem, truncated)

    def _finish(self, problem: str, truncated: bool) -> None:
        with self._lock:
            if self._state != "recording":
                return
            self._release_held()
            self._events = _normal(self._events)
            self._state = "stopped"
            self._problem = problem or self._problem
            self._truncated = self._truncated or truncated
        self._activity.release(RECORDING)
        self._publish()

    def _lost(self, reason: str) -> None:
        """The application is gone, or (without a reason) left on purpose: what was recorded is kept."""
        with self._lock:
            session, self._session = self._session, None
        truncated = bool(reason)
        if session is not None and not reason:  # it runs on, and would go on recording
            truncated = _end(session)
        self._finish(reason, truncated)

    # ---- editing ----------------------------------------------------------------------------

    def _editable(self) -> None:
        if self._state == "recording":
            raise NotNow("Stop the recording first.")

    def _now(self, what: str) -> _Edit:
        return _Edit(what, self._state, list(self._events), dict(self._names), self._truncated, self._problem, self._saved)

    def _edited(self, what: str) -> None:
        """Called before something is changed that can be undone."""
        self._undo = [*self._undo, self._now(what)][-MAX_UNDO:]
        self._redo = []

    def _go_to(self, there: _Edit) -> None:
        self._state, self._events, self._names = there.state, list(there.events), dict(there.names)
        self._truncated, self._problem, self._saved = there.truncated, there.problem, there.saved

    def undo(self) -> None:
        with self._lock:
            self._editable()
            if not self._undo:
                raise NotNow("There is nothing to undo.")
            last = self._undo.pop()
            self._redo.append(self._now(last.what))
            self._go_to(last)
        self._publish()

    def redo(self) -> None:
        with self._lock:
            self._editable()
            if not self._redo:
                raise NotNow("There is nothing to do again.")
            last = self._redo.pop()
            self._undo.append(self._now(last.what))
            self._go_to(last)
        self._publish()

    def clear(self) -> None:
        with self._lock:
            self._editable()
            if self._events:
                self._edited("discard the recording")
            self._replay = None
            self._events, self._names, self._held = [], {}, []
            self._state, self._truncated, self._problem, self._saved = "idle", False, "", ""
        self._publish()

    def remove(self, seqs: list[int]) -> None:
        with self._lock:
            self._editable()
            gone = set(seqs)
            left = [e for e in self._events if e.seq not in gone]
            if count := len(self._events) - len(left):
                self._edited("remove the step" if count == 1 else f"remove {count} steps")
                self._events, self._saved = left, ""
        self._publish()

    def rename(self, query: str, name: str) -> None:
        """Give the object of a query another name in this recording's script."""
        with self._lock:
            known = self._suites.known_names()
            if there := known.get(canonical(query)) or name_for(description(query), known):
                raise AppError(f"The suite's object map calls it {there}. Rename it there.")
            symbols = symbols_of(self._normalised(), self._names, known)
            if query not in symbols:
                raise Missing("The recording has no such object.")
            taken = {n for q, n in symbols.items() if q != query} | set(known.values())
            if problem := symbol_problem(name, taken):
                raise AppError(problem)
            if name == symbols[query]:
                return
            self._edited(f"rename {symbols[query]}")
            self._names[query] = name
            self._saved = ""
        self._publish()

    def add(self, action: str, object_id: str | None = None, args: dict[str, Any] | None = None,
            after: int | None = None) -> int:
        """Put a check, a comment or a screenshot into the recording: at its end, or after the event `after` (a seq).
        The answer is the seq of what was added."""
        return self.add_all([(action, args or {})], object_id, after)[0]

    def add_all(self, additions: Sequence[tuple[str, dict[str, Any]]], object_id: str | None = None,
                after: int | None = None) -> list[int]:
        """Several at once, all for one object: they are undone together."""
        events = [Event(next(self._seq), 0, action, *self._addition(action, object_id, args)) for action, args in additions]
        if not events:
            return []
        with self._lock:
            recording = self._state == "recording"
            if not recording:
                notes = all(e.action in NOTE_ACTIONS for e in events)
                self._edited(f"add the {events[0].action if notes else 'check'}" if len(events) == 1
                             else f"add {len(events)} checks")
            self._saved = ""
            if recording:
                for event in events:
                    event.t_ms = round((time.monotonic() - self._began) * 1000)
                self._held += events
                timer = threading.Timer(self._hold, self._held_long_enough, (self._run, events[-1].seq))
                timer.daemon = True
                timer.start()
            else:
                place = next((i + 1 for i, e in enumerate(self._events) if e.seq == after), len(self._events))
                for event in events:
                    event.t_ms = self._events[place - 1].t_ms if place else 0
                self._events[place:place] = events
                self._state = "stopped"
        self._publish()
        return [event.seq for event in events]

    def _addition(self, action: str, object_id: str | None, args: dict[str, Any]) -> tuple[ObjectRef, dict[str, Any]]:
        """The object and the arguments of something that is added, as they go into the script."""
        if action in NOTE_ACTIONS:
            return ObjectRef(""), dict(args)
        if action not in CHECK_ACTIONS:
            raise AppError(f"{action} cannot be added to a recording.")
        if not object_id:
            raise AppError("Select an object first.")
        if action == "checkProperty":
            name, how = str(args.get("name", "")), str(args.get("how") or "equals")
            values = self._objects.values(object_id)
            if name not in values:
                raise Missing(f"The object has no property {name}.")
            expected = args.get("expected", values[name])
            if expected == jsonable(values[name]):  # the page has "inf" for infinity
                expected = values[name]
            checked = {"name": name, "expected": expected, **({"how": how} if how != "equals" else {})}
            _must_fit(action, checked)
            return self.reference(object_id, (name,)), checked
        if action == "checkTable":
            columns = list(args.get("columns") or [])
            checked = {"expected": self._contents.rows(object_id, columns), **({"columns": columns} if columns else {})}
        elif action == "checkCell":
            checked = {name: args.get(name) for name in ("row", "column", "expected")}
            if isinstance(checked["row"], str):
                try:
                    self._contents.item(object_id, checked["row"])
                except AppError:  # there is none, or several are called like this: then its number tells which, if it is known
                    if args.get("number") is None:
                        raise
                    checked["row"] = args["number"]
        elif action == "checkPicture":
            checked = {"name": self.keep_picture(object_id, str(args.get("name") or "").strip(), bool(args.get("overwrite")))}
            if args.get("tolerance"):
                checked["tolerance"] = args["tolerance"]
        else:
            checked = {}
        _must_fit(action, checked)
        return self.reference(object_id), checked

    def keep_picture(self, object_id: str, name: str, overwrite: bool = False) -> str:
        """Keep how the object looks now in the suite, for `checkPicture` to compare with; the picture's name."""
        suite = self._suites.suite
        if suite.picture_file(name).exists() and not overwrite:
            raise Exists(f"The suite has a picture '{name}' already.")
        image, _ = self._contents.picture(object_id)
        if not image:
            raise AppError("There is nothing to see of this object.")
        suite.save_picture(name, image)
        return name

    def move(self, seqs: list[int], after: int | None) -> None:
        """Put these steps, in their order, behind another one; None: to the beginning."""
        with self._lock:
            self._editable()
            chosen = [e for e in self._events if e.seq in set(seqs)]
            left = [e for e in self._events if e not in chosen]
            place = 0 if after is None else next((i + 1 for i, e in enumerate(left) if e.seq == after), -1)
            if place < 0:
                raise Missing("The step they are to follow is not in the recording.")
            moved = [*left[:place], *chosen, *left[place:]]
            if chosen and [e.seq for e in moved] != [e.seq for e in self._events]:
                self._edited("move the step" if len(chosen) == 1 else f"move {len(chosen)} steps")
                self._events, self._saved = moved, ""
        self._publish()

    def change(self, seq: int, args: dict[str, Any] | None = None, object_id: str | None = None) -> None:
        """Give a step other arguments (all of them), or another object."""
        with self._lock:
            self._editable()
            event = next((e for e in self._events if e.seq == seq), None)
        if event is None:
            raise Missing("The recording has no such step any more.")
        if event.action in META_ACTIONS:
            raise AppError("This is a note of the recorder, not a step.")
        changed = replace(event)
        if args is not None:
            # As the page has them, infinity is a text.
            changed.args = {k: event.args[k] if k in event.args and jsonable(event.args[k]) == v else v for k, v in args.items()}
            if changed.args.get("text") != event.args.get("text"):
                changed.args.pop("masked", None)  # a password that was not recorded is known now
            _must_fit(event.action, changed.args)
        if object_id is not None:
            if event.action in NOTE_ACTIONS:
                raise AppError("This step has no object.")
            changed.object = self.reference(object_id, (changed.args["name"],) if event.action == "checkProperty" else ())
        with self._lock:
            self._editable()
            if changed != event and event in self._events:
                self._edited("change the step")
                self._events = [changed if e is event else e for e in self._events]
                self._saved = ""
        self._publish()

    def _held_long_enough(self, run: int, seq: int) -> None:
        with self._lock:
            if run != self._run or not any(e.seq == seq for e in self._held):
                return
            while self._held:  # it and those before it
                event = self._held.pop(0)
                self._events.append(event)
                if event.seq == seq:
                    break
        self._publish()

    def reference(self, object_id: str, without: tuple[str, ...] = ()) -> ObjectRef:
        """How the script finds the object: as it does already, or with a query of its own.

        The query must not contain what is checked: it would not find the object when the check fails.
        """
        data = description(self._objects.query(object_id))
        properties = data.get("properties") or {}
        context = {"objectName": str(properties.get("objectName") or ""), "text": str(properties.get("text") or ""),
                   "type": str(data.get("type") or "")}
        with self._lock:
            used = [e.object.query for e in self._events if e.object.query]
        # Not one as the recorder writes it, which asks for everything: that one gets replaced (see `_recognise`).
        for candidate in dict.fromkeys([*(q for q in reversed(used) if not is_recorded(q)), *self._suites.known_names()]):
            asks = description(candidate).get("properties") or {}
            if (matches(candidate, data) and not any(name in asks for name in without)
                    and self._objects.find(candidate) == [object_id]):
                return ObjectRef(candidate, context)
        return ObjectRef(self._objects.lasting_query(object_id, without), context)

    # ---- the script ----------------------------------------------------------------------------

    def script(self) -> dict[str, str]:
        """The script the recording makes, with the object map it needs."""
        with self._lock:
            events, names = list(self._normalised()), dict(self._names)
        return self._script_of(events, names)

    def _script_of(self, events: list[Event], names: dict[str, str]) -> dict[str, str]:
        suite = self._suites.current
        if suite is None:
            script = generate(events, name_overrides=names)
            return {"script": script.script_py, "names": script.names_py}
        text = suite.names_text()
        symbols = symbols_of(events, names, names_file.known(text))
        merged = names_file.merge(text, symbols)
        return {"script": generate(events, name_overrides=merged.symbols).script_py, "names": merged.text}

    def begin_replay(self) -> dict[str, str]:
        """The script to run. Whoever runs it tells with `replay_…` what becomes of it."""
        with self._lock:
            events, names = list(self._normalised()), dict(self._names)
        script = self._script_of(events, names)
        with self._lock:
            self._replayed = [e.seq for e in events]
            lines = script["script"].splitlines()  # every step is one line, and the first one follows `def main`
            self._first_line = next((n for n, line in enumerate(lines, 2) if line.startswith("def main(")), 0)
            self._replay = {"outcome": "", "message": "", "step": None, "failures": []}
        self._publish()
        return script

    def _step_at(self, line: int) -> int | None:
        index = line - self._first_line
        return self._replayed[index] if 0 <= index < len(self._replayed) else None

    def replay_at(self, line: int) -> None:
        """This line of the script runs now."""
        with self._lock:
            if self._replay is None or (step := self._step_at(line)) is None:
                return
            self._replay = {**self._replay, "step": step}
        self._batcher.poke()

    def replay_failed(self, line: int, text: str, detail: str, missing: str = "") -> None:
        """A step failed: a check, after which the script goes on, or what ended it."""
        with self._lock:
            if self._replay is None:
                return
            step = self._step_at(line)
            self._replay = {**self._replay, "step": step, "failures": [
                *self._replay["failures"], {"seq": step, "text": text, "detail": detail, "missing": missing}]}
        self._batcher.poke()

    def replay_ended(self, outcome: str, message: str) -> None:
        with self._lock:
            if self._replay is None or self._replay["outcome"]:  # it was another script that ended
                return
            self._replay = {**self._replay, "outcome": outcome, "message": message}
        self._publish()

    def _finished_events(self) -> tuple[list[Event], dict[str, str]]:
        """The finished recording, and the names that were chosen for its objects."""
        with self._lock:
            self._editable()
            events, names = list(self._events), dict(self._names)
        if not events:
            raise AppError("Nothing was recorded.")
        return events, names

    def _recorded(self) -> tuple[list[Event], dict[str, str]]:
        """The finished recording; names of the suite's object map, which gets the objects it does not have yet."""
        events, names = self._finished_events()
        known = names_file.known(self._suites.suite.names_text())
        return events, self._suites.add_names(symbols_of(events, names, known)).symbols

    def save(self, name: str, overwrite: bool = False) -> str:
        """Save it as a test of the open suite; the test's name."""
        self._suites.suite  # noqa: B018 - says so when none is open
        events, names = self._finished_events()
        test = self._suites.save_events(name, events, names=names, truncated=self._truncated, overwrite=overwrite)
        with self._lock:
            self._saved = test
        self._publish()
        return test

    def snippet(self) -> str:
        """The recorded lines alone, to be put into a test that is there; its objects go into the object map."""
        events, symbols = self._recorded()
        self._suites.refresh()
        return "".join(f"{line_of(e, symbols)}\n" for e in events)

    def close(self) -> None:
        self._batcher.close()
        self._unknown.put(None)


def _must_fit(action: str, args: dict[str, Any]) -> None:
    """Raise when the script could not say it: a wrong argument, or a way to compare that does not work."""
    if action in NOTE_ACTIONS or action in PROGRAM_ACTIONS:
        return
    method = getattr(ScriptModule, WRITTEN_AS.get(action, action))
    given = {PY_KEYWORD_ARGS.get(k, k): v for k, v in args.items() if k != "masked"}
    try:
        inspect.signature(method).bind(None, "", **given)
    except TypeError as e:
        raise AppError(f"The arguments do not fit {action}: {e}.") from None
    how = args.get("how", "equals")
    if action == "checkProperty" and how not in COMPARISONS:
        raise AppError(f"A check can compare with: {', '.join(COMPARISONS)}.")
    if how == "matches":
        try:
            re.compile(str(args.get("expected")))
        except re.error as e:
            raise AppError(f"This is not a regular expression: {e}.") from None


def _normal(events: list[Event]) -> list[Event]:
    """Normalised. An event that is not as the recorder writes it stays as it came, and the others do not suffer for it."""
    try:
        return normalise(events)
    except Exception:
        if len(events) < 2:
            log.debug("a recorded event is not as expected", exc_info=True)
            return events
        half = len(events) // 2
        return _normal(events[:half]) + _normal(events[half:])


def _end(session: RecordingSession) -> bool:
    """Stop a recording whose end nobody waits for; whether something of it is missing."""
    try:
        return bool(session.stop().meta.get("truncated"))
    except RecordingError:  # the application is gone, or recorded no more
        return False
