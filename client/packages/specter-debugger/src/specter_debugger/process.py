"""Starts a script in a process of its own, and controls it."""
from __future__ import annotations

import base64
import itertools
import json
import logging
import re
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from specter.client.client import CONNECT_TO_ENV
from specter.client.hosts import address
from specter.client.ports import HOST_ENV, PORT_ENV, TOKEN_ENV
from specter.client.process import terminate_tree
from specter.client.programs import apart, user_environment
from specter_debugger.events import Breakpoint

log = logging.getLogger(__name__)

STOP_GRACE_S = 2.0
# A test that took too long gets this time to notice it (a picture of the application is made meanwhile), and then this
# time for `teardown` and `after_test`.
TIME_LIMIT_GRACE_S = 4.0
TEARDOWN_GRACE_S = 10.0
APP_ENV = "SPECTER_APP"  # the application of the suite as JSON, for `m.startApplication`: see `Job.app`
UPDATE_PICTURES_ENV = "SPECTER_UPDATE_PICTURES"
PICTURES = ("image", "expected", "difference")
OUTCOMES = ("passed", "failed", "error", "stopped", "skipped")
_SURROGATE = re.compile("[\ud800-\udfff]")


def storable(data: Any) -> Any:
    """The same data without halves of characters, which a script can print (a file name that is not text, for example)
    but which can neither be written to a file nor be sent to the page."""
    if isinstance(data, str):
        return data if data.isascii() else _SURROGATE.sub("\N{REPLACEMENT CHARACTER}", data)
    if isinstance(data, list):
        return [storable(item) for item in data]
    if isinstance(data, dict):
        return {storable(key): storable(value) for key, value in data.items()}
    return data


@dataclass
class Job:
    file: str  # the script's path, or a made-up name in angle brackets
    source: str
    host: str = "127.0.0.1"
    port: int = 5010
    token: str = ""  # what the application's server asks for
    modules: dict[str, dict[str, str]] = field(default_factory=dict)  # {module: {"file": …, "source": …}}
    paths: list[str] = field(default_factory=list)  # folders to import from, also the files one can step into
    breakpoints: Mapping[str, Sequence[int | Breakpoint]] = field(default_factory=dict)  # by file
    stop_on_entry: bool = False  # pause at the first line of `setup` or `main`, without those at the first line
    cwd: str | None = None
    trace: bool = False  # a picture for every step, told as `picture`
    app: dict[str, Any] | None = None  # how the suite's application is started: see `suite_run.describe_app`
    update_pictures: bool = False  # `checkPicture` writes the pictures it compares with
    processes: list[int] = field(default_factory=list)  # end these when Specter is gone: nobody else knows of them
    call: str = ""  # call this function of the file, without `m`, instead of running a test (`before_suite`)


def child_command() -> list[str]:
    """The program that is `specter_debugger.child`: this Python, or the console program of a packaged Specter."""
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).with_name("specter-cli" + Path(sys.executable).suffix)), "--script-child"]
    return [sys.executable, "-X", "utf8", "-m", "specter_debugger.child"]


