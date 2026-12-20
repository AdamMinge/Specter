"""What a running script reports: its steps, checks and screenshots.

There is one reporter per process. Specter's script process gives it a `sink`, which sends every entry to the window or
into the results of a suite; a script started by hand prints its checks and log lines.
"""
from __future__ import annotations

import os
import sys
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import grpc

from specter.client.client import rpc_message
from specter.scripts.errors import missing_query

# "step" is one replayed action and only of interest next to the others; "app" is a message of the application itself.
KINDS = ("step", "pass", "fail", "error", "log", "section", "screenshot", "app")
MAX_FAILURE_PICTURES = 10


@dataclass
class Entry:
    kind: str
    text: str
    detail: str = ""
    file: str = ""
    line: int = 0
    t: float = field(default_factory=time.time)
    image: bytes | None = None  # PNG; what there was to see
    case: str = ""  # of `with m.case("Alice"):`
    # Of a picture that was compared (see ScriptModule.checkPicture): the one to have, what differs, and its name.
    expected: bytes | None = None
    difference: bytes | None = None
    picture_name: str = ""
    missing: str = ""  # the query that found no object, or several, when that is why it failed


def script_location() -> tuple[str, int]:
    """File and line of the innermost caller that is not Specter's own library: the line of the script."""
    frame = sys._getframe(1)
    while frame is not None:
        if frame.f_globals.get("__name__", "").split(".")[0] != "specter":
            return frame.f_code.co_filename, frame.f_lineno
        if frame.f_back is None:
            break
        frame = frame.f_back
    return "", 0


def script_folder() -> str:
    """Where the script has its other files: beside its object map, else beside the script itself."""
    if _current.folder:
        return _current.folder
    file = getattr(sys.modules.get("names"), "__file__", None) or script_location()[0]
    return os.path.dirname(os.path.abspath(file)) if file and os.path.isabs(file) and os.path.exists(file) else os.getcwd()


# The folders of what calls the script and of what the script calls. How it works inside explains nothing to its author.
_PACKAGE = Path(__file__).resolve().parents[1]
_INSIDE = tuple(str(folder) + os.sep for folder in (_PACKAGE, _PACKAGE.with_name("specter_debugger"), Path(grpc.__file__).parent))


def _is_inside(file: str) -> bool:
    return file.startswith(_INSIDE) or file == "<frozen runpy>"


def location_of(exc: BaseException) -> tuple[str, int]:
    """The innermost line of the script that an exception went through."""
    lines = [(f.f_code.co_filename, line) for f, line in traceback.walk_tb(exc.__traceback__)]
    return next((place for place in reversed(lines) if not _is_inside(place[0])), ("", 0))


def traceback_of(exc: BaseException) -> str:
    """The traceback as the script's author needs it: without the lines of Specter's own library."""
    shown = traceback.TracebackException.from_exception(exc)
    seen: set[int] = set()
    todo: list[traceback.TracebackException | None] = [shown]
    while todo:
        one = todo.pop()
        if one is None or id(one) in seen:
            continue
        seen.add(id(one))
        own = [frame for frame in one.stack if not _is_inside(frame.filename)]
        if own:
            one.stack = traceback.StackSummary.from_list(own)
        todo += [one.__cause__, one.__context__]
    return "".join(shown.format())


def described(exc: BaseException) -> str:
    """An exception in one line. What gRPC says about a failed call is a page long and names no cause."""
    if isinstance(exc, grpc.RpcError):
        return rpc_message(exc)
    try:
        return f"{type(exc).__name__}: {exc}"
    except Exception:  # its own `__str__` fails
        return type(exc).__name__


def print_entry(entry: Entry) -> None:
    if entry.kind == "step":
        return
    where = f"  ({entry.file}:{entry.line})" if entry.file and entry.kind in ("fail", "error") else ""
    print(f"{entry.kind.upper():<10} {entry.text}{where}", flush=True)
    if entry.detail and entry.kind != "error":  # an error's detail is the traceback, which Python prints itself
        print("           " + entry.detail.replace("\n", "\n           "), flush=True)


def _nothing() -> None:
    pass


class Reporter:
    def __init__(self, sink: Callable[[Entry], None] = print_entry):
        self.sink = sink
        self.passes = 0
        self.failures = 0
        # Makes the picture that goes with a failure (the ScriptModule in use sets it); None when there is none to make.
        self.camera: Callable[[], bytes | None] | None = None
        self.case = ""  # the one that runs now
        # The folder of the test, for its data and pictures; "": where the script is (see `script_folder`).
        self.folder = ""
        # Called by everything in the library that waits; the script process stops or pauses the script here.
        self.checkpoint: Callable[[], None] = _nothing
        self._pictures = 0
        self._kept: bytes | None = None

    def add(self, kind: str, text: str, detail: str = "", *, image: bytes | None = None,
            location: tuple[str, int] | None = None, expected: bytes | None = None, difference: bytes | None = None,
            picture_name: str = "", missing: str = "") -> None:
        file, line = location or script_location()
        if kind == "pass":
            self.passes += 1
        elif kind in ("fail", "error"):
            self.failures += 1
            image, self._kept = image or self._kept or self._picture(), None
        self.sink(Entry(kind, text, detail, file, line, image=image, case=self.case, expected=expected,
                        difference=difference, picture_name=picture_name, missing=missing))

    def error(self, exc: BaseException, location: tuple[str, int]) -> None:
        """An exception that ended the script, or one of its cases."""
        self.add("error", described(exc), traceback_of(exc), location=location,
                 missing=missing_query(exc))

    def keep_picture(self) -> None:
        """Make the picture for an exception now, while there is a connection; `error` comes after it was closed."""
        self._kept = self._picture()

    def _picture(self) -> bytes | None:
        if self.sink is print_entry or self.camera is None or self._pictures >= MAX_FAILURE_PICTURES:
            return None
        self._pictures += 1
        try:
            return self.camera()
        except Exception:  # the application may be gone, which is why the script failed
            return None


_current = Reporter()


def current() -> Reporter:
    return _current


def install(reporter: Reporter) -> None:
    global _current
    _current = reporter
