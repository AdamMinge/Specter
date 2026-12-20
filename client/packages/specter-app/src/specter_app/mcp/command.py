"""`specter mcp`: what an assistant starts, and speaks to over stdin and stdout."""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import threading
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.context import Context
from mcp_types import CallToolResult, TextContent

from specter.client.programs import remember_environment
from specter.suite import SuiteError
from specter_app import __version__
from specter_app.app import FAKE_ENV, Shutdown, log_to_file, stop_on_signals
from specter_app.context import fake_context, make_context
from specter_app.errors import AppError
from specter_app.mcp.bridge import ANSWER_S, Window, WindowGone, WindowLost, WindowSlow, find_window
from specter_app.mcp.server import make_server
from specter_app.mcp.session import Session
from specter_app.settings import home_folder

log = logging.getLogger(__name__)

HEARTBEAT_S = 5.0
IN = "(You work in Specter's window now, together with the user: the same application, suite and recording.)"
OUT = ("(Specter's window is closed, or does not let assistants in any more. You work without it now, with a suite of your own. "
       "An application that it had started has ended with it.)")
NOT_YET = "{tool} did nothing yet, because it would change something where you have not looked. This is how it is here:"
SLOW = (f"Specter's window did not answer for {ANSWER_S / 60:g} minutes, so {{tool}} was given up. Whether it was done is not known: look "
        "before you do it again.")
UNKNOWN = "The connection broke while {tool} was at work there. Whether it was done is not known: look before you do it again."


class AssistantServer(MCPServer):
    """The tools, over services of its own or in the open window: there whenever it lets assistants in, unless something
    was begun here that would be lost."""

    session: Session
    home: Path | None = None  # where to look for a window; None: nowhere
    knows_its_place = False  # an assistant that was given a suite, or has done something, expects to go on there

    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self._id = uuid.uuid4().hex
        self._window: Window | None = None

    def _look(self) -> Window | None:
        ctx = self.session.ctx
        if self.home is None or len(self.session.steps) or ctx.connection.state()["state"] in ("connected", "connecting"):
            return None
        return find_window(self.home, self._window)

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None = None) -> Any:
        async with _heartbeat(context):
            return await self._call(name, arguments, context)

    async def _call(self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None) -> Any:
        """In the window or here. Another place has another suite and another application: what would change something waits
        there until the assistant was told."""
        before, knew = self._window, self.knows_its_place
        self._window, self.knows_its_place = self._look(), True
        reads = await self._reads(name)
        news = ""
        if self._window is not None:
            if before is None or before.token != self._window.token:
                news = IN
            try:
                if news and knew and not reads:
                    return _not_yet(news, name, await self._there("status", {}, context))
                return _with(news, await self._there(name, arguments, context))
            except WindowSlow:
                return _error(news, SLOW.format(tool=name))
            except WindowGone:
                self._window = None
            except WindowLost:
                self._window = None
                if not reads:
                    return _error(news, UNKNOWN.format(tool=name), OUT)
        news = OUT if before is not None else ""
        if news and not reads:
            return _not_yet(news, name, await super().call_tool("status", {}, context))
        return _with(news, await super().call_tool(name, arguments, context))

    async def _there(self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None) -> CallToolResult:
        window, call = self._window, uuid.uuid4().hex
        assert window is not None
        try:
            return await asyncio.to_thread(window.call, self._id, _name_of(context), name, arguments, call)
        except (asyncio.CancelledError, WindowSlow):  # it is not to go on there, and keep others from what they want to do
            threading.Thread(target=window.cancel, args=(self._id, call), daemon=True).start()
            raise

    async def _reads(self, name: str) -> bool:
        tool = next((t for t in await self.list_tools() if t.name == name), None)
        return tool is None or bool(tool.annotations and tool.annotations.read_only_hint)

    def leave(self) -> None:
        if self._window is not None:
            self._window.leave(self._id)


def _with(news: str, result: Any) -> Any:
    if news and isinstance(result, CallToolResult):
        result.content.insert(0, TextContent(type="text", text=news))
    return result


def _not_yet(news: str, name: str, status: Any) -> CallToolResult:
    return _error(news, NOT_YET.format(tool=name), *(part.text for part in status.content if isinstance(part, TextContent)))


def _error(*said: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text="\n".join(filter(None, said)))], is_error=True)


def _name_of(context: Context[Any, Any] | None) -> str:
    """What the assistant's program calls itself: "claude-code"."""
    params = context.session.client_params if context is not None else None
    info = params.client_info if params is not None else None
    return ((info.title or info.name) if info is not None else "")[:100] or "An assistant"


@asynccontextmanager
async def _heartbeat(context: Context[Any, Any] | None) -> AsyncIterator[None]:
    """Tell now and then that the tool still works: some assistants give up on one that says nothing."""
    async def beat() -> None:
        assert context is not None
        for n in range(1, 10_000):
            await asyncio.sleep(HEARTBEAT_S)
            await context.report_progress(n, message="still working")

    task = asyncio.create_task(beat()) if context is not None else None
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def serve(suite: str = "", library: str = "", alone: bool = False, debug: bool = False) -> int:
    """Answer until stdin ends, or a signal comes; the exit code."""
    remember_environment()
    home = home_folder()
    ctx = fake_context() if os.environ.get(FAKE_ENV) == "1" else make_context(home, save_settings=False)
    shutdown = Shutdown(ctx)
    try:
        if library:
            ctx.settings.value.library = str(Path(library).absolute())
        if suite:
            ctx.suites.open(str(Path(suite).absolute()))
    except (AppError, SuiteError) as e:
        print(f"specter: {e}", file=sys.stderr)
        shutdown()
        return 2
    session = Session(ctx)
    server = make_server(session, AssistantServer)
    server.session = session
    server.home = None if alone else home
    server.knows_its_place = bool(suite)

    def end(stop: threading.Event) -> None:
        stop.wait()
        server.leave()
        shutdown()
        os._exit(0)  # the thread that reads stdin cannot be interrupted, nor one that waits for an answer

    async def answer() -> None:
        try:
            await server.run_stdio_async()
        finally:
            stop.set()  # whoever asked is gone: what still works for them is not waited for

    with log_to_file(home, debug, "assistant"), stop_on_signals() as stop:
        log.info("Specter %s for an assistant started", __version__)
        threading.Thread(target=end, args=(stop,), name="specter-signals", daemon=True).start()
        try:
            asyncio.run(answer())
        finally:
            server.leave()
            shutdown()
    return 0
