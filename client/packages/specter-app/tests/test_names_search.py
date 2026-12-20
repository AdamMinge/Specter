"""Looking for all names of the object map: in the background, one search at a time, told as it goes."""
from __future__ import annotations

import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from app_helpers import Page, launch

from specter_app.context import AppContext
from specter_app.errors import NotNow
from specter_app.services.activity import TESTS
from specter_fake.testing import wait_for


class Slow:
    """Counts the objects of a query only when it may go on."""

    def __init__(self, ctx: AppContext, monkeypatch: pytest.MonkeyPatch):
        self.asked: list[str] = []
        self.at_once = 0
        self.most = 0
        self.gate = threading.Semaphore(0)
        count = ctx.suites.count

        def slow(query: str) -> int:
            self.asked.append(query)
            self.at_once += 1
            self.most = max(self.most, self.at_once)
            assert self.gate.acquire(timeout=10)
            self.at_once -= 1
            return count(query)

        monkeypatch.setattr(ctx.suites, "count", slow)


@pytest.fixture
def slow(ctx: AppContext, page: Page, suite: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Slow]:
    launch(ctx.connection)
    wait_for(lambda: page.has("addButton"))
    ctx.objects.settle(quiet=0.3)
    slow = Slow(ctx, monkeypatch)
    yield slow
    slow.gate.release(100)


def told(page: Page) -> tuple[bool, int, int]:
    state = page.state["names_search"]
    return state["looking"], state["done"], state["total"]


def test_it_tells_how_far_it_is_and_what_it_has_found(ctx: AppContext, page: Page, slow: Slow) -> None:
    assert page.state["names_search"] == {"looking": False, "done": 0, "total": 0, "found": {}, "problem": ""}
    ctx.names_search.start()
    assert told(page) == (True, 0, 3)
    slow.gate.release()
    wait_for(lambda: told(page) == (True, 1, 3))
    assert page.state["names_search"]["found"] == {"nameEdit": 1}
    slow.gate.release(2)
    wait_for(lambda: told(page) == (False, 3, 3))
    assert page.state["names_search"]["found"] == {"nameEdit": 1, "addButton": 1, "statusLabel": 1}


def test_one_search_at_a_time_and_none_when_nothing_has_changed(ctx: AppContext, page: Page, slow: Slow) -> None:
    ctx.names_search.start()
    for _ in range(4):  # the panel is opened again and again
        ctx.names_search.start()
    slow.gate.release(3)
    wait_for(lambda: told(page) == (False, 3, 3))
    assert len(slow.asked) == 3 and slow.most == 1
    ctx.names_search.start()
    assert told(page) == (False, 3, 3) and len(slow.asked) == 3
    ctx.suites.change_name("addButton", query='{"type":"^QSpinBox$"}')
    ctx.names_search.start()  # only for what is new
    slow.gate.release()
    wait_for(lambda: told(page) == (False, 3, 3) and len(slow.asked) == 4)
    ctx.names_search.start(again=True)  # the user wants to know it now
    ctx.names_search.start(again=True)
    slow.gate.release(10)
    wait_for(lambda: told(page) == (False, 3, 3) and len(slow.asked) >= 7)
    assert slow.most == 1


def test_it_can_be_stopped_and_gives_way_to_tests(ctx: AppContext, page: Page, slow: Slow) -> None:
    ctx.names_search.start()
    slow.gate.release()
    wait_for(lambda: told(page) == (True, 1, 3))
    ctx.names_search.stop()
    assert told(page) == (False, 1, 3)
    slow.gate.release(10)
    ctx.names_search.start()  # the rest
    wait_for(lambda: told(page) == (False, 3, 3))
    ctx.activity.claim(TESTS)
    with pytest.raises(NotNow):
        ctx.names_search.start(again=True)
    ctx.activity.release(TESTS)
    while slow.gate.acquire(blocking=False):
        pass
    ctx.names_search.start(again=True)
    ctx.activity.claim(TESTS)
    slow.gate.release()
    wait_for(lambda: told(page)[0] is False)
    assert told(page)[1] < 3
    ctx.activity.release(TESTS)


def test_nothing_is_known_without_the_application(ctx: AppContext, page: Page, slow: Slow, tmp_path: Path) -> None:
    slow.gate.release(100)
    ctx.names_search.start()
    wait_for(lambda: told(page) == (False, 3, 3))
    ctx.suites.open(str(tmp_path / "other"), create=True)
    assert page.state["names_search"]["found"] == {}
    ctx.suites.open(str(tmp_path / "suite"))
    ctx.names_search.start()
    wait_for(lambda: told(page) == (False, 3, 3))
    ctx.connection.disconnect(True)
    assert page.state["names_search"] == {"looking": False, "done": 0, "total": 0, "found": {}, "problem": ""}
    with pytest.raises(NotNow):
        ctx.names_search.start()
