"""What an assistant did, kept like a recording, so that a test can be made of it."""
from __future__ import annotations

import dataclasses
import itertools
import threading
import time
from typing import Any

from specter.record.emit import line_of, symbols_of
from specter.record.model import Event, ObjectRef
from specter_app.context import AppContext
from specter_app.errors import AppError, Exists

MAX_STEPS = 5000
MAX_LINE = 300  # characters of a step in an answer; a test gets all of them
MAX_SHOWN = 200  # steps in one answer


def _short(line: str) -> str:
    return line if len(line) <= MAX_LINE else f"{line[:MAX_LINE]}… ({len(line)} characters)"


class Steps:
    def __init__(self, ctx: AppContext):
        self._ctx = ctx
        self._lock = threading.Lock()
        self._events: list[Event] = []
        self._numbers = itertools.count(1)
        self._began = time.monotonic()

    def __len__(self) -> int:
        return len(self._events)

    def event(self, action: str, reference: ObjectRef, args: dict[str, Any]) -> Event:
        """A step that is not kept yet."""
        return Event(0, round((time.monotonic() - self._began) * 1000), action, reference, args)

    @staticmethod
    def masked(event: Event) -> Event:
        """Something was written into a password field. What it was is not kept, as in a recording."""
        return dataclasses.replace(event, action="setText", args={"text": "", "masked": True})

    def keep(self, event: Event) -> int:
        with self._lock:
            last = self._events[-1] if self._events else None
            if event.args.get("masked") and last and last.args.get("masked") and last.object.query == event.object.query:
                return last.seq  # typed key by key
            event.seq = next(self._numbers)
            self._events.append(event)
            del self._events[:-MAX_STEPS]
            return event.seq

    def line(self, event: Event) -> str:
        """The step as a line of a script, with the name the object would get in a test."""
        with self._lock:
            events = list(self._events)
        if event not in events:
            events.append(event)
        return _short(line_of(event, symbols_of(events, known=self._ctx.suites.known_names())))

    def lines(self) -> list[tuple[int, str]]:
        """The newest ones."""
        with self._lock:
            events = list(self._events)
        symbols = symbols_of(events, known=self._ctx.suites.known_names())
        return [(e.seq, _short(line_of(e, symbols))) for e in events[-MAX_SHOWN:]]

    def remove(self, numbers: list[int]) -> None:
        with self._lock:
            there = {e.seq for e in self._events}
            if wrong := [n for n in numbers if n not in there]:
                raise AppError(f"There is no step {', '.join(map(str, wrong))}.")
            self._events = [e for e in self._events if e.seq not in numbers]

    def clear(self) -> None:
        with self._lock:
            self._events = []

    def save(self, name: str, numbers: list[int] | None, overwrite: bool) -> str:
        """Write them (or the ones with these numbers) as a test of the open suite; the test's file."""
        with self._lock:
            there = {e.seq for e in self._events}
            if wrong := [n for n in numbers or [] if n not in there]:
                raise AppError(f"There is no step {', '.join(map(str, wrong))}.")
            events = [e for e in self._events if numbers is None or e.seq in numbers]
        if not events:
            raise AppError("There are no steps to save. Actions and checks that went well are kept as steps.")
        try:
            return self._ctx.suites.save_events(name, events, overwrite=overwrite)
        except Exists as e:
            raise Exists(f"{e} Choose another name, or say overwrite=true to replace it.") from e
