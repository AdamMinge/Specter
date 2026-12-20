"""The recording."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import Field, JsonValue

from specter_app.routes.common import ASKS_THE_APPLICATION, OK, Body, Ctx

router = APIRouter()


class Start(Body):
    keep: bool = False


class Addition(Body):
    action: Literal["checkProperty", "checkExists", "checkMissing", "checkCell", "checkTable", "checkPicture", "comment",
                    "screenshot"]
    args: dict[str, JsonValue] = {}


class Add(Body):
    additions: list[Addition] = Field(min_length=1)
    object: str | None = None
    after: int | None = None


class Move(Body):
    seqs: list[int]
    after: int | None


class Change(Body):
    args: dict[str, JsonValue] | None = None
    object: str | None = None


class Seqs(Body):
    seqs: list[int]


class RenameObject(Body):
    query: str
    name: str


class Save(Body):
    name: str
    overwrite: bool = False


class Run(Body):
    stop_on_entry: bool = False


@router.post("/recorder/start")
def start_recording(ctx: Ctx, body: Start) -> dict[str, bool]:
    ctx.recorder.start(body.keep)
    return OK


@router.post("/recorder/stop")
def stop_recording(ctx: Ctx) -> dict[str, bool]:
    ctx.recorder.stop()
    return OK


@router.post("/recorder/clear")
def clear_recording(ctx: Ctx) -> dict[str, bool]:
    ctx.recorder.clear()
    return OK


@router.post("/recorder/add", dependencies=[ASKS_THE_APPLICATION])
def add_to_recording(ctx: Ctx, body: Add) -> dict[str, list[int]]:
    return {"seqs": ctx.recorder.add_all([(a.action, dict(a.args)) for a in body.additions], body.object, body.after)}


@router.post("/recorder/move")
def move_recorded(ctx: Ctx, body: Move) -> dict[str, bool]:
    ctx.recorder.move(body.seqs, body.after)
    return OK


@router.put("/recorder/events/{seq}", dependencies=[ASKS_THE_APPLICATION])
def change_recorded(ctx: Ctx, seq: int, body: Change) -> dict[str, bool]:
    ctx.recorder.change(seq, body.args, body.object)
    return OK


@router.post("/recorder/remove")
def remove_from_recording(ctx: Ctx, body: Seqs) -> dict[str, bool]:
    ctx.recorder.remove(body.seqs)
    return OK


@router.post("/recorder/undo")
def undo(ctx: Ctx) -> dict[str, bool]:
    ctx.recorder.undo()
    return OK


@router.post("/recorder/redo")
def redo(ctx: Ctx) -> dict[str, bool]:
    ctx.recorder.redo()
    return OK


@router.post("/recorder/rename")
def rename_recorded(ctx: Ctx, body: RenameObject) -> dict[str, bool]:
    ctx.recorder.rename(body.query, body.name)
    return OK


@router.get("/recorder/script")
def get_recorded_script(ctx: Ctx) -> dict[str, str]:
    return ctx.recorder.script()


@router.post("/recorder/save")
def save_recording(ctx: Ctx, body: Save) -> dict[str, str]:
    return {"test": ctx.recorder.save(body.name, body.overwrite)}


@router.post("/recorder/snippet")
def get_snippet(ctx: Ctx) -> dict[str, str]:
    return {"text": ctx.recorder.snippet()}


@router.post("/recorder/run")
def run_recording(ctx: Ctx, body: Run) -> dict[str, bool]:
    ctx.scripts.run_recording(body.stop_on_entry)
    return OK
