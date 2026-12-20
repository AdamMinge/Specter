"""One script at a time: the recording, or a test in the debugger, run against the connected application."""
from __future__ import annotations

import ast
import inspect
import queue
import threading
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from specter.scripts import ScriptModule
from specter_app.errors import AppError, NotNow
from specter_app.events import Batcher, EventHub, Send, Service
from specter_app.services.activity import SCRIPT, Activity
from specter_app.services.connection import ConnectionService
from specter_app.services.console import ConsoleService
from specter_app.services.recorder import RecorderService
from specter_app.services.suites import SuiteService
from specter_app.settings import SettingsStore
from specter_debugger.breakpoints import as_breakpoint, compiled, lines_with_code, placed
from specter_debugger.events import Breakpoint
from specter_debugger.process import Job, ScriptProcess
from specter_debugger.targets import describe_app

RECORDING_FILE = "<recording>"
RECORDING_NAMES_FILE = "<names of the recording>"
PYTHON_FILE = "<python>"
RUNNER_FILE = "<specter>"
# Runs a few lines as they are: with `m` and the suite's object map, and the value of the last line is printed.
PYTHON = '''from specter import run


def main(m):
    space = {{"m": m, "__name__": "python"}}
    try:
        import names
        space["names"] = names
    except ImportError:
        pass
    lines, last = {lines!r}, {last!r}
    exec(compile(lines, {file!r}, "exec"), space)
    if last and (value := eval(compile(last, {file!r}, "eval"), space)) is not None:
        print(repr(value))


def lines():
    run(main)
'''
INTERVAL_S = 0.05
# How long a script may take to fail by itself once the application is gone: its error says which line was running.
GONE_GRACE_S = 3.0
# How long an expression may take: it may ask the application for something.
EVALUATE_S = 20.0
MAX_FAILURES = 100  # told to the page; the console has all of them
CONTROLS = ("pause", "resume", "step", "next", "finish", "stop")


def script_api() -> list[dict[str, str]]:
    """The public methods of a script's `m`: name, signature and what its docstring says."""
    found = []
    for name, method in inspect.getmembers(ScriptModule, inspect.isfunction):
        if name.startswith("_"):
            continue
        parameters = [p.replace(annotation=inspect.Parameter.empty) for p in inspect.signature(method).parameters.values()]
        found.append({"name": name, "signature": str(inspect.Signature(parameters[1:])), "doc": inspect.getdoc(method) or ""})
    return found


def python_source(lines: str) -> str:
    """The script that runs these lines; the last of them is kept apart when it is an expression, to show its value."""
    last = ""
    try:
        body = ast.parse(lines).body
        if body and isinstance(body[-1], ast.Expr):
            place, text = body[-1], lines.splitlines(keepends=True)
            at = place.lineno - 1
            column = len(text[at].encode()[:place.col_offset].decode())
            # As many empty lines as were before it: an error in it names the right line.
            last = "\n" * at + "(" + "".join([text[at][column:], *text[at + 1:]]).strip().rstrip(";") + "\n)"
            compile(last, PYTHON_FILE, "eval")
            lines = "".join(text[:at]) + text[at][:column]
    except (SyntaxError, ValueError):  # it is told where the lines run
        last = ""
    return PYTHON.format(lines=lines, last=last, file=PYTHON_FILE)


def _asked(breakpoint: dict[str, Any]) -> Breakpoint:
    return {"line": breakpoint["line"], "condition": breakpoint["condition"]}


