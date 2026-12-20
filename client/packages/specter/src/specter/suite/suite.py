"""A suite: a folder with tests (`test_*.py`), their object map (`names.py`), settings (`suite.json`) and results."""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, fields
from difflib import get_close_matches
from pathlib import Path
from typing import Any

from specter.client.program import Program, beside, read_program

NAMES_FILE = "names.py"
CONFIG_FILE = "suite.json"
HOOKS_FILE = "hooks.py"  # what runs before and after the tests; see `specter.scripts.run`
RESULTS_FOLDER = "results"
PICTURES_FOLDER = "pictures"  # what `checkPicture` compares with
NEW_TEST = '''from specter import ScriptModule
import names


def main(m: ScriptModule):
    m.log("Nothing is tested yet")


if __name__ == "__main__":
    from specter import run

    run(main)
'''
_FILE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\.py")
_DATA = re.compile(r"\w[\w -]*\.(csv|tsv|json|txt)")  # what a test reads with `m.dataset`, or by itself
_TEST = re.compile(r"[A-Za-z0-9_]+")
_PICTURE = re.compile(r'[^\\/:*?"<>|\x00-\x1f]+')  # as `checkPicture` takes it, see `specter.scripts.pictures.path_of`
# On Windows a file that another program has open cannot be replaced: an editor, a virus scanner, or Specter itself
# while it reads the results. They let go of it soon. And one that is being replaced cannot be opened.
_REPLACE_TRIES, _REPLACE_WAIT_S = 20, 0.05


# What these of `app` in `suite.json` have to be; the others are texts.
_KINDS = {"environment": "names with their values as texts", "restart": "true or false",
          "start_timeout": "a number of seconds", "close_timeout": "a number of seconds"}


class SuiteError(Exception):
    """Something about the suite's files, in words for the user."""


class FileMissing(SuiteError):
    pass


class FileChanged(SuiteError):
    """The file on the disk is not the one that was read."""


@dataclass
class AppConfig(Program):
    """The application the tests are for. Its paths may start at the suite's folder, see `Suite.program`."""

    restart: bool = True  # a fresh application for every test


@dataclass
class RunSettings:
    """How the tests are run, at the top level of `suite.json`. What is missing or wrong there has its default."""

    timeout: float = 600  # seconds one test may take; 0: as long as it likes
    retries: int = 0  # how often a test that failed is run again
    keep_runs: int = 50  # older results are deleted when a new run begins; 0: none are


@dataclass
class TestInfo:
    """What a test's file says about itself: `TAGS = ["smoke"]` and `SKIP = "why"`, read without running it."""

    __test__ = False  # not a test of pytest

    tags: list[str] = field(default_factory=list)
    skip: str | None = None  # why it is not to run ("": it does not say why), or None
    problems: list[str] = field(default_factory=list)  # what is there and could not be read
    readable: bool = True  # else nothing is known of it: it is no Python, or no UTF-8


def as_test_name(name: str) -> str:
    """`login`, `test_login` and `test_login.py` all mean the test `test_login`."""
    stem = name.strip().removesuffix(".py")
    stem = stem if stem.startswith("test_") else f"test_{stem}"
    if not _TEST.fullmatch(stem) or stem == "test_":
        raise SuiteError("A test's name may only have letters (a-z), digits and underscores.")
    return stem


