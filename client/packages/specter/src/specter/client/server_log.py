"""What the server inside an application wrote into its log, to say why nobody can connect to it."""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

import psutil

from specter.client.ports import HOST_ENV, PORT_ENV

_PROBLEM = re.compile(r"^\S+ \S+ \[(?:WARN|ERROR) *\] \[[^\]]*\] \[[^\]]*\] (.+)$")
_END = 64_000  # bytes of the log that are looked at
_MOST = 3


def why_no_server(pid: int) -> str:
    """Why the server in this process does not answer, in words for the user, from what it wrote itself if it did."""
    file = _log_of(pid)
    if file is None:
        return (f"It may not have been loaded, or the application has no QApplication. The server listens on the {HOST_ENV} and "
                f"{PORT_ENV} of the application's environment.")
    problems = [match[1] for line in _last_lines(file) if (match := _PROBLEM.match(line))]
    said = f"The server says: {' '.join(problems[-_MOST:])}" if problems else \
        "The server was loaded and has not started: the application may be busy, or it has not created its QApplication yet."
    return f"{said} Its log: {file}"


def _log_of(pid: int) -> Path | None:
    """The file the server of this process writes to, see `specter::log::configFromEnvironment`; None when there is none."""
    try:
        process = psutil.Process(pid)
        environment, since = process.environ(), process.create_time()
    except (psutil.Error, OSError):
        environment, since = dict(os.environ), 0.0
    folder = environment.get("SPECTER_LOG_DIR") or (environment.get("TMPDIR") if os.name != "nt" else "") or tempfile.gettempdir()
    file = Path(environment.get("SPECTER_LOG_FILE") or Path(folder, f"specter-{pid}.log"))
    try:
        return file if file.stat().st_mtime >= since - 1 else None  # an older one is of another process with this number
    except OSError:
        return None


def _last_lines(file: Path) -> list[str]:
    try:
        with file.open("rb") as stream:
            stream.seek(max(0, file.stat().st_size - _END))
            return stream.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []
