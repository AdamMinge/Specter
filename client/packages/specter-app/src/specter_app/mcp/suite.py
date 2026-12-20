"""Tools for the suite: recordings, files, the object map, and runs of its tests."""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from mcp.server.mcpserver.utilities.types import Image

from specter.suite import AppConfig, RunSettings
from specter_app.errors import AppError, Missing, NotNow
from specter_app.mcp.session import PATIENCE_S, Group, tool
from specter_app.mcp.waiting import until

MAX_FILE = 200_000
MAX_PICTURES = 3
MAX_ENTRIES = 80
MAX_LINES = 200  # of the console
MAX_TEXT = 500  # of one of them


class SuiteTools(Group):
    # ---- recording what the user does -------------------------------------------------

    @tool("Start a recording", destroys=True)
    def start_recording(self, replace: bool = False) -> str:
        """Record what the user does in the application from now on. Tell them what to do, and call stop_recording when they
        are done. What you do yourself is kept anyway, see show_steps.

        replace: also when there is a recording that was not saved as a test yet; it is lost then.
        """
        if not replace and (count := self.ctx.recorder.unsaved):
            raise AppError(f"There is a recording with {count} steps that is not saved as a test, and a new one would replace "
                           "it. Ask the user; then save_recording_as_test, or replace=true.")
        self.ctx.recorder.start()
        self.ctx.assistant.did("started a recording")
        return "Recording. Ask the user to do it in the application and to tell you when they are done; then stop_recording."

    @tool("Stop the recording")
    def stop_recording(self) -> str:
        """Stop the recording, and show what was recorded as the lines of a script."""
        recorder = self.ctx.recorder
        if not recorder.recording and recorder.unsaved:  # the user has stopped it, or closed the application
            return f"The recording had ended already.\n\n{self._recording()}"
        recorder.stop()
        return self._recording()

    @tool("Show the recording", reads=True)
    def show_recording(self) -> str:
        """Show what was recorded, by you or by the user, as the lines of a script. While a recording runs: what it has so far."""
        if not self.ctx.recorder.recording and not len(self.ctx.recorder):
            raise Missing("Nothing was recorded.")
        return self._recording()

    def _recording(self) -> str:
        script = self.ctx.recorder.script()
        return f"names.py:\n\n{script['names']}\n\nThe script:\n\n{script['script']}\nsave_recording_as_test puts it into the suite."

    @tool("Save the recording as a test", destroys=True)
    def save_recording_as_test(self, name: str, overwrite: bool = False) -> str:
        """Write the recording as a test of the open suite, and its objects into the object map."""
        test = self.ctx.recorder.save(name, overwrite)
        return f"Saved as {test}.py:\n\n{self.session.read_file(f'{test}.py')}"

    # ---- the suite --------------------------------------------------------------------

    @tool("Open a suite")
    def open_suite(self, path: str, create: bool = False) -> str:
        """Open a suite, a folder with tests and their object map. create: make a new one there."""
        try:
            self.ctx.suites.open(path, create)
        except NotNow as e:
            if self.ctx.suites.unsaved:
                self.ctx.assistant.refused(f"could not open {path}", str(e))
            raise
        return self.show_suite()

    @tool("Show the suite", reads=True)
    def show_suite(self) -> str:
        """Show the open suite: its folder, its application, its tests and other files."""
        suite = self.ctx.suites.suite
        self.ctx.suites.refresh()
        app = suite.app()
        tests = suite.tests()
        files = [f for f in suite.files() if f.removesuffix(".py") not in tests] + suite.data_files()
        settings = suite.settings()
        command = f"{suite.app_path()} {app.args}".strip()
        lines = [f"Suite {suite.name} in {suite.path}",
                 f"Application: {command}" + (f", windows in the process {app.subprocess}" if app.subprocess else "")
                 + (f", runs in {app.folder}" if app.folder else "")
                 + "".join(f", with {name}={value}" for name, value in app.environment.items())
                 + f", {app.start_timeout:g} seconds to start and {app.close_timeout:g} to quit"
                 + (", started anew for every test" if app.restart else ", one for all tests") if suite.app_path()
                 else "Application: none is set (set_suite_application); tests run with the connected one",
                 f"Tests ({len(tests)}): {', '.join(tests) or 'none yet'}",
                 f"Other files: {', '.join(files) or 'none'}",
                 f"A test may take {f'{settings.timeout:g} seconds' if settings.timeout else 'as long as it likes'}, is run "
                 f"{settings.retries} times again when it fails, and {settings.keep_runs} runs are kept (set_run_settings)"]
        if problem := suite.config_problem():
            lines.append(problem)
        return "\n".join(lines)

    @tool("Set the suite's application")
    def set_suite_application(self, path: str, arguments: str = "", subprocess: str = "", restart: bool = True,
                              folder: str = "", environment: dict[str, str] | None = None, start_timeout: float | None = None,
                              close_timeout: float | None = None) -> str:
        """Set the application that the suite's tests are for. It is started for every run.

        path: the program, as an absolute path or relative to the suite's folder. arguments: its command line arguments.
        subprocess: the process that has the windows, when the program only starts another one.
        restart: start it anew for every test, so that tests do not depend on each other.
        folder: where it runs, also relative to the suite's folder; the folder it is in when you say nothing.
        environment: variables it gets beside the user's own, with ${NAME} for the value of one of those.
        start_timeout: how many seconds it may take until it can be tested. close_timeout: how many it has to quit after a test
        before it is ended. Both stay as they are when you say nothing.
        """
        before = self.ctx.suites.suite.app()
        self.ctx.suites.set_app(AppConfig(
            path, arguments, subprocess, folder, environment or {}, restart=restart,
            start_timeout=before.start_timeout if start_timeout is None else start_timeout,
            close_timeout=before.close_timeout if close_timeout is None else close_timeout))
        return self.show_suite()

    @tool("Read a file of the suite", reads=True)
    def read_file(self, name: str) -> str:
        """Read a file of the open suite, like test_login.py, names.py or people.csv."""
        return self.session.read_file(_file_name(name))

    @tool("Write a file of the suite", destroys=True)
    def write_file(self, name: str, text: str) -> str:
        """Write a file of the open suite. It replaces what is there, so read_file comes first for a file that is there
        already. A test is a file test_<name>.py with main(m); see scripting_help. Use names from names.py for objects, and
        name_object for new ones. Data for tests goes into csv, tsv, json or txt files."""
        name = _file_name(name)
        if len(text) > MAX_FILE:
            raise AppError("This is too long for a file of a suite.")
        suites = self.ctx.suites
        there = suites.suite.file(name).is_file()
        if name.endswith(".py"):
            try:
                ast.parse(text, name)
            except SyntaxError as e:
                raise AppError(f"It was not written: line {e.lineno} is not Python: {e.msg}.") from None
        self.session.write_file(name, text, there)
        self.ctx.assistant.did(f"wrote {name}")
        return f"{'Changed' if there else 'Wrote'} {name}."

    @tool("Delete a test", destroys=True)
    def delete_test(self, name: str) -> str:
        """Delete a test of the open suite."""
        self.ctx.suites.delete_test(name)
        self.ctx.assistant.did(f"deleted {name}")
        return f"Deleted {name}."

    @tool("Copy or rename a test")
    def copy_test(self, name: str, new_name: str, keep: bool = True) -> str:
        """Copy a test with its recording, or with keep=false give it another name."""
        suites = self.ctx.suites
        test = (suites.copy_test if keep else suites.rename_test)(name, new_name)
        self.ctx.assistant.did(f"{'copied' if keep else 'renamed'} {name} to {test}")
        return f"{name} is {'also there as' if keep else 'called'} {test} now."

    # ---- the object map ------------------------------------------------------------------

    @tool("Show the object map", reads=True)
    def show_object_map(self, check: bool = True) -> str:
        """Show the names of the suite's object map with their queries and how often tests use them.

        check: also count how many objects of the connected application each query finds now. One is right; none can also
        mean that its window is not open.
        """
        rows = self.ctx.suites.names()
        found = self.ctx.suites.check_names() if check and self.ctx.connection.state()["state"] == "connected" else {}
        said = {-1: "NOT A QUERY", 0: "finds nothing now", 1: "finds it"}
        return "\n".join(f"{r['symbol']}  ({r['uses']} uses" + (f", {said.get(n, f'FINDS {n} OBJECTS')}"
                                                                if (n := found.get(r["symbol"])) is not None else "")
                         + f")  {r['query']}" for r in rows) or "The object map is empty. name_object puts objects into it."

    @tool("Name an object, or mend its query")
    def name_object(self, object: str, name: str) -> str:
        """Put an object into the object map under a name. If the map has this name already, it means this object from now
        on: that is how a test is mended whose object is not found any more."""
        target = self.lookup.find(object)
        name = name.strip().removeprefix("names.")  # as the answers write it
        query = self.ctx.recorder.reference(target.id).query if not target.query else target.query
        entries = {r["symbol"]: r["query"] for r in self.ctx.suites.names()}
        if name in entries:
            self.ctx.suites.change_name(name, query=query)
            answer = f"names.{name} means {self.lookup.line(target.node)} now.\nbefore: {entries[name]}\nnow:    {query}"
        else:
            added = self.ctx.suites.add_names({query: name}).symbols.get(query, name)
            self.ctx.suites.refresh()
            answer = f"names.{added} is {self.lookup.line(target.node)}: {query}"
            if added != name:
                answer += f"\n(The object map had it already as {added}; rename_object gives it another name.)"
        self.ctx.assistant.did(f"named {name}")
        return answer

    @tool("Rename an object")
    def rename_object(self, name: str, new_name: str) -> str:
        """Give an object of the object map another name, also in all tests that use it."""
        self.ctx.suites.change_name(name, new_symbol=new_name)
        return f"{name} is called {new_name} now, in the object map and in the tests."

    @tool("Remove an object from the map", destroys=True)
    def remove_object(self, name: str) -> str:
        """Remove a name from the object map. Tests that still use it fail then."""
        uses = next((r["uses"] for r in self.ctx.suites.names() if r["symbol"] == name), 0)
        self.ctx.suites.remove_name(name)
        return f"Removed {name}." + (f" Tests still use it {uses} times." if uses else "")

    # ---- running ---------------------------------------------------------------------------

    @tool("Run tests")
    def run_tests(self, names: list[str] | None = None, tags: list[str] | None = None, retries: int | None = None,
                  trace: bool = False, update_pictures: bool = False) -> str:
        """Run tests of the open suite (without names: all), with the suite's application or else with the connected one, and
        tell how they ended. If it takes longer than a minute, the answer says so; test_results waits further.

        tags: only tests with one of them, and without those written as ~tag. A test has them as TAGS = ["smoke"].
        retries: run a test that failed up to so many times again. trace: keep a picture for every step.
        update_pictures: check_picture's pictures are replaced by how things look now, instead of compared.
        """
        chosen = [n.removesuffix(".py") for n in names] if names else None
        self.ctx.runs.start(chosen, tags=tags or (), trace=trace, retries=retries, update_pictures=update_pictures)
        self.ctx.assistant.did("ran tests")
        return self._progress()

    @tool("Set how tests are run")
    def set_run_settings(self, timeout: float | None = None, retries: int | None = None, keep_runs: int | None = None) -> str:
        """Change how the suite's tests are run; what you leave out stays. show_suite tells how it is now.

        timeout: seconds one test may take, 0 for as long as it likes. retries: how often one that failed is run again.
        keep_runs: how many results are kept, 0 for all.
        """
        now = self.ctx.suites.suite.settings()
        wanted = RunSettings(now.timeout if timeout is None else timeout, now.retries if retries is None else retries,
                             now.keep_runs if keep_runs is None else keep_runs)
        if min(wanted.timeout, wanted.retries, wanted.keep_runs) < 0:
            raise AppError("None of them can be less than 0.")
        self.ctx.runs.set_settings(wanted)
        return self.show_suite()

    def _progress(self) -> str:
        until(self.ctx.runs.wait, PATIENCE_S)
        run = self.ctx.runs.state()
        if run is None:
            raise Missing("No tests were run yet.")
        return _run_text(run)

    @tool("Results of tests", reads=True)
    def test_results(self, run: str = "", test: str = "") -> list[str | Image]:
        """Tell how tests ended. While tests run, it waits for them (up to a minute).

        run: an older run, by its id; "list" lists them; "history" tells what became of every test in all of them, the
        newest first. Without it: the last one.
        test: everything about one test: its steps, checks, messages and pictures.
        """
        if run == "list":
            rows = self.ctx.runs.results()
            return ["\n".join(f"{r['id']}  {r['outcome'] or r['state']}  {r.get('counts', '')}" for r in rows)
                    or "No tests were run yet."]
        if run == "history":
            became = [f"{name}: {' '.join(_outcome(one) for one in runs)}" for name, runs in sorted(self.ctx.runs.history().items())]
            return ["\n".join(became) or "No tests were run yet."]
        state = self.ctx.runs.state()
        if not run:
            if state is not None:
                told = self._progress()
                run = state["id"]
                if not test:
                    return [told]
            elif rows := self.ctx.runs.results():
                run = rows[0]["id"]
            else:
                raise Missing("No tests were run yet. run_tests runs them.")
        result = self.ctx.runs.result(run)
        if not test:
            return [_run_text({"id": result.id, "state": result.state, "current": "", "app": result.app,
                               "outcome": result.outcome, "message": result.message, "tests": [vars(t) for t in result.tests]})]
        name = test.removesuffix(".py")
        found = next((t for t in result.tests if t.name in (name, f"test_{name}")), None)
        if found is None:
            raise Missing(f"This run has no test {test}. It has: {', '.join(t.name for t in result.tests)}.")
        lines = [f"{found.name}: {found.outcome or 'not run yet'} in {found.duration:.1f} s"
                 + (f", {found.attempts} attempts" if found.attempts > 1 else "")
                 + (f": {found.message}" if found.message else ""), *(f"note: {note}" for note in found.notes)]
        pictures: list[str] = []
        entries = found.entries
        if len(entries) > MAX_ENTRIES:
            lines.append(f"({len(entries) - MAX_ENTRIES} earlier entries are left out)")
            entries = entries[-MAX_ENTRIES:]
        for entry in entries:
            where = f"  ({entry['file']}:{entry['line']})" if entry["file"] and entry["kind"] in ("fail", "error") else ""
            lines.append(f"{entry['kind']:<10} {entry['text'].rstrip()}{where}")
            if entry["detail"] and entry["kind"] != "output":
                lines += [f"           {line}" for line in str(entry["detail"]).splitlines()]
            if entry.get("image"):
                pictures.append(entry["image"])
        answer: list[str | Image] = ["\n".join(lines)]
        return answer + [Image(data=self.ctx.runs.image(run, name), format="png") for name in pictures[-MAX_PICTURES:]]

    @tool("Accept a picture", destroys=True)
    def accept_picture(self, test: str, picture: str, run: str = "") -> str:
        """Take how something looked in a run (without `run`: the last one) as right: for a failed check_picture whose
        picture, shown by test_results, is as it should be."""
        rows = self.ctx.runs.results()
        run = run or (rows[0]["id"] if rows else "")
        test = test.removesuffix(".py")
        test = test if test.startswith("test_") else f"test_{test}"
        entries = next((t.entries for t in self.ctx.runs.result(run).tests if t.name == test), []) if run else []
        found = [i for i, e in enumerate(entries) if e["picture_name"] == picture and e["kind"] == "fail" and e["image"]]
        if not found:
            raise Missing(f"No check of a picture {picture!r} failed in {test} then.")
        self.ctx.runs.accept_picture(run, test, found[-1])
        self.ctx.assistant.did(f"accepted the picture {picture}")
        return f"pictures/{picture}.png shows that now."

    @tool("Save a report")
    def save_report(self, path: str, run: str = "") -> str:
        """Write the results of a run (without `run`: the last one) into one file: a page with all pictures for people to read
        (….html), or JUnit for a CI server (….xml). path: absolute, or relative to the suite's folder; a file that is there
        already is not replaced."""
        file = self.ctx.suites.suite.path / Path(path).expanduser()
        if file.suffix not in (".html", ".xml"):
            raise AppError("The name of the file has to end with .html or .xml.")
        rows = self.ctx.runs.results()
        if not run and not rows:
            raise Missing("No tests were run yet. run_tests runs them.")
        text = self.ctx.runs.report(run or rows[0]["id"], file.suffix[1:])
        try:
            with open(file, "x", encoding="utf-8") as out:
                out.write(text)
        except FileExistsError:
            raise AppError(f"{file} is there already. Choose another name.") from None
        except OSError as e:
            raise AppError(f"{file} cannot be written: {e.strerror}.") from None
        return f"Wrote {file}."

    @tool("Show the console", reads=True)
    def show_console(self, lines: int = 50) -> str:
        """Show the last lines of Specter's console: what the application and scripts printed, checks, and what was done in
        Specter, by you or by the user."""
        there = self.ctx.console.since(0)[-min(max(lines, 1), MAX_LINES):]
        return "\n".join(f"{line['stream']}: {line['text'][:MAX_TEXT]}" for line in there) or "The console is empty."

    @tool("Stop what runs")
    def stop(self) -> str:
        """Stop the tests or the script that runs now."""
        for stop in (self.ctx.runs.stop, lambda: self.ctx.scripts.control("stop")):
            try:
                stop()
                return "Stopped."
            except NotNow:
                continue
        raise NotNow("Nothing is running.")


def _file_name(name: str) -> str:
    return f"{name}.py" if "." not in name else name


def _run_text(run: dict[str, Any]) -> str:
    tests = run["tests"]
    lines = [f"Run {run['id']} with {run['app']}: " + (run["outcome"] if run["state"] == "finished" else run["state"])]
    if run["state"] == "running":
        lines[0] += f", now {run['current']}. Call test_results to wait for the rest."
    if run["message"]:
        lines.append(f"  {run['message']}")
    for t in tests:
        if not t["outcome"]:
            lines.append(f"  (not yet)  {t['name']}")
            continue
        where = f"  ({t['file']}:{t['line']})" if t["message"] and t["file"] else ""
        lines.append(f"  {t['outcome']:<9}  {t['name']}" + (f": {t['message']}{where}" if t["message"] else ""))
        lines += [f"             note: {note}" for note in t["notes"]]
    if any(t["outcome"] in ("failed", "error") for t in tests):
        lines.append("test_results(test=…) tells everything about one test, with pictures of the moment it failed.")
    return "\n".join(lines)


def _outcome(one: dict[str, Any]) -> str:
    return str(one["outcome"]) + (f"({one['attempts']} attempts)" if one["attempts"] > 1 else "")
