"""What a `ScriptProcess` and a `SuiteRun` tell while they run: the data of every event, by the event's name.

A `ScriptProcess` tells `started`, `line`, `paused`, `resumed`, `breakpoints`, `evaluated`, `entry`, `picture`, `output`
and, always as the last one, `finished`. A `SuiteRun` tells `test`, `attempt`, `entry` and `picture`.
"""
from __future__ import annotations

from typing import Any, NotRequired, TypedDict


class Breakpoint(TypedDict):
    """One to set. A plain line number means the same as one without a condition."""

    line: int
    condition: NotRequired[str]  # it stops only when this expression is true there


class PlacedBreakpoint(TypedDict):
    """One that is set, and where."""

    asked: int  # the line that was given
    line: int  # where it is in the text it was given for: the next line with code; 0: there is none
    running: int  # where it stops in the text that runs; other than `line` only when the file was edited since
    condition: str
    error: str  # why the condition cannot work, or ""


class Variable(TypedDict):
    name: str
    type: str
    value: str


class Frame(TypedDict):
    file: str
    line: int
    function: str  # "<module>" for the file itself
    variables: list[Variable]


# ---- of a ScriptProcess ----------------------------------------------------------------


class Started(TypedDict):
    """The script begins."""


class Line(TypedDict):
    """Where it is now; told a few times a second at most."""

    file: str
    line: int


class Paused(TypedDict):
    reason: str  # breakpoint, pause (it was asked to), step (also at the beginning)
    message: str  # why it stopped although it was not to be expected: an error in the condition of a breakpoint
    stack: list[Frame]  # the innermost first


class Resumed(TypedDict):
    pass


class Breakpoints(TypedDict):
    """Where the breakpoints of a file are: at the beginning for every file that has some, and after each change."""

    file: str
    breakpoints: list[PlacedBreakpoint]


class Evaluated(TypedDict):
    """The answer to `ScriptProcess.evaluate`."""

    id: int
    ok: bool
    text: str  # the value, or the error in one line
    type: str  # of the value, or of the error
    plain: str | None  # of a text: how it reads, without quotes and escapes; a very long one is cut off


class ScriptEntry(TypedDict):
    """One line of the report. The pictures are PNG files as bytes."""

    n: int  # from 1; `picture` names an entry by it
    kind: str  # see `specter.suite.Entry`
    text: str
    detail: str
    file: str
    line: int
    t: float
    image: bytes | None
    case: str
    expected: bytes | None
    difference: bytes | None
    picture_name: str
    missing: str  # the query that found no object, or several


class ScriptPicture(TypedDict):
    """With `Job.trace`: how the application looked after a step that was told before."""

    n: int
    image: bytes


class Output(TypedDict):
    stream: str  # stdout, stderr
    text: str


class Finished(TypedDict):
    outcome: str  # passed, failed, error, stopped, skipped
    message: str
    file: str  # the line that failed, when there is one
    line: int
    checks: int  # passed and failed ones, without those of hooks.py
    notes: list[str]  # what to know about it, such as "Nothing was checked"


# ---- of a SuiteRun ----------------------------------------------------------------------


class SuiteTest(TypedDict):
    """A test begins or has ended: look at its `TestResult` in `SuiteRun.result` (outcome "" while it runs)."""

    test: str


class SuiteAttempt(TypedDict):
    """A test failed and is run again."""

    test: str
    attempt: int  # from 2
    attempts: int  # at most


class SuiteEntry(TypedDict):
    test: str  # "" for before_suite and after_suite
    index: int  # in the `entries` of the test (of the run)
    entry: dict[str, Any]  # `specter.suite.Entry`


class SuitePicture(TypedDict):
    """With `trace`: the picture of a step that was told before is there (it is in `entries` too)."""

    test: str
    index: int
    image: str  # the file's name, for `Results.image`
