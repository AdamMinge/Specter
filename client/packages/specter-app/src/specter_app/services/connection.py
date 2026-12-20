"""The connection to the application: starting it, attaching to it, and noticing that it is gone."""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import grpc
import psutil
from google.protobuf.empty_pb2 import Empty

from specter.client import (
    AttachException,
    Client,
    ClientException,
    Program,
    StartedApplication,
    attach_to_existing_process,
    port_of_process,
    reach,
)
from specter.client.attach import REACHING_TIMEOUT, Injector
from specter.client.hosts import address
from specter.client.process import terminate_tree
from specter_app.errors import AppError, Cancelled, NotNow
from specter_app.events import EventHub, Send, Service
from specter_app.settings import SettingsStore
from specter_debugger.process import storable

log = logging.getLogger(__name__)

CLOSE_WAIT_S = 5.0
QUIT_GRACE_S = 2.0  # when Specter itself ends: nobody wants to wait long for that
CANCEL_WAIT_S = 15.0  # attaching cannot be interrupted, and gives up by itself before that


@dataclass
class Link:
    """A connection that has just been made."""
    client: Client
    host: str
    port: int
    name: str = ""  # of the application; "": as its process is called


class ConnectionService(Service):
    """`on_connected` and `on_lost` are called (in this order of registering) when a connection begins and ends. `on_leaving` is
    called before another application takes the place of the connected one, and may raise: something works with it."""

    def __init__(self, hub: EventHub, settings: SettingsStore, inject: Injector | None = None):
        super().__init__(hub)
        self._settings = settings
        self.inject = inject
        self._client: Client | None = None
        self._state = "idle"  # connecting, connected, lost
        self._app: dict[str, Any] | None = None
        self._message = ""
        self._closed = False
        self._cancelled = False  # the connection that is being made is not wanted any more
        self._starting: psutil.Process | None = None  # for that connection
        self._nothing_begins = threading.Event()  # cleared while a connection is being made
        self._nothing_begins.set()
        self._started: list[StartedApplication] = []  # those that are still for Specter to end
        self.on_connected: list[Callable[[Client], None]] = []
        self.on_lost: list[Callable[[str], None]] = []
        self.on_leaving: list[Callable[[], None]] = []

    # ---- state ----------------------------------------------------------------

    def state(self) -> dict[str, Any]:
        with self._lock:
            return {"state": self._state, "app": self._app, "message": self._message}

    def snapshot(self, send: Send) -> None:
        with self._lock:
            send({"type": "connection", "connection": self.state()})

    def _set(self, state: str, message: str = "", app: dict[str, Any] | None = None) -> None:
        with self._lock:
            self._state, self._message, self._app = state, message, app
            self.snapshot(self._hub.publish)

    @property
    def client(self) -> Client:
        """The client of the connected application; raises when there is none."""
        with self._lock:
            if self._client is None or self._state != "connected":
                raise NotNow("Specter is not connected to an application.")
            return self._client

    def endpoint(self) -> tuple[str, int, str]:
        """(host, port, name) of the connected application's server."""
        with self._lock:
            self.client  # noqa: B018 - raises when there is none
            assert self._app is not None
            return self._app["host"], self._app["port"], self._app["name"]

    def may_leave(self) -> None:
        """Raises when the connected application is needed, and another one cannot take its place now."""
        if self.state()["state"] == "connected":
            for callback in self.on_leaving:
                callback()

    # ---- beginning ---------------------------------------------------------------

    def launch(self, program: Program) -> None:
        """Start an application and connect to it; returns when that is done."""
        path, folder = (os.path.expanduser(text.strip().strip('"')) for text in (program.path, program.folder))
        program = replace(program, path=path, folder=folder, subprocess=program.subprocess.strip())
        if not path:
            raise AppError("Choose the application to start.")
        mine: list[StartedApplication] = []

        def started(pid: int) -> None:
            with self._lock:
                if self._closed or self._cancelled:
                    raise AttachException("Specter is closing." if self._closed else "It is not wanted any more.")
                self._starting = psutil.Process(pid)

        def start() -> Link:
            application = StartedApplication.of(
                program, library=self._settings.library()[0], host=self._settings.value.host,
                port=self._settings.value.port, inject=self.inject, on_started=started)
            mine.append(application)
            with self._lock:
                self._started.append(application)
            return Link(application.client, application.host, application.port)

        try:
            self._connect(Path(path).name, start, path)
        except Cancelled:
            for application in mine:  # it was ready a moment before
                application.kill()
                self._forget(application)
            raise
        self._settings.remember_app(program)
        self._hub.publish({"type": "settings", "settings": self._settings.describe()})

    def attach(self, pid: int) -> None:
        """Connect to a running application; returns when that is done."""
        host, port = self._settings.value.host, port_of_process(pid, self._settings.value.port)
        try:
            name = psutil.Process(pid).name()
        except psutil.Error:
            raise AppError(f"Process {pid} is not running.") from None
        library = self._settings.library()[0]
        self._connect(name, lambda: Link(attach_to_existing_process(host, port, pid, library, inject=self.inject), host, port))

    def reach(self, host: str, port: int, token: str = "") -> None:
        """Connect to an application that has the server in it already, also on another computer or in a container. `token`: what
        the server asks for, if it does; it is not kept."""
        host = host.strip().strip("[]")
        if not host:
            raise AppError("Say on which computer the application runs, such as 127.0.0.1.")
        self._connect(address(host, port), lambda: self._reached(host, port, token))
        self._settings.update(reached=address(host, port))
        self._hub.publish({"type": "settings", "settings": self._settings.describe()})

    def _reached(self, host: str, port: int, token: str) -> Link:
        client = reach(host, port, token=token, timeout=REACHING_TIMEOUT, cancelled=lambda: self._cancelled or self._closed)
        return Link(client, host, port, client.info().application)

    def _connect(self, name: str, connect: Callable[[], Link], path: str = "") -> None:
        """`path`: of an application that is started for this."""
        self.may_leave()
        with self._lock:
            if self._closed:
                raise NotNow("Specter is closing.")
            if self._state == "connecting":
                raise NotNow("Specter is already connecting to an application.")
            old, self._client = self._client, None
            self._cancelled, self._starting = False, None
            self._nothing_begins.clear()
            self._set("connecting", f"Connecting to {name}…")
        try:
            if old is not None:
                self._end(old, "")
            self._begin(name, connect, path)
        finally:
            self._nothing_begins.set()

    def _begin(self, name: str, connect: Callable[[], Link], path: str) -> None:
        try:
            link = connect()
            client, process = link.client, link.client.process()
            # Where there is no such process on this computer, the application says which one it is in its own.
            pid = process.pid if process else _pid_there(client)
        except AttachException as e:
            if self._cancelled:
                self._set("idle")
                raise Cancelled(f"Connecting to {name} was cancelled.") from e
            self._set("idle", str(e))
            raise AppError(str(e)) from e
        except Exception as e:
            log.exception("connecting failed")
            self._set("idle", f"{type(e).__name__}: {e}")
            raise AppError(f"{type(e).__name__}: {e}") from e
        app = {"pid": pid, "name": link.name or (process.name if process else None) or name, "path": path, "host": link.host,
               "port": link.port, "launched": bool(path), "elsewhere": process is None}
        client.process_exited.connect(lambda reason: self._lost(client, reason))
        client.disconnected.connect(lambda: self._disconnected(client))
        with self._lock:
            closed, cancelled = self._closed, self._cancelled
            if not closed and not cancelled:
                self._client = client
                self._set("connected", app=app)
        if closed:  # what was started is ended by `close`
            client.close()
            raise NotNow("Specter is closing.")
        if cancelled:  # what was started is ended by `launch`
            client.close()
            self._set("idle")
            raise Cancelled(f"Connecting to {name} was cancelled.")
        for callback in self.on_connected:
            callback(client)
        # It may have ended between being connected and being watched here.
        if reason := client.check_process():
            self._lost(client, reason)

    # ---- ending --------------------------------------------------------------------

    def _disconnected(self, client: Client) -> None:
        """The server does not answer any more; when the application ended, its process says why a moment later."""
        def explain() -> None:
            deadline = time.monotonic() + 2
            while (reason := client.check_process()) is None and time.monotonic() < deadline:
                time.sleep(0.05)
            self._lost(client, reason or ("The connection to the application was lost." if client.process() is None else
                                          "The connection was lost, but the application still runs. Attach to it again to go on."))

        threading.Thread(target=explain, name="specter-lost", daemon=True).start()

    def _lost(self, client: Client, reason: str) -> None:
        with self._lock:
            if self._client is not client:  # known already, or disconnected on purpose
                return
            self._client = None
            self._set("lost", reason, self._app)
        self._end(client, reason)

    def _end(self, client: Client, reason: str) -> None:
        for callback in self.on_lost:
            callback(reason)
        client.close()

    def disconnect(self, stop_app: bool = False) -> str:
        """Without `stop_app` the application runs on, also when Specter ends; with it, it is asked to quit. One that Specter
        started is ended when it does not. One that was there before is the user's, and may be asking whether to save: it is
        left alone, and the answer says so ("" when it is gone). While a connection is being made this cancels it: an
        application that is being started is ended, one that was there already runs on."""
        with self._lock:
            connecting, starting = self._state == "connecting", self._starting
            if connecting:
                self._cancelled = True
                self._set("connecting", "Cancelling…")
            else:
                client, self._client = self._client, None
                self._set("idle")
        if connecting:
            _end_process(starting)
            self._nothing_begins.wait(CANCEL_WAIT_S)
            return ""
        if client is None:
            return ""
        for callback in self.on_lost:  # first: what is open to it must not keep it from quitting
            callback("")
        monitor = client.process()
        mine = next((a for a in self._started if monitor is not None and a.pid == monitor.pid), None)
        left = ""
        if mine is not None:
            self._forget(mine)
            if stop_app and (problem := mine.close()):
                log.warning("%s", problem)
        elif stop_app and monitor is None:
            left = "The application was asked to quit." if _ask_to_quit(client) else "The application could not be asked to quit."
        elif stop_app:
            left = _end_attached(client)
        client.close()
        if left:
            with self._lock:
                if self._state == "idle":  # nobody has connected to another one meanwhile
                    self._set("idle", left)
        return left

    def _forget(self, application: StartedApplication) -> None:
        with self._lock:
            self._started = [other for other in self._started if other is not application]

    def close(self) -> None:
        """Specter ends: the applications it started end with it, as nobody else knows that they are there for a test.
        Also one that is just starting, and one whose connection was lost."""
        with self._lock:
            self._closed = True
            client, self._client = self._client, None
            self._set("idle")
            started, self._started = self._started, []
            starting = self._starting
        if not self._nothing_begins.is_set():
            _end_process(starting)
        if client is not None:
            for callback in self.on_lost:
                callback("")
        ending = [threading.Thread(target=application.close, args=(QUIT_GRACE_S,), daemon=True) for application in started]
        for thread in ending:  # at the same time, so that one that does not want to keeps nobody waiting for the others
            thread.start()
        for thread in ending:
            thread.join(CLOSE_WAIT_S)
        if client is not None:
            client.close()
        self._nothing_begins.wait(CLOSE_WAIT_S)
        with self._lock:  # one that was ready at the last moment
            started, self._started = self._started, []
        for application in started:
            application.kill()


