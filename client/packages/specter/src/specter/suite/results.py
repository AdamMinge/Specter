"""The results of a suite's runs, kept as files in its `results` folder, and their JUnit form for CI servers.

The files of a run: `summary.json` (everything but the entries: what lists and the history need), `<test>.json` for
every test that has ended, its pictures (`<test>-1.png`, …) and `<test>.output.txt`, what the application printed.
Older versions wrote one `result.json` instead; those runs can be read too.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from pathlib import Path
from typing import Any, TypedDict

import psutil

from specter.suite.suite import RESULTS_FOLDER, FileMissing, Suite, write_atomic

OUTCOMES = ("passed", "failed", "error", "stopped", "skipped")
SUMMARY_FILE, HOOKS_RESULT_FILE, OLD_FILE = "summary.json", "hooks.json", "result.json"
NO_TURN, CUT_OFF = "It did not get its turn.", "The run was cut off during this test."
INTERRUPTED = "The run was interrupted: Specter ended before its tests did."
_RUN_ID = re.compile(r"\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d(-\d+)?")
_NAME = re.compile(r"[A-Za-z0-9_]+")
_IMAGE = re.compile(r"[A-Za-z0-9_]+-\d+\.png")
_NOT_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
# A run whose writer cannot be asked (it is on another computer) may still go on for so long.
_MAY_RUN_S = 24 * 3600
_JUNIT_OUTPUT = 100_000  # characters of the application's output in a JUnit file; the end of it


class Entry(TypedDict):
    """One line of a test's results. The pictures are the names of files, see `Results.image`."""

    kind: str  # step, pass, fail, error, log, section, screenshot; output (a script's print), app (a message of Qt)
    text: str
    detail: str  # what was expected, a traceback, the arguments; of "output": stdout or stderr; of "app": the level
    file: str
    line: int
    t: float  # seconds since 1970
    image: str | None  # of a screenshot, a failure, and with `trace` of the application after a step
    case: str  # of `with m.case("Alice"):`
    expected: str | None  # of `checkPicture`: the picture of the suite; `image` is the actual one
    difference: str | None
    picture_name: str  # the name `checkPicture` was given, for `Suite.save_picture`
    missing: str  # the query that found no object, or several, when that is why it failed
    attempt: int  # from 1; see `TestResult.attempts`


def make_entry(kind: str, text: str, detail: str = "", *, file: str = "", line: int = 0, t: float | None = None,
               image: str | None = None, case: str = "", expected: str | None = None, difference: str | None = None,
               picture_name: str = "", missing: str = "", attempt: int = 1) -> dict[str, Any]:
    entry: Entry = {"kind": kind, "text": text, "detail": detail, "file": file, "line": line,
                    "t": time.time() if t is None else t, "image": image, "case": case, "expected": expected,
                    "difference": difference, "picture_name": picture_name, "missing": missing, "attempt": attempt}
    return dict(entry)


@dataclass
class TestResult:
    __test__ = False  # not a test of pytest

    name: str
    outcome: str = ""  # one of OUTCOMES; "" while it runs or waits for its turn
    message: str = ""  # why it did not pass, in one line; of a skipped test the reason
    file: str = ""
    line: int = 0
    started: float = 0.0  # 0: it did not get its turn
    duration: float = 0.0
    entries: list[dict[str, Any]] = field(default_factory=list)  # `Entry`, those of all attempts one after the other
    checks: int = 0  # passed and failed ones of the last attempt
    attempts: int = 0  # how often it was run; more than 1 when it failed at first and the suite has `retries`
    tags: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # what to know about it, whatever its outcome, for the user to read
    output: str = ""  # the file with what the application printed, see `Results.output`

    def last_entries(self) -> list[dict[str, Any]]:
        """Those of the last attempt, which is the one that counts."""
        last = max((e.get("attempt", 1) for e in self.entries), default=1)
        return [e for e in self.entries if e.get("attempt", 1) == last]

    def problems(self) -> list[dict[str, Any]]:
        """The entries that say why it did not pass."""
        return [e for e in self.last_entries() if e["kind"] in ("fail", "error")]


