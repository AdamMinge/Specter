"""The desktop launcher: a local API server on a background thread, shown in a native window."""
from __future__ import annotations

import importlib
import json
import logging
import os
import secrets
import signal
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import IO, Any

import uvicorn

from specter.client.programs import remember_environment
from specter_app import __version__
from specter_app.context import AppContext, fake_context, make_context
from specter_app.errors import AppError
from specter_app.server import create_app
from specter_app.settings import home_folder, lock

log = logging.getLogger(__name__)

HOST = "127.0.0.1"
WINDOW_TITLE = "Specter"
WINDOW_SIZE, MIN_WINDOW_SIZE = (1400, 880), (960, 640)
_START_TIMEOUT = 15.0
_STOP_TIMEOUT = 10.0
# How long the page may leave the close question unanswered (a person answers it) before the window just stays open.
_ASK_TIMEOUT = 300.0
# A page without the hook (still loading, or broken) must not keep the user from closing the window.
BEFORE_CLOSE_JS = ("Promise.resolve(typeof window.specterBeforeClose === 'function' "
                   "? window.specterBeforeClose() : 'quit')")
FAKE_ENV = "SPECTER_FAKE"
# Fixes the launch token of `--serve-only` with SPECTER_FAKE=1 (end-to-end tests); never a command-line argument, which
# other users' `ps` can see.
TOKEN_ENV = "SPECTER_SERVE_TOKEN"
MAX_LOGS = 50  # so many Specters at the same time have a log each


@dataclass
class RunningServer:
    server: uvicorn.Server
    thread: threading.Thread
    port: int
    token: str

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.port}"

    @property
    def window_url(self) -> str:
        return f"{self.url}/?token={self.token}"

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(_STOP_TIMEOUT)


def start_server(ctx: AppContext, token: str | None = None, port: int = 0) -> RunningServer:
    """Serve the API on a free local port (or `port`) on a background thread; returns once it answers.

    The listening socket is opened here, so the port is known, and no other program can take it in between.
    """
    token = token or secrets.token_urlsafe(32)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if port and os.name == "posix":  # it may still be in TIME_WAIT from the last run (on Windows this would share it)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((HOST, port))
    except OSError as e:
        sock.close()
        raise AppError(f"Port {port} cannot be used: {e.strerror}. Without a port, Specter takes a free one.") from e
    port = sock.getsockname()[1]
    config = uvicorn.Config(
        create_app(ctx, token, port), host=HOST, port=port, log_level="warning",
        access_log=False,  # it would print the launch URL, which carries the token
        use_colors=False,  # the windowed program has no stdout to ask about colours
        ws="websockets-sansio", timeout_graceful_shutdown=3)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, name="specter-api", daemon=True)
    thread.start()
    deadline = time.monotonic() + _START_TIMEOUT
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            server.should_exit = True
            thread.join(_STOP_TIMEOUT)
            sock.close()
            raise RuntimeError("Specter's local server did not start")
        time.sleep(0.02)
    running = RunningServer(server, thread, port, token)
    try:
        ctx.assistant.open(running.url)
    except AppError as e:
        log.warning("%s", e)
    return running


class Shutdown:
    """Calls every closer of the context, once; a second caller waits for the first. One that fails, or a Ctrl+C in
    one, does not keep the others from running."""

    def __init__(self, ctx: AppContext):
        self._ctx = ctx
        self._lock = threading.Lock()
        self._done = False

    def __call__(self) -> None:
        with self._lock:
            if self._done:
                return
            self._done = True
            for closer in self._ctx.closers:
                try:
                    closer()
                except (Exception, KeyboardInterrupt):
                    log.warning("a step of the shutdown failed", exc_info=True)


