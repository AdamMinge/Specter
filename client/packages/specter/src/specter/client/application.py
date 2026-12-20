"""An application that Specter started, with everything that belongs to it: launcher, process, port, output and end."""
from __future__ import annotations

import logging
import os
import re
import shlex
import subprocess as programs_of_python
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import IO, Any

import grpc
import psutil
from google.protobuf.empty_pb2 import Empty

from specter.client.attach import START_TIMEOUT, AttachException, Injector, start_and_attach
from specter.client.client import Client
from specter.client.family import Family
from specter.client.hosts import Host, host_text
from specter.client.ports import claim_port
from specter.client.process import ProcessMonitor, is_crash
from specter.client.program import Program
from specter.proto.specter_pb2_grpc import ApplicationServiceStub

log = logging.getLogger(__name__)

# How long an application may take to end after it was asked to, when nobody says how long.
CLOSE_GRACE_S = float(Program.close_timeout)
# How long a launcher may take to end by itself once its application is gone; one that stays is ended then.
LAUNCHER_GRACE_S = 0.3
# A killed process is gone at once, except while the system finishes something for it.
KILL_WAIT_S = 2.0
# How long the system may take to write down the memory of a crashed application; until then the process is there.
CRASH_WAIT_S = 10.0
WHILE_CLOSING = " It happened while it was closing."
_POLL_S = 0.02


