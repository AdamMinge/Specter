"""The application: starting it, attaching to it, letting go of it."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import Field

from specter.client import Program
from specter_app.routes.common import Body, Ctx
from specter_app.services.connection import processes

router = APIRouter()


class Launch(Body):
    path: str
    args: str = ""
    subprocess: str = ""
    folder: str = ""
    environment: dict[str, str] = {}
    start_timeout: Annotated[float, Field(ge=0)] = Program.start_timeout
    close_timeout: Annotated[float, Field(ge=0)] = Program.close_timeout


class Attach(Body):
    pid: int


class Reach(Body):
    host: str
    port: Annotated[int, Field(ge=1, le=65535)]
    token: str = ""


class Disconnect(Body):
    stop_app: bool = False


@router.get("/processes")
def get_processes() -> list[dict[str, Any]]:
    return processes()


@router.post("/connection/launch")
def launch(ctx: Ctx, body: Launch) -> dict[str, Any]:
    ctx.connection.launch(Program(**body.model_dump()))
    return ctx.connection.state()


@router.post("/connection/attach")
def attach(ctx: Ctx, body: Attach) -> dict[str, Any]:
    ctx.connection.attach(body.pid)
    return ctx.connection.state()


@router.post("/connection/reach")
def reach(ctx: Ctx, body: Reach) -> dict[str, Any]:
    ctx.connection.reach(body.host, body.port, body.token)
    return ctx.connection.state()


@router.post("/connection/disconnect")
def disconnect(ctx: Ctx, body: Disconnect) -> dict[str, Any]:
    ctx.connection.disconnect(body.stop_app)
    return ctx.connection.state()
