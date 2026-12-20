"""What the protocol got in its second round, as the fake answers it, with and without the new things."""
import io
import json
import subprocess
import sys

import grpc
import pytest
from google.protobuf.empty_pb2 import Empty
from PIL import Image

from specter import Client
from specter.client import StreamReader, choose_port, convert_from_value, convert_to_value
from specter.proto import specter_pb2 as pb
from specter_fake import FakeApp, FakeServer, FakeUser
from specter_fake.testing import wait_for


@pytest.fixture
def quits():
    return []


@pytest.fixture
def server(quits):
    server = FakeServer(FakeApp(quit=quits.append))
    server.start()
    yield server
    server.stop()


@pytest.fixture
def old():
    server = FakeServer(old=True)
    server.start()
    yield server
    server.stop()


def connect(server):
    client = Client()
    client.connect_to_host("127.0.0.1", server.port)
    assert client.wait_for_connected(5)
    return client


@pytest.fixture
def client(server):
    client = connect(server)
    yield client
    client.close()


def oid(server, name):
    return pb.ObjectId(id=server.app.named(name).id)


def items(client, server, name, **options):
    return client.object_stub.GetItems(pb.ItemsRequest(object_id=oid(server, name), **options))


def find_item(client, server, name, path, column=None):
    request = pb.ItemRequest(object_id=oid(server, name), path=path)
    if column is not None:
        request.column.CopyFrom(convert_to_value(column))
    return client.object_stub.FindItem(request)


def perform(client, server, name, action, **args):
    request = pb.RecorderPerformRequest(object_id=oid(server, name), action=action)
    for key, value in args.items():
        request.args[key].CopyFrom(convert_to_value(value))
    return client.recorder_stub.Perform(request)


def add_people(server, *people):
    for name, age, role in people:
        server.app.add_person(name, age, role)


PEOPLE = [("Alice", 42, "Engineer"), ("Bob", 7, "Designer"), ("Eve", 30, "Manager")]


def test_the_table_is_read_cell_by_cell(client, server):
    add_people(server, *PEOPLE)
    page = items(client, server, "peopleTable")
    assert (page.row_count, page.column_count, list(page.columns)) == (3, 3, ["Name", "Age", "Role"])
    assert [(i.row, i.column, i.text) for i in page.items][:4] == [(0, 0, "Alice"), (0, 1, "42"), (0, 2, "Engineer"), (1, 0, "Bob")]
    assert convert_from_value(page.items[1].value) == 42 and not page.items[0].HasField("value")
    some = items(client, server, "peopleTable", first_row=1, rows=1)
    assert [i.text for i in some.items] == ["Bob", "7", "Designer"] and some.row_count == 3
    assert page.items[1].bounds.x > 0 and page.items[1].enabled


def test_the_tree_is_read_level_by_level_or_whole(client, server):
    top = items(client, server, "teamTree")
    assert [(i.text, i.children) for i in top.items if i.column == 0] == [("Development", 2), ("Research/Design", 1), ("Sales", 0)]
    below = items(client, server, "teamTree", parent="0:0")
    assert [(i.parent, i.row, i.path) for i in below.items if i.column == 0] == [
        ("0:0", 0, "Development/Ada"), ("0:0", 1, "Development/Grace")]
    whole = items(client, server, "teamTree", below=True)
    assert [i.path for i in whole.items if i.column == 0] == [
        "Development", "Development/Ada", "Development/Grace", "Research\\/Design", "Research\\/Design/Alan", "Sales"]
    with pytest.raises(grpc.RpcError) as wrong:
        items(client, server, "teamTree", parent="9:0")
    assert wrong.value.code() is grpc.StatusCode.NOT_FOUND
    with pytest.raises(grpc.RpcError) as wrong:
        items(client, server, "nameEdit")
    assert wrong.value.code() is grpc.StatusCode.INVALID_ARGUMENT


