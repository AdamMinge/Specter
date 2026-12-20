"""Start an application, or take a running one, and put the Specter server into it."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from typing import IO

import grpc
import psutil

from specter.client import fits, programs
from specter.client.client import Client, rpc_message
from specter.client.hosts import Host, address, host_text
from specter.client.ports import HOST_ENV, PORT_ENV, listener_of
from specter.client.process import ProcessMonitor, describe_exit, describe_process, is_crash, terminate_tree
from specter.client.program import Program, expanded
from specter.client.server_log import why_no_server

# How long the server may take to answer once it is in an application that runs already.
CONNECTING_TIMEOUT = 5.0
# How long one gets that is reached by its address: it may be on another computer.
REACHING_TIMEOUT = 10.0
# How long an application that was just started may take until it can be tested, when nobody says how long.
START_TIMEOUT = Program.start_timeout
# How long it gets to itself once it has loaded Qt: an injection into a process that is still loading its libraries can fail.
SETTLE_S = 0.5

Injector = Callable[[int, str], object]


class AttachException(Exception):
    """Why it did not work, in words for the user."""


def _inject(pid: int, library: str) -> None:
    import pyinjector  # here: a native module that only attaching needs

    if sys.platform != "win32" or library.isascii():
        pyinjector.inject(pid, library)
        return
    # It takes the bytes of the path for text in the system's code page, and those it makes itself are UTF-8.
    try:
        path = library.encode("mbcs", errors="strict")
    except UnicodeEncodeError:
        raise AttachException(f"The system cannot load {library}: there is a character in the path that its older programs do not "
                              "know. Put the library into another folder.") from None
    with pyinjector.attach(pid) as injector:
        injector.inject(path)


def _created(pid: int) -> float | None:
    try:
        return float(psutil.Process(pid).create_time())
    except psutil.Error:
        return None


def _find_process_by_name(name: str, since: float) -> int | None:
    """The process of that name that was started at `since` or later: an older one is the user's own."""
    found = [p for p in psutil.process_iter(["name", "create_time"])
             if p.info["name"] == name and (p.info["create_time"] or 0) >= since]
    pids = {p.pid for p in found}
    outermost = []
    for process in found:  # an application may start itself once more; what it started is not meant
        try:
            if not pids.intersection(parent.pid for parent in process.parents()):
                outermost.append(process.pid)
        except psutil.Error:
            continue
    if len(outermost) > 1:
        raise AttachException(f"Several processes named '{name}' were started (PID {', '.join(map(str, sorted(outermost)))}), "
                              "and Specter cannot tell which one is meant. Attach to the right one instead.")
    return outermost[0] if outermost else None


def _find_subprocess(pid: int, subprocess_name: str) -> int | None:
    try:
        children = psutil.Process(pid).children(recursive=True)
    except psutil.Error:
        return None
    for child in children:
        try:
            if child.name() == subprocess_name:
                return child.pid
        except psutil.Error:
            continue
    return None


def _check_launcher(process: subprocess.Popen[bytes], app: str) -> None:
    """Raise if the application we started has already ended."""
    code = process.poll()
    if code is not None:
        raise AttachException(describe_exit(process.pid, os.path.basename(app), code)
                              + " It exited before Specter could attach to it.")


def _wait_for_subprocess(process: subprocess.Popen[bytes], app: str, subprocess_name: str, timeout: float,
                         since: float) -> int:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pid = _find_subprocess(process.pid, subprocess_name)
        if pid is None and process.poll() is not None:
            # the launcher is gone; its child may have a new parent by now
            pid = _find_process_by_name(subprocess_name, since)
            if pid is None:
                _check_launcher(process, app)
        if pid is not None:
            return pid
        time.sleep(0.1)
    raise AttachException(f"{os.path.basename(app)} started no process named '{subprocess_name}' within {timeout:g} seconds.")


