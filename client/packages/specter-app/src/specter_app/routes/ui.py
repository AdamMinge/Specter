"""Specter itself: its settings, its window, and what the page asks of the desktop."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import Field, JsonValue

from specter.client.hosts import ip_address
from specter_app import __version__, desktop
from specter_app.errors import AppError
from specter_app.routes.common import OK, Body, Ctx

router = APIRouter()


class Settings(Body):
    library: str
    host: str = Field(min_length=1)
    port: int = Field(gt=0, le=65535)


class Dialog(Body):
    kind: Literal["app", "library", "folder"]
    start: str = ""


class Kept(Body):
    values: dict[Annotated[str, Field(pattern=r"^[a-z.]{1,40}$")], JsonValue]


class Unsaved(Body):
    unsaved: bool
    files: list[str] = []  # those of the suite whose text is not saved; the recording may be unsaved too


@router.get("/about")
def about(ctx: Ctx) -> dict[str, Any]:
    return {"version": __version__, "fake": ctx.fake, "dialogs": ctx.window is not None}


@router.put("/settings")
def put_settings(ctx: Ctx, body: Settings) -> dict[str, Any]:
    try:
        host = ip_address(body.host)
    except ValueError as e:
        raise AppError(str(e)) from None
    ctx.settings.save(library=body.library, host=host, port=body.port)
    settings = ctx.settings.describe()
    ctx.hub.publish({"type": "settings", "settings": settings})
    return settings


@router.post("/dialog")
def dialog(ctx: Ctx, body: Dialog) -> dict[str, str | None]:
    if ctx.window is None:
        raise AppError("Type the path: choosing files needs Specter's own window.")
    return {"path": desktop.choose(ctx.window, body.kind, body.start)}


@router.put("/ui/kept")
def keep(ctx: Ctx, body: Kept) -> dict[str, bool]:
    """How the page looks, for the next start."""
    ctx.settings.keep(body.values)
    return OK


@router.post("/ui/unsaved")
def unsaved(ctx: Ctx, body: Unsaved) -> dict[str, bool]:
    ctx.unsaved, ctx.suites.unsaved = body.unsaved, body.files
    return OK


@router.post("/ui/open-folder")
def open_folder(ctx: Ctx) -> dict[str, bool]:
    desktop.open_folder(ctx.suites.suite.path)  # never a path from the page
    return OK
