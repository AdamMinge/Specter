"""The way from `specter mcp` into the window of Specter that is open."""
from __future__ import annotations

import http.client
import json
import logging
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from mcp_types import CallToolResult

from specter_app import __version__
from specter_app.server import TOKEN_HEADER
from specter_app.services.assistant import INVITATIONS, living

log = logging.getLogger(__name__)

ANSWER_S = 300.0  # longer than any tool takes: one may wait twice for its `timeout`


class WindowGone(Exception):
    """There is no window (any more) that lets assistants in. It was not asked for anything."""


class WindowLost(Exception):
    """The window was asked, and did not answer: whether it did what it was asked is not known."""


class WindowSlow(Exception):
    """The window is there, and has not answered in `ANSWER_S`: whether it does what it was asked is not known."""


class Window:
    def __init__(self, url: str, token: str):
        self.url, self.token = url, token
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # this computer, whatever proxy is set

    def _ask(self, path: str, data: dict[str, Any], timeout: float) -> Any:
        request = urllib.request.Request(f"{self.url}/api/assistant/{path}", json.dumps(data).encode(), {
            "Content-Type": "application/json", TOKEN_HEADER: self.token})
        try:
            with self._opener.open(request, timeout=timeout) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as e:
            if e.code in (403, 409):  # they are not let in any more, or it is another program by now
                raise WindowGone from e
            raise
        except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
            if isinstance(e, urllib.error.URLError) and isinstance(e.reason, ConnectionRefusedError):
                raise WindowGone from e
            if isinstance(e, TimeoutError):
                raise WindowSlow from e
            raise WindowLost from e

    def call(self, session: str, name: str, tool: str, arguments: dict[str, Any], call: str) -> CallToolResult:
        """`call`: an id, for `cancel`."""
        return CallToolResult.model_validate(self._ask(
            "call", {"session": session, "name": name, "tool": tool, "arguments": arguments, "call": call}, ANSWER_S))

    def cancel(self, session: str, call: str) -> None:
        """Nobody waits for the answer any more."""
        self._tell("cancel", {"session": session, "call": call})

    def leave(self, session: str) -> None:
        self._tell("leave", {"session": session})

    def _tell(self, path: str, data: dict[str, Any]) -> None:
        try:
            self._ask(path, data, 2)
        except (WindowGone, WindowLost, WindowSlow, OSError):
            pass


def find_window(home: Path, before: Window | None = None) -> Window | None:
    """The open window that lets assistants in: the one the assistant is in (`before`), else the one that invited last. One
    of another version has other tools, so it does not count."""
    there = [i for i in map(living, home.glob(INVITATIONS)) if i and i.get("version") == __version__ and {"url", "token"} <= set(i)]
    if before is not None and before.token in [i["token"] for i in there]:
        return before
    newest = max(there, key=lambda i: float(i.get("since", 0)), default=None)
    return None if newest is None else Window(str(newest["url"]), str(newest["token"]))
