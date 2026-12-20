"""Runs a script line by line when asked to: breakpoints, steps, pausing, looking at values and stopping.

Only the files of the script are traced (the test, `names.py`, other modules of its suite), so the library under them
runs at full speed. The script runs on the main thread; every public method may be called from another one.
"""
from __future__ import annotations

import os
import queue
import reprlib
import sys
import threading
import time
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from itertools import islice
from types import CodeType, FrameType
from typing import Any

from specter_debugger.breakpoints import as_breakpoint, compiled, lines_with_code, moved, placed
from specter_debugger.events import Breakpoint, Frame, PlacedBreakpoint, Variable

CONTINUE, STEP, NEXT, FINISH = "resume", "step", "next", "finish"
LINE_EVENT_INTERVAL_S = 0.05
MAX_VARIABLES = 200
MAX_PLAIN = 100_000  # characters of a text that is shown as it reads
_HIDDEN = {"__builtins__", "__name__", "__file__", "__doc__", "__loader__", "__package__", "__spec__", "__cached__"}
_ENTRIES = ("setup", "main")  # where a test begins for its reader


class ScriptStopped(BaseException):
    """Ends the script; not an `Exception`, so that a script's own `except Exception` lets it through."""


class TimeLimit(BaseException):
    """The same for a test that takes too long. What is always called after a test still is."""


class _Repr(reprlib.Repr):
    def __init__(self, long: bool) -> None:
        super().__init__()
        self.maxstring = self.maxother = 20_000 if long else 300
        self.maxdict = self.maxlist = self.maxtuple = self.maxset = 500 if long else 20
        self.maxlevel = 6 if long else 3

    def repr_dict(self, x: dict[Any, Any], level: int) -> str:
        """In its own order: `reprlib` sorts the keys, and a test may be about just that."""
        if x and level <= 0:
            return "{...}"
        items = [f"{self.repr1(key, level - 1)}: {self.repr1(value, level - 1)}" for key, value in islice(x.items(), self.maxdict)]
        return "{" + ", ".join(items + ["..."] * (len(x) > self.maxdict)) + "}"


def show(value: Any, long: bool = False) -> str:
    """A text for any value, a short one unless `long`, also for one whose own `__repr__` fails."""
    try:
        return _Repr(long).repr(value)
    except Exception as e:
        return f"<{type(value).__name__}: its repr failed with {type(e).__name__}>"


def _variables(frame: FrameType) -> list[Variable]:
    # `co_name` of a module's own code is "<module>": its locals are the globals, where imports and functions are noise
    found: list[Variable] = []
    for name, value in list(frame.f_locals.items()):
        if name in _HIDDEN or (frame.f_code.co_name == "<module>" and (callable(value) or type(value).__name__ == "module")):
            continue
        found.append({"name": name, "type": type(value).__name__, "value": show(value)})
        if len(found) >= MAX_VARIABLES:
            break
    return found


def _value(code: CodeType, frame: FrameType) -> Any:
    """What an expression is in a frame. One dict for all names: a lambda or a comprehension in it does not see locals."""
    return eval(code, {**frame.f_globals, **frame.f_locals})


@dataclass
class _Question:
    id: int
    expression: str
    frame: int


@dataclass
class _Condition:
    text: str  # "": it always stops
    code: CodeType | None = None
    error: str = ""