@dataclass
class RunResult:
    id: str
    suite: str
    started: float
    state: str = "running"  # then "finished"; "interrupted": Specter ended before the run did
    finished: float = 0.0
    app: str = ""
    tests: list[TestResult] = field(default_factory=list)
    trace: bool = False  # it has a picture for every step
    message: str = ""  # what went wrong beside the tests, such as in `after_suite`; then the run did not pass
    entries: list[dict[str, Any]] = field(default_factory=list)  # `Entry`, of `before_suite` and `after_suite`

    @property
    def outcome(self) -> str:
        """The run passed when every test did that was not skipped, and nothing else went wrong."""
        if self.message:
            return "error"
        found = {t.outcome for t in self.tests} | ({"stopped"} if self.state == "interrupted" else set())
        return next((o for o in ("error", "failed", "stopped", "") if o in found), "passed")

    def counts(self) -> dict[str, int]:
        return {o: sum(t.outcome == o for t in self.tests) for o in OUTCOMES}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def summary(self) -> dict[str, Any]:
        return {"id": self.id, "started": self.started, "finished": self.finished, "state": self.state,
                "outcome": self.outcome, "app": self.app, "trace": self.trace, "message": self.message,
                "counts": self.counts(), "tests": [t.name for t in self.tests]}


class Results:
    def __init__(self, suite: Suite, folder: Path | None = None):
        """`folder`: another one than the suite's own, for a suite that cannot be written to."""
        self.folder = suite.path / RESULTS_FOLDER if folder is None else folder
        self._suite = suite
        self._pictures: dict[tuple[str, str], int] = {}

    # ---- writing --------------------------------------------------------------------

    def new_run(self, now: datetime, app: str = "", trace: bool = False) -> RunResult:
        """A run with a folder of its own; the oldest runs go when there are too many (`RunSettings.keep_runs`)."""
        base = now.strftime("%Y-%m-%dT%H-%M-%S")
        run_id, n = base, 2
        self.folder.mkdir(parents=True, exist_ok=True)
        while True:
            try:
                (self.folder / run_id).mkdir()
                break
            except FileExistsError:  # perhaps of another Specter that began in this second
                run_id, n = f"{base}-{n}", n + 1
        if keep := self._suite.settings().keep_runs:
            for old in self.ids()[keep:]:
                if old != run_id and not self._is_running(old):  # this one is not the newest when the clock was put back
                    shutil.rmtree(self.folder / old, ignore_errors=True)
        return RunResult(run_id, self._suite.name, now.timestamp(), app=app, trace=trace)

    def save(self, run: RunResult) -> None:
        for test in run.tests:
            self.save_test(run, test)
        self.save_summary(run)

    def save_test(self, run: RunResult, test: TestResult) -> None:
        """The file with a test's entries; `save_summary` has the rest, so call that too."""
        self._write(run, f"{test.name}.json", asdict(test))

    def save_summary(self, run: RunResult) -> None:
        data = {**_without_entries(run), "tests": [_without_entries(t) for t in run.tests],
                "process": {"computer": platform.node(), "pid": os.getpid(), "created": _created(os.getpid())}}
        if run.entries:
            self._write(run, HOOKS_RESULT_FILE, {"entries": run.entries})
        self._write(run, SUMMARY_FILE, data)

    def _write(self, run: RunResult, name: str, data: dict[str, Any]) -> None:
        write_atomic(self.folder / run.id / name, json.dumps(data, indent=1, ensure_ascii=False).encode("utf-8"))

    def save_image(self, run: RunResult, test: str, data: bytes) -> str:
        folder, n = self.folder / run.id, self._pictures.get((run.id, test), 0) + 1
        while (folder / f"{test}-{n}.png").exists():
            n += 1
        self._pictures[run.id, test] = n
        (folder / f"{test}-{n}.png").write_bytes(data)
        return f"{test}-{n}.png"

    def save_output(self, run: RunResult, test: TestResult, data: bytes) -> None:
        """Add to what the application printed during a test."""
        test.output = f"{test.name}.output.txt"
        with (self.folder / run.id / test.output).open("ab") as file:
            file.write(data)

    # ---- reading --------------------------------------------------------------------

    def ids(self) -> list[str]:
        """The newest first."""
        if not self.folder.is_dir():
            return []
        return sorted((p.name for p in self.folder.iterdir() if p.is_dir() and _RUN_ID.fullmatch(p.name)), key=_by_time, reverse=True)

    def load(self, run_id: str) -> RunResult:
        run = self._load(run_id)
        if (self.folder / run_id / SUMMARY_FILE).is_file():
            for test in run.tests:
                test.entries = self._entries(run_id, f"{test.name}.json")
            run.entries = self._entries(run_id, HOOKS_RESULT_FILE)
        return run

    def test(self, run_id: str, name: str) -> TestResult:
        """One test of a run with its entries, also while the run goes on: the others are not read."""
        test = next((t for t in self._load(run_id).tests if t.name == name), None)
        if test is None:
            raise FileMissing("This run has no such test.")
        if (self.folder / run_id / SUMMARY_FILE).is_file():
            test.entries = self._entries(run_id, f"{name}.json")
        return test

    def _load(self, run_id: str) -> RunResult:
        """Without the entries, except for a run of an older Specter, which has all in one file."""
        if not _RUN_ID.fullmatch(run_id):
            raise FileMissing("There is no such run.")
        folder = self.folder / run_id
        try:
            data = _read(folder / (SUMMARY_FILE if (folder / SUMMARY_FILE).is_file() else OLD_FILE))
            tests = [TestResult(**_known(TestResult, t)) for t in data["tests"]]
            run = RunResult(**{**_known(RunResult, data), "tests": tests})
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            raise FileMissing("There is no such run, or its file is damaged.") from None
        for test in tests:
            test.entries = list(map(_complete, test.entries))
        if run.state == "running" and not _still_runs(data.get("process"), run.started):
            _cut_off(run)
        return run

    def _entries(self, run_id: str, name: str) -> list[dict[str, Any]]:
        try:
            return [_complete(entry) for entry in _read(self.folder / run_id / name)["entries"]]
        except (OSError, ValueError, TypeError, KeyError):  # a test that has not ended has no file
            return []

    def _is_running(self, run_id: str) -> bool:
        try:
            return self._load(run_id).state == "running"
        except FileMissing:
            pass
        try:  # another Specter may have made the folder just now
            return time.time() - (self.folder / run_id).stat().st_mtime < _MAY_RUN_S
        except OSError:
            return False

    def image(self, run_id: str, name: str) -> Path:
        path = self.folder / run_id / name
        if not _RUN_ID.fullmatch(run_id) or not _IMAGE.fullmatch(name) or not path.is_file():
            raise FileMissing("There is no such picture.")
        return path

    def output(self, run_id: str, test: str) -> str:
        """What the application printed during a test."""
        try:
            if not _RUN_ID.fullmatch(run_id) or not _NAME.fullmatch(test):
                raise FileNotFoundError
            printed = (self.folder / run_id / f"{test}.output.txt").read_bytes()
            return printed.decode("utf-8", errors="replace").replace("\r\n", "\n")  # as programs on Windows end their lines
        except OSError:
            raise FileMissing("There is no output of the application.") from None

    def summaries(self) -> list[dict[str, Any]]:
        """`RunResult.summary()` of every run, the newest first."""
        return [run.summary() for run in self._all()]

    def history(self) -> dict[str, list[dict[str, Any]]]:
        """What became of every test: {test: [{run, started, outcome, duration, attempts, message}, …]}, the newest
        run first.

        Runs in which a test did not get its turn are left out, and so are tests that have not ended yet.
        """
        found: dict[str, list[dict[str, Any]]] = {}
        for run in self._all():
            for test in run.tests:
                if test.outcome and (test.started or test.outcome != "stopped"):
                    found.setdefault(test.name, []).append({
                        "run": run.id, "started": test.started, "outcome": test.outcome, "duration": test.duration,
                        "attempts": test.attempts, "message": test.message})
        return found

    def _all(self) -> Iterable[RunResult]:
        for run_id in self.ids():
            try:
                yield self._load(run_id)
            except FileMissing:
                continue  # it has only just begun, or was cut off before its first file


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _known(kind: type, data: dict[str, Any]) -> dict[str, Any]:
    """Without what a newer Specter has added."""
    names = {f.name for f in fields(kind)}
    return {name: value for name, value in data.items() if name in names}


