"""The connection to the Specter server inside an application."""
from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from typing import Any

import grpc
import psutil
from google.protobuf.empty_pb2 import Empty

from specter.client.hosts import Host, address, is_this_computer
from specter.client.ports import TOKEN_ENV, TOKEN_KEY, listener_of
from specter.client.process import ProcessMonitor, terminate_tree
from specter.client.signal import Signal
from specter.proto.specter_pb2 import ObjectId, ServerInfo
from specter.proto.specter_pb2_grpc import (
    ApplicationServiceStub,
    KeyboardServiceStub,
    MarkerServiceStub,
    MouseServiceStub,
    ObjectServiceStub,
    PreviewerServiceStub,
    RecorderServiceStub,
)

# Set by Specter for the scripts it runs: scripts name a fixed address (older ones always 127.0.0.1:5010), but they are
# meant for the application Specter is connected to.
CONNECT_TO_ENV = "SPECTER_CONNECT_TO"

_CHANNEL_OPTIONS = [
    ("grpc.max_receive_message_length", -1),  # the picture of a large window is larger than gRPC's 4 MB
    ("grpc.enable_http_proxy", 0),  # a company proxy has no business between two programs of one computer
    # The server starts a moment after it was injected: look again soon (gRPC's own first wait is a second, then longer).
    ("grpc.initial_reconnect_backoff_ms", 100),
    ("grpc.min_reconnect_backoff_ms", 100),
    ("grpc.max_reconnect_backoff_ms", 1000),
]


# How long one call may take when the caller does not say: an application that hangs, or stands at a breakpoint of a
# debugger, must not make the script or Specter wait for ever.
CALL_DEADLINE_S = 30.0
# A connection breaks a moment before the system knows that the process has ended, and why.
EXIT_REASON_S = 1.0


class ClientException(Exception):
    """Something about the connection, in words for the user."""


class ConnectionLost(ClientException, grpc.RpcError):
    """There is no application at the other end any more. Also a `grpc.RpcError`, so that whoever handles calls that
    failed handles this one with them."""

    def code(self) -> grpc.StatusCode:
        return grpc.StatusCode.UNAVAILABLE

    def details(self) -> str:
        return str(self)


LOST = "The connection to the application was lost."
CLOSED = "The connection to the application was closed."
ASKS_FOR_TOKEN = (f"The Specter server in the application asks for its token, the {TOKEN_ENV} of the application's environment, "
                  "and did not get the right one.")
TOO_OLD = "The Specter server in the application is too old for this. Use the library that belongs to this Specter."
# What a server without the capability cannot do, as the end of a sentence.
CAPABILITIES = {
    "items": "read the entries of lists, tables, trees and menus",
    "method-results": "give back what a method returns",
    "grab": "make a single picture",
    "object-at": "tell which object is at a place of the screen",
    "bounds": "tell where an object is on the screen",
    "get-property": "read a single property",
    "occurrence": "find the second or third of several alike objects",
    "quit": "ask the application to end",
    "messages": "pass on the application's own warnings",
    "item-text": "find an entry of a list, table, tree or menu by its text",
    "drag-drop": "drag something from one object to another",
    "real-input": "use the mouse and the keyboard like a user",
}


def rpc_message(error: grpc.RpcError) -> str:
    """What a failed call to the application means, in words for the user."""
    if isinstance(error, ConnectionLost):
        return str(error)
    code = error.code() if hasattr(error, "code") else None
    if code is grpc.StatusCode.DEADLINE_EXCEEDED:
        return "The application does not answer. It may be busy, or stopped in a debugger."
    if code in _LOST_CODES:
        return LOST
    if code is grpc.StatusCode.UNAUTHENTICATED:
        return ASKS_FOR_TOKEN
    if code is grpc.StatusCode.UNIMPLEMENTED:
        return TOO_OLD
    details = error.details() if hasattr(error, "details") else ""
    return {
        "There is not object for passed id": "The object does not exist any more.",
        "There is not widget for passed id": "The object is not a widget.",
    }.get(details or "", details or (str(error) if code is None else "The application refused it without saying why."))


