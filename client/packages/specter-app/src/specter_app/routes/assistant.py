"""AI assistants: letting them in, how to connect one, and what `specter mcp` asks of this window."""
from __future__ import annotations

import json
import shlex
import subprocess
import sys
from typing import Any

from fastapi import APIRouter
from pydantic import Field, JsonValue

from specter_app.errors import NotNow
from specter_app.routes.common import OK, Body, Ctx
from specter_app.services.assistant import command

router = APIRouter(prefix="/assistant")
# What the token of the invitation opens (see `server.SecurityMiddleware`); the rest is for the page.
FOR_ASSISTANTS = ("/api/assistant/call", "/api/assistant/cancel", "/api/assistant/leave")


class Allow(Body):
    on: bool


class Call(Body):
    session: str = Field(min_length=1, max_length=100)
    name: str = Field(max_length=100)
    tool: str = Field(max_length=100)
    arguments: dict[str, JsonValue]
    call: str = Field("", max_length=100)  # what `Cancel` names it by


class Cancel(Body):
    session: str
    call: str = Field(min_length=1)


class Leave(Body):
    session: str


@router.get("")
def how_to_connect() -> dict[str, Any]:
    words = command()
    line = subprocess.list2cmdline(words) if sys.platform == "win32" else shlex.join(words)
    server = {"command": words[0], "args": words[1:]}
    return {"claude": f"claude mcp add specter -- {line}", "json": json.dumps({"mcpServers": {"specter": server}}, indent=2)}


@router.put("")
def allow(ctx: Ctx, body: Allow) -> dict[str, bool]:
    ctx.assistant.allow(body.on)
    return OK


@router.post("/call")
async def call(ctx: Ctx, body: Call) -> dict[str, Any]:
    if not ctx.assistant.token:
        raise NotNow("Specter's window does not let assistants in.")
    return await ctx.assistant.call(body.session, body.name, body.tool, dict(body.arguments), body.call)


@router.post("/cancel")
def cancel(ctx: Ctx, body: Cancel) -> dict[str, bool]:
    ctx.assistant.cancel(body.session, body.call)
    return OK


@router.post("/leave")
def leave(ctx: Ctx, body: Leave) -> dict[str, bool]:
    ctx.assistant.leave(body.session)
    return OK
