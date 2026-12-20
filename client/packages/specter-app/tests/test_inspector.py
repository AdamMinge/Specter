from __future__ import annotations

from typing import Any

import grpc
import pytest
from app_helpers import Page, launch

import specter_fake.server
from specter.client import Client, rpc_message
from specter_app.context import AppContext
from specter_app.errors import AppError, Missing
from specter_app.services.inspector import InspectorService
from specter_fake import FakeServer
from specter_fake.model import FakeObject
from specter_fake.testing import wait_for


@pytest.fixture
def form(ctx: AppContext, page: Page) -> Page:
    launch(ctx.connection, "--user", "--pace", "0.05")
    wait_for(lambda: page.has("nameEdit") and page.has("statusLabel"))
    return page


def shows(page: Page, object_id: str) -> bool:
    preview = page.state["preview"]
    return preview is not None and preview["object"] == object_id and not preview["empty"]


def test_selecting_answers_with_everything_and_follows_changes(ctx: AppContext, form: Page) -> None:
    edit = form.id_of("nameEdit")
    answer = ctx.inspector.select(edit)
    assert answer is not None and answer["type"] == "QLineEdit" and answer["name"] == "nameEdit"
    assert {p["name"]: p["value"] for p in answer["properties"]}["text"] == ""
    ctx.objects.set_property(edit, "text", "Zoë")
    wait_for(lambda: form.properties.get("text") == "Zoë")
    wait_for(lambda: shows(form, edit))
    assert ctx.inspector.picture(form.state["preview"]["seq"]).startswith(b"\x89PNG")


def test_only_the_last_selection_sends_changes(ctx: AppContext, form: Page) -> None:
    for name in ("nameEdit", "ageSpin", "statusLabel", "nameEdit", "ageSpin"):
        ctx.inspector.select(form.id_of(name))
    ctx.objects.set_property(form.id_of("nameEdit"), "text", "not shown")
    ctx.objects.set_property(form.id_of("ageSpin"), "value", 33)
    wait_for(lambda: form.properties.get("value") == 33)
    assert form.properties.get("text") != "not shown"


def test_the_window_picture_marks_the_object_and_can_be_pointed_at(ctx: AppContext, form: Page) -> None:
    button = form.id_of("addButton")
    ctx.inspector.select(button, "window")
    wait_for(lambda: shows(form, button) and form.state["preview"]["frame"])
    preview = form.state["preview"]
    assert preview["target"] == form.id_of("personForm")
    frame = preview["frame"]
    assert 0 < frame["width"] < preview["width"] and frame["x"] + frame["width"] <= preview["width"]
    assert ctx.inspector.pick_at(frame["x"] + frame["width"] / 2, frame["y"] + frame["height"] / 2) == button


def test_picking_ends_when_the_pointer_stays(ctx: AppContext, form: Page) -> None:
    ctx.inspector._dwell = 0.3
    ctx.inspector.mark(True)
    assert form.state["marker"] is True
    wait_for(lambda: any(p["final"] for p in form.picked))
    assert form.picked[-1]["id"] == form.id_of("addButton") and len(form.picked) > 1
    wait_for(lambda: form.state["marker"] is False)
    ctx.inspector.mark(True)  # again, and ended by hand
    ctx.inspector.mark(False)
    assert form.state["marker"] is False


def test_an_object_that_is_gone(ctx: AppContext, form: Page) -> None:
    with pytest.raises(grpc.RpcError) as caught:
        ctx.inspector.select("12345")
    assert rpc_message(caught.value) == "The object does not exist any more."


def test_methods_and_properties(ctx: AppContext, form: Page) -> None:
    methods = {m["name"] for m in ctx.objects.methods(form.id_of("addButton"))}
    assert "click" in methods
    ctx.objects.set_property(form.id_of("newsletterCheck"), "checked", True)
    assert ctx.objects.values(form.id_of("emailEdit"))["enabled"] is True