class CloseGuard:
    """Closing the window while the page has something unsaved.

    `closing` comes on the GUI thread, which must never wait for the page (with Qt the page's JavaScript runs on that
    same thread). So the close is cancelled at once and the page is asked from another thread; it answers "quit" or
    "stay". After "quit" the work is shut down and the window destroyed, which raises `closing` again: let through.
    A page that does not answer, or answers anything else, leaves the window open.
    """

    def __init__(self, window: Any, ctx: AppContext, shutdown: Callable[[], None], timeout: float = _ASK_TIMEOUT):
        self.window, self.ctx = window, ctx
        self._shutdown = shutdown
        self._timeout = timeout
        self._lock = threading.Lock()
        self._asking = self._leaving = self._confirmed = False

    def on_closing(self) -> bool:
        """The `closing` handler; False cancels the close."""
        with self._lock:
            if self._confirmed:
                return True
            if self._leaving:
                return False
            if not self.ctx.unsaved:
                return True
            if self._asking:
                return False
            self._asking = True
        threading.Thread(target=self._ask, name="specter-close", daemon=True).start()
        return False

    def _ask(self) -> None:
        answered = threading.Event()
        reply: list[Any] = []

        def on_answer(raw: Any) -> None:
            reply.append(raw)
            answered.set()

        try:
            self.window.evaluate_js(BEFORE_CLOSE_JS, on_answer)
        except Exception:  # a window that cannot be asked must still close
            log.warning("could not ask before quitting", exc_info=True)
            self.leave()
            return
        answer = reply[0] if answered.wait(self._timeout) else "stay"
        if isinstance(answer, str) and answer.startswith('"'):
            answer = json.loads(answer)
        if answer == "quit":
            self.leave()
        with self._lock:
            self._asking = False

    def leave(self) -> None:
        """Shut the work down and close the window, whatever the page holds."""
        with self._lock:
            if self._leaving:
                return
            self._leaving = True
        self._shutdown()
        self._confirmed = True
        self.window.destroy()


def release_page(window: Any) -> None:
    """Free what the page of a closing Qt window holds on the graphics card. On the GUI thread, while the window is still there.

    pywebview deletes the page only after its window, when Qt cannot reach the page's OpenGL context any more and complains on the
    terminal. The second page it keeps for links that open a window it never deletes; Qt complains when that one is still there
    at the end.
    """
    try:
        page = window.native.webview.page()
        page.setVisible(False)  # Qt does not discard a page that is shown
        page.setLifecycleState(page.LifecycleState.Discarded)
        page.nav_handler.deleteLater()
    except Exception:  # these are insides of pywebview; the window closes without them too
        log.warning("could not release the page", exc_info=True)


def configure_qt_environment() -> None:
    """On GNOME hosts whose settings lack the `antialiasing` key, Qt's GNOME theme aborts the whole process when the
    first QApplication starts; the "generic" theme does not read it. What the user has set themselves is kept."""
    os.environ.setdefault("QT_QPA_PLATFORMTHEME", "generic")