def _has_qt(pid: int) -> bool | None:
    """Whether the process has loaded Qt's widgets; None when the system does not tell."""
    try:
        maps = psutil.Process(pid).memory_maps()
    except (psutil.Error, OSError, NotImplementedError, AttributeError):
        return None
    return any("qt6widgets" in os.path.basename(m.path).lower() for m in maps)


def _wait_for_qt(pid: int, deadline: float, timeout: float) -> None:
    """Wait until the process has loaded Qt. One that does not has nothing that could be tested."""
    while _has_qt(pid) is False:
        if not psutil.pid_exists(pid):
            return  # the caller says how it ended
        if time.monotonic() >= deadline:
            raise AttachException(
                f"{describe_process(pid, _name(pid))} has not loaded Qt 6 with its widgets within {timeout:g} seconds, so there is "
                "nothing in it that could be tested. If it only starts the real application, name that as the child process.")
        time.sleep(0.1)
    time.sleep(SETTLE_S)


def _name(pid: int) -> str | None:
    try:
        return str(psutil.Process(pid).name())
    except psutil.Error:
        return None


def validate_library(library: str | None) -> str:
    if not library:
        raise AttachException("The Specter server library is not set. Choose specter.dll (libspecter.so on Linux) in the "
                              "settings, or set the SPECTER_VIEWER_SERVER_DLL environment variable to its path.")
    if not os.path.isfile(library):
        raise AttachException(f"The Specter server library was not found: {library}")
    return os.path.abspath(library)


def reach(host: str, port: int, *, token: str = "", timeout: float = REACHING_TIMEOUT,
          cancelled: Callable[[], bool] = lambda: False) -> Client:
    """Connect to an application that has the server in it already, also on another computer or in a container.

    `token`: see `Client.connect_to`. The process is watched when it is one of this computer.
    """
    where, client = address(host, port), Client()
    try:
        client.connect_to(where, token)
        deadline = time.monotonic() + timeout
        while not client.wait_for_connected(0.2):
            if cancelled() or time.monotonic() >= deadline:
                raise AttachException(
                    f"No Specter server answered at {where} within {timeout:g} seconds. The application has to run there with "
                    f"the server in it, and the server has to listen on an address that can be reached from here ({HOST_ENV} in "
                    "the application's environment).")
        client.info()
        client.find_process(watch=True)
    except grpc.RpcError as e:
        client.close()
        if e.code() is grpc.StatusCode.UNAUTHENTICATED:
            raise AttachException(rpc_message(e)) from e
        raise AttachException(f"What answers at {where} is not Specter's server: {rpc_message(e)}") from e
    except BaseException:
        client.close()
        raise
    return client


def attach_to_existing_process(host: Host, port: int, pid: int, library: str | None, *,
                               inject: Injector | None = None, timeout: float = CONNECTING_TIMEOUT) -> Client:
    """Connect to the server in process `pid`, putting it there first unless it is there already.

    `inject` replaces the injection (then `library` is not looked at); the fake application uses it. `timeout`: how long the
    server may take to answer.
    """
    if inject is None:
        library = validate_library(library)
    # Before the injection: if that crashes the application, this is what still knows its exit code.
    monitor = ProcessMonitor(pid)
    if not monitor.is_valid():
        raise AttachException(f"Process {pid} is not running.")

    listener = listener_of(port)
    if listener is not None and listener.pid != pid:
        monitor.close()
        raise AttachException(
            f"Port {port} is already used by {listener.describe()}, so the Specter server in {monitor.describe()} cannot "
            f"use it. Close that program, or start the application from Specter, which then picks a free port.")
    if listener is None:  # otherwise the server runs there already, from an earlier connection
        if library and (problem := fits.why_not(fits.library_build(library), fits.application_build(pid))):
            monitor.close()
            raise AttachException(f"{library} does not fit {monitor.describe()}. {problem}")
        try:
            (inject or _inject)(pid, library or "")
        except Exception as e:
            exited, code = monitor.poll()
            monitor.close()
            if exited:
                raise AttachException(f"{monitor.describe_exit(code)} It exited while {library} was being injected.") from e
            raise AttachException(f"{library} could not be injected into {monitor.describe()}: {e}") from e

    client = Client()
    client.connect_to(address(host, port))
    client.watch_process(monitor)
    if not client.wait_for_connected(timeout):
        reason = client.process_exit_reason()
        client.close()
        if reason:
            if is_crash(monitor.poll()[1]):
                raise AttachException(f"{reason} It exited after the Specter server was injected and before it accepted a "
                                      "connection, so the injection most likely crashed it.")
            raise AttachException(f"{reason} It ended before the Specter server accepted a connection.")
        raise AttachException(
            f"{monitor.describe()} is running, but no Specter server answered on {address(host, port)} within "
            f"{timeout:g} seconds. {why_no_server(pid)}")

    listener = listener_of(port)
    if listener is not None and listener.pid not in (pid, None):
        client.close()
        raise AttachException(f"The Specter server on port {port} belongs to {listener.describe()}, not to "
                              f"{monitor.describe()}.")
    return client


