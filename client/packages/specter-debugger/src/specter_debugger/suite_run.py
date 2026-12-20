"""Runs the tests of a suite, each in a process of its own, and keeps the results."""
from __future__ import annotations

import logging
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from specter.client import AttachException
from specter.client.application import WHILE_CLOSING
from specter.client.process import tells_crash
from specter.suite import Results, RunResult, Suite, SuiteError, TestResult, make_entry
from specter.suite.results import NO_TURN
from specter.suite.suite import HOOKS_FILE
from specter_debugger.child import NOTHING_CHECKED
from specter_debugger.process import PICTURES, Job, ScriptProcess
from specter_debugger.targets import Target, describe_app, tells_clean_end

log = logging.getLogger(__name__)

# Entries of one attempt that are kept; a test that loops for hours must not fill the memory and the disk. As many
# failures are kept after them: they are what the results are for.
MAX_ENTRIES = 5000
# `after_suite` of a run that was stopped: whoever stops it wants it to end.
STOPPED_HOOK_S = 5.0
# Tests at the same time: each has an application and a Python of its own.
MAX_JOBS = 64


@dataclass(frozen=True)
class _How:
    """How the tests of a run are run, see `SuiteRun`."""

    timeout: float
    attempts: int
    trace: bool
    strict: bool
    update_pictures: bool


