"""The console: what scripts print and report, and what Specter has to say about them."""
from __future__ import annotations

import time
from collections import deque
from typing import Any

from specter_app.errors import Missing
from specter_app.events import Batcher, EventHub, Send, Service, numbers

MAX_LINES = 5000
MAX_LINE_LENGTH = 20_000
MAX_PICTURE_BYTES = 50_000_000  # of all pictures together: some hundred windows
INTERVAL_S = 0.05


class ConsoleService(Service):
    def __init__(self, hub: EventHub):
        super().__init__(hub)
        self._lines: deque[dict[str, Any]] = deque(maxlen=MAX_LINES)
        self._new: deque[dict[str, Any]] = deque(maxlen=MAX_LINES)
        self._reset = False
        self._ids = numbers()
        self._pictures: dict[int, bytes] = {}
        self._dropped = 0  # older lines that are not kept
        self._test = ""
        self._batcher = Batcher(INTERVAL_S, self._flush, "specter-console")

    def about(self, test: str) -> None:
        """This test runs from now on, or none (""): the lines that come meanwhile belong to it, whoever writes them."""
        with self._lock:
            self._test = test

    def add(self, stream: str, text: str, *, detail: str = "", file: str = "", line: int = 0,
            image: bytes | None = None, case: str = "") -> None:
        """`stream`: "info" (Specter itself), "note", "assistant", "app", "stdout", "stderr" or the kind of a report's entry.
        `case`: the case of the test it belongs to."""
        with self._lock:
            picture = None
            if image:
                picture = next(self._ids)
                self._pictures[picture] = image
                kept = sum(map(len, self._pictures.values()))
                while kept > MAX_PICTURE_BYTES and len(self._pictures) > 1:
                    kept -= len(self._pictures.pop(next(iter(self._pictures))))
            entry = {"id": next(self._ids), "stream": stream, "text": text[:MAX_LINE_LENGTH],
                     "detail": detail[:MAX_LINE_LENGTH], "file": file, "line": line, "t": time.time(), "image": picture,
                     "case": case, "test": self._test}
            self._dropped += len(self._lines) == MAX_LINES
            self._lines.append(entry)
            self._new.append(entry)
        self._batcher.poke()

    def last(self) -> int:
        """The id of the newest line, for `since`."""
        with self._lock:
            return int(self._lines[-1]["id"]) if self._lines else 0

    def since(self, line_id: int) -> list[dict[str, Any]]:
        with self._lock:
            return [line for line in self._lines if line["id"] > line_id]

    def clear(self) -> None:
        with self._lock:
            self._lines.clear()
            self._new.clear()
            self._pictures.clear()
            self._dropped = 0
            self._reset = True
        self._batcher.poke()

    def _flush(self) -> None:
        with self._lock:
            if self._new or self._reset:
                self._hub.publish({"type": "console", "reset": self._reset, "lines": list(self._new), "dropped": self._dropped})
            self._new.clear()
            self._reset = False

    def snapshot(self, send: Send) -> None:
        with self._lock:
            # What is still waiting in `_new` is in `_lines` too; the page drops the ids it has.
            send({"type": "console", "reset": True, "lines": list(self._lines), "dropped": self._dropped})

    def picture(self, picture_id: int) -> bytes:
        with self._lock:
            image = self._pictures.get(picture_id)
        if image is None:
            raise Missing("There is no such picture any more.")
        return image

    def close(self) -> None:
        self._batcher.close()