class StartedApplication:
    """The one owner of an application that was started for Specter. Made by `start`; may be used by several threads."""

    def __init__(self, client: Client, launcher: programs_of_python.Popen[bytes], host: str, port: int, output: Path | None,
                 close_timeout: float = CLOSE_GRACE_S, family: Family | None = None):
        """`family`: to be ended with it."""
        monitor = client.process()
        assert monitor is not None  # `attach_to_existing_process` watches it
        self.client = client
        self.host, self.port = host, port
        self.output = output  # what it prints is written there; None: nowhere, also when the file could not be made
        self.pid = monitor.pid
        self.name = monitor.name or "The application"
        self.launcher_pid = launcher.pid  # the same as `pid` without a launcher
        self._launcher, self._close_timeout = launcher, close_timeout
        self._family = family
        self._monitor: ProcessMonitor = monitor
        # These very processes, not later ones that got their numbers.
        self._processes = [p for p in map(_process, dict.fromkeys((launcher.pid, monitor.pid))) if p is not None]
        self._closing = threading.Lock()
        self._killed = False

    @classmethod
    def of(cls, program: Program, *, library: str | None, host: Host = "127.0.0.1", port: int = 0,
           inject: Injector | None = None, output: Path | None = None,
           on_started: Callable[[int], object] | None = None, for_tests: bool = False) -> StartedApplication:
        """`start`, with everything that a suite or the settings say about the application."""
        return cls.start(program.path, program.args, library=library, host=host, port=port, subprocess=program.subprocess,
                         inject=inject, output=output, on_started=on_started, env=program.environment, folder=program.folder,
                         start_timeout=program.start_timeout, close_timeout=program.close_timeout, for_tests=for_tests)

    @classmethod
    def start(cls, path: str, args: str | Sequence[str] = (), *, library: str | None, host: Host = "127.0.0.1",
              port: int = 0, subprocess: str = "", inject: Injector | None = None, output: Path | None = None,
              on_started: Callable[[int], object] | None = None,
              env: Mapping[str, str] | None = None, folder: str = "", start_timeout: float = START_TIMEOUT,
              close_timeout: float = CLOSE_GRACE_S, for_tests: bool = False) -> StartedApplication:
        """Start an application with the Specter server in it, and connect to it. Raises AttachException.

        `args`: a list, or one text as on a command line. `port`: the one to use when it is free (0: any).
        `subprocess`: the name of the process to attach to, when `path` is a launcher that starts the real application.
        `env`: variables it gets beside the user's own, with `${NAME}` for one of those. `folder`: where it runs ("": where
        it is). `start_timeout`: how long it may take until it can be tested. `close_timeout`: how long `close` waits for its end.
        `for_tests`: nothing that it has started is left when it ends, and it ends with this process where the system does that
        (Windows). Without it what the user has opened from it, such as a browser, stays.
        `output`: a file for what the application prints. `on_started` gets the process id of `path` as soon as it runs;
        when it raises, the application is ended again, and so it is when somebody ends that process.
        `inject` replaces the injection of `library` (the fake application needs none).
        """
        arguments = split_arguments(args) if isinstance(args, str) else list(args)
        address = host_text(host)
        try:
            claim = claim_port(address, port)
        except OSError as e:
            raise AttachException(f"The server cannot listen on {address}: {e.strerror or e}.") from e
        file = _opened(output)
        family: Family | None = None

        def begun(pid: int) -> None:
            nonlocal family
            family = Family(pid) if for_tests else None  # at once, before it has started anything
            if on_started is not None:
                on_started(pid)

        try:
            with claim:
                launcher, client = start_and_attach(address, claim.port, path, library, subprocess.strip() or None,
                                                    args=arguments, env=env, folder=folder, inject=inject,
                                                    on_started=begun, output=file, timeout=start_timeout)
        except BaseException:
            if family is not None:
                family.end(ended=False)
            raise
        finally:
            if file is not None:
                file.close()  # the application has its own
        return cls(client, launcher, address, claim.port, None if file is None else output, close_timeout, family)

    # ---- while it runs --------------------------------------------------------

    def alive(self) -> bool:
        return not self._monitor.poll()[0]

    def exit_reason(self) -> str:
        """How it ended, in words for the user; "" while it runs."""
        exited, code = self._monitor.poll()
        return self._monitor.describe_exit(code) if exited else ""

    def wait_if_crashing(self, timeout_s: float = CRASH_WAIT_S) -> None:
        """Wait for the end of an application that has crashed and is only there because its memory is being written down.

        Linux tells of that; on another system, and for an application that is well, this returns at once.
        """
        until = time.monotonic() + timeout_s
        while dumps_core(self.pid) and self.alive() and time.monotonic() < until:
            time.sleep(_POLL_S)

    def crashed(self) -> bool:
        """Whether it ended with a crash: not by itself, and not because somebody ended it."""
        return is_crash(self._monitor.poll()[1])

    # ---- its end ----------------------------------------------------------------

    def close(self, grace_s: float | None = None) -> str:
        """Ask it to quit, and end whatever is left of it and of its launcher after `grace_s` seconds (None: as many as were
        said when it was started).

        Returns why it was not a clean end, or "". Not its fault, and so "": a server that does not know `Quit`, and a
        `kill` by another thread meanwhile. After this the client is closed.
        """
        grace_s = self._close_timeout if grace_s is None else grace_s
        with self._closing:
            try:
                return self._ask_to_end(time.monotonic() + grace_s, grace_s) if self._processes else ""
            finally:
                self.kill()

    def _ask_to_end(self, deadline: float, grace_s: float) -> str:
        self.wait_if_crashing(grace_s)
        if not self.alive():
            return "" if self._killed else self._unclean("")
        asked, why = self._quit(grace_s)
        if not asked and why is None:
            return ""
        # Also when the question failed: the application may have been faster with ending than with its answer.
        self.wait_if_crashing(max(0.0, deadline - time.monotonic()))
        until = deadline if asked else min(deadline, time.monotonic() + LAUNCHER_GRACE_S)
        while self.alive() and time.monotonic() < until:
            time.sleep(_POLL_S)
        if self._killed:
            return ""
        if not self.alive():
            self._let_launcher_end(deadline)
            return self._unclean(WHILE_CLOSING if asked else "")  # without an answer it was gone before
        if not asked:
            return f"{self._monitor.describe()} did not end when it was asked to ({why}), so Specter ended it."
        return (f"{self._monitor.describe()} was asked to quit and still ran after {grace_s:g} seconds, so Specter ended it. "
                "It may have asked something, such as whether to save.")

    def _quit(self, timeout: float) -> tuple[bool, str | None]:
        """Whether the application was asked, else why not; (False, None) when its server does not know the question."""
        if self.client._channel is None:  # it was closed already
            return False, None
        try:
            stub_of(self.client).Quit(Empty(), timeout=max(timeout, 0.05), metadata=self.client.metadata())
            return True, ""
        except grpc.RpcError as e:
            code = e.code() if hasattr(e, "code") else None
            if code is grpc.StatusCode.UNIMPLEMENTED:
                return False, None
            if code is grpc.StatusCode.DEADLINE_EXCEEDED:
                return False, f"no answer within {timeout:g} seconds"
            return False, "the connection was lost"
        except Exception as e:  # a channel that was closed meanwhile raises a plain ValueError
            return False, f"{type(e).__name__}: {e}"

    def _unclean(self, when: str) -> str:
        """The end of the application in words when something was wrong with it. An unknown exit code says nothing."""
        _, code = self._monitor.poll()
        return "" if code in (0, None) else self._monitor.describe_exit(code) + when

    def _let_launcher_end(self, deadline: float) -> None:
        if self.launcher_pid == self.pid:
            return
        until = min(deadline, time.monotonic() + LAUNCHER_GRACE_S)
        while any(map(_runs, self._processes)) and time.monotonic() < until:
            time.sleep(_POLL_S)

    def kill(self) -> None:
        """End the application, its launcher and what they started, at once, and close the client."""
        if self.alive():
            self._killed = True
        _end(self._processes)
        self._monitor.poll()  # keeps the exit code, before something else asks the system for it
        # A process with threads counts as ended a moment before the system gives back its number.
        try:
            self._launcher.wait(KILL_WAIT_S)
            ended = True
        except programs_of_python.TimeoutExpired:
            ended = False
        if self._family is not None:
            self._family.end(ended)
        self.client.close()


