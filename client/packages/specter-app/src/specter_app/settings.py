"""What Specter remembers between runs: `settings.json` in its home folder."""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import IO, Any

from specter.client.hosts import ip_address
from specter.client.program import Program, read_program
from specter.suite.suite import read_settled, write_atomic

log = logging.getLogger(__name__)

MAX_RECENT = 8
HOST, PORT = "127.0.0.1", 5010  # of the server, when nobody says anything else
# Of the file. The first one had no number, and held the server's address also when nobody had chosen it.
FORMAT = 2
# The server as CMake names it: as a release, and as a debug build.
LIBRARY_NAMES = ("specter.dll", "specter-d.dll") if os.name == "nt" else ("libspecter.so", "libspecter-d.so")
# The first name is the right one; the others are how the variable was spelt before.
LIBRARY_ENV = ("SPECTER_VIEWER_SERVER_DLL", "SPECTER_VIEVER_SERVER_DLL")


def home_folder() -> Path:
    return Path(os.environ.get("SPECTER_HOME") or Path.home() / ".specter")


@dataclass
class Settings:
    library: str = ""  # of the server; empty: from the environment, or found beside the program
    host: str = field(default_factory=lambda: _host(os.environ.get("SPECTER_VIEWER_SERVER_HOST")))
    port: int = field(default_factory=lambda: _port(os.environ.get("SPECTER_VIEWER_SERVER_PORT")))
    recent_apps: list[dict[str, Any]] = field(default_factory=list)  # as `Program`
    reached: str = ""  # host:port that was connected to last by its address
    recent_suites: list[str] = field(default_factory=list)
    suite: str = ""  # opened again at the next start
    assistants: bool = False  # AI assistants may work in the window (see `specter_app.mcp`)
    page: dict[str, Any] = field(default_factory=dict)  # how the page looks: its theme, the sizes of its panes, …