def no_screen() -> bool:
    """Whether a window cannot be shown, as in a container or over ssh. Qt does not say so, it ends the whole process."""
    if not sys.platform.startswith("linux") or any(os.environ.get(name) for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")):
        return False
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    return not (runtime and Path(runtime, "wayland-0").exists())  # where Wayland is looked for when nothing names it


def _own_log(home: Path, name: str) -> tuple[Path, IO[bytes]]:
    """The first log that no other Specter writes, and the file that keeps it ours: two in one file would lose lines whenever one
    of them begins a new file."""
    home.mkdir(0o700, parents=True, exist_ok=True)
    for number in range(1, MAX_LOGS + 1):
        own = name if number == 1 else f"{name}-{number}"
        file = open(home / f"{own}.lock", "ab")  # noqa: SIM115 - it stays open as long as the log is written
        if lock(file, wait=False):
            return home / f"{own}.log", file
        file.close()
    raise OSError(f"{MAX_LOGS} others are being written in {home}")


@contextmanager
def log_to_file(home: Path, debug: bool, name: str = "app") -> Iterator[None]:
    """What Specter's own loggers report goes to `<home>/app.log`, or to app-2.log when another Specter writes that one, and warnings
    to the terminal. The root logger stays untouched: libraries log whole requests, with the launch token."""
    loggers = [logging.getLogger(name) for name in ("specter", "specter_app", "specter_debugger")]
    handlers: list[logging.Handler] = [] if logging.lastResort is None else [logging.lastResort]
    file = ours = None
    try:
        path, ours = _own_log(home, name)
        file = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        file.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        handlers.append(file)
    except OSError as e:
        print(f"Specter has no log file: {e}", file=sys.stderr)
    for logger in loggers:
        logger.setLevel(logging.DEBUG if debug else logging.INFO)
        for handler in handlers:
            logger.addHandler(handler)
    try:
        yield
    finally:
        for logger in loggers:
            for handler in handlers:
                logger.removeHandler(handler)
        for opened in (file, ours):
            if opened is not None:
                opened.close()


@contextmanager
def stop_on_signals() -> Iterator[threading.Event]:
    """SIGINT, SIGTERM and SIGHUP set the event instead of killing the process half-way, which would leave the tested
    application behind. A SIGHUP that is ignored already (`nohup`) stays ignored."""
    stop = threading.Event()
    signals = [signal.SIGINT, signal.SIGTERM]
    if sys.platform != "win32" and signal.getsignal(signal.SIGHUP) != signal.SIG_IGN:
        signals.append(signal.SIGHUP)
    if sys.platform == "win32":
        signals.append(signal.SIGBREAK)  # Ctrl+Break, and what ends a job of a build server
    previous = {sig: signal.signal(sig, lambda *_: stop.set()) for sig in signals}
    try:
        yield stop
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def open_app(serve_only: bool = False, port: int = 0, debug: bool = False, suite: str = "") -> None:
    """Run the app until its window is closed, or with `serve_only` until a signal. `suite` is the folder of the one to open, else it
    is the one used last. An AppError says why there is nothing to run."""
    remember_environment()  # before this process changes it for its window
    fake = os.environ.get(FAKE_ENV) == "1"
    webview: Any = None
    if not serve_only:
        if no_screen():
            raise AppError("There is no screen to show the window on. With --serve-only Specter prints an address for a browser instead, "
                           "and `specter run <folder>` runs tests without a window.")
        if sys.platform.startswith("linux"):
            configure_qt_environment()  # before Qt is imported
        webview = importlib.import_module("webview")  # here: it loads Qt, which --serve-only never needs
    with stop_on_signals() as stop:
        ctx = fake_context() if fake else make_context(home_folder())
        with log_to_file(ctx.home, debug):
            log.info("Specter %s started", __version__)
            _serve(ctx, stop, webview, port, os.environ.get(TOKEN_ENV) if fake and serve_only else None, suite)


def _serve(ctx: AppContext, stop: threading.Event, webview: Any, port: int, token: str | None, suite: str) -> None:
    shutdown = Shutdown(ctx)
    try:
        if suite:
            ctx.suites.open(suite)
        server = start_server(ctx, token, port)
    except Exception:
        shutdown()
        raise
    try:
        if webview is None:
            print(server.window_url, flush=True)
            while not stop.wait(0.5):  # with a timeout: on Windows Ctrl+C does not interrupt a wait without one
                pass
            return
        window = ctx.window = webview.create_window(WINDOW_TITLE, server.window_url, width=WINDOW_SIZE[0],
                                                    height=WINDOW_SIZE[1], min_size=MIN_WINDOW_SIZE,
                                                    text_select=True)  # messages and paths are there to be copied
        guard = CloseGuard(window, ctx, shutdown)
        with_qt = sys.platform.startswith("linux")

        def on_closing() -> bool:
            closes = guard.on_closing()
            if closes and with_qt:
                release_page(window)
            return closes

        window.events.closing += on_closing

        def leave_on_a_signal() -> None:
            stop.wait()
            guard.leave()

        threading.Thread(target=leave_on_a_signal, name="specter-signals", daemon=True).start()
        webview.start(gui="qt") if with_qt else webview.start()
    finally:
        with stop_on_signals():  # pywebview has put a handler of its own for Ctrl+C in place
            ctx.window = None
            shutdown()
            server.stop()
