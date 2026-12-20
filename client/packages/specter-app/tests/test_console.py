"""The console: what is kept of it, and which test a line belongs to."""
from __future__ import annotations

from pathlib import Path

import pytest
from app_helpers import Page, launch, write_test

from specter_app.context import AppContext
from specter_app.errors import Missing
from specter_app.services import console
from specter_fake.testing import wait_for


def test_it_tells_how_many_lines_are_not_kept(ctx: AppContext, page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    told: list[dict[str, object]] = []
    ctx.hub.add(type("Listener", (), {"send": lambda self, message: told.append(message)})())
    for n in range(console.MAX_LINES + 7):
        ctx.console.add("stdout", str(n))
    wait_for(lambda: bool(told) and told[-1].get("dropped") == 7)
    ctx.console.snapshot(told.append)
    assert told[-1]["dropped"] == 7 and told[-1]["lines"][0]["text"] == "7"  # type: ignore[index]
    ctx.console.clear()
    ctx.console.snapshot(told.append)
    assert told[-1]["dropped"] == 0


def test_pictures_are_kept_up_to_a_size(ctx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(console, "MAX_PICTURE_BYTES", 1000)
    for _ in range(100):
        ctx.console.add("screenshot", "small", image=b"x" * 10)
    lines = [line["image"] for line in ctx.console.since(0)]
    assert all(ctx.console.picture(image) for image in lines)
    ctx.console.add("screenshot", "large", image=b"x" * 995)
    newest = ctx.console.since(0)[-1]["image"]
    assert len(ctx.console.picture(newest)) == 995
    with pytest.raises(Missing):
        ctx.console.picture(lines[-1])
    ctx.console.add("screenshot", "larger than all", image=b"x" * 2000)
    assert len(ctx.console.picture(ctx.console.since(0)[-1]["image"])) == 2000


def test_a_line_belongs_to_the_test_that_runs(ctx: AppContext, page: Page, suite: Path) -> None:
    launch(ctx.connection)
    wait_for(lambda: page.has("addButton"))
    write_test(suite, "test_a", "print('from a')", "m.checkExists(names.addButton)")
    write_test(suite, "test_b", "print('from b')")
    ctx.console.add("info", "before")
    ctx.scripts.run_test("test_a")
    wait_for(lambda: page.state["script"]["outcome"] == "passed", 20)
    ctx.runs.start(["test_a", "test_b"])
    assert ctx.runs.wait(30)
    ctx.console.add("info", "after")
    lines = {(line["text"], line["test"]) for line in ctx.console.since(0)}
    assert {("before", ""), ("from a", "test_a"), ("from b", "test_b"), ("test_a passed", "test_a"), ("after", "")} <= lines
    assert all(test in ("", text[:6]) for text, test in lines if text.startswith("test_"))
