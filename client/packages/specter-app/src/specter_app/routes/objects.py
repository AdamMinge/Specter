"""The objects of the application: the selected one, its picture, and picking another one."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from pydantic import JsonValue

from specter_app.routes.common import ASKS_THE_APPLICATION, OK, Body, Ctx, png

router = APIRouter(dependencies=[ASKS_THE_APPLICATION])


class Selection(Body):
    id: str | None
    scope: Literal["object", "window"] = "object"


class Value(Body):
    value: JsonValue


class Call(Body):
    method: str
    args: list[JsonValue] = []


class Find(Body):
    query: str


class Point(Body):
    x: float
    y: float


class On(Body):
    on: bool


@router.post("/selection")
def select(ctx: Ctx, body: Selection) -> dict[str, Any] | None:
    return ctx.inspector.select(body.id, body.scope)


@router.get("/objects/{object_id}/methods")
def get_methods(ctx: Ctx, object_id: str) -> list[dict[str, Any]]:
    return ctx.objects.methods(object_id)


@router.get("/objects/{object_id}/items")
def get_items(ctx: Ctx, object_id: str, parent: str = "", first_row: Annotated[int, Query(ge=0)] = 0,
              rows: Annotated[int, Query(ge=1, le=1000)] = 200) -> dict[str, Any]:
    return ctx.contents.items(object_id, parent, first_row, rows)


@router.put("/objects/{object_id}/properties/{name}")
def set_property(ctx: Ctx, object_id: str, name: str, body: Value) -> dict[str, bool]:
    ctx.objects.set_property(object_id, name, body.value)
    return OK


@router.post("/objects/{object_id}/call")
def call_method(ctx: Ctx, object_id: str, body: Call) -> dict[str, bool]:
    ctx.objects.call(object_id, body.method, body.args)
    return OK


@router.post("/find")
def find(ctx: Ctx, body: Find) -> list[str]:
    return ctx.objects.find(body.query)


@router.post("/find/shown")
def look(ctx: Ctx, body: Find) -> dict[str, Any]:
    return ctx.finder.look(body.query)


@router.get("/find/{seq}.png")
def get_found(ctx: Ctx, seq: int) -> Response:
    return png(ctx.finder.picture(seq))


@router.get("/preview/{seq}.png")
def get_preview(ctx: Ctx, seq: int) -> Response:
    return png(ctx.inspector.picture(seq))


@router.post("/preview/pick")
def pick(ctx: Ctx, body: Point) -> dict[str, str]:
    return {"id": ctx.inspector.pick_at(body.x, body.y)}


@router.post("/marker")
def marker(ctx: Ctx, body: On) -> dict[str, bool]:
    ctx.inspector.mark(body.on)
    return OK
