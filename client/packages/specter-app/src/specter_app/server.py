"""The FastAPI app: security first, then the API, then the built page.

Security (every HTTP request and WebSocket, no exceptions):
  * `Host` must be `127.0.0.1:<port>` or `localhost:<port>` (stops DNS rebinding);
  * `Origin`, when sent, must be `http://<that host>` (stops other web pages using the API);
  * the launch token must come in the `X-Specter-Token` header or the cookie.
The one way in without either is `GET /?token=<token>`, which sets the cookie and serves the page.
The API runs scripts and starts programs, so none of these is optional.
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qs

import grpc
from fastapi import FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

from specter.client import AttachException, rpc_message
from specter.record.names_file import NamesError
from specter.suite import FileChanged, FileMissing, SuiteError
from specter_app.context import AppContext
from specter_app.errors import AppError, Cancelled, Exists, Missing, NotNow
from specter_app.events import Message
from specter_app.routes import router
from specter_app.routes.assistant import FOR_ASSISTANTS
from specter_app.routes.common import PLACES

log = logging.getLogger(__name__)

TOKEN_HEADER = "x-specter-token"
DEFAULT_WEB_DIST = Path(__file__).resolve().parent / "web_dist"

NOT_BUILT_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Specter</title></head>
<body style="font-family: sans-serif; margin: 3rem;">
<h1>Specter</h1>
<p>The page is not built: run <code>npm --prefix web ci &amp;&amp; npm --prefix web run build</code> in the client folder.</p>
</body></html>
"""


def token_cookie(port: int) -> str:
    """The cookie's name. A browser sends a cookie to every port of a computer, so two Specters must not share one."""
    return f"specter_token_{port}"


def _same(given: str | None, expected: str) -> bool:
    return given is not None and secrets.compare_digest(given.encode(), expected.encode())


class SecurityMiddleware:
    """Pure ASGI, so that it covers WebSockets as well as HTTP."""

    def __init__(self, app: ASGIApp, token: str, port: int, assistant: Callable[[], str] = str):
        """`assistant`: the token that only opens what assistants use, or ""."""
        self.app = app
        self.token = token
        self.assistant = assistant
        self.cookie = token_cookie(port)
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _refusal(self, scope: Scope) -> str | None:
        """Why this request is refused (a fixed text, never anything the client sent), or None."""
        conn = HTTPConnection(scope)
        host = conn.headers.get("host", "").lower()
        if host not in self.hosts:
            return "Host not allowed"
        origin = conn.headers.get("origin")
        if origin is not None and origin != f"http://{host}":
            return "Origin not allowed"
        if _same(conn.headers.get(TOKEN_HEADER), self.token) or _same(conn.cookies.get(self.cookie), self.token):
            return None
        if scope["path"] in FOR_ASSISTANTS and (theirs := self.assistant()) and _same(conn.headers.get(TOKEN_HEADER), theirs):
            return None
        if scope["type"] == "http" and scope["method"] == "GET" and scope["path"] == "/":
            given = parse_qs(conn.url.query).get("token")
            if given and _same(given[0], self.token):
                return None
        return "A valid token is required"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        reason = self._refusal(scope)
        if reason is None:
            await self.app(scope, receive, send)
        elif scope["type"] == "websocket":
            await receive()  # the connect message; closing before accepting answers 403
            await send({"type": "websocket.close", "code": 1008})
        else:
            await JSONResponse({"message": reason}, status_code=403)(scope, receive, send)


def _answers(app: FastAPI) -> None:
    """How errors are answered: `{message}`, written for the user, and for some a `code` the page acts on."""

    def answer(status: int, message: str, **more: str) -> JSONResponse:
        return JSONResponse({"message": message, **more}, status_code=status)

    kinds: tuple[tuple[type[Exception], int, dict[str, str]], ...] = (
        (AppError, 400, {}), (SuiteError, 400, {}), (NamesError, 400, {}), (AttachException, 400, {}),
        (NotNow, 409, {"code": "not_now"}), (Cancelled, 409, {"code": "cancelled"}),
        (Exists, 409, {"code": "exists"}), (FileChanged, 409, {"code": "changed"}),
        (Missing, 404, {}), (FileMissing, 404, {}),
    )
    for kind, status, more in kinds:
        async def handler(request: Request, exc: Exception, status: int = status,
                          more: dict[str, str] = more) -> JSONResponse:
            return answer(status, str(exc), **more)

        app.add_exception_handler(kind, handler)

    @app.exception_handler(grpc.RpcError)
    async def _rpc(request: Request, exc: grpc.RpcError) -> JSONResponse:
        return answer(400, rpc_message(exc))

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Only where and why: FastAPI's default also repeats the input.
        return answer(422, "; ".join(f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg']}" for e in exc.errors()))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.error("%s %s failed", request.method, request.url.path, exc_info=exc)
        return answer(500, f"Something went wrong in Specter ({type(exc).__name__}). The log has the details.")


def _dumps(message: Message) -> str:
    return json.dumps(message, ensure_ascii=False, separators=(",", ":"))


async def _events(websocket: WebSocket, ctx: AppContext) -> None:
    """Everything the page shows: first the whole state, then every change."""
    # Subscribed before the state is described, so that no change falls between the two.
    subscription = ctx.hub.subscribe()
    tasks: list[asyncio.Task[None]] = []

    async def pump() -> None:
        while True:
            await websocket.send_text(_dumps(await subscription.queue.get()))

    async def watch_for_disconnect() -> None:
        while (await websocket.receive())["type"] != "websocket.disconnect":
            pass

    def describe() -> None:
        subscription.send({"type": "settings", "settings": ctx.settings.describe()})
        for service in ctx.services:
            service.snapshot(subscription.send)
        subscription.send({"type": "ready"})

    try:
        await websocket.accept()
        tasks = [asyncio.create_task(pump()), asyncio.create_task(watch_for_disconnect())]
        await asyncio.to_thread(describe)  # the services' locks must not stop the loop
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        ctx.hub.discard(subscription)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def create_app(ctx: AppContext, token: str, port: int, web_dist: Path = DEFAULT_WEB_DIST) -> FastAPI:
    app = FastAPI(title="Specter", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ctx, app.state.places = ctx, asyncio.Semaphore(PLACES)
    _answers(app)
    app.include_router(router, prefix="/api")

    @app.websocket("/api/events")
    async def events(websocket: WebSocket) -> None:
        await _events(websocket, ctx)

    index = web_dist / "index.html"

    @app.get("/", include_in_schema=False)
    def _index(request: Request) -> Response:
        # How the page looked comes with it, so that it is drawn like that from the start. The browser's own storage
        # forgets it: it belongs to the address, and the port is another one every time.
        kept = json.dumps(ctx.settings.value.page).replace("<", "\\u003c")
        html = index.read_text(encoding="utf-8") if index.is_file() else NOT_BUILT_HTML
        response: Response = HTMLResponse(
            html.replace("</head>", f'<script id="kept" type="application/json">{kept}</script></head>', 1))
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        if _same(request.query_params.get("token"), token):
            response.set_cookie(token_cookie(port), token, httponly=True, samesite="strict", path="/")
        return response

    if web_dist.is_dir():
        app.mount("/", StaticFiles(directory=web_dist), name="web")

    app.add_middleware(SecurityMiddleware, token=token, port=port, assistant=lambda: ctx.assistant.token)
    return app