class ScriptProcess:
    """One run of one script. `on_event(name, data)` is called on a background thread, `finished` always as the last.

    The events and their data are in `specter_debugger.events`.
    """

    def __init__(self, job: Job, on_event: Callable[[str, dict[str, Any]], None]):
        self._on_event = on_event
        self._lock = threading.Lock()
        self._telling = threading.RLock()
        self._ended = False  # `finished` was told
        self._stopping = False
        self._finished: dict[str, Any] | None = None
        self._overtime: dict[str, Any] | None = None  # `finished` of a test that does not end in time
        self._end_by: threading.Timer | None = None
        self._questions = itertools.count(1)
        self._checks = 0  # for a process that does not get to tell
        environment = {**user_environment(), "PYTHONIOENCODING": "utf-8", HOST_ENV: job.host, PORT_ENV: str(job.port),
                       CONNECT_TO_ENV: address(job.host, job.port)}
        if job.token:
            environment[TOKEN_ENV] = job.token
        if job.app is not None:
            environment[APP_ENV] = json.dumps(job.app)
        if job.update_pictures:
            environment[UPDATE_PICTURES_ENV] = "1"
        self._process = subprocess.Popen(
            child_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", env=environment, cwd=job.cwd, **_without_window())
        self._send(asdict(replace(job, token="")))
        self._error_reader = threading.Thread(target=self._read_errors, name="specter-script-stderr", daemon=True)
        self._error_reader.start()
        self._reader = threading.Thread(target=self._read, name="specter-script", daemon=True)
        self._reader.start()

    @property
    def running(self) -> bool:
        return self._reader.is_alive()

    def wait(self, timeout: float | None = None) -> dict[str, Any] | None:
        """The data of `finished`, or None when the script still runs after `timeout`."""
        self._reader.join(timeout)
        return None if self._reader.is_alive() else self._finished

    def control(self, command: str) -> None:
        """"pause", "resume", "step" (into), "next" (over), "finish" (out of the function) or "stop"."""
        if command == "stop":
            self.stop()
        else:
            self._send({"command": command})

    def set_breakpoints(self, file: str, breakpoints: Sequence[int | Breakpoint], text: str | None = None) -> None:
        """Replace the breakpoints of a file; the event `breakpoints` tells where they are.

        The process runs the text the file had when it began. When it was edited since, give the `text` that the lines
        are of: each breakpoint then stays at its line of code, wherever that is in the text that runs.
        """
        self._send({"command": "breakpoints", "file": file, "breakpoints": list(breakpoints), "text": text})

    def evaluate(self, expression: str, frame: int = 0) -> int:
        """Ask for the value of an expression while the script is paused, in a frame of the stack (0: the innermost).

        The event `evaluated` with the returned id has the answer. It does not come when the script ends before.
        What the expression reports (`m.checkExists(…)`) is not part of the test; what it does to the application is done.
        """
        question = next(self._questions)
        self._send({"command": "evaluate", "id": question, "expression": expression, "frame": frame})
        return question

    def stop(self, grace: float = STOP_GRACE_S) -> None:
        """Ask the script to end; a script that does not (it sleeps, or catches everything) is ended after `grace`."""
        with self._lock:
            if self._stopping:
                return
            self._stopping = True
        self._send({"command": "stop"})
        self._kill_after(grace)

    def time_is_up(self, seconds: float) -> None:
        """End a test that took longer than its time limit. It is an `error` that names the line where the test was;
        `teardown` and `after_test` are still called, if the script can be interrupted at all."""
        self._overtime = {"outcome": "error", "file": "", "line": 0,
                          "message": f"The test took longer than {seconds:g} seconds, its time limit."}
        self._send({"command": "timeout", "seconds": seconds})
        self._kill_after(TIME_LIMIT_GRACE_S)

    def _kill_after(self, seconds: float) -> None:
        with self._lock:
            if self._end_by is not None:
                self._end_by.cancel()
            # With what it started: an application of `m.startApplication` would stay for nobody.
            timer = self._end_by = threading.Timer(seconds, terminate_tree, (self._process.pid,))
            timer.daemon = True
            timer.start()

    def _send(self, message: dict[str, Any]) -> None:
        with self._lock:
            try:
                assert self._process.stdin is not None
                self._process.stdin.write(json.dumps(message) + "\n")
                self._process.stdin.flush()
            except (OSError, ValueError):  # it has ended; the reader tells
                pass

    def _read_errors(self) -> None:
        """What did not go through the script's own stderr: a crash of Python itself, or of a library in C, and what
        programs print that the script started. Those may outlive it and then still hold this pipe."""
        assert self._process.stderr is not None
        with self._process.stderr as errors:
            for line in errors:
                self._tell("output", {"stream": "stderr", "text": line})

    def _read(self) -> None:
        assert self._process.stdout is not None
        for line in self._process.stdout:
            try:
                data = storable(json.loads(line))
            except json.JSONDecodeError:
                continue
            event = data.pop("event")
            if event == "finished":
                self._finished = data
            elif event == "overtime":
                self._overtime = data
            elif event == "tidying":  # it noticed that its time is up
                if not self._stopping:
                    self._kill_after(TEARDOWN_GRACE_S)
            else:
                self._checks += event == "entry" and data["kind"] in ("pass", "fail")
                for name in PICTURES:
                    if data.get(name):
                        data[name] = base64.b64decode(data[name])
                self._tell(event, data)
        code = self._process.wait()
        self._error_reader.join(1)
        if self._finished is None:
            message = "" if self._stopping else f"The script's process ended unexpectedly (exit code {code})."
            ended = {"outcome": "stopped" if self._stopping else "error", "message": message, "file": "", "line": 0}
            self._finished = {**(ended if self._stopping or self._overtime is None else self._overtime),
                              "checks": self._checks, "notes": []}
        with self._lock:
            if self._end_by is not None:
                self._end_by.cancel()
        for pipe in (self._process.stdin, self._process.stdout):
            try:
                if pipe is not None:
                    pipe.close()
            except OSError:
                pass
        self._tell("finished", self._finished)

    def _tell(self, event: str, data: dict[str, Any]) -> None:
        with self._telling:
            if self._ended:
                return
            self._ended = event == "finished"
            try:
                self._on_event(event, data)
            except Exception:
                log.exception("the handler of a script's event failed")


def _without_window() -> dict[str, Any]:
    """On Windows a console of its own that is not shown, so also apart from the Ctrl+C of Specter's console."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return apart()