class Tracer:
    """`text_of(file)` is the text of a file of the script that runs; `quietly()` is around what is only looked at."""

    def __init__(self, files: set[str], emit: Callable[..., None], text_of: Callable[[str], str] = lambda file: "",
                 quietly: Callable[[], AbstractContextManager[Any]] = nullcontext):
        self._files = files
        self._emit = emit
        self._text_of, self._quietly = text_of, quietly
        self._breakpoints: dict[str, dict[int, list[_Condition]]] = {}
        self._commands: queue.SimpleQueue[str | _Question] = queue.SimpleQueue()
        self._pause_requested = threading.Event()
        self._stop_requested = threading.Event()
        self._time_is_up = threading.Event()
        self._mode = CONTINUE
        self._entry = ""  # the file whose `setup` or `main` is waited for, to stop at its first line
        self._depth = 0  # of the frame the last step was asked in
        self._last_line_event = 0.0
        self._held: tuple[str, int] | None = None  # the line that came too soon after another one to be told at once
        self._holding = threading.Event()
        self._telling = threading.Lock()  # of lines, so that an older one never comes after a newer one
        self._ended = False
        self._looking = False  # at a value, while paused or for a condition
        self.paused = False
        self.on_time_limit: Callable[[], None] = lambda: None
        # Called when the script's own lines call Specter's library, until it answers True: see `child.Facts`.
        self.on_library: Callable[[FrameType], bool] = lambda frame: True
        self._library_seen = False
        self._entered: set[CodeType] = set()

    # ---- from another thread ----------------------------------------------------

    def set_breakpoints(self, file: str, breakpoints: Sequence[int | Breakpoint], text: str | None = None) -> None:
        """Replace those of the file. `text`: the one their lines are of, when the file was edited since it runs."""
        running = self._text_of(file)
        lines = lines_with_code(running, file)
        old, new = running.splitlines(), None if text is None else text.splitlines()
        set_now: dict[int, list[_Condition]] = {}
        told: list[PlacedBreakpoint] = []
        for asked, condition in map(as_breakpoint, breakpoints):
            wanted = asked if new is None else moved(asked, new, old)
            at = placed(wanted, lines) if lines else wanted  # a file that cannot be read keeps its lines
            checked = _Condition(condition, *compiled(condition))
            if at:
                set_now.setdefault(at, []).append(checked)
            shown = at if new is None or not at else moved(at, old, new)
            told.append({"asked": asked, "line": shown, "running": at, "condition": condition, "error": checked.error})
        self._breakpoints = {**self._breakpoints, file: set_now}
        self._emit("breakpoints", file=file, breakpoints=told)

    def pause(self) -> None:
        self._pause_requested.set()

    def go(self, command: str) -> None:
        """One of CONTINUE, STEP, NEXT, FINISH; only means something while paused."""
        if self.paused:
            self._commands.put(command)

    def evaluate(self, question: int, expression: str, frame: int = 0) -> None:
        """Answered with the event `evaluated`, by the script's own thread."""
        if self.paused:
            self._commands.put(_Question(question, expression, frame))
        else:
            self._refuse(question)

    def stop(self) -> None:
        self._stop_requested.set()
        self._commands.put("stop")

    def time_is_up(self) -> None:
        """Raise TimeLimit in the script, once, as soon as it gets to its next line or waits for something."""
        self._time_is_up.set()

    @property
    def stopping(self) -> bool:
        return self._stop_requested.is_set()

    def place(self, thread: int) -> tuple[str, int]:
        """The line of the script that this thread is at, also when it is deep in a library."""
        frame = sys._current_frames().get(thread)
        while frame is not None and frame.f_code.co_filename not in self._files:
            frame = frame.f_back
        return ("", 0) if frame is None else (frame.f_code.co_filename, frame.f_lineno)

    # ---- on the script's thread -----------------------------------------------------

    def run(self, work: Callable[[], Any], stop_on_entry: bool = False, entry: str = "") -> None:
        """`stop_on_entry`: pause at the first line, with `entry` at the first one of `setup` or `main` in this file."""
        if stop_on_entry:
            self._entry, self._mode = entry, CONTINUE if entry else STEP
        threading.Thread(target=self._tell_held, name="line", daemon=True).start()
        sys.settrace(self._call)
        try:
            work()
        finally:
            sys.settrace(None)
            self._forget_held()
            self._ended = True
            self._holding.set()

    def begin(self, phase: str) -> None:
        """A function of the test is called next."""
        if self._entry and phase in _ENTRIES:  # it may have another name: `run(other)`
            self._entry, self._mode = "", STEP
        # Python stops tracing after an exception out of a trace function, such as TimeLimit.
        sys.settrace(self._call)

    def entered(self, function: Any) -> bool:
        """Whether this function of the script was called."""
        return getattr(function, "__code__", None) in self._entered

    def checkpoint(self) -> None:
        """Called by the library while it waits for something: a place to stop or pause without a new line."""
        self._check_end()
        if self._pause_requested.is_set() and not self._looking:
            frame: FrameType | None = sys._getframe(1)
            while frame is not None and frame.f_code.co_filename not in self._files:
                frame = frame.f_back
            if frame is not None:
                self._wait(frame, "pause")

    def _check_end(self) -> None:
        if self._stop_requested.is_set():
            raise ScriptStopped
        if self._time_is_up.is_set():
            self._time_is_up.clear()
            self.on_time_limit()
            raise TimeLimit

    def _call(self, frame: FrameType, event: str, arg: Any) -> Callable[..., Any] | None:
        # Only the script's own code is interrupted: a library may be holding a lock, or be half-way through an import.
        code = frame.f_code
        if code.co_filename not in self._files:
            if not self._library_seen and frame.f_back is not None and frame.f_back.f_code.co_filename in self._files \
                    and frame.f_globals.get("__name__", "").split(".")[0] == "specter":
                self._library_seen = self.on_library(frame)
            return None
        if self._entry and code.co_name in _ENTRIES and code.co_filename == self._entry:
            self._entry, self._mode = "", STEP
        self._entered.add(code)
        self._check_end()
        return self._line

    def _line(self, frame: FrameType, event: str, arg: Any) -> Callable[..., Any]:
        self._check_end()
        if event == "line":
            file, line = frame.f_code.co_filename, frame.f_lineno
            reason = message = ""
            conditions = self._breakpoints.get(file, {}).get(line)
            if conditions is not None:
                stops, message = self._holds(conditions, frame)
                reason = "breakpoint" if stops else ""
            if reason:
                pass
            elif self._pause_requested.is_set():
                reason = "pause"
            elif self._mode == STEP or self._mode in (NEXT, FINISH) and self._depth_of(frame) <= self._depth:
                reason = "step"
            if reason:
                self._wait(frame, reason, message)
            else:
                self._tell(file, line)
        return self._line

    def _tell(self, file: str, line: int) -> None:
        """Where the script is, but only a few times a second: of many lines at once, the first and the last."""
        if time.monotonic() - self._last_line_event < LINE_EVENT_INTERVAL_S:
            self._held = (file, line)
            if not self._holding.is_set():
                self._holding.set()
            return
        with self._telling:
            self._held = None
            self._last_line_event = time.monotonic()
            self._emit("line", file=file, line=line)

    def _tell_held(self) -> None:
        """On a thread of its own: the line where the script stays after many quick ones, perhaps waiting for long."""
        while self._holding.wait() and not self._ended:
            time.sleep(LINE_EVENT_INTERVAL_S)
            self._holding.clear()
            with self._telling:
                held, self._held = self._held, None
                if held is not None:
                    self._last_line_event = time.monotonic()
                    self._emit("line", file=held[0], line=held[1])

    def _forget_held(self) -> None:
        with self._telling:
            self._held = None

    def _holds(self, conditions: list[_Condition], frame: FrameType) -> tuple[bool, str]:
        """Whether to stop, and what is wrong with a condition: one that cannot be answered stops too."""
        for condition in conditions:
            if not condition.text:
                return True, ""
            error = condition.error
            if condition.code is not None:
                try:
                    if self._look(condition.code, frame):
                        return True, ""
                except Exception as e:
                    error = f"{type(e).__name__}: {e}"
            if error:
                return True, f"The condition {condition.text} cannot be answered here. {error}"
        return False, ""

    def _look(self, code: CodeType, frame: FrameType) -> Any:
        self._looking = True
        try:
            with self._quietly():
                return _value(code, frame)
        finally:
            self._looking = False

    def _depth_of(self, frame: FrameType | None) -> int:
        """How many frames of the script are on the stack, this one included."""
        return len(self._frames(frame))

    def _frames(self, frame: FrameType | None) -> list[FrameType]:
        frames = []
        while frame is not None:
            if frame.f_code.co_filename in self._files:
                frames.append(frame)
            frame = frame.f_back
        return frames

    def _wait(self, frame: FrameType, reason: str, message: str = "") -> None:
        self._pause_requested.clear()
        while not self._commands.empty():  # a command given before this pause does not answer it
            early = self._commands.get()
            if early == "stop":
                raise ScriptStopped
            if isinstance(early, _Question):
                self._refuse(early.id)
        sys.settrace(None)  # a __repr__ of the script is not stepped through while the variables are read
        frames = self._frames(frame)
        stack: list[Frame] = [{"file": f.f_code.co_filename, "line": f.f_lineno, "function": f.f_code.co_name,
                               "variables": _variables(f)} for f in frames]
        self.paused = True
        self._forget_held()  # it would say that the script runs
        self._emit("paused", reason=reason, message=message, stack=stack)
        while isinstance(command := self._commands.get(), _Question):
            self._answer(command, frames)
        self.paused = False
        if command == "stop" or self._stop_requested.is_set():
            raise ScriptStopped
        self._mode = command
        depth = len(frames)
        self._depth = depth - 1 if command == FINISH else depth
        self._emit("resumed")
        sys.settrace(self._call)

    def _answer(self, question: _Question, frames: list[FrameType]) -> None:
        try:
            if not 0 <= question.frame < len(frames):
                raise LookupError(f"there is no frame {question.frame}")
            code = compile(question.expression.strip(), "<expression>", "eval", dont_inherit=True)
            value = self._look(code, frames[question.frame])
            plain = "".join(value)[:MAX_PLAIN] if isinstance(value, str) else None
            self._emit("evaluated", id=question.id, ok=True, text=show(value, long=True), type=type(value).__name__,
                       plain=plain)
        except (Exception, SystemExit, KeyboardInterrupt) as e:  # `sys.exit()` was asked for, not meant for the test
            self._emit("evaluated", id=question.id, ok=False, text=f"{type(e).__name__}: {e}", type=type(e).__name__,
                       plain=None)

    def _refuse(self, question: int) -> None:
        self._emit("evaluated", id=question, ok=False, text="The script is not paused.", type="", plain=None)


def normalised(path: str) -> str:
    """The form in which the script's files are compared: absolute, except the made-up names in angle brackets."""
    return path if path.startswith("<") else os.path.abspath(path)
