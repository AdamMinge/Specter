"""Start programs as the user would: in the user's environment, not in the one Specter made for itself.

The window changes the environment of its own process (Qt's theme and style, Chromium's flags), and in a packaged
Specter the paths of its own Qt and libraries are in it. An application under test that inherited those would look
different than usual, or load the wrong plugins and not start.
"""
from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

# Where a packaged Specter keeps the environment from before PyInstaller's hooks (client/scripts/exe_environment.py).
STARTED_WITH = "_specter_environment"

_remembered: dict[str, str] | None = None


def user_environment() -> dict[str, str]:
    """What a started program gets: the remembered environment, else this process's own as it is now."""
    return dict(os.environ if _remembered is None else _remembered)


def remember_environment() -> None:
    """From now on what changes in `os.environ` is for this process only. For the window, before it changes anything."""
    global _remembered
    _remembered = _as_the_user_had_it()


def forget_environment() -> None:
    global _remembered
    _remembered = None


def restore_environment() -> None:
    """Give this process the user's environment back. For the processes of a packaged Specter that run test scripts:
    what a script starts by itself must not get Specter's libraries either, and what it sets must count."""
    environment = _as_the_user_had_it()
    forget_environment()
    os.environ.clear()
    os.environ.update(environment)


def apart() -> dict[str, Any]:
    """Options of `subprocess.Popen` for a program that does not get the Ctrl+C meant for Specter. Specter ends what it
    started itself, in the right order: a script whose application was gone first would end with an error."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def start(command: Sequence[str], extra: Mapping[str, str] | None = None, **options: Any) -> subprocess.Popen[bytes]:
    """`subprocess.Popen` in the user's environment, with `extra` added to it."""
    with _without_own_libraries():
        return subprocess.Popen(list(command), env={**user_environment(), **(extra or {})}, **apart(), **options)


def _as_the_user_had_it() -> dict[str, str]:
    if not getattr(sys, "frozen", False):
        return dict(os.environ)
    started_with: Mapping[str, str] = getattr(sys, STARTED_WITH, os.environ)
    environment = {name: value for name, value in started_with.items() if not name.startswith("_PYI_")}
    if os.name != "nt":  # PyInstaller's start program puts its own folder there, and what was there under another name
        environment.pop("LD_LIBRARY_PATH", None)
        if "LD_LIBRARY_PATH_ORIG" in environment:
            environment["LD_LIBRARY_PATH"] = environment.pop("LD_LIBRARY_PATH_ORIG")
    return environment


@contextmanager
def _without_own_libraries() -> Iterator[None]:
    """On Windows a started program also inherits the folder that a packaged program loads its DLLs from."""
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        import ctypes

        kernel = ctypes.windll.kernel32
        kernel.SetDllDirectoryW(None)
        try:
            yield
        finally:
            kernel.SetDllDirectoryW(getattr(sys, "_MEIPASS", None))
    else:
        yield