def attach_to_new_process(host: Host, port: int, app: str, library: str | None, subprocess_name: str | None = None, *,
                          args: Sequence[str] = (), env: Mapping[str, str] | None = None,
                          inject: Injector | None = None, on_started: Callable[[int], object] | None = None) -> Client:
    """Start `app` with its server on `port` (see `ports.claim_port`) and connect to it.

    `subprocess_name`: attach to this child of `app` instead, for an application started by a launcher.
    `on_started` gets the process id of `app` as soon as it runs; when it raises, the application is ended again.
    Whoever wants to end the application later takes `application.StartedApplication`.
    """
    return start_and_attach(host, port, app, library, subprocess_name, args=args, env=env, inject=inject,
                            on_started=on_started)[1]


def start_and_attach(host: Host, port: int, app: str, library: str | None, subprocess_name: str | None = None, *,
                     args: Sequence[str] = (), env: Mapping[str, str] | None = None, folder: str = "",
                     inject: Injector | None = None, on_started: Callable[[int], object] | None = None,
                     output: IO[bytes] | None = None,
                     timeout: float = START_TIMEOUT) -> tuple[subprocess.Popen[bytes], Client]:
    """What `attach_to_new_process` does, with the process of `app`. `output`: a file for what the application prints.
    `folder`: where it runs ("": where it is). `env`: see `program.expanded`. `timeout`: how long it may take until it can be
    tested."""
    if inject is None:
        library = validate_library(library)  # first, so that a wrong setting does not start the application
    path = os.path.abspath(app)
    if folder and not os.path.isdir(folder):
        raise AttachException(f"{path} cannot be started in {folder}: there is no such folder.")
    try:
        extra = {**expanded(env or {}, programs.user_environment()), HOST_ENV: host_text(host), PORT_ENV: str(port)}
    except ValueError as e:
        raise AttachException(f"{path} cannot be started: {e}") from e
    before, deadline = time.time(), time.monotonic() + timeout
    try:
        process = programs.start([path, *args], extra, cwd=folder or os.path.dirname(path), stdin=subprocess.DEVNULL, stdout=output,
                                 stderr=None if output is None else subprocess.STDOUT)
    except OSError as e:
        raise AttachException(f"{path} could not be started: {e.strerror or e}") from e
    try:
        # By the system's clock for processes, which may be up to a second off the other one.
        since = _created(process.pid) or before - 1
        if on_started is not None:
            on_started(process.pid)
        if subprocess_name:
            pid = _wait_for_subprocess(process, app, subprocess_name, timeout, since)
        else:
            pid = process.pid
        if inject is None:
            _wait_for_qt(pid, deadline, timeout)
        if not subprocess_name:
            _check_launcher(process, app)
        left = max(min(CONNECTING_TIMEOUT, timeout), deadline - time.monotonic())
        return process, attach_to_existing_process(host, port, pid, library, inject=inject, timeout=left)
    except BaseException:
        terminate_tree(process.pid)  # no application without Specter is left behind, so the user can try again
        raise
