"""The applications that the tests of a suite run against."""
from __future__ import annotations

import logging
import os
import tempfile
import threading
import time
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any, Protocol

from specter.client import AttachException, Client, Program, StartedApplication
from specter.client.application import CRASH_WAIT_S, dumps_core
from specter.client.attach import Injector
from specter.client.client import EXIT_REASON_S, LOST
from specter.client.process import terminate_tree
from specter.suite import Suite

log = logging.getLogger(__name__)

# What the application printed during one test; of more, the end is kept.
MAX_OUTPUT = 5_000_000
# An application that has not answered for so long after a test hangs, and the next test would only wait for it.
HANGS_AFTER_S = 10.0
NO_ANSWER = f"The application has not answered for {HANGS_AFTER_S:g} seconds. It may hang, or stand in a debugger."


class Target(Protocol):
    """The application the tests run against."""

    name: str

    def describe(self) -> dict[str, Any] | None:
        """What a test needs to start it once more (`describe_app`); None: what the suite says."""

    def prepare(self) -> tuple[str, int]:
        """Called before every test: the address of a server that answers. Raises AttachException."""

    def token(self) -> str:
        """What its server asks for, "" for nothing."""

    def processes(self) -> list[int]:
        """Those that are only there for the tests: they have to end when Specter does, whatever ends it."""

    def ended(self) -> str:
        """Asked after every test: how the application ended, or "" while it runs."""

    def finish(self) -> str:
        """Called after every test, when it is over: why the application did not end as it should, or ""."""

    def printed(self) -> bytes:
        """What the application printed since this was asked last."""

    def cancel(self) -> None:
        """Called by another thread when the run is to stop: a `prepare` that still waits ends with an AttachException."""

    def release(self) -> str:
        """Called once, after the last test; answers like `finish`."""

    def another(self) -> Target | None:
        """One like this with an application of its own, for tests that run at the same time; None: there is only this."""


def describe_app(suite: Suite, library: str | None = None, *, host: str = "127.0.0.1",
                 fake: bool = False) -> dict[str, Any] | None:
    """The suite's application for `Job.app`: what `m.startApplication()` starts in a test; None when it names none."""
    program = suite.program()
    return _description(program, library, host, fake) if program.path else None


def _description(program: Program, library: str | None, host: str, fake: bool) -> dict[str, Any]:
    return {**asdict(program), "library": library or "", "host": host, "fake": fake}


def tells_clean_end(reason: str) -> bool:
    return reason.endswith("exited normally (exit code 0).")


class RunningApp:
    """An application someone else started: the tests share it."""

    def __init__(self, name: str, host: str, port: int, client: Client, app: dict[str, Any] | None = None):
        """`client`: a connection to it, to see whether it is still there. `app`: see `describe_app`."""
        self.name, self._host, self._port, self._client, self._app = name, host, port, client, app

    def describe(self) -> dict[str, Any] | None:
        return self._app

    def prepare(self) -> tuple[str, int]:
        if problem := self._client.check_process():
            raise AttachException(problem)
        if not self._client.answers(HANGS_AFTER_S):
            raise AttachException(self._client.check_process() or NO_ANSWER)
        return self._host, self._port

    def token(self) -> str:
        return self._client.token

    def processes(self) -> list[int]:
        return []

    def ended(self) -> str:
        if self._client.answers(EXIT_REASON_S):
            return ""
        # A connection breaks a moment before the system knows that the process has ended, or long before: while it crashes.
        process, begun = self._client.process(), time.monotonic()
        while (reason := self._client.check_process()) is None and time.monotonic() < begun + (
                CRASH_WAIT_S if process is not None and dumps_core(process.pid) else EXIT_REASON_S):
            time.sleep(0.05)
        return reason or ("" if self._client.is_connected() else LOST)

    def finish(self) -> str:
        return ""

    def printed(self) -> bytes:
        return b""

    def cancel(self) -> None:
        pass

    def release(self) -> str:
        return ""

    def another(self) -> None:
        return None