_LOST_CODES = (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.CANCELLED)


class _Calls:
    """The calls of one service. Every call with one answer gets a deadline, unless it has its own (streams stay open as
    long as they like), all have the token, and a connection that is gone becomes a `ConnectionLost`.

    The stub is made once, on the plain channel. gRPC's interceptors make a new call object on the channel for every call,
    and gRPC ends the whole process when that happens on a channel that was just closed.
    """

    def __init__(self, stub: object, client: Client):
        for name, call in vars(stub).items():
            one_answer = isinstance(call, grpc.UnaryUnaryMultiCallable)
            setattr(self, name, _with_deadline(call, client) if one_answer else _stream(call, client))

    def __getattr__(self, name: str) -> Any:  # for the type checker, which does not see what `__init__` sets
        raise AttributeError(f"the protocol has no call {name}")


def _with_deadline(call: Any, client: Client) -> Callable[..., Any]:
    def ask(request: Any, timeout: float | None = None) -> Any:
        sent = client.token
        try:
            try:
                return call(request, timeout=CALL_DEADLINE_S if timeout is None else timeout, metadata=client.metadata())
            except grpc.RpcError as e:
                if e.code() is not grpc.StatusCode.UNAUTHENTICATED or not client.find_token(sent):
                    raise
            return call(request, timeout=CALL_DEADLINE_S if timeout is None else timeout, metadata=client.metadata())
        except grpc.RpcError as e:
            if e.code() in _LOST_CODES:
                raise client.lost(e) from None
            raise
        except ValueError as e:
            if "closed" in str(e).lower():
                raise client.lost(None) from None
            raise

    return ask


def _stream(call: Any, client: Client) -> Callable[..., Any]:
    def listen(request: Any, timeout: float | None = None) -> Any:
        try:
            return call(request, timeout=timeout, metadata=client.metadata())
        except ValueError as e:
            if "closed" in str(e).lower():
                raise client.lost(None) from None
            raise

    return listen


