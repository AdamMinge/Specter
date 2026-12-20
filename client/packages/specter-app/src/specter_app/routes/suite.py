"""The suite: its files, its object map, and the runs of its tests."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Response
from pydantic import Field

from specter.client import Program
from specter.suite import AppConfig, RunSettings
from specter_app import desktop
from specter_app.errors import AppError
from specter_app.routes.common import OK, Body, Ctx, png

router = APIRouter()


class OpenSuite(Body):
    path: str
    create: bool = False
    anyway: bool = False  # the user knows that unsaved text is lost


class CloseSuite(Body):
    anyway: bool = False


class AppSettings(Body):
    path: str = ""
    args: str = ""
    subprocess: str = ""
    folder: str = ""
    environment: dict[str, str] = {}
    start_timeout: Annotated[float, Field(ge=0)] = Program.start_timeout
    close_timeout: Annotated[float, Field(ge=0)] = Program.close_timeout
    restart: bool = True


class FileText(Body):
    text: str
    etag: str | None = None


class CheckNames(Body):
    again: bool = False  # also when nothing has changed since the last time


class CheckFile(Body):
    file: str
    text: str
    unsaved: dict[str, str] = {}  # what the editor has of other files: {name: text}


class ChangeName(Body):
    query: str | None = None
    rename: str | None = None


class NewName(Body):
    name: str


class Settings(Body):
    timeout: Annotated[float, Field(ge=0)]
    retries: Annotated[int, Field(ge=0, le=20)]
    keep_runs: Annotated[int, Field(ge=0)]


class RunTests(Body):
    tests: list[str] | None = None
    tags: list[str] = []
    trace: bool = False
    retries: int | None = Field(None, ge=0, le=20)
    update_pictures: bool = False


class Accept(Body):
    test: str
    entry: int  # its place in the entries of the test


@router.post("/suite/open")
def open_suite(ctx: Ctx, body: OpenSuite) -> dict[str, bool]:
    ctx.suites.open(body.path, body.create, body.anyway)
    return OK


@router.post("/suite/close")
def close_suite(ctx: Ctx, body: CloseSuite | None = None) -> dict[str, bool]:
    ctx.suites.close_suite(body is not None and body.anyway)
    return OK


@router.put("/suite/app")
def set_app(ctx: Ctx, body: AppSettings) -> dict[str, bool]:
    ctx.suites.set_app(AppConfig(**body.model_dump()))
    return OK


@router.post("/suite/tests/{name}")
def add_test(ctx: Ctx, name: str) -> dict[str, str]:
    return {"test": ctx.suites.add_test(name)}


@router.delete("/suite/tests/{name}")
def delete_test(ctx: Ctx, name: str) -> dict[str, bool]:
    ctx.suites.delete_test(name)
    return OK


@router.post("/suite/tests/{name}/copy")
def copy_test(ctx: Ctx, name: str, body: NewName) -> dict[str, str]:
    return {"test": ctx.suites.copy_test(name, body.name)}


@router.post("/suite/tests/{name}/rename")
def rename_test(ctx: Ctx, name: str, body: NewName) -> dict[str, str]:
    return {"test": ctx.suites.rename_test(name, body.name)}


@router.put("/suite/settings")
def set_settings(ctx: Ctx, body: Settings) -> dict[str, bool]:
    ctx.runs.set_settings(RunSettings(**body.model_dump()))
    return OK


@router.get("/suite/search")
def search(ctx: Ctx, text: str) -> dict[str, Any]:
    return ctx.suites.search(text)


@router.get("/suite/files/{name}")
def get_file(ctx: Ctx, name: str) -> dict[str, str]:
    return ctx.suites.read(name)


@router.put("/suite/files/{name}")
def put_file(ctx: Ctx, name: str, body: FileText) -> dict[str, str]:
    return ctx.suites.write(name, body.text, body.etag)


@router.post("/suite/check")
def check_file(ctx: Ctx, body: CheckFile) -> list[dict[str, Any]]:
    """What cannot work in a file as it is in the editor, without running it."""
    return ctx.suites.check(body.file, body.text, body.unsaved)


@router.get("/suite/names")
def get_names(ctx: Ctx) -> list[dict[str, Any]]:
    return ctx.suites.names()


@router.post("/suite/names/check")
def check_names(ctx: Ctx, body: CheckNames) -> dict[str, bool]:
    """Look for all names in the application. What is found is told in messages ("names_search")."""
    ctx.names_search.start(body.again)
    return OK


@router.post("/suite/names/check/stop")
def stop_checking_names(ctx: Ctx) -> dict[str, bool]:
    ctx.names_search.stop()
    return OK


@router.put("/suite/names/{symbol}")
def change_name(ctx: Ctx, symbol: str, body: ChangeName) -> dict[str, bool]:
    ctx.suites.change_name(symbol, body.query, body.rename)
    return OK


@router.delete("/suite/names/{symbol}")
def remove_name(ctx: Ctx, symbol: str) -> dict[str, bool]:
    ctx.suites.remove_name(symbol)
    return OK


@router.post("/suite/run")
def run_tests(ctx: Ctx, body: RunTests) -> dict[str, str]:
    return {"id": ctx.runs.start(body.tests, tags=body.tags, trace=body.trace, retries=body.retries,
                                 update_pictures=body.update_pictures)}


@router.post("/suite/stop")
def stop_tests(ctx: Ctx) -> dict[str, bool]:
    ctx.runs.stop()
    return OK


@router.get("/suite/results")
def get_results(ctx: Ctx) -> list[dict[str, Any]]:
    return ctx.runs.results()


@router.get("/suite/history")
def get_history(ctx: Ctx) -> dict[str, list[dict[str, Any]]]:
    return ctx.runs.history()


@router.get("/suite/results/{run_id}")
def get_result(ctx: Ctx, run_id: str) -> dict[str, Any]:
    result = ctx.runs.result(run_id)
    return {**result.to_dict(), "outcome": result.outcome, "counts": result.counts()}


@router.get("/suite/results/{run_id}/test/{test}")
def get_test_result(ctx: Ctx, run_id: str, test: str) -> dict[str, Any]:
    return asdict(ctx.runs.test_result(run_id, test))


@router.get("/suite/results/{run_id}/report.{form}")
def get_report(ctx: Ctx, run_id: str, form: Literal["xml", "html"]) -> Response:
    """The run as JUnit XML for a CI server, or as a page to send to somebody."""
    return Response(ctx.runs.report(run_id, form), media_type="application/xml" if form == "xml" else "text/html",
                    headers={"Content-Disposition": f'attachment; filename="{run_id}.{form}"'})


@router.post("/suite/results/{run_id}/report.{form}")
def save_report(ctx: Ctx, run_id: str, form: Literal["xml", "html"]) -> dict[str, str | None]:
    """The same into a file the user chooses: Specter's own window does not download."""
    text = ctx.runs.report(run_id, form)
    if ctx.window is None:
        raise AppError("Choosing files needs Specter's own window.")
    path = desktop.save_as(ctx.window, f"{run_id}.{form}", str(ctx.suites.suite.path))
    if path is not None:
        try:
            Path(path).write_text(text, encoding="utf-8")
        except OSError as e:
            raise AppError(f"{path} cannot be written: {e.strerror}") from e
    return {"path": path}


@router.post("/suite/results/{run_id}/accept")
def accept_picture(ctx: Ctx, run_id: str, body: Accept) -> dict[str, str]:
    return {"picture": ctx.runs.accept_picture(run_id, body.test, body.entry)}


@router.get("/suite/results/{run_id}/output/{test}")
def get_output(ctx: Ctx, run_id: str, test: str) -> dict[str, str]:
    """What the application printed during a test."""
    return {"text": ctx.runs.output(run_id, test)}


@router.get("/suite/results/{run_id}/{image}")
def get_result_image(ctx: Ctx, run_id: str, image: str) -> Response:
    return png(ctx.runs.image(run_id, image))