def test_an_item_is_found_by_its_texts(client, server):
    add_people(server, *PEOPLE, ("Bob", 8, "Manager"))
    grace = find_item(client, server, "teamTree", "Development/Grace")
    assert (grace.parent, grace.row, grace.check) == ("0:0", 1, pb.Item.UNCHECKED)
    assert find_item(client, server, "teamTree", "Research\\/Design/Alan").row == 0
    assert find_item(client, server, "peopleTable", "Alice", "Age").text == "42"
    assert find_item(client, server, "peopleTable", "Alice", 2).text == "Engineer"
    for path, column, code in (("Bob", None, "FAILED_PRECONDITION"), ("Zoe", None, "NOT_FOUND"), ("Alice", "Size", "INVALID_ARGUMENT")):
        with pytest.raises(grpc.RpcError) as wrong:
            find_item(client, server, "peopleTable", path, column)
        assert wrong.value.code().name == code


def test_combo_boxes_lists_and_menus_have_items_too(client, server):
    assert [(i.text, i.current) for i in items(client, server, "roleCombo").items] == [
        ("Engineer", True), ("Designer", False), ("Manager", False)]
    assert [i.text for i in items(client, server, "availableList").items] == ["Backup", "Newsletter", "Reports"]
    assert find_item(client, server, "menubar", "File/About").parent == "0:0"
    assert perform(client, server, "menubar", "selectItem", item="File/About").ok
    assert server.app.named("aboutDialog")


def test_actions_take_an_item_by_its_texts(client, server):
    add_people(server, *PEOPLE)
    table, tree = server.app.named("peopleTable"), server.app.named("teamTree")
    assert perform(client, server, "peopleTable", "selectItem", item="Bob").ok and table.selection == {(1,)}
    assert perform(client, server, "peopleTable", "selectItem", item="Eve", mode="range").ok and table.selection == {(1,), (2,)}
    assert perform(client, server, "peopleTable", "selectItem", item="Bob", mode="toggle").ok and table.selection == {(2,)}
    assert perform(client, server, "peopleTable", "selectItem", row=0, column=0, parent="", extend=True).ok
    assert table.selection == {(0,), (2,)}
    assert perform(client, server, "peopleTable", "editItem", item="Bob", column="Age", text="8").ok
    assert table.items[1] == ["Bob", "8", "Designer"]
    assert perform(client, server, "teamTree", "checkItem", item="Development/Ada", checked=True).ok
    assert tree.items[0].children[0].checked is True
    assert perform(client, server, "teamTree", "expandItem", item="Sales").ok and tree.items[2].expanded
    assert perform(client, server, "roleCombo", "selectItem", item="Manager").ok
    assert server.app.named("roleCombo").properties["currentText"] == "Manager"
    assert "'Zoe'" in perform(client, server, "peopleTable", "selectItem", item="Zoe").error


def test_an_entry_is_dragged_from_one_list_into_the_other(client, server):
    target = server.app.named("chosenList").id
    assert perform(client, server, "availableList", "dragDrop", item="Reports", target=target, target_item="Calendar").ok
    assert [r.texts[0] for r in server.app.named("availableList").items] == ["Backup", "Newsletter"]
    assert [r.texts[0] for r in server.app.named("chosenList").items] == ["Reports", "Calendar"]
    assert "object not found" in perform(client, server, "availableList", "dragDrop", item="Backup", target="7").error
    assert not perform(client, server, "nameEdit", "dragDrop", target=target).ok


def test_the_recording_has_the_item_and_the_target(client, server):
    add_people(server, *PEOPLE)
    user = FakeUser(server, pace_s=60)
    client.recorder_stub.Start(pb.RecorderStartRequest(record_raw=True))
    stream = client.recorder_stub.ListenEvents(Empty())
    wait_for(lambda: server.recorder.listener)  # `Stop` must not overtake it
    user.do("peopleTable", "selectItem", row=1, column=0, parent="", extend=False)
    user.do("availableList", "dragDrop", item="Backup", target="chosenList")
    client.recorder_stub.Stop(Empty())
    selected, dragged = [{k: convert_from_value(v) for k, v in e.args.items()} for e in stream]
    assert selected == {"row": 1, "column": 0, "parent": "", "extend": False, "item": "Bob"}
    assert dragged == {"item": "Backup", "target": server.app.recorded(server.app.named("chosenList"))}
    assert [r.texts[0] for r in server.app.named("chosenList").items] == ["Calendar", "Backup"]


