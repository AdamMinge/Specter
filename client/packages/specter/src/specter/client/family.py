"""The processes an application has started, also those that are left when it has ended itself."""
from __future__ import annotations

import os
import sys
from typing import Any

import psutil


class Family:
    """The application that `programs.start` has just started, and everything below it.

    Windows keeps them together in a job. Elsewhere the application has a session of its own (`programs.apart`), and what it
    starts is in it too; a helper that has made a session for itself is meant to stay.
    """

    def __init__(self, pid: int):
        self._pid, self._job = pid, _job_of(pid) if sys.platform == "win32" else None

    def left(self, ended: bool) -> list[psutil.Process]:
        """Those that are still there; on Windows nobody is named, see `end`. `ended`: the application itself is gone, so the
        system may have given its number to another process."""
        if sys.platform == "win32":
            return []
        found = []
        for pid in psutil.pids():
            try:
                if os.getsid(pid) == self._pid:
                    if pid == self._pid and ended:
                        return []
                    found.append(psutil.Process(pid))
            except (OSError, psutil.Error):
                continue
        return found

    def end(self, ended: bool) -> None:
        """End them all at once. `ended`: see `left`."""
        if self._job is not None:
            self._job.end()
        for process in self.left(ended):
            try:
                process.kill()
            except psutil.Error:
                pass


def _job_of(pid: int) -> Any:
    from specter.client.windows_job import Job

    return Job.around(pid)