def test_pointing_that_cannot_start_or_stop_is_off(ctx: AppContext, form: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    class Failed(grpc.RpcError):
        def code(self) -> grpc.StatusCode:
            return grpc.StatusCode.DEADLINE_EXCEEDED

    def fail(client: object, name: str) -> None:
        raise Failed

    monkeypatch.setattr(InspectorService, "_marker_call", staticmethod(fail))
    with pytest.raises(grpc.RpcError):
        ctx.inspector.mark(True)
    assert form.state["marker"] is False and ctx.inspector._marker_stream is None
    monkeypatch.undo()
    ctx.inspector.mark(True)
    assert form.state["marker"] is True
    monkeypatch.setattr(InspectorService, "_marker_call", staticmethod(fail))
    with pytest.raises(grpc.RpcError):
        ctx.inspector.mark(False)
    assert form.state["marker"] is False and ctx.inspector._marker_stream is None


def test_leaving_the_application_takes_the_overlay_off_it(ctx: AppContext, inside: Page, fake: FakeServer) -> None:
    ctx.inspector.mark(True)
    assert fake.services.marking
    ctx.connection.disconnect()
    assert not fake.services.marking and inside.state["marker"] is False


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The objects whose properties a fake application that is started after this is asked for."""
    ids: list[str] = []
    old = specter_fake.server._Services.GetProperties

    def get(self: Any, request: Any, context: Any) -> Any:
        ids.append(request.id)
        return old(self, request, context)

    monkeypatch.setattr(specter_fake.server._Services, "GetProperties", get)
    return ids


def test_places_are_asked_for_once_for_every_picture(asked: list[str], ctx: AppContext, inside: Page, fake: FakeServer,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """Of a server from before `GetBounds` and `ObjectAt`: every place is a call that brings all properties."""
    has = Client.has
    monkeypatch.setattr(Client, "has", lambda self, what: what not in ("bounds", "object-at") and has(self, what))
    far = {"type": "QRect", "x": 500, "y": 300, "width": 1, "height": 1}
    central = fake.app.named("centralwidget")
    for number in range(40):
        FakeObject("QLabel", f"label{number}", central, geometry=far)
        FakeObject("QAction", f"action{number}", central)  # it has no place
    wait_for(lambda: inside.has("action39"))
    button = inside.id_of("addButton")

    def choose() -> None:
        before = (inside.state["preview"] or {}).get("seq", 0)
        ctx.inspector.select(button, "window")
        wait_for(lambda: shows(inside, button) and inside.state["preview"]["seq"] > before)

    choose()
    frame = inside.state["preview"]["frame"]
    x, y = frame["x"] + 5, frame["y"] + 5
    asked.clear()
    assert ctx.inspector.pick_at(x, y) == button
    assert 40 < len(asked) < 60 and sum(inside.nodes[i]["type"] == "QAction" for i in asked) == 1
    choose()  # what a click does; the new picture shows the same
    asked.clear()
    assert ctx.inspector.pick_at(x, y) == button and asked == []
    before = inside.state["preview"]["seq"]
    fake.app.set_property(fake.app.named("addButton"), "geometry", far)
    wait_for(lambda: inside.state["preview"]["seq"] > before)
    assert ctx.inspector.pick_at(x, y) != button


def test_places_come_from_the_application_when_it_can_tell_them(asked: list[str], ctx: AppContext, inside: Page) -> None:
    button = inside.id_of("addButton")
    ctx.inspector.select(button, "window")
    wait_for(lambda: shows(inside, button) and inside.state["preview"]["frame"])
    frame = inside.state["preview"]["frame"]
    asked.clear()
    assert ctx.inspector.pick_at(frame["x"] + 5, frame["y"] + 5) == button
    assert asked == []


def test_a_selected_object_comes_with_the_smallest_query_and_the_exact_one(ctx: AppContext, inside: Page) -> None:
    answer = ctx.inspector.select(inside.id_of("addButton"))
    assert answer is not None
    assert answer["query"] == '{"properties":{"objectName":"addButton"},"type":"^QPushButton$"}'
    assert '"order_index"' in answer["exact"] and '"enabled"' in answer["exact"]


def test_what_a_query_finds_is_shown(ctx: AppContext, inside: Page) -> None:
    found = ctx.finder.look('{"type": "^QPushButton$"}')
    assert found["count"] == len(found["ids"]) > 1 and inside.id_of("addButton") in found["ids"]
    frame, picture = found["frames"][inside.id_of("addButton")], found["picture"]
    assert 0 < frame["x"] < frame["x"] + frame["width"] <= picture["width"]
    assert ctx.finder.picture(picture["seq"]).startswith(b"\x89PNG")
    with pytest.raises(Missing):
        ctx.finder.picture(picture["seq"] + 1)
    action = ctx.finder.look('{"type": "^QAction$"}')
    assert action["count"] and action["frames"] == {}


def test_what_is_to_blame_when_a_query_finds_nothing(ctx: AppContext, inside: Page) -> None:
    found = ctx.finder.look('{"type": "^QPushButton$", "properties": {"objectName": "addButton", "text": "Old text"}}')
    assert found["count"] == 0 and found["picture"] is None
    assert {w["part"]: w["count"] for w in found["without"]} == {"type": 0, "objectName": 0, "text": 1}
    assert ctx.finder.look('{"type": "^Nothing$"}')["without"] == []
    for wrong in ("no query", "[1]", "{}", '{"properties": 3}'):
        with pytest.raises(AppError, match="uer"):
            ctx.finder.look(wrong)