class Client:
    """One connection. `connected`, `disconnected` and `process_exited(reason)` are emitted on background threads, `closing`
    by `close`, before it does anything."""

    PROCESS_POLL_INTERVAL_S = 0.5

    application_stub: Any
    recorder_stub: Any
    marker_stub: Any
    object_stub: Any
    preview_stub: Any
    mouse_stub: Any
    keyboard_stub: Any

    def __init__(self) -> None:
        self.connected = Signal()
        self.disconnected = Signal()
        self.process_exited = Signal()
        self.closing = Signal()
        self._state = grpc.ChannelConnectivity.IDLE
        self._changed = threading.Condition()
        self._channel: grpc.Channel | None = None
        self._info: ServerInfo | None = None
        self._target = ""
        self.token = ""  # what every call sends, see `ports.TOKEN_ENV`
        self._process: ProcessMonitor | None = None
        self._found: ProcessMonitor | None = None  # see `find_process`
        self._process_lock = threading.Lock()
        self._exit_reason: str | None = None
        self._stop_watching: threading.Event | None = None

    # ---- the application's process --------------------------------------

    def watch_process(self, process: ProcessMonitor) -> None:
        """Watch the process the server runs in, so that a crash or an exit is noticed and explained."""
        self.stop_watching_process()
        with self._process_lock:
            self._process = process
            self._exit_reason = None
        stop = self._stop_watching = threading.Event()

        def watch() -> None:
            while not stop.wait(self.PROCESS_POLL_INTERVAL_S):
                if self.check_process() is not None:
                    return

        threading.Thread(target=watch, name="specter-process-watch", daemon=True).start()

    def stop_watching_process(self) -> None:
        if self._stop_watching is not None:
            self._stop_watching.set()
            self._stop_watching = None

    def process_exit_reason(self) -> str | None:
        """Why the watched application is gone, in words, or None while it runs."""
        return self._exit_reason

    def find_process(self, watch: bool = False) -> None:
        """For somebody who did not start the application, such as a script: look which process of this computer the server
        is in, so that `ConnectionLost` can tell how it ended. Without `watch` it is not `terminate_process`'s."""
        if self._process is not None or self._found is not None or not self.is_connected():
            return
        host, _, port = self._target.rpartition(":")
        if not is_this_computer(host):
            return
        try:
            listener = listener_of(int(port))
            said = self.info().pid
        except (grpc.RpcError, ValueError):
            return
        # Where the two differ, the port leads to another computer or into a container.
        if listener is not None and listener.pid and said in (0, listener.pid):
            monitor = ProcessMonitor(listener.pid)
            if watch:
                self.watch_process(monitor)
            else:
                self._found = monitor

    def process(self) -> ProcessMonitor | None:
        return self._process

    def process_description(self) -> str | None:
        return None if self._process is None else self._process.describe()

    def check_process(self) -> str | None:
        """Look at the watched application now; the reason when it is gone, else None."""
        with self._process_lock:
            if self._exit_reason is not None or self._process is None:
                return self._exit_reason
            exited, code = self._process.poll()
            if not exited:
                return None
            reason = self._exit_reason = self._process.describe_exit(code)
        self.stop_watching_process()
        with self._changed:
            self._changed.notify_all()
        self.process_exited.emit(reason)
        return reason

    def terminate_process(self) -> None:
        """End the watched application and what it started: for an application that was started for a test."""
        if self._process is not None:
            terminate_tree(self._process.pid)

    # ---- the connection ---------------------------------------------------

    def connect_to_host(self, host: Host, port: int) -> None:
        """Start connecting (see `wait_for_connected`). A script that Specter runs is sent to Specter's application."""
        self.connect_to(os.environ.get(CONNECT_TO_ENV) or address(host, port))

    def connect_to(self, target: str, token: str = "") -> None:
        """`token`: what the server asks for, if it does. Without it that of this process's environment is taken, or of the
        application's own when it runs on this computer."""
        self.close()
        self._info, self._target = None, target
        self.token = token or os.environ.get(TOKEN_ENV, "")
        with self._process_lock:
            self._process = self._exit_reason = None  # of the application before this one
        self._state = grpc.ChannelConnectivity.IDLE
        channel = self._channel = grpc.insecure_channel(target, options=_CHANNEL_OPTIONS)
        channel.subscribe(self._on_state, try_to_connect=True)
        self.application_stub = _Calls(ApplicationServiceStub(channel), self)
        self.recorder_stub = _Calls(RecorderServiceStub(channel), self)
        self.marker_stub = _Calls(MarkerServiceStub(channel), self)
        self.object_stub = _Calls(ObjectServiceStub(channel), self)
        self.preview_stub = _Calls(PreviewerServiceStub(channel), self)
        self.mouse_stub = _Calls(MouseServiceStub(channel), self)
        self.keyboard_stub = _Calls(KeyboardServiceStub(channel), self)

    def close(self) -> None:
        if self._channel is not None:
            self.closing.emit()
        self.stop_watching_process()
        with self._process_lock:
            for monitor in (self._process, self._found):
                if monitor is not None:
                    monitor.close()
            self._found = None
        channel, self._channel = self._channel, None
        if channel is not None:
            self._shut(channel)

    def _shut(self, channel: grpc.Channel) -> None:
        try:
            channel.unsubscribe(self._on_state)
        except Exception:  # gRPC raises when the callback is not known any more
            pass
        # gRPC's own thread looks every 0.2 seconds whether somebody still listens. Closed before that, it ends with an
        # exception, which a script's user would see.
        state, deadline = getattr(channel, "_connectivity_state", None), time.monotonic() + 0.5
        while getattr(state, "polling", False) and time.monotonic() < deadline:
            time.sleep(0.01)
        channel.close()

    def give_up(self) -> None:
        """End every call that still waits for its answer, also those of other threads: they raise `ConnectionLost`, and so do
        all later ones. For an application that hangs, so `closing` is not emitted. `close` is still to be called."""
        channel, self._channel = self._channel, None
        if channel is not None:
            self._shut(channel)

    def answers(self, timeout: float) -> bool:
        """Whether the application itself answers in time: its process may be there and hang."""
        try:
            self.object_stub.GetParent(ObjectId(id="0"), timeout=timeout)  # any answer will do, also that there is none
        except ConnectionLost:
            return False
        except grpc.RpcError as e:
            return e.code() is not grpc.StatusCode.DEADLINE_EXCEEDED
        return True

    def wait_for_connected(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while not self.is_connected():
            # no point in waiting for a server whose application is gone
            if self.check_process() is not None or time.monotonic() >= deadline:
                return False
            with self._changed:
                if not self.is_connected():
                    self._changed.wait(min(0.1, max(0.0, deadline - time.monotonic())))
        return True

    def is_connected(self) -> bool:
        return self._state == grpc.ChannelConnectivity.READY

    def _on_state(self, state: grpc.ChannelConnectivity) -> None:
        with self._changed:
            before, self._state = self._state, state
            if state != grpc.ChannelConnectivity.READY:
                self._info = None  # when it is back, it may be another application with another server
            self._changed.notify_all()
        if before == state:
            return
        if before == grpc.ChannelConnectivity.READY:
            self.disconnected.emit()
        if state == grpc.ChannelConnectivity.READY:
            self.connected.emit()

    def metadata(self) -> tuple[tuple[str, str], ...]:
        """What every call has to send with its question."""
        return ((TOKEN_KEY, self.token),) if self.token else ()

    def find_token(self, sent: str) -> bool:
        """The server did not take the token that was `sent`. Whether there is another one now: an application on this computer
        has it in its environment, which only its own user can read."""
        if self.token != sent:
            return True  # another call was faster
        process = self._process
        pid = process.pid if process else None
        if pid is None:  # an application that Specter did not start
            host, _, port = self._target.rpartition(":")
            listener = listener_of(int(port)) if is_this_computer(host) and port.isdecimal() else None
            pid = listener.pid if listener else None
        if not pid:
            return False
        try:
            found = psutil.Process(pid).environ().get(TOKEN_ENV, "")
        except (psutil.Error, OSError):
            return False
        self.token = found or sent
        return self.token != sent

    def lost(self, error: grpc.RpcError | None) -> ConnectionLost:
        """What to raise for a call that found nobody; `error` is None when this side has closed the connection."""
        if error is None or self._channel is None:
            return ConnectionLost(CLOSED)
        deadline = time.monotonic() + EXIT_REASON_S
        while self._process is not None or self._found is not None:
            if (reason := self.check_process() or self._end_of_found()) is not None:
                return ConnectionLost(f"The application has ended: {reason}")
            if time.monotonic() >= deadline:
                break
            time.sleep(0.05)
        return ConnectionLost(LOST)

    def _end_of_found(self) -> str | None:
        monitor = self._found
        if monitor is None:
            return None
        exited, code = monitor.poll()
        return monitor.describe_exit(code) if exited else None

    # ---- what the server can do ---------------------------------------------

    def info(self) -> ServerInfo:
        """What the server says of itself and the application. An old server cannot say it: then everything is empty."""
        if self._info is None:
            try:
                found: ServerInfo = self.application_stub.GetInfo(Empty())
            except grpc.RpcError as e:
                if e.code() is not grpc.StatusCode.UNIMPLEMENTED:
                    raise
                found = ServerInfo()
            self._info = found
            return found
        return self._info

    def has(self, capability: str) -> bool:
        """Whether the server in the application can do this (see `CAPABILITIES`)."""
        return capability in self.info().capabilities

    def need(self, *capabilities: str) -> None:
        """Raise a ClientException, in words for the user, unless the server can do all of it."""
        for capability in capabilities:
            if not self.has(capability):
                version = self.info().version
                raise ClientException(
                    f"The Specter server in the application{f' ({version})' if version else ''} is too old to "
                    f"{CAPABILITIES.get(capability, f'do this ({capability})')}. Use the library that belongs to this "
                    "Specter, and start the application again.")
