"""The process one script runs in: `python -m specter_debugger.child`, started and spoken to by `process.ScriptProcess`.

Commands come as JSON lines on stdin, events go as JSON lines to what was stdout. The script's own output is an event,
and what is written to the real stdout by others (a library in C, a program the script starts) goes to stderr.
"""
from __future__ import annotations

import ast
import base64
import importlib.abc
import importlib.util
import io
import itertools
import json
import linecache
import logging
import os
import sys
import threading
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from importlib.machinery import ModuleSpec
from types import FrameType, ModuleType
from typing import IO, Any

import grpc

import specter
from specter.client import Client
from specter.client.process import terminate_tree
from specter.scripts import applications, qt_compat, report
from specter.scripts.errors import TestSkipped, missing_query
from specter.scripts.run import AFTER_TEST, BEFORE_TEST, MAIN, Runner, install_runner, run_test
from specter_debugger.tracer import ScriptStopped, TimeLimit, Tracer, normalised

log = logging.getLogger(__name__)

PICTURES = ("image", "expected", "difference")  # what an entry may carry besides its texts
ANSWER_S = 1.0  # so long an application has to answer whether it is still there, when a test took too long
MAX_TRACE_PICTURES = 500  # a loop over thousands of steps must not fill the disk
NOTHING_CHECKED = "Nothing was checked"
_HOOKS = (BEFORE_TEST, AFTER_TEST)
# In a packaged Specter the files of modules have names without a folder before them.
_LIBRARIES = (*(os.path.join(os.path.dirname(os.path.abspath(module.__file__ or "")), "") for module in (specter, grpc)),
              os.path.join("specter", ""), os.path.join("grpc", ""))


class Channel:
    def __init__(self, stream: IO[str]):
        self._stream = stream
        self._lock = threading.Lock()
        self.on_gone: Callable[[], object] = lambda: os._exit(1)  # nobody reads it any more

    def emit(self, event: str, **data: Any) -> None:
        line = json.dumps({"event": event, **data})
        with self._lock:
            try:
                self._stream.write(line + "\n")
                self._stream.flush()
            except (OSError, ValueError):
                self.on_gone()


class _Bytes(io.RawIOBase):
    """`sys.stdout.buffer` of the script."""

    def __init__(self, output: Output):
        self._output = output

    def writable(self) -> bool:
        return True

    def write(self, data: Any) -> int:
        self._output.write(bytes(data).decode("utf-8", errors="replace"))
        return len(data)


class Output(io.TextIOBase):
    """stdout or stderr of the script: whole lines, so that prints of several pieces stay together."""

    def __init__(self, channel: Channel, stream: str, on_text: Callable[[], None] = lambda: None):
        self._channel, self._stream, self._buffer = channel, stream, ""
        self._on_text = on_text
        self._lock = threading.Lock()
        self.buffer = _Bytes(self)

    def fileno(self) -> int:
        """For a program that the script starts with it: what that prints comes the way of the process's own stderr."""
        return 2

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        self._on_text()
        with self._lock:
            self._buffer += text
            whole, newline, rest = self._buffer.rpartition("\n")
            if len(rest) > 8000:
                whole, rest = whole + newline + rest, ""
                newline = ""
            if whole or newline:
                self._buffer = rest
                self._channel.emit("output", stream=self._stream, text=whole + newline)
        return len(text)

    def finish(self) -> None:
        with self._lock:
            if self._buffer:
                self._channel.emit("output", stream=self._stream, text=self._buffer)
                self._buffer = ""


