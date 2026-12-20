"""The fake answers as the real server's source says it does, seen through the real client."""
import io
import json

import grpc
import pytest
from google.protobuf.empty_pb2 import Empty
from PIL import Image

from specter import Client
from specter.client import StreamReader, convert_from_value, convert_to_value
from specter.proto import specter_pb2 as pb
from specter_fake import FakeServer, FakeUser
from specter_fake.testing import wait_for


@pytest.fixture
def server():
    server = FakeServer()
    server.start()
    yield server
    server.stop()


@pytest.fixture
def client(server):
    client = Client()
    client.connect_to_host("127.0.0.1", server.port)
    assert client.wait_for_connected(5)
    yield client
    client.close()


def find(client, **query):
    return [i.id for i in client.object_stub.Find(pb.ObjectSearchQuery(query=json.dumps(query))).ids]


def properties(client, object_id):
    return {p.property_name: convert_from_value(p.value)
            for p in client.object_stub.GetProperties(pb.ObjectId(id=object_id)).properties}


def test_queries_match_type_and_path_as_patterns_and_properties_exactly(client):
    assert len(find(client, type="QPushButton")) == 2
    assert len(find(client, path="^personForm/centralwidget/addButton$")) == 1
    assert len(find(client, properties={"text": "Add"})) == 1
    assert find(client, properties={"text": "add"}) == []
    assert find(client, type="QPushButton", order_index=99) == []


@pytest.mark.parametrize("query, why", [
    ("", "not a JSON object"),
    ("[]", "another JSON value"),
    ('{"path":"["}', "'path' is not a regular expression"),
    ('{"type":"QLabel","propertys":{}}', "a key that is unknown: 'propertys'"),
    ('{"type":"QLabel","occurrence":0}', "'occurrence' has to be a whole number from 1"),
])
def test_a_query_that_can_never_match_is_refused(client, query, why):
    with pytest.raises(grpc.RpcError) as refused:
        client.object_stub.Find(pb.ObjectSearchQuery(query=query))
    assert refused.value.code() is grpc.StatusCode.INVALID_ARGUMENT and why in refused.value.details()


def test_the_recorded_query_finds_exactly_its_object(client, server):
    for obj in server.app.objects():
        assert [obj.id] == [i.id for i in client.object_stub.Find(
            pb.ObjectSearchQuery(query=server.app.recorded(obj))).ids]


def test_properties_are_read_written_and_refused(client):
    spin = find(client, path="ageSpin$")[0]
    assert properties(client, spin)["geometry"] == {"type": "QRect", "x": 104, "y": 52, "width": 80, "height": 26}

    def update(name, value):
        client.object_stub.UpdateProperty(pb.PropertyUpdate(
            object_id=pb.ObjectId(id=spin), property_name=name, value=convert_to_value(value)))

    update("value", 500)
    assert properties(client, spin)["value"] == 120  # the spin box limits it
    for name, value, text in (("value", "x", "value is incorrect"), ("modal", True, "could not be set"), ("no", 1, "type is unknown")):
        with pytest.raises(grpc.RpcError) as error:
            update(name, value)
        assert text in error.value.details() and error.value.code() is grpc.StatusCode.INVALID_ARGUMENT


def collect(stream):
    found = []
    return found, StreamReader(stream, on_data=found.append)


def test_the_tree_stream_starts_with_everything_and_reports_a_dialog(client, server):
    changes, reader = collect(client.object_stub.ListenTreeChanges(Empty()))
    count = len(server.app.objects())
    wait_for(lambda: len(changes) >= count * 2)
    assert changes[0].added.parent_id.id == "0" and changes[1].HasField("renamed")
    del changes[:]
    about = server.app.named("actionAbout")
    assert client.recorder_stub.Perform(pb.RecorderPerformRequest(object_id=pb.ObjectId(id=about.id), action="trigger")).ok
    wait_for(lambda: len([c for c in changes if c.HasField("added")]) == 3)
    del changes[:]
    server.app.call(server.app.named("closeButton"), "click", [])
    wait_for(lambda: len([c for c in changes if c.HasField("removed")]) == 3)
    reader.stop()


def test_previews_are_pictures_and_empty_for_what_cannot_be_seen(client, server):
    window = server.app.window
    images, reader = collect(client.preview_stub.ListenPreview(pb.ObjectId(id=window.id)))
    wait_for(lambda: images)
    assert Image.open(io.BytesIO(images[0].image)).size == (560, 420)
    server.app.set_property(server.app.named("nameEdit"), "text", "Bob")
    wait_for(lambda: len(images) == 2)
    reader.stop()
    images, reader = collect(client.preview_stub.ListenPreview(pb.ObjectId(id=server.app.named("actionAbout").id)))
    wait_for(lambda: images)
    assert images[0].image == b""
    reader.stop()


def test_a_failed_action_is_an_answer_not_an_error(client, server):
    def perform(name, action, **args):
        request = pb.RecorderPerformRequest(object_id=pb.ObjectId(id=server.app.named(name).id), action=action)
        for key, value in args.items():
            request.args[key].CopyFrom(convert_to_value(value))
        return client.recorder_stub.Perform(request)

    assert perform("emailEdit", "setText", text="x").error == "widget is disabled"
    assert perform("nameLabel", "setValue", value=1).error == "action 'setValue' is not supported by QLabel"
    assert perform("actionAbout", "click").error == "QAction only supports 'trigger'"
    assert client.recorder_stub.Perform(pb.RecorderPerformRequest(object_id=pb.ObjectId(id="7"), action="click")).error == "object not found"
    assert perform("nameEdit", "setText", text="Eve").ok and perform("addButton", "click").ok
    assert server.app.named("statusLabel").properties["text"] == "Added Eve"


def test_a_recording_is_drained_and_then_ends(client, server):
    with pytest.raises(grpc.RpcError) as error:
        list(client.recorder_stub.ListenEvents(Empty()))
    assert error.value.code() is grpc.StatusCode.FAILED_PRECONDITION
    user = FakeUser(server, pace_s=60)
    assert client.recorder_stub.Start(pb.RecorderStartRequest(record_raw=True)).ok
    stream = client.recorder_stub.ListenEvents(Empty())
    user.do("nameEdit", "setText", text="Alice")
    user.do("addButton", "click")
    assert client.recorder_stub.Stop(Empty()).ok
    events = list(stream)
    assert [(e.seq, e.action, e.object.context["objectName"]) for e in events] == [(1, "setText", "nameEdit"), (2, "click", "addButton")]


def test_the_marker_reports_what_the_pointer_is_over(client, server):
    client.marker_stub.Start(Empty())
    with pytest.raises(grpc.RpcError):
        client.marker_stub.Start(Empty())
    picked, reader = collect(client.marker_stub.ListenSelectionChanges(Empty()))
    # what was picked before the stream listens is not repeated
    wait_for(lambda: server.pick("addButton") or picked)
    assert picked[0].id == server.app.named("addButton").id
    client.marker_stub.Stop(Empty())
    reader.stop()