def etag_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def write_atomic(path: Path, data: bytes, private: bool = False) -> None:
    """Replace the file in one step: a crash leaves the old one or the new one, never half of it. `private`: only the user
    can read it."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
        if not private:  # else it stays as `mkstemp` has made it
            os.chmod(temporary, path.stat().st_mode & 0o777 if path.exists() else 0o644)
        _patiently(lambda: os.replace(temporary, path))
    except BaseException:
        os.chmod(temporary, 0o600)  # Windows does not delete a file that is for reading only, as the one to replace may be
        Path(temporary).unlink(missing_ok=True)
        raise


def read_settled(path: Path) -> bytes:
    """What is in a file that `write_atomic` may replace right now, in another process."""
    return _patiently(path.read_bytes)


def _patiently[T](act: Callable[[], T]) -> T:
    for _ in range(_REPLACE_TRIES - 1):
        try:
            return act()
        except PermissionError:
            time.sleep(_REPLACE_WAIT_S)
    return act()


class Suite:
    def __init__(self, path: str | Path):
        given = Path(os.path.expanduser(path))
        try:
            self.path = given.resolve()
            there = self.path.is_dir()
        except (OSError, RuntimeError, ValueError) as e:  # no right to look there, links in a circle, no possible name
            raise SuiteError(f"The folder {given} cannot be opened: {getattr(e, 'strerror', None) or e}.") from e
        if not there:
            raise SuiteError(f"There is no folder {self.path}.")
        self._writing = threading.Lock()

    @classmethod
    def create(cls, path: str | Path) -> Suite:
        """A suite in a new folder, or in one that is there (its files stay)."""
        folder = Path(os.path.expanduser(path))
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except (OSError, ValueError) as e:
            raise SuiteError(f"{folder} cannot be made: {getattr(e, 'strerror', None) or e}") from e
        suite = cls(folder)
        if not (suite.path / CONFIG_FILE).exists():
            suite.set_app(AppConfig())
        return suite

    @property
    def name(self) -> str:
        return self.path.name

    def tests(self) -> list[str]:
        return sorted(p.stem for p in self.path.glob("test_*.py") if p.is_file() and _FILE.fullmatch(p.name))

    def info(self, test: str) -> TestInfo:
        """The tags of a test and whether it is to be skipped. A test that is no Python says so when it runs."""
        try:
            tree = ast.parse(self.read(f"{as_test_name(test)}.py")[0])
        except (SyntaxError, ValueError, RecursionError, MemoryError, SuiteError):
            return TestInfo(readable=False)
        info = TestInfo()
        for statement in tree.body:
            if isinstance(statement, ast.Assign):
                names = [target.id for target in statement.targets if isinstance(target, ast.Name)]
            elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
                names = [statement.target.id]
            else:
                continue
            if "TAGS" in names:
                read_tags(info, statement.value)
            if "SKIP" in names:
                read_skip(info, statement.value)
        info.problems += [problem for _, problem in set_while_running(tree)]
        return info

    def select(self, tags: Sequence[str], tests: Sequence[str] | None = None) -> list[str]:
        """The tests (of these, or of all) with any of the tags, and with none of those written as `~tag`. A test whose tags
        cannot be read is always one of them: it fails, where it would be missing without a word."""
        wanted, unwanted = {t for t in tags if not t.startswith("~")}, {t[1:] for t in tags if t.startswith("~")}
        found = []
        for test in self.tests() if tests is None else tests:
            info = self.info(test) if tags else TestInfo()
            has = set(info.tags)
            if not info.readable or (not wanted or has & wanted) and not has & unwanted:
                found.append(test)
        if tags and not found:
            raise SuiteError(f"No test has the tag {' or '.join(sorted(wanted))}." if wanted and not unwanted
                             else f"No test is left with the tags {', '.join(tags)}.")
        return found

    def files(self) -> list[str]:
        """Every Python file of the folder, the object map first, then the tests, then helper modules."""
        names = [p.name for p in self.path.glob("*.py") if p.is_file() and _FILE.fullmatch(p.name)]
        return sorted(names, key=lambda n: (n != NAMES_FILE, not n.startswith("test_"), n))

    def data_files(self) -> list[str]:
        """The files beside the tests with what they work with."""
        return sorted(p.name for p in self.path.iterdir() if _DATA.fullmatch(p.name) and p.name != CONFIG_FILE and p.is_file())

    def file(self, name: str) -> Path:
        """The path of one of the suite's Python or data files. Only plain names: never a way out of the folder."""
        if not _FILE.fullmatch(name) and not _DATA.fullmatch(name) or name == CONFIG_FILE:
            raise SuiteError(f"{name!r} is not the name of a file of the suite.")
        path = self.path / name
        if path.is_symlink() and path.resolve().parent != self.path:
            raise SuiteError(f"{name} is a link to a file outside of the suite.")
        return path

    def read(self, name: str) -> tuple[str, str]:
        """The text (with `\\n` line ends) and its etag, to give to `write`."""
        path = self.file(name)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            raise FileMissing(f"{name} is not in the suite.") from None
        except OSError as e:
            raise SuiteError(f"{name} cannot be read: {e.strerror}") from e
        try:
            return data.decode("utf-8-sig").replace("\r\n", "\n"), etag_of(data)
        except UnicodeDecodeError:
            raise SuiteError(f"{name} is not UTF-8 text.") from None

    def write(self, name: str, text: str, etag: str | None = None) -> str:
        """Write the file and return its new etag. With `etag`, only when the file is still the one that was read.

        A file with Windows line ends keeps them.
        """
        path = self.file(name)
        with self._writing:  # of two who have read the same, only one is the first
            before = path.read_bytes() if path.is_file() else None
            if etag is not None and (before is None or etag_of(before) != etag):
                raise FileChanged(f"{name} was {'deleted' if before is None else 'changed'} outside of this editor.")
            text = text.replace("\r\n", "\n")
            if before is not None and b"\r\n" in before:
                text = text.replace("\n", "\r\n")
            data = text.encode("utf-8")
            if data != before:
                self._write(path, data)
        return etag_of(data)

    def names_text(self) -> str:
        """The object map's text; empty when there is none yet."""
        return self.read(NAMES_FILE)[0] if (self.path / NAMES_FILE).is_file() else ""

    def add_test(self, name: str, text: str = NEW_TEST, overwrite: bool = False) -> str:
        test = as_test_name(name)
        if not overwrite and self.file(f"{test}.py").exists():
            raise FileExistsError(f"{test} is already in the suite.")
        if not (self.path / NAMES_FILE).exists():
            from specter.record.names_file import HEADER
            self.write(NAMES_FILE, HEADER)
        self.write(f"{test}.py", text)
        return test

    def delete_test(self, name: str) -> None:
        test = as_test_name(name)
        path = self.file(f"{test}.py")
        if not path.is_file():
            raise FileMissing(f"{test} is not in the suite.")
        path.unlink()
        self.recording_file(test).unlink(missing_ok=True)

    def copy_test(self, name: str, new_name: str) -> str:
        """The new test's name. Its recording, if it has one, is copied with it."""
        test, new = as_test_name(name), as_test_name(new_name)
        text, _ = self.read(f"{test}.py")
        self.add_test(new, text)
        try:
            self._write(self.recording_file(new), self.recording_file(test).read_bytes())
        except OSError:  # it was written by hand
            pass
        return new

    def rename_test(self, name: str, new_name: str) -> str:
        """The test's new name. Earlier results keep the old one."""
        test, new = as_test_name(name), as_test_name(new_name)
        if test == new:
            return test
        path = self.file(f"{test}.py")
        if not path.is_file():
            raise FileMissing(f"{test} is not in the suite.")
        there = self.file(f"{new}.py")
        if there.exists() and not (path.samefile(there)):  # other capitals only, where files are the same with both
            raise FileExistsError(f"{new} is already in the suite.")
        try:
            path.rename(there)
            if self.recording_file(test).is_file():
                self.recording_file(test).replace(self.recording_file(new))
        except OSError as e:
            raise SuiteError(f"{test} cannot be renamed: {e.strerror}") from e
        return new

    def recording_file(self, test: str) -> Path:
        return self.path / f"{as_test_name(test).removeprefix('test_')}.recording.json"

    def save_recording(self, test: str, recording_json: str) -> None:
        self._write(self.recording_file(test), recording_json.encode("utf-8"))

    def _config(self) -> dict[str, Any]:
        """What is in `suite.json`; raises SuiteError when that cannot be read."""
        path = self.path / CONFIG_FILE
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return {}
        except OSError as e:
            raise SuiteError(f"{CONFIG_FILE} cannot be read: {e.strerror}") from e
        except ValueError as e:  # also text that is not UTF-8
            raise SuiteError(f"{CONFIG_FILE} is not valid JSON: {e}") from e
        if not isinstance(data, dict):
            raise SuiteError(f"{CONFIG_FILE} is not the settings of a suite.")
        return data

    def config_problem(self) -> str:
        """Why the suite's settings do not count, or why a file that looks like a test is none; or ""."""
        odd = [f"{p.name} is not run: a test's file name may only have letters (a-z), digits and underscores."
               for p in sorted(self.path.glob("test_*.py")) if p.is_file() and not _FILE.fullmatch(p.name)]
        odd += [f"{p.name} is not run: the file name of a test begins with test_."
                for p in sorted(self.path.glob("*_test.py")) if p.is_file() and not p.name.startswith("test_")]
        if below := sorted(p.relative_to(self.path).as_posix() for p in self.path.glob("[!._]*/test_*.py") if p.is_file()):
            odd.append(f"{below[0]}{f' and {len(below) - 1} more' if len(below) > 1 else ''}: tests in a folder of the suite are "
                       "not run. Make that folder a suite of its own, or give the tests tags.")
        try:
            data = self._config()
        except SuiteError as e:
            return " ".join([str(e), *odd])
        wrong = [f"{name} in {CONFIG_FILE} has to be {'a number' if name == 'timeout' else 'a whole number'}, 0 or more."
                 for name in _known_settings(data)[1]]
        usual = {f.name for f in fields(RunSettings)}
        wrong += [f"{name} in {CONFIG_FILE} means nothing. Is {near[0]} meant?" for name in data
                  if name not in usual and (near := get_close_matches(name, usual, 1, 0.65))]
        wrong += [f"{name} of app in {CONFIG_FILE} has to be {_KINDS.get(name, 'a text')}."
                  for name in read_program(AppConfig, data.get("app", {}))[1]]
        return " ".join(wrong + odd)

    def settings(self) -> RunSettings:
        """How long a test may take, how often it is tried, how many runs are kept."""
        try:
            return RunSettings(**_known_settings(self._config())[0])
        except SuiteError:  # see `config_problem`
            return RunSettings()

    def set_settings(self, settings: RunSettings) -> None:
        self._set_config(asdict(settings))

    def app(self) -> AppConfig:
        try:
            return read_program(AppConfig, self._config().get("app", {}))[0]
        except SuiteError:  # see `config_problem`
            return AppConfig()

    def program(self) -> AppConfig:
        """`app` with whole paths; `path` is "" when the suite names none."""
        return beside(self.app(), self.path)

    def set_app(self, app: AppConfig) -> None:
        self._set_config({"app": asdict(app)})

    def _set_config(self, changes: dict[str, Any]) -> None:
        data = {**self._config(), **changes}  # a file that cannot be read is not overwritten
        self._write(self.path / CONFIG_FILE, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    def app_path(self) -> str:
        """Where the application is, or "" when the suite does not say."""
        return self.program().path

    def picture_file(self, name: str) -> Path:
        """Where the picture is that `checkPicture(query, name)` compares with (it may not be there yet)."""
        name = name.removesuffix(".png")
        if not _PICTURE.fullmatch(name) or name.startswith(".") or name != name.strip():
            raise SuiteError(f"{name!r} cannot be the name of a picture: use letters, digits, spaces, - and _.")
        return self.path / PICTURES_FOLDER / f"{name}.png"

    def save_picture(self, name: str, data: bytes) -> Path:
        """Make this the picture to compare with, for example the one that a failed check found."""
        path = self.picture_file(name)
        try:
            path.parent.mkdir(exist_ok=True)
        except OSError as e:
            raise SuiteError(f"{PICTURES_FOLDER} cannot be made: {e.strerror}") from e
        self._write(path, data)
        return path

    @staticmethod
    def _write(path: Path, data: bytes) -> None:
        try:
            write_atomic(path, data)
        except OSError as e:
            raise SuiteError(f"{path.name} cannot be written: {e.strerror}") from e


def _known_settings(data: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The settings of a run in `suite.json` that can be used, and the names of those that cannot."""
    good: dict[str, Any] = {}
    wrong = []
    for f in fields(RunSettings):
        value = data.get(f.name)
        kinds = (int, float) if f.name == "timeout" else int
        if isinstance(value, kinds) and not isinstance(value, bool) and 0 <= value < float("inf"):
            good[f.name] = value
        elif f.name in data:
            wrong.append(f.name)
    return good, wrong


def set_while_running(tree: ast.Module) -> list[tuple[ast.stmt, str]]:
    """Where a file sets `TAGS` or `SKIP` in a way that only running it tells, in an `if` for example, and what to say."""
    found: list[tuple[ast.stmt, str]] = []
    waiting: list[ast.stmt] = list(tree.body)
    while waiting:
        statement = waiting.pop(0)
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        waiting += [below for below in ast.iter_child_nodes(statement) if isinstance(below, ast.stmt)]
        targets = statement.targets if isinstance(statement, ast.Assign) else \
            [statement.target] if isinstance(statement, (ast.AugAssign, ast.AnnAssign)) else []
        plain = statement in tree.body and not isinstance(statement, ast.AugAssign)
        for name in (t.id for t in targets if isinstance(t, ast.Name) and t.id in ("TAGS", "SKIP") and not plain):
            instead = "" if name == "TAGS" else ', or call m.skip("why") in the test'
            found.append((statement, f"{name} does not count here: the file is read and not run before its test. "
                                     f"Write it at the top of the file{instead}."))
    return found


def read_tags(info: TestInfo, value: ast.expr | None) -> None:
    tags = _literal(value)
    tags = [tags] if isinstance(tags, str) else tags
    if isinstance(tags, (list, tuple, set)) and all(isinstance(tag, str) for tag in tags):
        info.tags = sorted(tags) if isinstance(tags, set) else list(dict.fromkeys(tags))
    else:
        info.problems.append('TAGS was not read: it has to be a list of plain texts, such as ["smoke"].')


def read_skip(info: TestInfo, value: ast.expr | None) -> None:
    skip = _literal(value)
    if isinstance(skip, str):
        info.skip = skip.strip() or None
    elif skip is True:
        info.skip = ""
    elif skip in (False, None):
        info.skip = None
    else:
        info.problems.append('SKIP was not read: it has to be a plain text that says why, such as "needs a printer".')


def _literal(value: ast.expr | None) -> Any:
    """The value of a constant in a file; `...` when it has to be worked out."""
    try:
        return None if value is None else ast.literal_eval(value)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return ...
