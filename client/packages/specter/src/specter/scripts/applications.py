"""Applications that a script starts itself. They end with it."""
from __future__ import annotations

import atexit
import json
import os
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from specter.client.application import StartedApplication
from specter.client.attach import AttachException
from specter.client.program import Program, read_program
from specter.scripts import report
from specter.scripts.errors import ReplayError

# Set by Specter for the scripts it runs, as JSON: the fields of `Program`, and library, host, fake.
APP_ENV = "SPECTER_APP"
LIBRARY_ENV = "SPECTER_VIEWER_SERVER_DLL"

_started: list[StartedApplication] = []
_lock = threading.Lock()


def _of_the_suite() -> dict[str, Any]:
    try:
        found = json.loads(os.environ.get(APP_ENV) or "{}")
    except json.JSONDecodeError:
        return {}
    return found if isinstance(found, dict) else {}


def start(path: str, args: str | Sequence[str] | None, folder: str = "",
          environment: Mapping[str, str] | None = None) -> StartedApplication:
    """Start the application at `path`, or that of the suite; raises ReplayError."""
    suite = _of_the_suite()
    of_the_suite = read_program(Program, suite)[0]
    subprocess, variables = "", dict(environment or {})
    if not path:
        program = of_the_suite
        path, subprocess, variables = program.path, program.subprocess, {**program.environment, **variables}
        args = suite.get("args") or [] if args is None else args
        folder = folder or program.folder
        if not path:
            raise ReplayError("startApplication failed: which application? The suite has none, so give the path of one.")
    beside = Path(report.script_folder(), path)
    if folder:
        folder = str(Path(report.script_folder(), folder).absolute())
    library = suite.get("library") or os.environ.get(LIBRARY_ENV)
    try:
        started = StartedApplication.start(
            str(beside if beside.exists() else path), args or [], library=library, host=str(suite.get("host") or "127.0.0.1"),
            subprocess=subprocess, folder=folder, env=variables, start_timeout=of_the_suite.start_timeout,
            close_timeout=of_the_suite.close_timeout, for_tests=True,
            inject=(lambda pid, library: None) if suite.get("fake") else None)
    except AttachException as e:
        raise ReplayError(f"startApplication failed: {e}") from None
    with _lock:
        if not _started:
            atexit.register(end_started_applications)
        _started.append(started)
    return started


def end(started: StartedApplication, grace_s: float | None = None) -> str:
    """Close one; why it was not a clean end, or ""."""
    with _lock:
        if started not in _started:
            return ""  # it was closed already
        _started.remove(started)
    return started.close(grace_s)


def kill_started_applications() -> None:
    """End them at once, when nobody is left to wait for a good end."""
    with _lock:
        left = list(_started)
        _started.clear()
    for started in left:
        started.kill()


def end_started_applications() -> list[str]:
    """Close what was started and is still there; returns why some of them did not end cleanly. It is called at the end of
    the program, for a script that does not close its connection. Otherwise they end with that: see `Client.closing`."""
    atexit.unregister(end_started_applications)
    with _lock:
        left = list(reversed(_started))
    return [reason for reason in map(end, left) if reason]