class SuiteRun:
    """`run()` returns when all tests had their turn; `stop()` may come from another thread.

    `on_event(event, data)` tells what happens, see `specter_debugger.events`: "test" when a test begins or ends,
    "attempt" when one that failed is run again, "entry" for every entry, and "picture" when a step got its picture.
    `result` has every test from the start, `results` is where its files are, and `problem` says why they could not be
    kept, or not in the suite's folder (the run goes on without).
    """

    def __init__(self, suite: Suite, tests: list[str], target: Target,
                 on_event: Callable[[str, dict[str, Any]], None] = lambda event, data: None, *,
                 timeout: float | None = None, retries: int | None = None, trace: bool = False, strict: bool = False,
                 update_pictures: bool = False, jobs: int = 1):
        """`timeout` (seconds for one test, 0: none) and `retries`: None means what `suite.json` says.

        `trace`: a picture for every step. `strict`: a test that checked nothing has failed. `update_pictures`:
        `checkPicture` writes the pictures it compares with instead of comparing. `jobs`: how many tests run at the same
        time, each with an application of its own. Events then come from several threads.
        """
        known = suite.tests()
        if missing := [t for t in tests if t not in known]:
            raise SuiteError(f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not in the suite.")
        if not tests:
            raise SuiteError("There are no tests to run.")
        if not 1 <= jobs <= MAX_JOBS:
            raise SuiteError(f"From 1 to {MAX_JOBS} tests can run at the same time.")
        targets = [target]
        for _ in range(min(jobs, len(tests)) - 1):
            if (another := target.another()) is None:
                raise SuiteError(f"Tests can only run at the same time when each starts the application; {target.name} runs already.")
            targets.append(another)
        settings = suite.settings()
        self._how = _How(settings.timeout if timeout is None else timeout, 1 + (settings.retries if retries is None else retries),
                         trace, strict, update_pictures)
        self.suite, self.on_event = suite, on_event
        self.stopped = threading.Event()
        self._saving, self._taking = threading.Lock(), threading.Lock()
        self._lanes = [_Lane(self, target, self._how) for target in targets]
        self.results = Results(suite)
        self._elsewhere = ""
        try:
            self.result: RunResult = self.results.new_run(datetime.now(), target.name, trace)
        except OSError as e:
            folder = Path(tempfile.mkdtemp(prefix="specter-results-"))
            self._elsewhere = f"The results cannot be written into the suite ({e.strerror or e}). They are in {folder}."
            self.results = Results(suite, folder)
            self.result = self.results.new_run(datetime.now(), target.name, trace)
        self.problem = self._elsewhere
        self.result.tests = [TestResult(name) for name in tests]
        self._waiting = iter(self.result.tests)

    @property
    def folder(self) -> Path:
        """Where the files of this run are."""
        return self.results.folder / self.result.id

    @property
    def current(self) -> str | None:
        """What runs: a test, "before_suite" or "after_suite"; of several the first."""
        return next((lane.current for lane in self._lanes if lane.current), None)

    # ---- the run -----------------------------------------------------------------------

    def run(self) -> RunResult:
        run = self.result
        self._save()
        try:
            why_not = self._hook("before_suite")
            others = [threading.Thread(target=self._work, args=(lane, why_not), name="specter-lane", daemon=True)
                      for lane in self._lanes[1:]]
            for thread in others:
                thread.start()
            self._work(self._lanes[0], why_not)
            for thread in others:
                thread.join()
        finally:
            for test in run.tests:
                if not test.outcome:
                    test.outcome, test.message = "stopped", NO_TURN
            try:
                self._hook("after_suite")
            finally:
                run.state, run.finished = "finished", time.time()
                self._save()
        return run

    def _work(self, lane: _Lane, why_not: str) -> None:
        """Run one test after the other in `lane`, until none waits for its turn any more."""
        try:
            while (test := self._next()) is not None:
                if self.stopped.is_set() or why_not:
                    test.outcome, test.message = "stopped", why_not or NO_TURN
                else:
                    lane.one(test)
                self._save(test)
                self.on_event("test", {"test": test.name})
        finally:
            lane.release()

    def _next(self) -> TestResult | None:
        with self._taking:
            return next(self._waiting, None)

    def _save(self, test: TestResult | None = None) -> None:
        """The summary every time, so a later one makes up for one that failed."""
        with self._saving:
            try:
                if test is not None:
                    self.results.save_test(self.result, test)
                self.results.save_summary(self.result)
                self.problem = self._elsewhere
            except OSError as e:
                log.warning("the results could not be saved", exc_info=True)
                self.problem = f"The results could not be saved: {e.strerror or e}"

    def stop(self) -> None:
        """End the tests that run; the others do not get their turn."""
        self.stopped.set()
        for lane in self._lanes:
            lane.stop()

    def _hook(self, name: str) -> str:
        """Call a function of `hooks.py` without `m`, in a process of its own. Returns why the tests cannot run, or ""."""
        path = self.suite.path / HOOKS_FILE
        if not path.is_file() or self.stopped.is_set() and name == "before_suite":
            return ""
        try:
            source = self.suite.read(HOOKS_FILE)[0]
        except SuiteError as e:
            return self._hook_failed(str(e))
        if name not in source:
            return ""
        limit = self._how.timeout
        if self.stopped.is_set():
            limit = min(limit or STOPPED_HOOK_S, STOPPED_HOOK_S)
        try:
            finished = self._lanes[0].hook(name, Job(str(path), source, call=name), limit)
        except OSError as e:
            return self._hook_failed(f"{name} failed: {e}")
        if finished["outcome"] in ("passed", "stopped"):
            return ""
        said = finished["message"]
        return self._hook_failed(said if said.startswith(name) else f"{name} failed: {said}")

    def _hook_failed(self, said: str) -> str:
        if said not in self.result.message:
            self.result.message = f"{self.result.message} {said}".strip()
        return f"{NO_TURN} {said}"


class _Lane:
    """One application, and the tests that run in it one after the other."""

    def __init__(self, run: SuiteRun, target: Target, how: _How):
        self._run, self._target, self._how = run, target, how
        self._process: ScriptProcess | None = None
        self._lock = threading.Lock()
        self.current: str | None = None  # what runs here; "before_suite" and "after_suite" too
        self._first = 0  # where the entries of the attempt that runs begin
        self._left_out = 0  # how many of them were not kept
        self._index_of: dict[int, int] = {}  # the script's number of an entry: its index, for a picture that comes later

    def stop(self) -> None:
        self._target.cancel()
        with self._lock:
            if self._process is not None:
                self._process.stop()

    def release(self) -> None:
        if said := self._target.release():
            self._add(None, make_entry("app", said, "application"))

    def hook(self, name: str, job: Job, limit: float) -> dict[str, Any]:
        self.current = name
        self._first, self._left_out = len(self._run.result.entries), 0
        try:
            return self._script(None, job, limit, False)
        finally:
            self.current = None

    def one(self, test: TestResult) -> None:
        self.current = test.name
        try:
            self._one(test)
        finally:
            self.current = None

    def _one(self, test: TestResult) -> None:
        info = self._run.suite.info(test.name)
        test.tags, test.notes = info.tags, list(info.problems)
        if info.skip is not None:
            test.outcome, test.message = "skipped", info.skip
            return
        test.started = time.time()
        self._run.on_event("test", {"test": test.name})
        failed_before: list[str] = []
        notes = test.notes
        for attempt in range(1, self._how.attempts + 1):
            test.attempts, test.checks, test.notes = attempt, 0, list(notes)
            self._first, self._left_out = len(test.entries), 0
            if attempt > 1:
                test.outcome, test.message, test.file, test.line = "", "", "", 0
                self._run.on_event("attempt", {"test": test.name, "attempt": attempt, "attempts": self._how.attempts})
                self._add(test, make_entry("section", f"Attempt {attempt} of {self._how.attempts}"))
            try:
                outcome = self._attempt(test)
            except Exception as e:  # of Specter itself: the other tests still get their turn
                log.exception("%s could not be run", test.name)
                test.message, outcome = f"{type(e).__name__}: {e}", "error"
            if outcome not in ("failed", "error") or attempt == self._how.attempts or self._run.stopped.is_set():
                break
            failed_before.append(test.message)
        if failed_before and outcome == "passed":
            test.notes.append(f"Passed at attempt {test.attempts} of {self._how.attempts}. Before that: {failed_before[-1]}")
        test.outcome = outcome  # last: whoever looks at it meanwhile takes a test with an outcome for one that has ended
        test.duration = round(time.time() - test.started, 3)

    def _attempt(self, test: TestResult) -> str:
        """Run it once and return the outcome; everything else goes into `test`."""
        try:
            path = self._run.suite.file(f"{test.name}.py")
            source, _ = self._run.suite.read(path.name)
            host, port = self._target.prepare()
        except (SuiteError, AttachException) as e:
            self._keep_output(test)
            if self._run.stopped.is_set():
                return "stopped"
            test.message = str(e)
            self._add(test, make_entry("error", str(e)))
            return "error"
        job = Job(str(path), source, host, port, self._target.token())
        finished = self._script(test, job, self._how.timeout, self._how.trace)
        test.message, test.file, test.line = finished["message"], finished["file"], finished["line"]
        test.checks = finished["checks"]
        test.notes += finished["notes"]
        if self._left_out:
            test.notes.append(f"Only the first {MAX_ENTRIES} entries are kept; {self._left_out} more are left out.")
        outcome = self._with_application(test, finished["outcome"])
        if outcome == "passed" and self._how.strict and not test.checks:
            test.message = f"{NOTHING_CHECKED}."
            test.notes = [note for note in test.notes if note != NOTHING_CHECKED]
            return "failed"
        return str(outcome)

    def _with_application(self, test: TestResult, outcome: str) -> str:
        """Look at what became of the application during the test, and end it when the next test gets a new one."""
        ended = self._target.ended()
        closed = self._target.finish()
        self._keep_output(test)
        said = ended or closed
        if outcome == "stopped" or not said or outcome == "passed" and ended and tells_clean_end(ended):
            return outcome
        self._add(test, make_entry("app", said, "application"))
        during = said if ended or not said.endswith(WHILE_CLOSING) else ""
        if tells_crash(during) or ended and outcome == "error" and not tells_clean_end(ended):
            test.message = f"The application ended during the test. {during}"
            return "error"
        test.notes.append(said)
        return outcome

    def _keep_output(self, test: TestResult) -> None:
        if not (data := self._target.printed()):
            return
        if test.attempts > 1 and test.output:
            data = f"\n--- attempt {test.attempts} ---\n".encode() + data
        try:
            self._run.results.save_output(self._run.result, test, data)
        except OSError:
            log.warning("what the application printed could not be saved", exc_info=True)

    def _script(self, test: TestResult | None, job: Job, timeout: float, trace: bool) -> dict[str, Any]:
        """Run a script of the suite to its end; the data of its event `finished`."""
        folder = str(self._run.suite.path)
        job.paths, job.cwd, job.trace, job.update_pictures = [folder], folder, trace, self._how.update_pictures
        job.app = self._target.describe() or describe_app(self._run.suite)
        job.processes = self._target.processes()
        self._index_of = {}
        with self._lock:
            process = self._process = ScriptProcess(job, lambda event, data: self._on_script(test, event, data))
        try:
            if self._run.stopped.is_set() and test is not None:
                process.stop()
            finished = process.wait(timeout or None)
            if finished is None:
                if self._run.stopped.is_set():
                    process.stop()
                else:
                    process.time_is_up(timeout)
                finished = process.wait()
        finally:
            with self._lock:
                self._process = None
        assert finished is not None
        return finished

    # ---- what a script tells (on its reader's thread) ---------------------------------------

    def _on_script(self, test: TestResult | None, event: str, data: dict[str, Any]) -> None:
        if event == "entry":
            number = data.pop("n")
            for name in PICTURES:
                data[name] = self._saved(test, data[name]) if data.get(name) else None
            self._index_of[number] = self._add(test, data)
        elif event == "picture":
            index = self._index_of.get(data["n"], -1)
            if index >= 0 and test is not None and (image := self._saved(test, data["image"])):
                test.entries[index]["image"] = image
                self._run.on_event("picture", {"test": test.name, "index": index, "image": image})
        elif event == "output":
            self._add(test, make_entry("output", data["text"], data["stream"]))

    def _saved(self, test: TestResult | None, picture: bytes) -> str | None:
        try:
            return self._run.results.save_image(self._run.result, test.name if test is not None else "suite", picture)
        except OSError:
            log.warning("a picture could not be saved", exc_info=True)
            return None

    def _add(self, test: TestResult | None, entry: dict[str, Any]) -> int:
        """Keep an entry, of `before_suite` and `after_suite` without a test. Returns its index, -1 when it is left out."""
        entries = self._run.result.entries if test is None else test.entries
        entry["attempt"] = 1 if test is None else max(1, test.attempts)
        failure = entry["kind"] in ("fail", "error")
        if len(entries) - self._first >= MAX_ENTRIES * (2 if failure else 1):
            self._left_out += 1
            return -1
        entries.append(entry)
        index = len(entries) - 1
        self._run.on_event("entry", {"test": "" if test is None else test.name, "index": index, "entry": entry})
        return index