def _process(pid: int) -> psutil.Process | None:
    try:
        return psutil.Process(pid)
    except psutil.Error:
        return None


def dumps_core(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/status", encoding="utf-8", errors="replace") as file:
            return any(line.split() == ["CoreDumping:", "1"] for line in file)
    except OSError:
        return False


def _runs(process: psutil.Process) -> bool:
    try:
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def _end(processes: list[psutil.Process]) -> None:
    """Kill these and all below them. The outermost first: a launcher that watches its application could start it anew."""
    family: dict[int, psutil.Process] = {}
    for process in processes:
        if not _runs(process):
            continue
        family.setdefault(process.pid, process)
        try:
            for child in process.children(recursive=True):
                family.setdefault(child.pid, child)
        except psutil.Error:
            pass
    for process in family.values():
        try:
            process.kill()
        except psutil.Error:
            pass
    deadline = time.monotonic() + KILL_WAIT_S
    while any(map(_runs, family.values())) and time.monotonic() < deadline:
        time.sleep(_POLL_S)


def _opened(output: Path | None) -> IO[bytes] | None:
    """The application matters more than what it prints: without the file it is started all the same."""
    try:
        return None if output is None else output.open("wb")
    except OSError:
        log.warning("the application's output cannot be written to %s", output, exc_info=True)
        return None


# ---- arguments ------------------------------------------------------------------------


def split_arguments(text: str, windows: bool = os.name == "nt") -> list[str]:
    """A command line's arguments, by the rules of the system's own programs. Raises AttachException."""
    try:
        return _split_as_windows(text) if windows else shlex.split(text)
    except ValueError as e:
        raise AttachException(f"The application's arguments cannot be read: {e}") from e


def _split_as_windows(text: str) -> list[str]:
    """As Windows programs do it: quotes may be anywhere in an argument (--file="C:\\My files\\a.txt"), and a backslash is
    one of a path, except for those right before a quote: they come in pairs, and a single one makes it a plain quote."""
    found: list[str] = []
    argument: str | None = None
    quoted, i = False, 0
    while i < len(text):
        if match := re.compile(r'(\\+)(")?').match(text, i):
            slashes, quote = match.groups()
            if quote is None:
                argument = (argument or "") + slashes
            else:
                argument = (argument or "") + "\\" * (len(slashes) // 2) + ('"' if len(slashes) % 2 else "")
            i = match.end() - (1 if quote and len(slashes) % 2 == 0 else 0)  # then the quote is a real one
            continue
        if text[i] == '"':
            if quoted and text[i + 1:i + 2] == '"':
                argument = (argument or "") + '"'
                i += 1
            else:
                quoted, argument = not quoted, argument or ""
        elif text[i] in " \t" and not quoted:
            if argument is not None:
                found.append(argument)
            argument = None
        else:
            argument = (argument or "") + text[i]
        i += 1
    if quoted:
        raise ValueError("No closing quotation")
    return [*found, argument] if argument is not None else found


def stub_of(client: Client) -> Any:
    """The `ApplicationService` of a connected client. An old server answers its calls with UNIMPLEMENTED."""
    return ApplicationServiceStub(client._channel)