class ScriptService(Service):
    def __init__(self, hub: EventHub, connection: ConnectionService, suites: SuiteService, recorder: RecorderService,
                 settings: SettingsStore, console: ConsoleService, activity: Activity):
        super().__init__(hub)
        self._connection, self._suites, self._recorder, self._settings = connection, suites, recorder, settings
        self._console, self._activity = console, activity
        self._process: ScriptProcess | None = None
        self._questions: dict[int, queue.Queue[dict[str, Any] | None]] = {}  # expressions that wait for their value
        # By the file's name in the suite: `line`, `condition`, `at` (where it stops: the next line with code; 0: nowhere)
        # and `error` (why the condition cannot work).
        self._breakpoints: dict[str, list[dict[str, Any]]] = {}
        self._folder = suites.folder
        self._script: dict[str, Any] = {"state": "idle", "name": "", "file": "", "line": None, "stack": [], "reason": "",
                                        "problem": "", "outcome": "", "message": "", "failures": []}
        self._batcher = Batcher(INTERVAL_S, self._publish, "specter-script-state")
        connection.on_lost.append(self._lost)
        connection.on_leaving.append(lambda: activity.must_not_run(SCRIPT))
        suites.on_changed.append(self._suite_changed)
        suites.on_moved.append(self._file_moved)

    def _file_moved(self, old: str, new: str | None) -> None:
        """Its breakpoints go with a file. Of one that another program deletes they stay: it may be back soon."""
        with self._lock:
            others = dict(self._breakpoints)
            there = others.pop(old, None)
            if there is not None:
                self._breakpoints = others if new is None else {**others, new: there}
                self._hub.publish({"type": "breakpoints", "breakpoints": self._breakpoints})

    def _suite_changed(self) -> None:
        with self._lock:
            if self._suites.folder != self._folder:  # another suite may have files of the same names
                self._folder, self._breakpoints = self._suites.folder, {}
                self._hub.publish({"type": "breakpoints", "breakpoints": {}})
                if self._script["state"] == "idle":  # nor has a test of the same name ended like the one before
                    self._set(name="", file="", line=None, outcome="", message="", failures=[])

    def snapshot(self, send: Send) -> None:
        with self._lock:
            send({"type": "script", "script": dict(self._script)})
            send({"type": "breakpoints", "breakpoints": self._breakpoints})

    def state(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._script)

    def wait(self, timeout: float, states: tuple[str, ...] = ("idle",)) -> bool:
        """Wait until no script runs (or until it is in one of these states); whether that was in time."""
        deadline = time.monotonic() + timeout
        while self.state()["state"] not in states:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.02)
        return True

    def _publish(self) -> None:
        with self._lock:
            self._hub.publish({"type": "script", "script": dict(self._script)})

    def _set(self, **changes: Any) -> None:
        with self._lock:
            self._script = {**self._script, **changes}
            self._publish()

    # ---- running --------------------------------------------------------------------

    def run_recording(self, stop_on_entry: bool = False) -> None:
        if self._recorder.recording:
            raise NotNow("Stop the recording first.")
        with self._claimed():
            self._connection.endpoint()  # before anybody is told of a replay
            text = self._recorder.begin_replay()
            try:
                self._start("Recording", self._job(RECORDING_FILE, text["script"], stop_on_entry=stop_on_entry, modules={
                    "names": {"file": RECORDING_NAMES_FILE, "source": text["names"]}}))
            except AppError as e:
                self._recorder.replay_ended("error", str(e))
                raise

    def _job(self, file: str, source: str, **more: Any) -> Job:
        """A script that is at home in the open suite, if there is one: its modules, data, pictures and application."""
        suite = self._suites.current
        if suite is None:
            return Job(file, source, **more)
        app = describe_app(suite, self._settings.library()[0], host=self._settings.value.host,
                           fake=self._connection.inject is not None)
        return Job(file, source, paths=[str(suite.path)], cwd=str(suite.path), app=app, **more)

    def run_python(self, lines: str, title: str = "Python") -> None:
        """Run a few lines with `m`, and with `names` when a suite is open."""
        with self._claimed():
            # As a module, though it is never imported, so that Python knows the file: for tracebacks, and for where it failed.
            self._start(title, self._job(RUNNER_FILE, python_source(lines), call="lines",
                                         modules={"specter_lines": {"file": PYTHON_FILE, "source": lines}}))

    @contextmanager
    def _claimed(self) -> Iterator[None]:
        """The application is for this script, from before it is started until `_finished`, or an error here."""
        self._activity.claim(SCRIPT)
        try:
            yield
        except BaseException:
            self._activity.release(SCRIPT)
            raise

    def run_test(self, name: str, stop_on_entry: bool = False, update_pictures: bool = False) -> None:
        """Run a test of the suite. Without a connection the suite's application is started first.

        `update_pictures`: its `checkPicture` writes the pictures it compares with.
        """
        suite = self._suites.suite
        path = suite.file(f"{name}.py")
        source, _ = suite.read(path.name)
        with self._claimed():
            if self._connection.state()["state"] != "connected":
                program = suite.program()
                if not program.path:
                    raise NotNow("Connect to an application first, or set the suite's application.")
                self._connection.launch(program)
            with self._lock:
                breakpoints = {str(suite.path / f): [_asked(b) for b in those] for f, those in self._breakpoints.items()}
            self._start(name, self._job(str(path), source, breakpoints=breakpoints, stop_on_entry=stop_on_entry,
                                        update_pictures=update_pictures))

    def _start(self, name: str, job: Job) -> None:
        job.host, job.port, app = self._connection.endpoint()
        job.token = self._connection.client.token
        self._console.about(name)
        self._console.add("info", f"{name} runs against {app}")
        self._set(state="running", name=name, file=self._suites.display(job.file), line=None, stack=[], reason="",
                  problem="", outcome="", message="", failures=[])
        try:
            with self._lock:  # its first events wait until the process is known
                self._process = ScriptProcess(job, self._on_event)
        except OSError as e:
            self._console.about("")
            self._set(state="idle", outcome="error", message=str(e))
            raise AppError(f"Python could not be started: {e}") from e

    def control(self, command: str) -> None:
        if command not in CONTROLS:
            raise AppError(f"There is no command {command}.")
        with self._lock:
            process = self._process
            if process is None or self._script["state"] == "idle":
                raise NotNow("No script is running.")
            if command in ("resume", "step", "next", "finish") and self._script["state"] != "paused":
                raise NotNow("The script is not paused.")
            if command == "stop":
                self._set(state="stopping")
            elif command != "pause":
                self._set(state="running", stack=[], reason="", problem="")
        process.control(command)

    def set_breakpoints(self, file: str, breakpoints: Sequence[int | Breakpoint], text: str | None = None) -> None:
        """Replace the breakpoints of a file. `text` is what the lines are of, when that is not saved (yet)."""
        path = self._suites.path_of(file)
        if text is None:
            text = self._suites.read(file)["text"] if not file.startswith("<") else ""
        code = lines_with_code(text, path)
        conditions = dict(sorted(map(as_breakpoint, breakpoints)))
        there = [{"line": line, "condition": condition, "at": placed(line, code) if code else line,
                  "error": compiled(condition)[1]} for line, condition in conditions.items()]
        with self._lock:
            self._breakpoints = {f: those for f, those in {**self._breakpoints, file: there}.items() if those}
            self._hub.publish({"type": "breakpoints", "breakpoints": self._breakpoints})
            process = self._process
        if process is not None:
            process.set_breakpoints(path, [_asked(b) for b in there], text)

    def breakpoints(self) -> dict[str, list[dict[str, Any]]]:
        with self._lock:
            return self._breakpoints

    def evaluate(self, expression: str, frame: int = 0, timeout: float = EVALUATE_S) -> dict[str, Any]:
        """The value of an expression where the script is paused, in a frame of its stack (0: the innermost one):
        `ok`, `text` (the value, or the error), `type`, and `plain`: a text as it reads, without quotes and escapes, or None."""
        if not expression.strip():
            raise AppError("Type an expression, like m.exists(names.saveButton).")
        answer: queue.Queue[dict[str, Any] | None] = queue.Queue()
        with self._lock:
            if self._process is None or self._script["state"] != "paused":
                raise NotNow("Values can be asked for while the script is paused.")
            question = self._process.evaluate(expression, frame)
            self._questions[question] = answer
        try:
            data = answer.get(timeout=timeout)
        except queue.Empty:
            raise AppError(f"There is no answer after {timeout:g} seconds. The script goes on when there is one.") from None
        finally:
            with self._lock:
                self._questions.pop(question, None)
        if data is None:
            raise NotNow("The script has ended.")
        return {name: data[name] for name in ("ok", "text", "type", "plain")}

    # ---- what the script says (on its reader's thread) ----------------------------------

    def _on_event(self, event: str, data: dict[str, Any]) -> None:
        display = self._suites.display
        if event == "line":
            with self._lock:
                self._script = {**self._script, "file": display(data["file"]), "line": data["line"]}
            if data["file"] == RECORDING_FILE:
                self._recorder.replay_at(data["line"])
            self._batcher.poke()
        elif event == "paused":
            stack = [{**frame, "file": display(frame["file"])} for frame in data["stack"]]
            self._set(state="paused", reason=data["reason"], problem=data["message"], stack=stack, file=stack[0]["file"],
                      line=stack[0]["line"])
        elif event == "breakpoints":
            self._placed(display(data["file"]), {b["asked"]: b for b in data["breakpoints"]})
        elif event == "evaluated":
            with self._lock:
                if (waiting := self._questions.get(data["id"])) is not None:
                    waiting.put(data)
        elif event == "resumed":
            with self._lock:
                self._set(state="running" if self._script["state"] == "paused" else self._script["state"], stack=[], reason="",
                          problem="")
        elif event == "output":
            self._console.add(data["stream"], data["text"].removesuffix("\n"))
        elif event == "entry":
            self._console.add(data["kind"], data["text"], detail=data["detail"], file=display(data["file"]),
                              line=data["line"], image=data["image"], case=data["case"])
            if data["kind"] in ("fail", "error"):
                self._failed({"file": display(data["file"]), "line": data["line"], "text": data["text"],
                              "detail": data["detail"], "missing": data["missing"]})
        elif event == "finished":
            self._finished(data)

    def _placed(self, file: str, told: dict[int, dict[str, Any]]) -> None:
        """Where the script's process really stops: the file may have been changed by another program."""
        with self._lock:
            before = self._breakpoints.get(file, [])
            after = [{**b, "at": told[b["line"]]["line"], "error": told[b["line"]]["error"]}
                     if b["line"] in told and told[b["line"]]["condition"] == b["condition"] else b for b in before]
            if after != before:
                self._breakpoints = {**self._breakpoints, file: after}
                self._hub.publish({"type": "breakpoints", "breakpoints": self._breakpoints})

    def _failed(self, failure: dict[str, Any]) -> None:
        """A check that failed, or the error that ended the script: where, what, and the details."""
        with self._lock:
            if len(self._script["failures"]) < MAX_FAILURES:
                self._script = {**self._script, "failures": [*self._script["failures"], failure]}
        if failure["file"] == RECORDING_FILE:
            self._recorder.replay_failed(failure["line"], failure["text"], failure["detail"], failure["missing"])
        self._batcher.poke()

    def _finished(self, data: dict[str, Any]) -> None:
        outcome, message = data["outcome"], data["message"]
        with self._lock:
            self._process = None
            name = self._script["name"]
            for waiting in self._questions.values():
                waiting.put(None)
        where = {"file": self._suites.display(data["file"]), "line": data["line"]} if data["file"] else {}
        for note in data.get("notes", ()):
            self._console.add("note", note, **where)
        text = {"passed": f"{name} passed", "stopped": f"{name} was stopped", "skipped": f"{name} was skipped"}.get(
            outcome, f"{name} failed: {message}")
        self._console.add("info" if outcome in ("passed", "stopped", "skipped") else "result", text, **where)
        self._console.about("")
        if outcome == "error" and data["file"] and not self._script["failures"]:
            self._failed({"file": self._suites.display(data["file"]), "line": data["line"], "text": message, "detail": "",
                          "missing": ""})
        self._recorder.replay_ended(outcome, message)
        with self._lock:  # together: whoever sees that it has ended can start the next one
            self._activity.release(SCRIPT)
            self._set(state="idle", stack=[], reason="", problem="", outcome=outcome, message=message, **(where or {"line": None}))

    # ---- ending ---------------------------------------------------------------------------

    def _lost(self, reason: str) -> None:
        with self._lock:
            process, paused = self._process, self._script["state"] == "paused"
        if reason:
            self._console.add("result", reason)
        if process is None:
            return
        timer = threading.Timer(0 if paused or not reason else GONE_GRACE_S, process.stop)
        timer.daemon = True
        timer.start()

    def close(self) -> None:
        self._batcher.close()
        process = self._process
        if process is not None:
            process.stop(grace=0.5)
            process.wait(3)
