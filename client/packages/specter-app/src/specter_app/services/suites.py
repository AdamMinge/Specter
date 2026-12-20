"""The open suite: its files, its object map and its application."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict
from typing import Any

import grpc

from specter.record import names_file
from specter.record.emit import generate, symbols_of
from specter.record.model import Event, Recording
from specter.record.names_file import HEADER, NamesError
from specter.record.names_use import count_uses, rename_uses
from specter.record.naming import symbol_problem
from specter.suite import AppConfig, FileMissing, Suite, SuiteError, as_test_name, check_file
from specter.suite.suite import NAMES_FILE
from specter_app.errors import AppError, Exists, Missing, NotNow
from specter_app.events import EventHub, Send, Service
from specter_app.services.activity import SCRIPT, TESTS, Activity
from specter_app.services.objects import ObjectService
from specter_app.settings import SettingsStore

log = logging.getLogger(__name__)

WATCH_INTERVAL_S = 1.0
MAX_FOUND = 500  # lines of a search


class SuiteService(Service):
    """`on_changed` is called after the suite, or a file of it, has changed (also by another program); `on_moved(old, new)`
    before that, when a file gets another name here, or (with None) is deleted."""

    def __init__(self, hub: EventHub, settings: SettingsStore, objects: ObjectService, activity: Activity,
                 watch: float = WATCH_INTERVAL_S):
        super().__init__(hub)
        self._settings, self._objects, self._activity = settings, objects, activity
        self._suite: Suite | None = None
        self._shown: dict[str, Any] | None = None
        self._known: tuple[object, dict[str, str]] = (None, {})
        self._infos: dict[str, tuple[str, dict[str, Any]]] = {}  # of a test: the version of its file, what that says
        self.on_changed: list[Callable[[], None]] = []
        self.on_moved: list[Callable[[str, str | None], None]] = []
        self.unsaved: list[str] = []  # files with text in the page's editor that is not saved
        self.problem = ""  # why the suite that was open the last time is not open now
        self._closed = threading.Event()
        if settings.value.suite:
            self._open_again(settings.value.suite)
        threading.Thread(target=self._watch, args=(watch,), name="specter-suite", daemon=True).start()

    def _open_again(self, path: str) -> None:
        """Whatever is wrong with the suite: Specter starts, else the user could not open another one."""
        try:
            self._suite = Suite(path)
            self._shown = self._describe()
        except Exception as e:
            if not isinstance(e, SuiteError):  # it was moved or deleted, or is on a disk that is not there now
                log.exception("the suite %s cannot be used", path)
            self._suite = None
            self.problem = f"The suite opened last is not open now. {e if isinstance(e, SuiteError) else f'{type(e).__name__}: {e}'}"

    # ---- state ------------------------------------------------------------------

    def _describe(self) -> dict[str, Any] | None:
        suite = self._suite
        if suite is None:
            return None
        problem = ""
        files = []
        infos: dict[str, dict[str, Any]] = {}
        try:
            for name in suite.files():
                files.append({"name": name, "version": str((suite.path / name).stat().st_mtime_ns)})
            problem = suite.config_problem() if suite.path.is_dir() else "The suite's folder is gone."
            infos = self._infos_of(suite, {f["name"][:-3]: f["version"] for f in files if f["name"].startswith("test_")})
        except OSError as e:
            problem = f"The suite's folder cannot be read: {e.strerror}"
        return {"path": str(suite.path), "name": suite.name, "tests": [f["name"][:-3] for f in files
                                                                       if f["name"].startswith("test_")],
                "infos": infos, "files": files, "app": asdict(suite.app()), "app_path": suite.app_path(),
                "app_folder": suite.program().folder,
                "settings": asdict(suite.settings()), "problem": problem}

    def _infos_of(self, suite: Suite, versions: dict[str, str]) -> dict[str, dict[str, Any]]:
        """The tags of every test and whether it is skipped; a file is read again only when it has changed."""
        before, self._infos = self._infos, {}
        for test, version in versions.items():
            key = f"{suite.path}|{version}"
            known = before.get(test)
            self._infos[test] = known if known and known[0] == key else (key, asdict(suite.info(test)))
        return {test: info for test, (_, info) in self._infos.items()}

    def snapshot(self, send: Send) -> None:
        with self._lock:
            send({"type": "suite", "suite": self._shown})

    def refresh(self) -> None:
        """Look at the files again and tell about changes."""
        with self._lock:
            described = self._describe()
            if described == self._shown:
                return
            self._shown = described
            self.snapshot(self._hub.publish)
        for callback in self.on_changed:
            callback()

    def _watch(self, interval: float) -> None:
        while not self._closed.wait(interval):
            try:
                self.refresh()
            except Exception:
                log.exception("looking at the suite's files failed")

    def close(self) -> None:
        self._closed.set()

    @property
    def suite(self) -> Suite:
        suite = self._suite
        if suite is None:
            raise NotNow("No suite is open.")
        return suite

    @property
    def current(self) -> Suite | None:
        return self._suite

    @property
    def folder(self) -> str:
        """The path of the open suite, or "": for whoever keeps something that belongs to it."""
        suite = self._suite
        return "" if suite is None else str(suite.path)

    def open(self, path: str, create: bool = False, anyway: bool = False) -> None:
        """`anyway`: also when that loses what is not saved in the page's editor."""
        self._activity.must_not_run(SCRIPT, TESTS)
        path = path.strip().strip('"')
        if not path:
            raise AppError("Choose a folder for the suite.")
        if not anyway and os.path.realpath(os.path.expanduser(path)) != self.folder:
            self._nothing_unsaved()
        suite = Suite.create(path) if create else Suite(path)
        with self._lock:
            self._suite = suite
            self.unsaved = []
        self._settings.remember_suite(str(suite.path))
        self._hub.publish({"type": "settings", "settings": self._settings.describe()})
        self.refresh()

    def _nothing_unsaved(self) -> None:
        if files := self.unsaved:
            raise NotNow(f"The changes in {' and '.join(filter(None, [', '.join(files[:-1]), files[-1]]))} are not saved in Specter's "
                         "window, and would be lost. Save them there first.")

    def close_suite(self, anyway: bool = False) -> None:
        """`anyway`: as for `open`."""
        self._activity.must_not_run(SCRIPT, TESTS)
        if not anyway:
            self._nothing_unsaved()
        with self._lock:
            self._suite = None
            self.unsaved = []
        self._settings.update(suite="")
        self.refresh()

    # ---- files ---------------------------------------------------------------------

    def read(self, name: str) -> dict[str, str]:
        text, etag = self.suite.read(name)
        return {"name": name, "text": text, "etag": etag}

    def write(self, name: str, text: str, etag: str | None) -> dict[str, str]:
        etag = self.suite.write(name, text, etag)
        self.refresh()
        return {"name": name, "etag": etag}

    def add_test(self, name: str) -> str:
        try:
            test = self.suite.add_test(name)
        except FileExistsError as e:
            raise Exists(str(e)) from e
        self.refresh()
        return test

    def save_events(self, name: str, events: list[Event], *, names: dict[str, str] | None = None, truncated: bool = False,
                    overwrite: bool = False) -> str:
        """Save normalised events as a test, and their objects in the object map; the test's name. `names` are those that
        were chosen for objects ({query: name})."""
        suite = self.suite
        test = as_test_name(name)
        if not overwrite and suite.file(f"{test}.py").exists():
            raise Exists(f"{test} is already in the suite.")
        symbols = self.add_names(symbols_of(events, names, names_file.known(suite.names_text()))).symbols
        suite.add_test(test, generate(events, name_overrides=symbols).script_py, overwrite=True)
        suite.save_recording(test, Recording(events, {"truncated": True} if truncated else {}).to_json())
        self.refresh()
        return test

    def delete_test(self, name: str) -> None:
        self._activity.must_not_run(SCRIPT, TESTS)
        self.suite.delete_test(name)
        self._moved(f"{as_test_name(name)}.py", None)
        self.refresh()

    def copy_test(self, name: str, new_name: str) -> str:
        return self._renewed(self.suite.copy_test, name, new_name)

    def rename_test(self, name: str, new_name: str) -> str:
        self._activity.must_not_run(SCRIPT, TESTS)

        def rename(old: str, new: str) -> str:
            test = self.suite.rename_test(old, new)
            self._moved(f"{as_test_name(old)}.py", f"{test}.py")
            return test

        return self._renewed(rename, name, new_name)

    def _moved(self, old: str, new: str | None) -> None:
        for callback in self.on_moved if old != new else ():
            callback(old, new)

    def _renewed(self, change: Callable[[str, str], str], name: str, new_name: str) -> str:
        try:
            test = change(name, new_name)
        except FileExistsError as e:
            raise Exists(str(e)) from e
        self.refresh()
        return test

    def search(self, text: str) -> dict[str, Any]:
        """The lines of all files with this text, whatever its capitals: `found` ({file, line, column, text}), and whether
        there are `more`."""
        found: list[dict[str, Any]] = []
        wanted = re.compile(re.escape(text), re.IGNORECASE)
        for name, content in self._texts() if text else ():
            for number, line in enumerate(content.split("\n"), 1):  # the lines an editor counts
                at = wanted.search(line)
                if at is None:
                    continue
                if len(found) == MAX_FOUND:
                    return {"found": found, "more": True}
                found.append({"file": name, "line": number, "column": at.start(), "text": line[:500]})
        return {"found": found, "more": False}

    def check(self, file: str, text: str, unsaved: Mapping[str, str]) -> list[dict[str, Any]]:
        """What cannot work in this text of a file, see `check_file`. `unsaved` are the texts an editor has of other files:
        they are saved before anything runs."""
        self.suite.file(file)  # it has to be one that the suite could have
        return [asdict(found) for found in check_file(file, text, {**dict(self._texts()), **unsaved})]

    def _texts(self, names_too: bool = True) -> Iterator[tuple[str, str]]:
        """The files that can be read."""
        suite = self.suite
        for name in suite.files():
            if names_too or name != NAMES_FILE:
                try:
                    yield name, suite.read(name)[0]
                except SuiteError:  # it is not text, or just gone
                    continue

    def set_app(self, app: AppConfig) -> None:
        self.suite.set_app(app)
        self.refresh()

    def path_of(self, name: str) -> str:
        """The full path of a file the page named; made-up names in angle brackets are kept."""
        return name if name.startswith("<") else str(self.suite.file(name))

    def display(self, file: str) -> str:
        """The other way round: the name the page knows a file by, or its path when it is not of the suite."""
        suite = self._suite
        if suite is not None and file and os.path.dirname(file) == str(suite.path):
            return os.path.basename(file)
        return file

    # ---- the object map ------------------------------------------------------------------

    def known_names(self) -> dict[str, str]:
        """{canonical query: name} of the open suite; empty without one, or while its `names.py` is broken."""
        suite = self._suite
        if suite is None:
            return {}
        try:
            stat = (suite.path / NAMES_FILE).stat()
        except OSError:
            return {}
        key = (suite.path, stat.st_mtime_ns, stat.st_size)
        with self._lock:
            if self._known[0] != key:
                try:
                    self._known = key, names_file.known(suite.names_text())
                except (NamesError, SuiteError):
                    self._known = key, {}
            return self._known[1]

    def add_names(self, wanted: dict[str, str]) -> names_file.MergeResult:
        """Put the queries ({query: name}) into the object map; the result says which names they have there."""
        suite = self.suite
        before, etag = self._names()
        if problem := next((p for name in wanted.values() if (p := symbol_problem(name))), None):
            raise AppError(problem)  # as a line of names.py it would break every test
        merged = names_file.merge(before, wanted)
        if merged.text != before or etag is None:
            suite.write(NAMES_FILE, merged.text or HEADER, etag)
        return merged

    def _names(self) -> tuple[str, str | None]:
        try:
            return self.suite.read(NAMES_FILE)
        except FileMissing:
            return "", None

    def names(self) -> list[dict[str, Any]]:
        uses: Counter[str] = Counter()
        for _, text in self._texts(names_too=False):
            uses += count_uses(text)
        return [{"symbol": e.symbol, "query": e.query, "line": e.line, "uses": uses[e.symbol]}
                for e in names_file.parse(self._names()[0])]

    def change_name(self, symbol: str, query: str | None = None, new_symbol: str | None = None) -> None:
        """Give an object another query, or another name, also in the files that use it."""
        suite = self.suite
        text, etag = self._names()
        entries = {e.symbol for e in names_file.parse(text)}
        if symbol not in entries:
            raise Missing(f"{symbol} is not in the object map.")
        if query is not None:
            if not _is_query(query):
                raise AppError('This is not a query. A query looks like {"type": "^QPushButton$", "path": "…"}.')
            text = names_file.set_query(text, symbol, query.strip())
        if new_symbol and new_symbol != symbol:
            if problem := symbol_problem(new_symbol, entries):
                raise AppError(problem)
            text = names_file.rename(text, symbol, new_symbol)
            self._rename_everywhere(suite, symbol, new_symbol, text, etag)
        else:
            suite.write(NAMES_FILE, text, etag)
        self.refresh()

    @staticmethod
    def _rename_everywhere(suite: Suite, symbol: str, new_symbol: str, names_text: str, names_etag: str | None) -> None:
        """In all files or in none: first all of them are read, and when one cannot be written, the others are put back."""
        files = [(name, *suite.read(name)) for name in suite.files() if name != NAMES_FILE]
        changed = []
        try:
            for name, before, etag in files:
                after = rename_uses(before, symbol, new_symbol)
                if after != before:
                    changed.append((name, before, suite.write(name, after, etag)))
            suite.write(NAMES_FILE, names_text, names_etag)
        except SuiteError:
            for name, before, etag in changed:
                try:
                    suite.write(name, before, etag)
                except SuiteError:
                    log.exception("%s could not be put back", name)
            raise

    def remove_name(self, symbol: str) -> None:
        text, etag = self._names()
        try:
            text = names_file.remove(text, symbol)
        except KeyError:
            raise Missing(f"{symbol} is not in the object map.") from None
        self.suite.write(NAMES_FILE, text, etag)
        self.refresh()

    def check_names(self) -> dict[str, int]:
        """How many objects of the connected application every query finds now; -1 for a query it refuses."""
        return {symbol: self.count(query) for symbol, query in self.queries().items()}

    def queries(self) -> dict[str, str]:
        """The object map: {name: query}."""
        return {entry.symbol: entry.query for entry in names_file.parse(self._names()[0])}

    def count(self, query: str) -> int:
        """How many objects of the connected application this query finds now; -1 when it is refused."""
        if not _is_query(query):
            return -1
        try:
            return len(self._objects.find(query))
        except grpc.RpcError as e:
            if e.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.CANCELLED, grpc.StatusCode.DEADLINE_EXCEEDED):
                raise
            return -1


def _is_query(text: str) -> bool:
    """Whether it asks for something. The server refuses what is no JSON object, and finds nothing without a condition."""
    try:
        return bool(json.loads(text)) and isinstance(json.loads(text), dict)
    except ValueError:
        return False
