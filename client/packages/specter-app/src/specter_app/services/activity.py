"""One thing at a time: a recording, a script or a run of tests each want the application for themselves."""
from __future__ import annotations

import threading

from specter_app.errors import NotNow

RECORDING, SCRIPT, TESTS = "recording", "script", "tests"
_RUNNING = {RECORDING: "A recording is running.", SCRIPT: "A script is running.", TESTS: "Tests are running."}


class Activity:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._current: str | None = None

    @property
    def current(self) -> str | None:
        """What runs now."""
        return self._current

    def claim(self, what: str) -> None:
        with self._lock:
            if self._current is not None:
                raise NotNow(f"{_RUNNING[self._current]} Stop it first.")
            self._current = what

    def must_not_run(self, *what: str) -> None:
        """Raise when one of these runs now: for what would take away from under it what it works with."""
        with self._lock:
            if self._current in what:
                raise NotNow(f"{_RUNNING[self._current]} Stop it first.")

    def release(self, what: str) -> None:
        with self._lock:
            if self._current == what:
                self._current = None