def test_the_nth_of_alike_objects(client, server):
    def find(**query):
        return [i.id for i in client.object_stub.Find(pb.ObjectSearchQuery(query=json.dumps(query))).ids]

    labels = find(type="^QLabel$")
    assert find(type="^QLabel$", occurrence=2) == [labels[1]] and find(type="^QLabel$", occurrence=99) == []
    assert find(occurrence=1) == []  # it says nothing about the object


def test_methods_give_their_result(client, server):
    def call(name, method, *args):
        return client.object_stub.CallMethod(pb.MethodCall(
            object_id=oid(server, name), method_name=method, arguments=[convert_to_value(a) for a in args]))

    add_people(server, *PEOPLE)
    server.app.set_property(server.app.named("ageSpin"), "value", 5)
    assert call("ageSpin", "stepUp").finished and server.app.named("ageSpin").properties["value"] == 6
    assert convert_from_value(call("peopleTable", "rowsWith", "Engineer").value) == 1
    with pytest.raises(grpc.RpcError):
        call("ageSpin", "fly")


def test_one_property_one_picture_and_places_on_the_screen(client, server):
    one = client.object_stub.GetProperty(pb.PropertyRequest(object_id=oid(server, "ageSpin"), property_name="maximum"))
    assert convert_from_value(one.value) == 120 and one.property_name == "maximum"
    with pytest.raises(grpc.RpcError) as wrong:
        client.object_stub.GetProperty(pb.PropertyRequest(object_id=oid(server, "ageSpin"), property_name="nope"))
    assert wrong.value.code() is grpc.StatusCode.NOT_FOUND
    whole = client.preview_stub.Grab(pb.GrabRequest(object_id=oid(server, "personForm")))
    assert whole.scale == 1 and Image.open(io.BytesIO(whole.image)).size == (560, 420)
    part = client.preview_stub.Grab(pb.GrabRequest(object_id=oid(server, "personForm"), part=pb.Rect(x=5, y=5, width=30, height=9)))
    assert Image.open(io.BytesIO(part.image)).size == (30, 9)
    with pytest.raises(grpc.RpcError, match="There is not widget"):
        client.preview_stub.Grab(pb.GrabRequest(object_id=oid(server, "actionAbout")))

    bounds = client.object_stub.GetBounds(oid(server, "addButton"))
    assert bounds.visible and (bounds.rect.x, bounds.rect.y, bounds.rect.width) == (120 + 104, 90 + 24 + 232, 86)
    inside = pb.Offset(x=bounds.rect.x + 2, y=bounds.rect.y + 2)
    assert client.object_stub.ObjectAt(inside).id == server.app.named("addButton").id
    assert client.object_stub.ObjectAt(pb.Offset(x=-5, y=0)).id == ""


def test_the_mouse_and_the_keyboard_do_something(client, server):
    place = client.object_stub.GetBounds(oid(server, "nameEdit")).rect
    client.mouse_stub.ClickButton(pb.MouseEvent(offset=pb.Offset(x=place.x + 3, y=place.y + 3)))
    client.keyboard_stub.EnterText(pb.TextInput(text="Zoe"))
    assert server.app.named("nameEdit").properties["text"] == "Zoe"
    place = client.object_stub.GetBounds(oid(server, "addButton")).rect
    client.mouse_stub.ClickButton(pb.MouseEvent(offset=pb.Offset(x=place.x + 3, y=place.y + 3)))
    assert server.app.named("statusLabel").properties["text"] == "Added Zoe"


def test_a_dialog_that_comes_by_itself(client, server):
    server.app.offer_update()
    dialog = server.app.named("updateDialog")
    assert dialog.properties["modal"] and dialog.properties["visible"]
    assert perform(client, server, "laterButton", "click").ok
    assert all(o.name != "updateDialog" for o in server.app.objects())


def test_messages_of_the_application(client, server):
    found = []
    reader = StreamReader(client.application_stub.ListenMessages(Empty()), on_data=found.append)
    wait_for(lambda: server.app.warn("QLayout: it does not fit") or found)
    assert found[0].level == pb.AppMessage.WARNING and found[0].text == "QLayout: it does not fit" and found[0].t_ms > 0
    reader.stop()