class _GivenModules(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Modules whose text comes with the job (`names` of a recording, files with unsaved changes)."""

    def __init__(self, modules: dict[str, dict[str, str]]):
        self._modules = modules

    def find_spec(self, fullname: str, path: Any = None, target: ModuleType | None = None) -> ModuleSpec | None:
        return importlib.util.spec_from_loader(fullname, self) if path is None and fullname in self._modules else None

    def exec_module(self, module: ModuleType) -> None:
        given = self._modules[module.__name__]
        module.__file__ = given["file"]
        exec(compile(given["source"], given["file"], "exec"), module.__dict__)


def _remember_source(file: str, source: str) -> None:
    """Tracebacks quote the text that runs, not an older one on the disk (or none at all)."""
    linecache.cache[file] = (len(source), None, source.splitlines(keepends=True), file)


def _script_files(job: dict[str, Any]) -> set[str]:
    files = {job["file"], *(m["file"] for m in job["modules"].values())}
    for folder in job["paths"]:
        try:
            files.update(os.path.join(folder, name) for name in os.listdir(folder) if name.endswith(".py"))
        except OSError:
            pass
    return files


def _where(exc: BaseException, files: set[str]) -> tuple[str, int]:
    """The innermost line of the script that the exception went through."""
    if isinstance(exc, SyntaxError) and exc.filename in files:
        return exc.filename or "", exc.lineno or 0
    place = ("", 0)
    for frame, line in traceback.walk_tb(exc.__traceback__):
        if frame.f_code.co_filename in files:
            place = frame.f_code.co_filename, line
    return place


def _without_own_frames(exc: BaseException, files: set[str]) -> None:
    """Start the traceback at the script: how Specter called it explains nothing."""
    tb = exc.__traceback__
    while tb is not None and tb.tb_frame.f_code.co_filename not in files:
        tb = tb.tb_next
    if tb is not None or isinstance(exc, SyntaxError):
        exc.__traceback__ = tb


class Report:
    """Sends what the script reports, and knows what the result has to say about it: the checks, and whether it did
    anything at all. What `hooks.py` does is the same for every test, so it does not count as something a test did."""

    def __init__(self, channel: Channel, reporter: report.Reporter, trace: bool):
        self._channel, self._reporter, self._trace = channel, reporter, trace
        self._numbers = itertools.count(1)
        self._lock = threading.Lock()
        self._step = 0  # the entry of the last step, while its picture is still to be made
        self._pictures = 0
        self._looking = False
        self.phase = ""  # the function that runs; "" is the file itself
        self._active: set[str] = set()
        self.checks = 0
        self.notes: list[str] = []
        self.told: list[BaseException] = []  # errors that have their entry already

    @property
    def did_something(self) -> bool:
        return bool(self._active.difference(_HOOKS))

    def active(self) -> None:
        if not self._looking:
            self._active.add(self.phase)

    def library_called(self, frame: FrameType) -> bool:
        if frame.f_globals.get("__name__") == "specter.scripts.run":  # `run(main)` alone does nothing yet
            return False
        self.active()
        return self.phase not in _HOOKS

    def entry(self, entry: report.Entry) -> None:
        if self._looking:
            return
        if entry.kind != "app":  # the application speaks whenever it likes, also in the middle of a step
            self.active()
            # Others may have a picture of one object only: of `screenshot(title, query)` and `checkPicture`.
            whole = entry.kind in ("fail", "error") and not entry.picture_name
            self.finish_step(entry.image if whole else None)
        if entry.kind in ("pass", "fail") and self.phase not in _HOOKS:
            self.checks += 1
        n = next(self._numbers)
        data = {"case": "", "picture_name": "", "missing": "", **vars(entry)}
        self._channel.emit("entry", **data | {name: _encoded(getattr(entry, name, None)) for name in PICTURES}, n=n)
        if entry.kind == "step" and self._trace:
            self._step = n

    def finish_step(self, image: bytes | None = None) -> None:
        """Picture the application as the last step left it: now, because the next thing begins. `image`: one just made."""
        with self._lock:
            step, self._step = self._step, 0
            if not step or self._pictures > MAX_TRACE_PICTURES:
                return
            self._pictures += 1
        if self._pictures > MAX_TRACE_PICTURES:
            self.notes.append(f"Only the first {MAX_TRACE_PICTURES} steps have a picture.")
            return
        try:
            image = image or (self._reporter.camera() if self._reporter.camera is not None else None)
        except Exception:  # the application may be gone
            return
        if image:
            self._channel.emit("picture", n=step, image=_encoded(image))

    @contextmanager
    def quietly(self) -> Iterator[None]:
        """What is asked while the script is paused is no part of the test."""
        counts = self._reporter.passes, self._reporter.failures
        self._looking = True
        try:
            yield
        finally:
            self._looking = False
            self._reporter.passes, self._reporter.failures = counts


def _encoded(picture: bytes | None) -> str | None:
    return base64.b64encode(picture).decode() if picture else None


class _ScriptRunner(Runner):
    def __init__(self, tracer: Tracer, report_: Report, files: set[str]):
        super().__init__()
        self._tracer, self._report, self._files = tracer, report_, files
        self.failed_in = ""
        self.client: Client | None = None

    def connected(self, client: Client) -> None:
        self.client = client

    def begin(self, phase: str) -> None:
        self._report.phase = phase
        self._tracer.begin(phase)

    def failed(self, phase: str, error: BaseException, first: bool) -> None:
        if first:
            self.failed_in = phase
        if isinstance(error, (ScriptStopped, TimeLimit)) or self._tracer.stopping or isinstance(error, SystemExit) and first:
            return  # not an error of the script, or told when it has ended
        # Now, while there is a connection to make the picture with, and before what `teardown` reports.
        _tell_error(error, self._files, phase)
        self._report.told.append(error)

    def note(self, what: str) -> None:
        self._report.notes.append(what)

    def end(self) -> None:
        self._report.finish_step()
        report.current().camera = None  # a call on a closed connection crashes gRPC


def _tell_error(error: BaseException, files: set[str], phase: str) -> None:
    place = _where(error, files)
    _without_own_frames(error, files)
    report.current().add("error", _words(error, phase), _traceback(error), location=place,
                         missing=missing_query(error))


def _traceback(error: BaseException) -> str:
    """As Python writes it, without the lines of Specter and of gRPC: the reader looks for the mistake in the suite."""
    shown: traceback.TracebackException | None = traceback.TracebackException.from_exception(error)
    text = shown
    seen = error
    while shown is not None:
        shown.stack = traceback.StackSummary.from_list([f for f in shown.stack if not f.filename.startswith(_LIBRARIES)])
        before = seen.__cause__ or (None if seen.__suppress_context__ else seen.__context__)
        if before is None or isinstance(before, grpc.RpcError):  # a page that says what the error itself says in a line
            shown.__cause__ = shown.__context__ = None
            break
        shown, seen = shown.__cause__ or shown.__context__, before
    assert text is not None
    return "".join(text.format())


def _words(error: BaseException, phase: str) -> str:
    """The error in one line, and where it was unless that is the test itself."""
    said = report.described(error)
    return said if phase in ("", MAIN) else f"{phase} failed: {said}"


def _result(outcome: str, message: str = "", place: tuple[str, int] = ("", 0)) -> dict[str, Any]:
    return {"outcome": outcome, "message": message, "file": place[0], "line": place[1]}


def _has_main(source: str) -> bool:
    try:
        return any(isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)) and s.name == MAIN for s in ast.parse(source).body)
    except (SyntaxError, ValueError, RecursionError):
        return False


class ScriptRun:
    """One run of the script of a job."""

    def __init__(self, job: dict[str, Any], channel: Channel, files: set[str]):
        self._job, self._channel, self._files = job, channel, files
        self._overtime: dict[str, Any] | None = None
        self._processes: list[int] = job.get("processes") or []
        self._ending = threading.RLock()
        channel.on_gone = self.specter_is_gone
        self._main_thread = threading.get_ident()
        self._thread_failed: dict[str, Any] | None = None
        reporter = self._reporter = report.Reporter(lambda entry: self.report.entry(entry))
        self.report = Report(channel, reporter, job.get("trace", False))
        self.tracer = Tracer(files, channel.emit, self._text_of, self.report.quietly)
        self.tracer.on_library = self.report.library_called
        self.tracer.on_time_limit = lambda: channel.emit("tidying")
        self._runner = _ScriptRunner(self.tracer, self.report, files)
        reporter.checkpoint = self.tracer.checkpoint
        report.install(reporter)
        install_runner(self._runner)
        self._texts = {job["file"]: job["source"], **{m["file"]: m["source"] for m in job["modules"].values()}}

    def _text_of(self, file: str) -> str:
        """The text of a file as it is when it is asked for first: what runs does not change with the file."""
        if file not in self._texts:
            try:
                with open(file, "rb") as stream:
                    self._texts[file] = stream.read().decode("utf-8-sig")
            except (OSError, ValueError):
                self._texts[file] = ""
        return self._texts[file]

    def keep_texts(self) -> None:
        """Read the files of the suite now, for breakpoints that are set when one of them was changed."""
        for file in self._files:
            self._text_of(file)

    def time_is_up(self, seconds: float) -> None:
        """On another thread: the test took too long. Say where it is, with a picture, then end it."""
        place = self.tracer.place(self._main_thread)
        message = f"The test took longer than {seconds:g} {'second' if seconds == 1 else 'seconds'}, its time limit."
        client = self._runner.client
        hangs = client is not None and not client.answers(ANSWER_S)
        if hangs:
            message += " The application did not answer any more."
            self._reporter.camera = None
        self._overtime = _result("error", message, place)
        self._channel.emit("overtime", **self._overtime)
        self._reporter.add("error", message, location=place)
        self.tracer.time_is_up()
        if hangs and client is not None:  # the script waits for an answer, and `teardown` would not be called in time
            client.give_up()

    def specter_is_gone(self) -> None:
        """There is nobody to run for, and what Specter and the script have started would stay for nobody."""
        with self._ending:  # several threads notice it
            applications.kill_started_applications()
            for pid in self._processes:
                terminate_tree(pid)
            os._exit(1)

    def thread_failed(self, failed: threading.ExceptHookArgs) -> None:
        """A thread that the script started ended with an error: without this the test would pass."""
        error = failed.exc_value
        if error is None or not isinstance(error, Exception) or self.tracer.stopping:
            return
        where = _where(error, self._files)
        if not where[0]:  # a thread of a library, which nobody but the library knows of
            log.warning("a thread ended with an error", exc_info=(type(error), error, error.__traceback__))
            return
        self._thread_failed = _result("error", _words(error, "A thread"), where)
        _tell_error(error, self._files, "A thread")

    def run(self) -> dict[str, Any]:
        """Run it; the data of `finished`."""
        result = self._run()
        if self._overtime is not None and result["outcome"] != "stopped":
            result = self._overtime
        report_ = self.report
        if result["outcome"] == "passed" and not self._job.get("call"):
            if not report_.did_something:
                result = self._did_nothing()
            elif not report_.checks:
                report_.notes.insert(0, NOTHING_CHECKED)
        return {**result, "checks": report_.checks, "notes": report_.notes}

    def _did_nothing(self) -> dict[str, Any]:
        source, file = self._job["source"], self._job["file"]
        line = next((s.lineno for s in ast.parse(source).body
                     if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)) and s.name == MAIN), 0)
        message = ("The test did nothing: its main has no step and no check." if line else
                   "The test did nothing: it has no main(m), which is what Specter calls.")
        self._reporter.add("error", message, location=(file, line or 1))
        return _result("error", message, (file, line or 1))

    def _run(self) -> dict[str, Any]:
        job, reporter = self._job, self._reporter
        try:
            code = compile(job["source"], job["file"], "exec")
            name = job.get("call") or "__main__"
            namespace = {"__name__": name, "__file__": job["file"], "__builtins__": __builtins__}

            def work() -> None:
                exec(code, namespace)
                if job.get("call"):
                    function = namespace.get(job["call"])
                    if callable(function):
                        self.report.phase = job["call"]
                        function()
                elif not self._runner.called and callable(main := namespace.get(MAIN)) and not self.tracer.entered(main):
                    run_test(main, namespace)

            self.tracer.run(work, job.get("stop_on_entry", False), job["file"] if _has_main(job["source"]) else "")
        except ScriptStopped:
            return _result("stopped")
        except TimeLimit:
            pass  # `run` knows
        except TestSkipped as e:
            if not reporter.failures:
                return _result("skipped", e.why)
        except SystemExit as e:
            if e.code not in (None, 0) and not (e.code == 1 and reporter.failures):  # `run` ends with 1 after failed checks
                said = e.code if isinstance(e.code, str) else f"The script ended with exit code {e.code}"
                return _result("error", said, _where(e, self._files))
            self.report.active()  # it ended itself on purpose, for example because there is nothing to test here
        except BaseException as e:
            if self.tracer.stopping:  # what went wrong while it was made to end is not the script's error
                return _result("stopped")
            phase = job.get("call") or self._runner.failed_in
            if not any(e is told for told in self.report.told):
                _tell_error(e, self._files, phase)
            return _result("error", _words(e, phase), _where(e, self._files))
        if self._thread_failed is not None:
            return self._thread_failed
        if reporter.failures:
            return _result("failed", f"{reporter.failures} {'check' if reporter.failures == 1 else 'checks'} failed")
        return _result("passed")


def _listen(commands: IO[str], script: ScriptRun) -> None:
    tracer = script.tracer
    for line in commands:
        command = json.loads(line)
        name = command["command"]
        if name == "breakpoints":
            tracer.set_breakpoints(normalised(command["file"]), command["breakpoints"], command.get("text"))
        elif name == "evaluate":
            tracer.evaluate(command["id"], command["expression"], command["frame"])
        elif name == "timeout":
            script.time_is_up(command["seconds"])
        elif name == "pause":
            tracer.pause()
        elif name == "stop":
            tracer.stop()
        else:
            tracer.go(name)
    script.specter_is_gone()  # or the pipe would be open


def main() -> None:
    # The protocol keeps the pipes it was given; file descriptor 1 becomes another name for stderr.
    commands = os.fdopen(os.dup(0), "r", encoding="utf-8")
    events = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)  # a script that reads its input gets its end, not Specter's commands
    os.close(null)
    channel = Channel(events)

    job = json.loads(commands.readline())
    job["file"] = normalised(job["file"])
    for module in job["modules"].values():
        module["file"] = normalised(module["file"])
        _remember_source(module["file"], module["source"])
    job["paths"] = [normalised(p) for p in job["paths"]]
    _remember_source(job["file"], job["source"])

    script = ScriptRun(job, channel, _script_files(job))
    qt_compat.install()
    sys.meta_path.insert(0, _GivenModules(job["modules"]))
    sys.path[:0] = job["paths"]
    sys.argv = [job["file"]]
    sys.dont_write_bytecode = True  # no __pycache__ in the user's suite
    active = script.report.active
    out, err = Output(channel, "stdout", active), Output(channel, "stderr", active)
    sys.stdout, sys.stderr = out, err
    threading.excepthook = script.thread_failed

    channel.emit("started")
    for file, breakpoints in job["breakpoints"].items():
        script.tracer.set_breakpoints(normalised(file), breakpoints)
    script.keep_texts()
    threading.Thread(target=_listen, args=(commands, script), name="specter-commands", daemon=True).start()
    result = script.run()
    report.current().checkpoint = lambda: None
    out.finish()
    err.finish()
    channel.emit("finished", **result)
    os._exit(0)  # threads a script left behind do not keep it alive


if __name__ == "__main__":
    main()
