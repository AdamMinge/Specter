from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from app_helpers import NAMES, Page, connect_to, watch

from specter_app.context import AppContext, make_context
from specter_fake import FakeServer
from specter_fake.testing import wait_for


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[AppContext]:
    context = make_context(tmp_path / "home", inject=lambda pid, library: None)
    context.settings.value.port = 0  # any free one: tests run at the same time
    yield context
    for closer in context.closers:
        closer()


@pytest.fixture
def page(ctx: AppContext) -> Page:
    return watch(ctx)


@pytest.fixture
def suite(ctx: AppContext, tmp_path: Path) -> Path:
    ctx.suites.open(str(tmp_path / "suite"), create=True)
    (tmp_path / "suite" / "names.py").write_text(NAMES)
    ctx.suites.refresh()
    return tmp_path / "suite"


@pytest.fixture
def fake() -> Iterator[FakeServer]:
    """The fake application in this process, not connected yet."""
    running = FakeServer()
    running.start()
    yield running
    running.stop()


@pytest.fixture
def inside(ctx: AppContext, page: Page, fake: FakeServer) -> Page:
    """The page, connected to `fake`."""
    connect_to(ctx, fake)
    wait_for(lambda: page.has("nameEdit") and page.has("statusLabel"))
    return page
