"""How a test runs: `run(main)`, what a generated test script ends with.

    hooks.py: before_test(m)  →  setup(m)  →  main(m)  →  teardown(m)  →  hooks.py: after_test(m)

All but `main` are optional. `setup` and `teardown` are functions of the test's file, `hooks.py` is a file beside it. The
last two are called whatever happened before them. Specter calls `run` itself for a file that has a `main` and does not.
"""
from __future__ import annotations

import importlib
import inspect
import os
import sys
import traceback
from collections.abc import Callable, Mapping
from typing import Any

from google.protobuf.empty_pb2 import Empty

from specter.client.application import WHILE_CLOSING
from specter.client.client import Client
from specter.client.ports import DEFAULT_PORT, HOST_ENV, PORT_ENV
from specter.client.process import tells_crash
from specter.client.stream import StreamReader
from specter.proto.specter_pb2 import AppMessage
from specter.scripts import applications, report
from specter.scripts.errors import ReplayError
from specter.scripts.module import ScriptModule

CONNECT_TIMEOUT_S = 10.0
HOOKS = "hooks"
BEFORE_TEST, SETUP, MAIN, TEARDOWN, AFTER_TEST = "before_test", "setup", "main", "teardown", "after_test"
_LEVELS = {AppMessage.WARNING: "warning", AppMessage.CRITICAL: "critical", AppMessage.FATAL: "fatal"}

TestFunction = Callable[[ScriptModule], Any]


class Runner:
    """What the process around a test learns while it runs. This one is for a test that was started by hand."""

    def __init__(self) -> None:
        self.called = False  # `run` was

    def connected(self, client: Client) -> None:
        """This is the connection to the application under test."""

    def begin(self, phase: str) -> None:
        """One of the five functions is called next."""

    def failed(self, phase: str, error: BaseException, first: bool) -> None:
        """One of them raised. The first error is raised again in the end, after the functions that are always called."""
        if not first:
            report.current().error(error, _place(error))

    def note(self, what: str) -> None:
        """Something to know about the test that does not make it fail."""
        report.current().add("log", what, location=("", 0))

    def end(self) -> None:
        """All are done; the connection is closed next."""


_runner = Runner()


def install_runner(runner: Runner) -> None:
    global _runner
    _runner = runner


def run(main: TestFunction) -> None:
    """Connect to the application and run the test; ends the program with exit code 1 when a check failed.

    The server's address comes from SPECTER_SERVER_HOST and SPECTER_SERVER_PORT, else 127.0.0.1:5010.
    """
    run_test(main, sys._getframe(1).f_globals)


def run_test(main: TestFunction, test: Mapping[str, Any]) -> None:
    """`run`, with the names of the test's file, where `setup` and `teardown` are."""
    _runner.called = True
    hooks = _hooks_beside(test)
    functions = {BEFORE_TEST: getattr(hooks, BEFORE_TEST, None), SETUP: test.get(SETUP), MAIN: main,
                 TEARDOWN: test.get(TEARDOWN), AFTER_TEST: getattr(hooks, AFTER_TEST, None)}
    host, port = os.environ.get(HOST_ENV, "127.0.0.1"), int(os.environ.get(PORT_ENV) or DEFAULT_PORT)
    client = Client()
    client.connect_to_host(host, port)
    try:
        if not client.wait_for_connected(CONNECT_TIMEOUT_S):
            raise SystemExit(f"Could not connect to the Specter server on {host}:{port}")
        _runner.connected(client)
        m = ScriptModule(client)
        messages = _tell_messages(client)
        crash = ""
        try:
            try:
                _call_all(m, functions)
            finally:
                report.current().camera = m._failure_picture
                crash = _end_applications()
            if crash:
                raise ReplayError(f"An application that the test had started ended during it. {crash}")
        finally:
            _runner.end()
            messages.stop()  # before the client is closed: nobody may use a connection that is closing
        failures = report.current().failures
    finally:
        client.close()
    if failures:
        raise SystemExit(1)


def _end_applications() -> str:
    """Close what `m.startApplication` has started and the test has not closed; how one of them had crashed, or ""."""
    crash = ""
    for said in applications.end_started_applications():
        if tells_crash(said) and not said.endswith(WHILE_CLOSING):
            crash = crash or said
        else:
            _runner.note(said)
    return crash


def _call_all(m: ScriptModule, functions: Mapping[str, Any]) -> None:
    first: BaseException | None = None
    for phases, always in ((BEFORE_TEST, SETUP, MAIN), False), ((TEARDOWN, AFTER_TEST), True):
        for phase in phases:
            function = functions[phase]
            if not callable(function) or first is not None and not always:
                continue
            if phase != MAIN and not _takes_m(function):
                # An older suite may have a function of this name for itself, and calls it with what it needs.
                _runner.note(f"{phase} was not called: it has to be a function with one argument, m.")
                continue
            try:
                _runner.begin(phase)
                _has_to_run(function, phase)
                function(m)
            except BaseException as e:  # SystemExit too: what was set up is put away before the program ends
                _runner.failed(phase, e, first is None)
                first = first or e
    if first is not None:
        raise first


def _has_to_run(function: Callable[..., Any], phase: str) -> None:
    """Calling an `async` function, or one with a `yield`, runs nothing of it: the test would pass without a word."""
    why = "is async. Write it without: def" if inspect.iscoroutinefunction(function) or inspect.isasyncgenfunction(function) \
        else "has a yield in it. Take that out of def" if inspect.isgeneratorfunction(function) else ""
    if why:
        code = inspect.unwrap(function).__code__
        raise SyntaxError(f"nothing of {phase} would run, because it {why} {phase}(m)", (code.co_filename, code.co_firstlineno, None, None))


def _takes_m(function: Callable[..., Any]) -> bool:
    try:
        inspect.signature(function).bind(None)
    except TypeError:
        return False
    except ValueError:  # it does not say what it takes
        pass
    return True


def _hooks_beside(test: Mapping[str, Any]) -> Any:
    """The module `hooks.py` in the folder of the test, or None."""
    file = test.get("__file__")
    if not isinstance(file, str) or file.startswith("<"):  # a recording, or a script without a file
        return None
    if not os.path.isfile(os.path.join(os.path.dirname(os.path.abspath(file)), f"{HOOKS}.py")):
        return None
    return importlib.import_module(HOOKS)


def _tell_messages(client: Client) -> StreamReader:
    """Report what the application says through qWarning and the like. An old server has no such stream: then nothing."""
    def told(message: Any) -> None:
        report.current().add("app", message.text, level_of(message), location=("", 0))

    return StreamReader(client.application_stub.ListenMessages(Empty()), told)


def level_of(message: Any) -> str:
    """How bad it is, and where in the application it comes from: "warning, qt.network"."""
    category = "" if message.category in ("", "default") else f", {message.category}"
    return _LEVELS.get(message.level, "warning") + category


def _place(error: BaseException) -> tuple[str, int]:
    """The innermost line that is not Specter's own."""
    place = ("", 0)
    for frame, line in traceback.walk_tb(error.__traceback__):
        if frame.f_globals.get("__name__", "").split(".")[0] != "specter":
            place = frame.f_code.co_filename, line
    return place