def _pid_there(client: Client) -> int:
    try:
        return client.info().pid
    except (grpc.RpcError, ClientException) as e:
        client.close()
        raise AttachException(f"The application does not say who it is: {e}") from e


def _ask_to_quit(client: Client) -> bool:
    """Whether the application was asked, and has answered. It may still have a question of its own before it ends."""
    try:  # an old server does not know the question; asking it first what it knows could take long when it hangs
        client.application_stub.Quit(Empty(), timeout=CLOSE_WAIT_S)
        return True
    except (grpc.RpcError, ClientException) as e:
        log.warning("the application was not asked to quit: %s", e)
        return False


def _end_attached(client: Client) -> str:
    """End an application that ran before Specter came. Only one that cannot be asked, as it hangs or has an old server, is
    ended by force."""
    if not _ask_to_quit(client):
        client.terminate_process()
        return ""
    deadline = time.monotonic() + CLOSE_WAIT_S
    while client.check_process() is None:
        if time.monotonic() >= deadline:
            return (f"{client.process_description()} was asked to quit and still runs. It may be asking something, such as whether "
                    "to save.")
        time.sleep(0.05)
    return ""


def _end_process(process: psutil.Process | None) -> None:
    if process is not None and process.is_running():  # this very process, not a later one with its number
        terminate_tree(process.pid)


def _has_qt(process: psutil.Process) -> bool:
    """Whether it uses Qt's widgets. False also where the system does not tell, or when Qt is a part of the program."""
    try:
        if sys.platform == "linux":  # psutil asks for much more about every mapping, which takes seconds for all programs
            files = Path(f"/proc/{process.pid}/maps").read_text(encoding="utf-8", errors="replace")
        else:
            files = "\n".join(mapping.path for mapping in process.memory_maps())
    except (psutil.Error, OSError, NotImplementedError, AttributeError):
        return False
    return "qt6widgets" in files.lower()


def processes() -> list[dict[str, Any]]:
    """The running programs one can attach to: those with Qt first, the newest first among them."""
    found = []
    own = os.getpid()
    for process in psutil.process_iter(["pid", "name", "exe", "create_time"]):
        info = process.info
        if info["pid"] == own or not info["name"] or not info["exe"]:  # without a path: the system's, or another user's
            continue
        found.append(storable({"pid": info["pid"], "name": info["name"], "path": info["exe"],
                               "started": info["create_time"] or 0, "qt": _has_qt(process)}))
    return sorted(found, key=lambda p: (not p["qt"], -p["started"]))