def test_quitting_is_answered_first(client, server, quits):
    client.application_stub.Quit(Empty())
    wait_for(lambda: quits == [0])


def test_ids_are_only_used_again_when_asked():
    for reuse, same in ((False, False), (True, True)):
        app = FakeApp(reuse_ids=reuse)
        app.offer_update()
        ids = {app.named(n).id for n in ("updateDialog", "laterButton")}
        app.call(app.named("laterButton"), "click", [])
        app.offer_update()
        assert (app.named("updateDialog").id in ids) is same


def test_an_old_server_has_none_of_it(old):
    client = connect(old)
    thing = oid(old, "peopleTable")
    for call, request in ((client.application_stub.GetInfo, Empty()), (client.application_stub.Quit, Empty()),
                          (client.object_stub.GetItems, pb.ItemsRequest(object_id=thing)),
                          (client.object_stub.FindItem, pb.ItemRequest(object_id=thing, path="x")),
                          (client.object_stub.GetProperty, pb.PropertyRequest(object_id=thing, property_name="x")),
                          (client.object_stub.ObjectAt, pb.Offset()), (client.object_stub.GetBounds, thing),
                          (client.preview_stub.Grab, pb.GrabRequest(object_id=thing))):
        with pytest.raises(grpc.RpcError) as refused:
            call(request)
        assert refused.value.code() is grpc.StatusCode.UNIMPLEMENTED
    with pytest.raises(grpc.RpcError) as refused:
        list(client.application_stub.ListenMessages(Empty()))
    assert refused.value.code() is grpc.StatusCode.UNIMPLEMENTED
    result = client.object_stub.CallMethod(pb.MethodCall(object_id=thing, method_name="rowsWith", arguments=[convert_to_value("x")]))
    assert not result.finished and not result.HasField("value")
    assert len(client.object_stub.Find(pb.ObjectSearchQuery(query='{"type":"^QLabel$","occurrence":1}')).ids) > 1
    assert not perform(client, old, "peopleTable", "selectItem", item="Alice").ok
    assert not perform(client, old, "availableList", "dragDrop", item="Backup", target=old.app.named("chosenList").id).ok
    user = FakeUser(old, pace_s=60)
    old.app.add_person("Bob", 7, "Designer")
    client.recorder_stub.Start(pb.RecorderStartRequest(record_raw=True))
    stream = client.recorder_stub.ListenEvents(Empty())
    wait_for(lambda: old.recorder.listener)
    user.do("peopleTable", "selectItem", row=0, column=0, parent="", extend=False)
    client.recorder_stub.Stop(Empty())
    assert "item" not in next(iter(stream)).args
    client.close()


def program(*args):
    port = choose_port("127.0.0.1", 0)
    process = subprocess.Popen([sys.executable, "-m", "specter_fake", "--port", str(port), *args],
                               stdout=subprocess.PIPE, text=True)
    client = Client()
    client.connect_to_host("127.0.0.1", port)
    return process, client


@pytest.mark.parametrize(("option", "code"), [([], 0), (["--on-quit", "crash"], None), (["--on-quit", "stay"], "stays")])
def test_the_program_ends_as_it_is_told_to(option, code):
    process, client = program("--say", "hello", *option)
    try:
        assert client.wait_for_connected(10)
        client.application_stub.Quit(Empty())
        if code == "stays":
            with pytest.raises(subprocess.TimeoutExpired):
                process.wait(0.5)
        else:
            assert (process.wait(10) == 0) is (code == 0)
    finally:
        process.kill()
        assert process.communicate()[0] == "hello\n"
        client.close()


def test_the_program_can_end_by_itself_later_and_open_its_dialog():
    process, client = program("--dialog-after", "0.1", "--exit", "4", "--exit-after", "1.5")
    try:
        assert client.wait_for_connected(10)
        wait_for(lambda: client.object_stub.Find(pb.ObjectSearchQuery(query='{"path":"updateDialog$"}')).ids)
        assert process.wait(10) == 4
    finally:
        process.kill()
        process.communicate()
        client.close()
