"""The connection as the rest of Specter sees it: deadlines, a closed one, and what the server can do."""
import subprocess
import sys
import threading

import grpc
import pytest
from google.protobuf.empty_pb2 import Empty

from specter import Client
from specter.client import ClientException, ConnectionLost, rpc_message
from specter.proto.specter_pb2 import ObjectId, ObjectSearchQuery
from specter_fake import FakeServer

QUERY = ObjectSearchQuery(query="{}")

# gRPC ends the whole process (a segmentation fault) when a call is made through an interceptor on a closed channel.
CALLS_AFTER_CLOSE = """
from specter import Client
from specter.client import ConnectionLost
from specter.proto.specter_pb2 import ObjectId, ObjectSearchQuery
from specter_fake import FakeServer
server = FakeServer(); server.start()
client = Client(); client.connect_to_host("127.0.0.1", server.port); assert client.wait_for_connected(5)
client.close()
for call in (lambda: client.object_stub.Find(ObjectSearchQuery(query="{}")),
             lambda: next(iter(client.preview_stub.ListenPreview(ObjectId(id="1"))))):
    try:
        call()
    except ConnectionLost as e:
        print(e)
server.stop()
"""


def test_a_call_on_a_closed_connection_is_an_error_and_not_a_crash():
    done = subprocess.run([sys.executable, "-c", CALLS_AFTER_CLOSE], capture_output=True, text=True, timeout=60)
    assert (done.returncode, done.stdout) == (0, "The connection to the application was closed.\n" * 2), done.stderr


def test_a_lost_connection_is_known_by_both_of_its_names(client):
    client.close()
    with pytest.raises(ClientException) as lost:
        client.object_stub.Find(QUERY)
    assert isinstance(lost.value, grpc.RpcError) and lost.value.code() is grpc.StatusCode.UNAVAILABLE
    assert rpc_message(lost.value) == str(lost.value) == "The connection to the application was closed."


def test_closing_while_others_are_calling(server):
    """What a click on Disconnect does while the page still asks for things."""
    said = []

    def ask(client):
        try:
            while True:
                client.object_stub.Find(QUERY)
        except Exception as e:
            said.append(e)

    for _ in range(5):
        client = Client()
        client.connect_to_host("127.0.0.1", server.port)
        assert client.wait_for_connected(5)
        threads = [threading.Thread(target=ask, args=(client,)) for _ in range(4)]
        for thread in threads:
            thread.start()
        client.close()
        for thread in threads:
            thread.join(10)
            assert not thread.is_alive()
    assert len(said) == 20 and all(isinstance(e, ConnectionLost) for e in said), said


def test_an_application_that_ended_is_named(server, client, monkeypatch):
    class Ended:
        pid = 7

        def poll(self):
            return True, 3

        def describe_exit(self, code):
            return f"form (PID 7) exited with exit code {code}."

        def close(self):
            pass

    server.stop()
    client._process = Ended()
    with pytest.raises(ConnectionLost, match=r"The application has ended: form \(PID 7\) exited with exit code 3\."):
        client.object_stub.Find(QUERY)


def test_what_the_server_says_of_itself(client):
    info = client.info()
    assert info.version and info.qt_version and info.pid and info.application == "Person form"
    assert client.info() is info  # asked once
    assert client.has("items") and not client.has("flying")
    client.need("items", "grab")


def test_an_old_server_is_told_apart_and_explained():
    server = FakeServer(old=True)
    server.start()
    client = Client()
    client.connect_to_host("127.0.0.1", server.port)
    assert client.wait_for_connected(5)
    try:
        assert client.info().version == "" and not client.has("items")
        with pytest.raises(ClientException, match="too old to read the entries of lists, tables, trees and menus"):
            client.need("items")
        with pytest.raises(grpc.RpcError) as refused:
            client.application_stub.Quit(Empty())
        assert "too old" in rpc_message(refused.value)
    finally:
        client.close()
        server.stop()


def test_a_server_that_does_not_answer_is_not_taken_for_an_old_one(client, monkeypatch):
    import specter.client.client as module
    real = client.application_stub.GetInfo

    class Slow(grpc.RpcError):
        def code(self):
            return grpc.StatusCode.DEADLINE_EXCEEDED

    def slow(request, timeout=None):
        raise Slow()

    client.application_stub.GetInfo = slow
    with pytest.raises(grpc.RpcError):
        client.info()
    client.application_stub.GetInfo = real
    assert client.has("items")  # nothing wrong was remembered
    assert module.CALL_DEADLINE_S == 30.0


def test_streams_go_through_the_wrapper_too(client, server):
    stream = client.preview_stub.ListenPreview(ObjectId(id=server.app.window.id), timeout=5)
    assert next(iter(stream)).image
    stream.cancel()
