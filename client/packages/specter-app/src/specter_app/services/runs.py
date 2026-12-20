"""Runs of the suite's tests."""
from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from typing import Any

from specter.suite import Results, RunResult, RunSettings, Suite, TestResult, to_html, to_junit
from specter_app.errors import AppError, NotNow
from specter_app.events import EventHub, Send, Service
from specter_app.services.activity import TESTS, Activity
from specter_app.services.connection import ConnectionService
from specter_app.services.console import ConsoleService
from specter_app.services.suites import SuiteService
from specter_app.settings import SettingsStore
from specter_debugger.suite_run import SuiteRun
from specter_debugger.targets import LaunchedApp, RunningApp, Target, describe_app

log = logging.getLogger(__name__)


class RunService(Service):
    def __init__(self, hub: EventHub, connection: ConnectionService, suites: SuiteService, settings: SettingsStore,
                 console: ConsoleService, activity: Activity):
        super().__init__(hub)
        self._connection, self._suites, self._settings = connection, suites, settings
        self._console, self._activity = console, activity
        self._run: SuiteRun | None = None
        self._thread: threading.Thread | None = None
        self._stopping = False
        self._in_connected = False  # the tests run in the application Specter is connected to
        self._folder = suites.folder
        suites.on_changed.append(self._suite_changed)
        connection.on_leaving.append(self._leaving)

    def _leaving(self) -> None:
        if self._in_connected:
            self._activity.must_not_run(TESTS)

    def _suite_changed(self) -> None:
        with self._lock:
            if self._suites.folder != self._folder:  # the last run was one of another suite
                self._folder, self._run = self._suites.folder, None
                self._publish()

    def _slice(self) -> dict[str, Any] | None:
        run = self._run
        if run is None:
            return None
        result = run.result
        tests = [{"name": t.name, "outcome": t.outcome, "message": t.message, "file": self._suites.display(t.file),
                  "line": t.line, "started": t.started, "duration": t.duration, "attempts": t.attempts, "notes": t.notes}
                 for t in result.tests]
        state = "stopping" if self._stopping and result.state == "running" else result.state
        return {"id": result.id, "state": state, "current": run.current, "started": result.started,
                "finished": result.finished, "outcome": result.outcome, "app": result.app, "trace": result.trace,
                "message": result.message, "tests": tests}

    def state(self) -> dict[str, Any] | None:
        """The last run since Specter was started, as the page has it."""
        with self._lock:
            return self._slice()

    def wait(self, timeout: float) -> bool:
        """Wait until the run has ended; whether that was in time."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
        return thread is None or not thread.is_alive()

    def snapshot(self, send: Send) -> None:
        with self._lock:
            send({"type": "run", "run": self._slice()})

    def _publish(self) -> None:
        with self._lock:
            self.snapshot(self._hub.publish)

    def _target(self, suite: Suite) -> Target:
        """The suite's application, started for the run; without one, the application Specter is connected to."""
        program = suite.program()
        if program.path:
            return LaunchedApp(program, self._settings.library()[0], restart=program.restart, inject=self._connection.inject)
        if self._connection.state()["state"] != "connected":
            raise NotNow("Connect to an application first, or set the suite's application.")
        host, port, name = self._connection.endpoint()
        client = self._connection.client
        return RunningApp(name, host, port, client, describe_app(
            suite, self._settings.library()[0], host=host, fake=self._connection.inject is not None))

    def start(self, tests: list[str] | None = None, *, tags: Sequence[str] = (), trace: bool = False,
              retries: int | None = None, update_pictures: bool = False) -> str:
        """Run these tests (None: all) in the background; the id of the run.

        `tags`: only those with one of them, and without those written as `~tag`. `trace`: a picture for every step.
        `retries`: how often a test that failed is run again; None: as the suite says. `update_pictures`: `checkPicture`
        writes the pictures it compares with.
        """
        suite = self._suites.suite
        target = self._target(suite)
        chosen = suite.tests() if tests is None else tests
        chosen = suite.select(tags, chosen) if tags else chosen
        self._activity.claim(TESTS)
        self._in_connected = isinstance(target, RunningApp)
        try:
            run = SuiteRun(suite, chosen, target, self._on_event, retries=retries, trace=trace,
                           update_pictures=update_pictures)
        except BaseException:
            self._activity.release(TESTS)
            raise
        with self._lock:
            self._run, self._stopping = run, False
        count = len(run.result.tests)
        self._console.add("info", f"Running {count} {'test' if count == 1 else 'tests'} of {suite.name} with {target.name}")
        self._publish()
        self._thread = threading.Thread(target=self._work, args=(run,), name="specter-tests", daemon=True)
        self._thread.start()
        return run.result.id

    def _work(self, run: SuiteRun) -> None:
        try:
            run.run()
        except Exception as e:
            log.exception("the run of the tests failed")
            self._console.add("result", f"The run ended early: {type(e).__name__}: {e}")
        finally:
            self._console.about("")
            self._activity.release(TESTS)
        if run.problem:
            self._console.add("result", run.problem)
        counts = run.result.counts()
        said = ", ".join(f"{n} {name}" for name, n in counts.items() if n) or "no tests"
        self._console.add("info" if run.result.outcome == "passed" else "result", f"The run has finished: {said}")
        self._publish()

    def _on_event(self, event: str, data: dict[str, Any]) -> None:
        if event == "entry":
            entry = data["entry"]
            kind = entry["detail"] if entry["kind"] == "output" else entry["kind"]
            detail = "" if entry["kind"] == "output" else entry["detail"]
            self._console.add(kind, entry["text"].removesuffix("\n"), detail=detail,
                              file=self._suites.display(entry["file"]), line=entry["line"], case=entry["case"])
            return
        if event == "attempt":
            self._console.add("section", f"{data['test']} failed; attempt {data['attempt']} of {data['attempts']}")
            return
        if event != "test":
            return
        run = self._run
        test = next((t for t in run.result.tests if t.name == data["test"]), None) if run else None
        if test is not None:
            if test.outcome:
                for note in test.notes:
                    self._console.add("note", f"{test.name}: {note}")
                good = test.outcome in ("passed", "stopped", "skipped")
                self._console.add("info" if good else "result", f"{test.name}: {test.outcome}"
                                  + (f": {test.message}" if test.message else ""),
                                  file=self._suites.display(test.file), line=test.line)
                self._console.about("")
            else:
                self._console.about(test.name)
                self._console.add("section", test.name)
        self._publish()

    def stop(self) -> None:
        run = self._run
        if run is None or run.result.state != "running":
            raise NotNow("No tests are running.")
        with self._lock:
            self._stopping = True
        self._publish()
        run.stop()

    # ---- results ---------------------------------------------------------------------

    def _results(self, run_id: str) -> Results:
        """Where this run is kept: in the suite, or elsewhere when the suite cannot be written to."""
        run = self._run
        return run.results if run is not None and run.result.id == run_id else Results(self._suites.suite)

    def results(self) -> list[dict[str, Any]]:
        """A summary of every run, the newest first."""
        kept, run = Results(self._suites.suite).summaries(), self._run
        if run is not None and run.result.id not in {summary["id"] for summary in kept}:
            return [run.result.summary(), *kept]
        return kept

    def history(self) -> dict[str, list[dict[str, Any]]]:
        """What became of every test in the runs that are kept, the newest first."""
        return Results(self._suites.suite).history()

    def result(self, run_id: str) -> RunResult:
        result = self._results(run_id).load(run_id)
        for test in result.tests:
            self._display(test)
        for entry in result.entries:
            entry["file"] = self._suites.display(entry["file"])
        return result

    def test_result(self, run_id: str, test: str) -> TestResult:
        """One test of a run. It can be had as soon as the test has ended, when the run may still go on."""
        return self._display(self._results(run_id).test(run_id, test))

    def _display(self, test: TestResult) -> TestResult:
        test.file = self._suites.display(test.file)
        for entry in test.entries:
            entry["file"] = self._suites.display(entry["file"])
        return test

    def image(self, run_id: str, name: str) -> bytes:
        return self._results(run_id).image(run_id, name).read_bytes()

    def output(self, run_id: str, test: str) -> str:
        """What the application printed during a test."""
        return self._results(run_id).output(run_id, test)

    def report(self, run_id: str, form: str) -> str:
        """The run as one file for others: "xml" (JUnit, for a CI server) or "html" (with its pictures, to read)."""
        results = self._results(run_id)
        run = results.load(run_id)
        return to_html(run, results) if form == "html" else to_junit(run, results)

    def accept_picture(self, run_id: str, test: str, index: int) -> str:
        """Make the picture that a `checkPicture` found the one to compare with from now on; its name."""
        entries = next((t.entries for t in self._results(run_id).load(run_id).tests if t.name == test), [])
        entry = entries[index] if 0 <= index < len(entries) else None
        if entry is None or not entry["picture_name"] or not entry["image"]:
            raise AppError("This result has no picture of a checkPicture.")
        self._suites.suite.save_picture(entry["picture_name"], self.image(run_id, entry["image"]))
        return str(entry["picture_name"])

    def set_settings(self, settings: RunSettings) -> None:
        self._suites.suite.set_settings(settings)
        self._suites.refresh()

    def close(self) -> None:
        run, thread = self._run, self._thread
        if run is not None and thread is not None and thread.is_alive():
            run.stop()
            thread.join(8)