def _programs(recent: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Also those that an older Specter has written, which knew less about an application."""
    return [asdict(read_program(Program, app)[0]) for app in recent]


def _host(text: str | None) -> str:
    try:
        return ip_address(text or "")
    except ValueError:
        return HOST


def _port(text: str | None) -> int:
    try:
        value = int(text or "")
    except ValueError:
        return PORT
    return value if 0 < value <= 65535 else PORT


def find_library() -> str:
    """The server library that belongs to this Specter, wherever it runs from."""
    if getattr(sys, "frozen", False):
        return library_of_program(Path(sys.executable))
    return library_of_repository(Path(__file__).resolve().parents[5])


def library_of_program(program: Path) -> str:
    """Beside the packaged program, or in the `bin` (on Linux `lib`) folder of the build it was deployed to."""
    for folder in program.parents[:5]:
        for place in (folder, folder / "bin", folder / "lib"):
            for name in LIBRARY_NAMES:
                if (place / name).is_file():
                    return str(place / name)
    return ""


def library_of_repository(root: Path) -> str:
    """The newest one that was built with the presets of the repository."""
    if not (root / "CMakePresets.json").is_file():  # Specter was installed as a package
        return ""
    built = [file for name in LIBRARY_NAMES for place in ("bin", "lib")
             for file in root.glob(f"build/*/output/*/{place}/{name}")]
    return str(max(built, key=lambda file: file.stat().st_mtime)) if built else ""


def lock(file: IO[bytes], wait: bool = True) -> bool:
    """Take this file for one Specter, until it is closed or the process ends, however that ends. False when another one has it."""
    try:
        if sys.platform == "win32":
            import msvcrt

            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(file, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, PermissionError):  # the second is how Windows says it
        return False
    except OSError:  # a file system without locks: it is used as if there were nobody else
        pass
    return True


@contextmanager
def _alone(path: Path) -> Iterator[None]:
    """Only one Specter at a time is in here."""
    with open(path, "ab") as file:
        lock(file)  # on Windows it gives up after 10 seconds: better written than lost
        yield


class SettingsStore:
    """The settings in use, and the file they are kept in. Several Specters share the file: what is written is only what
    was changed here, put into what the file says by now."""

    def __init__(self, home: Path, saves: bool = True):
        """Without `saves`, changes are for this process alone: it only uses the settings of the user's Specter."""
        self.path = home / "settings.json"
        self._saves = saves
        self._lock = threading.Lock()
        try:
            self.value = self._usable(self._read())
        except (OSError, ValueError) as e:
            log.warning("%s cannot be used: %s", self.path, e)
            self.value = self._usable({})

    def _read(self) -> dict[str, Any]:
        """Raises OSError when there is a file that cannot be read now, and ValueError when it has no settings in it."""
        try:
            data = json.loads(read_settled(self.path).decode("utf-8-sig"))  # some editors put a mark at the beginning
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict):
            raise ValueError("these are no settings")
        if "format" not in data:
            data = {name: value for name, value in data.items() if (name, value) not in (("host", HOST), ("port", PORT))}
        return data

    @staticmethod
    def _usable(data: dict[str, Any]) -> Settings:
        defaults = Settings()
        settings = Settings(**{f.name: data[f.name] for f in fields(Settings)
                               if type(data.get(f.name)) is type(getattr(defaults, f.name))})
        settings.host = _host(settings.host)
        return settings

    def _change(self, change: Callable[[Settings], dict[str, Any]]) -> None:
        """`change` gets what the file says now, and answers with what is to be different."""
        if not self._saves:
            with self._lock:
                for name, value in change(self.value).items():
                    setattr(self.value, name, value)
            return
        self.path.parent.mkdir(0o700, parents=True, exist_ok=True)
        with self._lock, _alone(self.path.with_suffix(".lock")):
            try:
                data = self._read()
            except ValueError:  # a person has written in it: it is put aside, not lost
                data = {}
                os.replace(self.path, self.path.with_name(self.path.name + ".broken"))
                log.warning("%s could not be used, and is settings.json.broken now", self.path)
            changes = change(self._usable(data))
            data.update(changes, format=FORMAT)
            write_atomic(self.path, json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"),
                         private=True)  # the arguments of an application may have a password in them
            for name, value in changes.items():
                setattr(self.value, name, value)

    def update(self, **changes: Any) -> None:
        self._change(lambda saved: changes)

    def save(self, **chosen: Any) -> None:
        """What the user saved in the dialog, which shows everything: only what is different was chosen. The rest goes on
        coming from the environment."""
        if changes := {name: value for name, value in chosen.items() if value != getattr(self.value, name)}:
            self.update(**changes)

    def keep(self, values: dict[str, Any]) -> None:
        """How the page looks."""
        self._change(lambda saved: {"page": {**saved.page, **values}})

    def remember_app(self, program: Program) -> None:
        app = asdict(program)
        self._change(lambda saved: {"recent_apps": [app, *(a for a in _programs(saved.recent_apps) if a != app)][:MAX_RECENT]})

    def remember_suite(self, path: str) -> None:
        self._change(lambda saved: {"suite": path, "recent_suites": [
            path, *(s for s in saved.recent_suites if s != path)][:MAX_RECENT]})

    def library(self) -> tuple[str, str]:
        """(path, where it comes from: "settings", "environment", "found" or "")."""
        if self.value.library:
            return self.value.library, "settings"
        for name in LIBRARY_ENV:
            if os.environ.get(name):
                return os.environ[name], "environment"
        found = find_library()
        return found, "found" if found else ""

    def describe(self) -> dict[str, Any]:
        library, source = self.library()
        shown = {name: value for name, value in asdict(self.value).items() if name != "page"}
        shown["recent_apps"] = _programs(self.value.recent_apps)
        return {**shown, "library_used": library, "library_source": source,
                "library_exists": bool(library) and Path(library).is_file()}
