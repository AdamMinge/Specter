"""The AI assistants that work in this window, when the user lets them in: who is there, and what they did last.

An assistant starts `specter mcp`, which finds the window through a file in Specter's home folder: the window's address and
a token that is good for nothing else (`INVITATIONS`). Only the user can read it, and it is there only while they are let in.
Every window has a file of its own.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import sys
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psutil

from specter_app import __version__
from specter_app.errors import AppError
from specter_app.events import EventHub, Send, Service
from specter_app.services.console import ConsoleService
from specter_app.settings import SettingsStore

if TYPE_CHECKING:  # it takes half a second to import, and only a window with an assistant in it needs it
    from mcp.server import MCPServer

log = logging.getLogger(__name__)

INVITATIONS = "assistant-*.json"
QUIET_S = 15 * 60.0  # an assistant that did nothing for so long is not shown any more; it may go on later
MAX_KEPT = 20  # assistants whose steps are kept: those that ended without a word are never heard of again
_SAME_START_S = 2.0  # the system tells the start of a process only so well


def living(file: Path) -> dict[str, Any] | None:
    """The invitation in this file when its window is still there; {} when that has ended. None: it cannot be read."""
    try:
        invitation = json.loads(file.read_text(encoding="utf-8"))
        began = psutil.Process(int(invitation["pid"])).create_time()
        return dict(invitation) if abs(began - float(invitation["began"])) < _SAME_START_S else {}
    except psutil.NoSuchProcess:
        return {}
    except (OSError, ValueError, KeyError, TypeError, psutil.Error):
        return None


class AssistantService(Service):
    """`tools` makes the tools over the services of this window, for one assistant: each has steps of its own."""

    def __init__(self, hub: EventHub, settings: SettingsStore, console: ConsoleService, home: Path):
        super().__init__(hub)
        self._settings, self._console = settings, console
        self._file = home / INVITATIONS.replace("*", str(os.getpid()))
        self.tools: Callable[[], MCPServer] | None = None
        self.doing = threading.RLock()  # for what acts: assistants call tools at the same time, and there is one mouse
        self._servers: dict[str, MCPServer] = {}  # by the id of the assistant's `specter mcp`
        self._working: dict[tuple[str, str], asyncio.Future[Any]] = {}  # by that id and the one of the call
        self._url = ""  # empty: there is no window to come to
        self.token = ""  # empty: nobody is let in
        self._here: dict[str, tuple[str, float]] = {}  # by the id of its `specter mcp`: its name, when it last did something
        self._last: dict[str, Any] | None = None

    def _slice(self) -> dict[str, Any]:
        return {"enabled": bool(self.token), "names": sorted({name for name, _ in self._here.values()}), "last": self._last}

    def snapshot(self, send: Send) -> None:
        with self._lock:
            send({"type": "assistant", "assistant": self._slice()})

    def _publish(self) -> None:
        with self._lock:
            self.snapshot(self._hub.publish)

    # ---- letting them in ---------------------------------------------------------------

    def open(self, url: str) -> None:
        """The window is served at this address from now on."""
        self._url = url
        if self._settings.value.assistants:
            self._invite()

    def allow(self, on: bool) -> None:
        self._settings.update(assistants=on)
        self._hub.publish({"type": "settings", "settings": self._settings.describe()})
        if on:
            self._invite()
        else:
            self._withdraw()

    def _invite(self) -> None:
        token = secrets.token_urlsafe(32)
        invitation = {"url": self._url, "token": token, "version": __version__, "pid": os.getpid(),
                      "began": psutil.Process().create_time(), "since": time.time()}
        new = self._file.with_suffix(".new")
        try:
            self._file.parent.mkdir(0o700, parents=True, exist_ok=True)
            new.unlink(missing_ok=True)
            with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
                json.dump(invitation, file)
            os.replace(new, self._file)
            for other in self._file.parent.glob("assistant*.json"):
                if living(other) == {}:  # its window has crashed
                    other.unlink(missing_ok=True)
        except OSError as e:
            log.warning("assistants cannot be let in", exc_info=True)
            raise AppError(f"{self._file} cannot be written: {e.strerror}. Assistants look there for the window.") from e
        with self._lock:
            self.token = token
            self._publish()

    def _withdraw(self) -> None:
        with self._lock:
            self.token = ""
            self._here = {}
            self._publish()
        try:
            self._file.unlink(missing_ok=True)
        except OSError:
            log.warning("%s could not be deleted", self._file, exc_info=True)

    def close(self) -> None:
        if self.token:
            self._withdraw()

    # ---- what they do ---------------------------------------------------------------------

    def did(self, text: str) -> None:
        """An assistant has done this."""
        self._console.add("assistant", text)
        with self._lock:
            self._last = {"text": text, "t": time.time()}
            self._publish()

    def refused(self, text: str, why: str) -> None:
        """An assistant could not do this because of something that only the user can change: the window tells them."""
        self._console.add("assistant", f"{text}: {why}")
        with self._lock:
            self._last = {"text": text, "t": time.time(), "refused": why}
            self._publish()

    async def call(self, session: str, name: str, tool: str, arguments: dict[str, Any], call: str = "") -> dict[str, Any]:
        """Use a tool for the assistant `name`; the answer as the protocol has it. `call`: how `cancel` can name it."""
        from mcp.server.mcpserver.exceptions import ToolError

        with self._lock:
            new = session not in self._here
            self._here[session] = name, time.monotonic()
        if new:
            self._console.add("assistant", f"{name} works here now")
            self._publish()
            self._watch(session)
        key = session, call or uuid.uuid4().hex
        work = self._working[key] = asyncio.ensure_future(self._server_of(session).call_tool(tool, arguments))
        try:
            result = await work
        except ToolError as e:
            return _error(str(e))
        except asyncio.CancelledError:
            if not work.cancelled():  # it is this call that ends: Specter does
                raise
            return _error("It was given up.")
        finally:
            self._working.pop(key, None)
        return dict(result.model_dump(mode="json", by_alias=True, exclude_none=True))

    def _server_of(self, session: str) -> MCPServer:
        server = self._servers.pop(session, None)
        if server is None:
            assert self.tools is not None
            server = self.tools()
        self._servers[session] = server  # the last one is the one used last
        while len(self._servers) > MAX_KEPT:
            self._servers.pop(next(iter(self._servers)))
        return server

    def cancel(self, session: str, call: str = "") -> None:
        """The assistant does not wait any more: for this call, or for any."""
        for (whose, which), work in list(self._working.items()):
            if whose == session and call in ("", which):
                work.get_loop().call_soon_threadsafe(work.cancel)

    def leave(self, session: str) -> None:
        self.cancel(session)
        self._servers.pop(session, None)
        self._not_here(session)

    def _not_here(self, session: str) -> None:
        with self._lock:
            gone = self._here.pop(session, None)
        if gone:
            self._console.add("assistant", f"{gone[0]} has left")
            self._publish()

    def _watch(self, session: str) -> None:
        with self._lock:
            if session not in self._here:
                return
            left = self._here[session][1] + QUIET_S - time.monotonic()
        if left <= 0:
            self._not_here(session)
            return
        timer = threading.Timer(left, self._watch, (session,))
        timer.daemon = True
        timer.start()


def _error(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": True}


def command() -> list[str]:
    """What an assistant has to start."""
    program = Path(sys.executable)
    if getattr(sys, "frozen", False):
        return [str(program.with_name("specter-cli" + program.suffix)), "mcp"]
    script = program.with_name("specter" + program.suffix)
    return [str(script), "mcp"] if script.is_file() else [str(program), "-m", "specter_app", "mcp"]