class LaunchedApp:
    """An application started for the run: a new one for every test, or (restart=False) one for all that do not crash it."""

    def __init__(self, program: Program, library: str | None, *, restart: bool = True, host: str = "127.0.0.1",
                 inject: Injector | None = None):
        self.name = os.path.basename(program.path)
        self._program, self._library = replace(program, path=os.path.abspath(program.path)), library
        self._restart, self._host, self._inject = restart, host, inject
        self._started: StartedApplication | None = None
        self._closing: StartedApplication | None = None
        self._lock = threading.Lock()
        self._starting: int | None = None  # the process that is being attached to
        self._cancelled = False
        self._output: Path | None = None  # everything the application prints
        self._read = 0  # up to where `printed` has told it

    def describe(self) -> dict[str, Any]:
        return _description(self._program, self._library, self._host, self._inject is not None)

    def prepare(self) -> tuple[str, int]:
        started = self._started
        if started is not None and not self._restart and started.alive():
            return started.host, started.port
        self._close()
        self._new_output()
        try:
            started = self._started = StartedApplication.of(
                self._program, library=self._library, host=self._host, inject=self._inject, output=self._output,
                on_started=self._has_started, for_tests=True)
        finally:
            with self._lock:
                self._starting = None
        with self._lock:
            if self._cancelled:  # just now, when there was nothing left to interrupt
                raise AttachException("The run was stopped.")
        return started.host, started.port

    def _has_started(self, pid: int) -> None:
        with self._lock:
            if self._cancelled:
                raise AttachException("The run was stopped.")
            self._starting = pid

    def token(self) -> str:
        return "" if self._started is None else self._started.client.token

    def processes(self) -> list[int]:
        return [] if self._started is None else list(dict.fromkeys((self._started.launcher_pid, self._started.pid)))

    def ended(self) -> str:
        if self._started is None:
            return ""
        self._started.wait_if_crashing()
        return self._started.exit_reason()

    def finish(self) -> str:
        started = self._started
        if self._restart:
            return self._close()
        if started is None or self._cancelled or not started.alive() or started.client.answers(HANGS_AFTER_S):
            return ""
        started.wait_if_crashing()
        if not started.alive():
            return started.exit_reason()  # it was still ending when `ended` was asked
        self._started = None
        started.kill()
        return f"{NO_ANSWER} Specter ended it, and the next test gets a new one."

    def _close(self) -> str:
        started, self._started = self._started, None
        if started is None:
            return ""
        with self._lock:
            self._closing = started
            cancelled = self._cancelled
        try:
            if not cancelled:
                return started.close()
            started.kill()
            return ""
        finally:
            with self._lock:
                self._closing = None

    def _new_output(self) -> None:
        self._drop_output()
        try:
            handle, name = tempfile.mkstemp(prefix="specter-output-", suffix=".txt")
        except OSError:
            log.warning("what the application prints cannot be kept", exc_info=True)
            return
        os.close(handle)
        self._output, self._read = Path(name), 0

    def _drop_output(self) -> None:
        if self._output is not None:
            try:
                self._output.unlink(missing_ok=True)
            except OSError:  # on Windows while something the application started still has it open
                pass
            self._output = None

    def printed(self) -> bytes:
        if self._output is None:
            return b""
        try:
            with self._output.open("rb") as file:
                size = file.seek(0, os.SEEK_END)
                begin = max(self._read, size - MAX_OUTPUT)
                file.seek(begin)
                data = file.read(size - begin)
        except OSError:
            return b""
        left_out = b"... (the beginning is left out)\n" if begin > self._read else b""
        self._read = size
        return left_out + data

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            starting, closing = self._starting, self._closing
        if starting is not None:
            terminate_tree(starting)
        if closing is not None:  # nobody waits for its good end any more
            closing.kill()

    def release(self) -> str:
        try:
            return self._close()
        finally:
            self._drop_output()

    def another(self) -> LaunchedApp:
        return LaunchedApp(self._program, self._library, restart=self._restart, host=self._host, inject=self._inject)