def _complete(entry: dict[str, Any]) -> dict[str, Any]:
    """An entry with everything this version knows, also when an older one wrote it."""
    return {**make_entry("", "", t=0.0), **entry}


def _without_entries(result: TestResult | RunResult) -> dict[str, Any]:
    return {f.name: getattr(result, f.name) for f in fields(result) if f.name != "entries"}


def _created(pid: int) -> float:
    try:
        return float(psutil.Process(pid).create_time())
    except psutil.Error:
        return 0.0


def _by_time(run_id: str) -> tuple[str, int]:
    """The key of a run's id: the tenth run of a second (`…-10`) comes after its second (`…-2`)."""
    return run_id[:19], int(run_id[20:] or 1)


def _still_runs(process: Any, started: float) -> bool:
    """Whether the Specter that wrote "running" into a file is still there."""
    if not isinstance(process, dict) or not isinstance(process.get("pid"), int):
        return False  # an older version
    if process.get("computer", platform.node()) != platform.node():
        return time.time() - started < _MAY_RUN_S
    created = _created(process["pid"])
    return created > 0 and abs(created - process.get("created", 0)) < 2


def _cut_off(run: RunResult) -> None:
    run.state = "interrupted"
    for test in run.tests:
        if not test.outcome:
            test.outcome, test.message = "stopped", CUT_OFF if test.started else NO_TURN


