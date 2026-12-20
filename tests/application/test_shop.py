"""What a script does with a real Qt application: the real client, the real library, real events."""
import time

import grpc
import names
import pytest
from conftest import APP, LIBRARY
from google.protobuf.empty_pb2 import Empty

from specter import ScriptModule
from specter.client import StartedApplication
from specter.proto.specter_pb2_grpc import ApplicationServiceStub
from specter.scripts.errors import ReplayError

CAPABILITIES = {"items", "method-results", "grab", "object-at", "bounds", "get-property", "occurrence", "quit", "messages", "item-text",
                "drag-drop", "real-input"}


def add(m: ScriptModule, name: str = "Alice", age: int = 42, role: str = "Staff") -> None:
    m.setText(names.name, name)
    m.setValue(names.age, age)
    m.selectItem(names.role, role)
    m.click(names.add)  # it is enabled only a moment after there is a name
    m.checkProperty(names.state, "text", f"Added {name}")


def test_the_library_has_everything_the_client_knows(m: ScriptModule, app: StartedApplication) -> None:
    assert {c for c in CAPABILITIES if not app.client.has(c)} == set()


def test_a_disabled_button_is_waited_for(m: ScriptModule) -> None:
    add(m)
    assert m.table(names.customers) == [["Alice", "42", "Staff"]]
    assert m.cell(names.customers, 0, "Age") == "42"


def test_rows_by_their_text(m: ScriptModule) -> None:
    for name in ("Ann", "Ben", "Cid"):
        add(m, name, 30, "Guest")
    m.checkTable(names.customers, [["Ann"], ["Ben"], ["Cid"]], columns=["Name"])
    m.selectItem(names.customers, "Ben")
    assert [i.text for i in m.items(names.customers) if i.selected] == ["Ben"]
    m.doubleClickItem(names.customers, "Cid")
    m.checkProperty(names.state, "text", "Opened Cid")


def test_a_question_that_is_answered(m: ScriptModule) -> None:
    add(m, "Dora")
    m.selectItem(names.customers, "Dora")
    m.click(names.remove)
    m.click(names.button("&Yes"))
    m.checkProperty(names.state, "text", "Removed Dora")
    assert m.table(names.customers) == []


def test_a_dialog_that_comes_now_and_then(m: ScriptModule) -> None:
    m.whenAppears(names.offer_box, lambda m: m.click('{"type":"^QPushButton$","path":"offerBox"}'))
    m.click(names.offer)
    time.sleep(1.0)
    add(m, "Eve")
    assert not m.exists(names.offer_box)


def test_an_entry_of_a_menu_in_a_menu(m: ScriptModule) -> None:
    m.click(names.named("warnAction"))
    m.checkProperty(names.state, "text", "Warned")


def test_look_alikes(m: ScriptModule) -> None:
    for n in (1, 2):
        m.click(names.button("Help", occurrence=n))
        m.checkProperty(names.state, "text", f"Help {n}")


def test_a_tree(m: ScriptModule) -> None:
    m.selectItem(names.tabs, "Stock")
    assert [i.text for i in m.items(names.stock) if i.column == 0] == ["Fruit", "Tools"]
    assert [i.text for i in m.items(names.stock, "Fruit") if i.column == 0] == ["Apple", "Pear", "Fig/Date"]
    m.selectItem(names.stock, "Tools/Saw")
    m.checkProperty(names.state, "text", "Chose Saw")
    m.setItemChecked(names.stock, r"Fruit/Fig\/Date", True)
    assert next(i for i in m.items(names.stock, "Fruit") if i.text == "Fig/Date").checked


def test_a_row_far_below(m: ScriptModule) -> None:
    m.selectItem(names.tabs, "Stock")
    assert m.cell(names.big, 1999, "Article") == "Article 1999"
    m.selectItem(names.big, "1500")
    m.checkProperty(names.state, "text", "Row 1500")
    rows = m.table(names.big)
    assert (len(rows), rows[777]) == (2000, ["777", "Article 777", "1165.5"])


def test_drag_and_drop(m: ScriptModule) -> None:
    m.selectItem(names.tabs, "Basket")
    m.dragDrop(names.shelf, names.basket, item="Hammer")
    m.waitFor(lambda: [i.text for i in m.items(names.basket)] == ["Hammer"], 5, "the hammer is in the basket")
    assert [i.text for i in m.items(names.shelf)] == ["Apple", "Pear", "Saw"]


def test_properties_and_methods(m: ScriptModule) -> None:
    edit = m.waitForObject(names.name)
    edit.text = "Gil"
    assert edit.text == "Gil"
    assert edit.geometry["width"] > 10
    edit.clear()
    m.waitFor(lambda: m.waitForObject(names.name).text == "", 3, "it is empty")
    with pytest.raises(AttributeError, match="Did you mean 'text'"):
        _ = edit.txet


def test_typing_goes_where_the_focus_is(m: ScriptModule) -> None:
    m.click(names.name)
    m.typeText(names.name, "Zoë Ünal")
    m.keyClick(names.name, key=0x41, modifiers="ctrl")
    m.typeText(names.name, "Hugo")
    assert m.waitForObject(names.name).text == "Hugo"


def test_a_slider_and_a_date(m: ScriptModule) -> None:
    m.setValue(names.named("levelSlider"), 50)
    m.checkProperty(names.state, "text", "Level 50")
    m.setDateTime(names.named("bornEdit"), "1999-12-31")
    assert m.waitForObject(names.named("bornEdit")).date["iso"] == "1999-12-31"


def test_a_picture(m: ScriptModule, entries: list) -> None:
    m.screenshot("the window")
    assert any(e.image for e in entries)


def test_a_crash_is_told(app: StartedApplication) -> None:
    m = ScriptModule(app.client)
    with pytest.raises(ReplayError, match="The application has ended: .*(SIGSEGV|0xC0000005)"):
        m.trigger(names.named("crashAction"))
        m.waitForObject(names.named("nothing"), 10)
    assert app.crashed()


def test_a_server_with_a_token(entries: list) -> None:
    app = StartedApplication.start(APP, [], library=LIBRARY, env={"SPECTER_SERVER_TOKEN": "a secret"})
    try:
        add(ScriptModule(app.client))  # the client finds it in the environment of the application
        with grpc.insecure_channel(f"127.0.0.1:{app.port}") as channel:
            for sent in (None, [("specter-token", "another")]):
                with pytest.raises(grpc.RpcError) as refused:
                    ApplicationServiceStub(channel).GetInfo(Empty(), metadata=sent, timeout=10)
                assert refused.value.code() is grpc.StatusCode.UNAUTHENTICATED
                with pytest.raises(grpc.RpcError) as refused:
                    next(ApplicationServiceStub(channel).ListenMessages(Empty(), metadata=sent, timeout=10))
                assert refused.value.code() is grpc.StatusCode.UNAUTHENTICATED
    finally:
        assert app.close() == ""
