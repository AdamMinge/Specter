"""What was recorded does the same once more: from the server's events over the generated script to a fresh application."""
import sys
import types

import pytest

from specter import Client, ScriptModule
from specter.client import convert_from_value
from specter.record.emit import generate
from specter.record.model import Event, ObjectRef
from specter.record.normalise import normalise
from specter.record.smallest import description
from specter_fake import FakeApp, FakeServer
from specter_fake.user import FakeUser

DONE_BY_HAND = [
    ("nameEdit", "setText", {"text": "Alice"}), ("ageSpin", "setValue", {"value": 42}),
    ("roleCombo", "setCurrentIndex", {"index": 1}), ("newsletterCheck", "setChecked", {"checked": True}),
    ("emailEdit", "setText", {"text": "a@b"}),  # it was disabled until the line before
    ("addButton", "click", {}), ("peopleTable", "selectItem", {"row": 0, "column": 0, "parent": "", "extend": False}),
    ("teamTree", "expandItem", {"row": 1, "column": 0, "parent": ""}),
    ("teamTree", "checkItem", {"row": 0, "column": 0, "parent": "0:0", "checked": True}),
]
DRAGGED = ("availableList", "dragDrop", {"target": "chosenList", "item": "Newsletter", "target_item": "Calendar"})


def state(app):
    """All that a user could have changed."""
    def rows(entries):
        return [r if isinstance(r, (str, list)) else (r.texts, r.checked, r.expanded, rows(r.children)) for r in entries]

    return [(o.name, dict(o.properties), rows(o.items), o.selection) for o in app.objects()]


def connected(server):
    client = Client()
    client.connect_to_host("127.0.0.1", server.port)
    assert client.wait_for_connected(5)
    return client


@pytest.mark.parametrize("old", [False, True])
def test_a_recording_does_the_same_to_a_fresh_application(old, entries, monkeypatch):
    by_hand, replayed = (FakeServer(FakeApp(quit=lambda code: None), old=old) for _ in range(2))
    by_hand.start()
    replayed.start()
    client = connected(replayed)
    try:
        by_hand.recorder.start()
        user = FakeUser(by_hand)
        for name, action, args in [*DONE_BY_HAND, *([] if old else [DRAGGED])]:
            user.do(name, action, **args)
        events = [Event(e.seq, e.t_ms, e.action, ObjectRef(e.object.query, dict(e.object.context)),
                        {key: convert_from_value(value) for key, value in e.args.items()}, e.raw) for e in by_hand.recorder.events]
        others = [description(by_hand.app.query(o)) for o in by_hand.app.objects()]
        script = generate(normalise(events), others=others, occurrence=not old)
        names = types.ModuleType("names")
        exec(script.names_py, names.__dict__)
        monkeypatch.setitem(sys.modules, "names", names)
        space = {"__name__": "test_recorded"}
        exec(script.script_py, space)
        space["main"](ScriptModule(client, timeout=3))
        assert state(replayed.app) == state(by_hand.app)
        assert "enabled" not in script.names_py and ("item='Development/Ada'" in script.script_py) is not old
    finally:
        client.close()
        by_hand.stop()
        replayed.stop()
