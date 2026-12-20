"""The script that runs, its breakpoints, and the console."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Response
from pydantic import Field

from specter_app.routes.common import OK, Body, Ctx, png
from specter_app.services.scripts import script_api

router = APIRouter()


class RunTest(Body):
    test: str
    stop_on_entry: bool = False
    update_pictures: bool = False


class Control(Body):
    command: Literal["pause", "resume", "step", "next", "finish", "stop"]


class BreakpointAt(Body):
    line: Annotated[int, Field(gt=0)]
    condition: str = Field("", max_length=10_000)


class Breakpoints(Body):
    file: str
    breakpoints: list[BreakpointAt]
    text: str | None = None  # of the editor, when it is not saved


class Expression(Body):
    expression: str = Field(max_length=10_000)
    frame: int = Field(0, ge=0)


@router.post("/script/run")
def run_test(ctx: Ctx, body: RunTest) -> dict[str, bool]:
    ctx.scripts.run_test(body.test, body.stop_on_entry, body.update_pictures)
    return OK


@router.post("/script/control")
def control(ctx: Ctx, body: Control) -> dict[str, bool]:
    ctx.scripts.control(body.command)
    return OK


@router.put("/script/breakpoints")
def set_breakpoints(ctx: Ctx, body: Breakpoints) -> dict[str, bool]:
    ctx.scripts.set_breakpoints(body.file, [{"line": b.line, "condition": b.condition} for b in body.breakpoints], body.text)
    return OK


@router.post("/script/evaluate")
def evaluate(ctx: Ctx, body: Expression) -> dict[str, Any]:
    return ctx.scripts.evaluate(body.expression, body.frame)


@router.get("/script/api")
def get_script_api() -> list[dict[str, str]]:
    """What a script can do with its `m`, for the editor."""
    return script_api()


@router.post("/console/clear")
def clear_console(ctx: Ctx) -> dict[str, bool]:
    ctx.console.clear()
    return OK


@router.get("/console/pictures/{picture}.png")
def get_console_picture(ctx: Ctx, picture: int) -> Response:
    return png(ctx.console.picture(picture))