# ---- JUnit -----------------------------------------------------------------------------------


def to_junit(run: RunResult, results: Results | None = None) -> str:
    """The run as JUnit XML, the form CI servers read. With `results` also what the application printed."""
    beside = run.message or (INTERRUPTED if run.state == "interrupted" else "")
    counts = run.counts()
    root = ET.Element("testsuites")
    suite = ET.SubElement(root, "testsuite", name=run.suite, tests=str(len(run.tests) + bool(beside)),
                          failures=str(counts["failed"]), errors=str(counts["error"] + bool(beside)),
                          skipped=str(sum(t.outcome in ("skipped", "stopped", "") for t in run.tests)),
                          time=f"{sum(t.duration for t in run.tests):.3f}",
                          timestamp=datetime.fromtimestamp(run.started).isoformat(timespec="seconds"))
    for test in run.tests:
        case = ET.SubElement(suite, "testcase", classname=run.suite, name=test.name, time=f"{test.duration:.3f}")
        if test.outcome in ("failed", "error"):
            element = ET.SubElement(case, "failure" if test.outcome == "failed" else "error", message=_xml(test.message))
            element.text = _xml(_problems_text(test.problems()))
        elif test.outcome == "skipped":
            ET.SubElement(case, "skipped", message=_xml(test.message or "skipped"))
        elif test.outcome != "passed":
            ET.SubElement(case, "skipped", message=_xml(test.message or ("stopped" if test.outcome else NO_TURN)))
        notes = "".join(f"note: {note}\n" for note in test.notes)
        output = notes + "".join(e["text"] for e in test.entries if e["kind"] == "output")
        if output:
            ET.SubElement(case, "system-out").text = _xml(output)
        if results is not None and test.output:
            try:
                ET.SubElement(case, "system-err").text = _xml(results.output(run.id, test.name)[-_JUNIT_OUTPUT:])
            except FileMissing:
                pass
    if beside:
        case = ET.SubElement(suite, "testcase", classname=run.suite, name="(the run itself)", time="0.000")
        ET.SubElement(case, "error", message=_xml(beside)).text = _xml(_problems_text(
            [e for e in run.entries if e["kind"] in ("fail", "error")]))
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _problems_text(problems: list[dict[str, Any]]) -> str:
    texts = []
    for entry in problems:
        case = f"{entry['case']}: " if entry.get("case") else ""
        where = f" ({Path(entry['file']).name}:{entry['line']})" if entry["file"] else ""
        texts.append(f"{case}{entry['text']}{where}\n{entry['detail']}".strip())
    return "\n\n".join(texts)


def _xml(text: str) -> str:
    """XML has no way to write most control characters, and HTML has none either."""
    return _NOT_XML.sub("\N{REPLACEMENT CHARACTER}", text)
