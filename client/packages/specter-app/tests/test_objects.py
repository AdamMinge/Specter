"""The live copy of the application's tree."""
from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from app_helpers import Page, connect_to

import specter_fake.server
from specter.proto import specter_pb2 as pb
from specter_app.context import AppContext
from specter_app.services import objects
from specter_fake import FakeServer
from specter_fake.testing import wait_for


def added(object_id: str, kind: str, name: str) -> list[pb.TreeChange]:
    own, query = pb.ObjectId(id=object_id), json.dumps({"type": kind, "properties": {"objectName": name}})
    return [pb.TreeChange(added=pb.ObjectAdded(object_id=own, parent_id=pb.ObjectId(id="0"))),
            pb.TreeChange(renamed=pb.ObjectRenamed(object_id=own, object_query=pb.ObjectSearchQuery(query=query)))]


def test_an_id_that_is_used_again_at_once_is_another_object(ctx: AppContext, page: Page) -> None:
    """Ids are addresses: an object is deleted, and a new one gets its place within the same tenth of a second."""
    service = ctx.objects

    def apply(*changes: pb.TreeChange) -> None:
        with service._lock:  # nothing is sent in between
            for change in changes:
                service._apply(service._generation, change)

    apply(*added("500", "QPushButton", "deleteAll"))
    wait_for(lambda: page.has("deleteAll"))
    seen: list[dict[str, Any]] = []
    page_send = page.send

    def send(message: dict[str, Any]) -> None:
        seen.extend(message["changes"] if message["type"] == "tree" else [])
        page_send(message)

    page.send = send  # type: ignore[method-assign]
    gone = pb.TreeChange(removed=pb.ObjectRemoved(object_id=pb.ObjectId(id="500")))
    apply(gone, *added("500", "QLabel", "other"))
    wait_for(lambda: page.has("other"))
    assert [change["op"] for change in seen] == ["remove", "set"]
    seen.clear()
    apply(*added("600", "QLabel", "short"), pb.TreeChange(removed=pb.ObjectRemoved(object_id=pb.ObjectId(id="600"))))
    wait_for(lambda: seen)
    assert [change["op"] for change in seen] == ["remove"]


def test_the_page_knows_which_objects_can_be_seen(ctx: AppContext, page: Page, fake: FakeServer) -> None:
    """It selects the first window after connecting, and an application has objects on the top that are none."""
    connect_to(ctx, fake)
    wait_for(lambda: page.has("nameEdit") and page.has("actionAbout"))
    widgets = {node["name"]: node["widget"] for node in page.nodes.values()}
    assert widgets["nameEdit"] and widgets["personForm"] and not widgets["actionAbout"]


@pytest.fixture
def breaking(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """The streams of the tree: each one takes the next word of the list: "ends" (nothing comes), "breaks" (after the whole
    tree) or, when the list is empty, works."""
    plan: list[str] = []
    old = specter_fake.server._Services.ListenTreeChanges

    def listen(self: Any, request: Any, context: Any) -> Iterator[Any]:
        what = plan.pop(0) if plan else ""
        if what == "ends":
            return
        for change in old(self, request, context):
            yield change
            if what == "breaks" and change.WhichOneof("change_type") == "renamed" and "actionAbout" in str(change):
                return

    monkeypatch.setattr(specter_fake.server._Services, "ListenTreeChanges", listen)
    monkeypatch.setattr(objects, "LISTEN_AGAIN_S", (0.05,))
    yield plan


def test_a_tree_stream_that_ends_is_opened_again(ctx: AppContext, page: Page, breaking: list[str]) -> None:
    breaking.append("breaks")
    fake = FakeServer()
    fake.start()
    try:
        connect_to(ctx, fake)
        wait_for(lambda: page.has("nameEdit") and not breaking)
        fake.app.set_property(fake.app.named("statusLabel"), "objectName", "newName")
        wait_for(lambda: page.has("newName"))
        assert not page.has("statusLabel") and page.state["objects"] == ""
    finally:
        fake.stop()


def test_a_tree_that_is_not_told_any_more_says_so_until_it_is(ctx: AppContext, page: Page, breaking: list[str]) -> None:
    breaking += ["breaks"] + ["ends"] * 6
    fake = FakeServer()
    fake.start()
    said: list[str] = []
    page_send = page.send

    def send(message: dict[str, Any]) -> None:
        if message["type"] == "objects":
            said.append(message["problem"])
        page_send(message)

    page.send = send  # type: ignore[method-assign]
    try:
        connect_to(ctx, fake)
        wait_for(lambda: len(said) > 1 and said[-1] == "" and page.has("nameEdit"))
        assert any("object tree" in problem for problem in said)
    finally:
        fake.stop()
