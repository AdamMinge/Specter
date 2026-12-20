import sys
import types

import pytest

from specter import Client, ScriptModule
from specter.scripts import report
from specter_fake import FakeApp, FakeServer

FAKE = [sys.executable, "-m", "specter_fake"]


@pytest.fixture
def server():
    server = FakeServer(FakeApp(quit=lambda code: None))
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


@pytest.fixture
def entries():
    """What the script reports."""
    found = []
    before = report.current()
    report.install(report.Reporter(found.append))
    yield found
    report.install(before)


@pytest.fixture
def m(client, entries):
    return ScriptModule(client)


@pytest.fixture
def q(server, monkeypatch):
    """The queries of the fake's widgets by name, also as the script's object map."""
    names = types.ModuleType("names")
    for obj in server.app.objects():
        if obj.name:
            setattr(names, obj.name, server.app.recorded(obj))
    monkeypatch.setitem(sys.modules, "names", names)
    return names
