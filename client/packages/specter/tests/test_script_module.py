import inspect
from types import SimpleNamespace

import grpc
import pytest
from google.protobuf.json_format import MessageToDict

from specter.proto.specter_pb2 import Anchor
from specter.proto.utils import create_position
from specter.record.actions import KNOWN_ACTIONS
from specter.record.emit import line_of as _line
from specter.record.model import Event, ObjectRef
from specter.scripts.module import ReplayError, ScriptModule


class FakeStub:
    def __init__(self, ok=True, error=""):
        self.requests = []
        self.timeouts = []
        self._ack = SimpleNamespace(ok=ok, error=error)

    def Perform(self, request, timeout=None):
        self.requests.append(request)
        self.timeouts.append(timeout)
        return self._ack


class FakeObjects:
    def Find(self, request, timeout=None):
        return SimpleNamespace(ids=[SimpleNamespace(id="42")])


def make(ok=True, error=""):
    stub = FakeStub(ok, error)
    client = SimpleNamespace(recorder_stub=stub, object_stub=FakeObjects(), need=lambda *capabilities: None,
                             has=lambda capability: False, find_process=lambda: None)
    return ScriptModule(client, timeout=0), stub


@pytest.fixture(autouse=True)
def fake_wrapper(monkeypatch):
    monkeypatch.setattr(
        "specter.scripts.module.ObjectWrapper.create_wrapper_object",
        lambda client, oid: SimpleNamespace(_object_id=oid, id=oid),
    )


def test_every_known_action_has_a_helper():
    for action in KNOWN_ACTIONS:
        assert hasattr(ScriptModule, action), action


def test_primary_argument_is_positional_in_every_helper():
    for action, primary in KNOWN_ACTIONS.items():
        if primary:
            params = list(inspect.signature(getattr(ScriptModule, action)).parameters)
            assert params[:3] == ["self", "query", primary], action


def test_set_value_sends_object_id_action_and_args():
    m, stub = make()
    m.setValue('{"q":1}', 42)
    req = stub.requests[0]
    assert req.object_id.id == "42"
    assert req.action == "setValue"
    assert req.args["value"].number_value == 42


def test_failed_ack_raises_replay_error():
    m, _ = make(ok=False, error="widget is disabled")
    with pytest.raises(ReplayError, match="widget is disabled"):
        m.click("q")


def test_move_tab_maps_from_underscore():
    m, stub = make()
    m.moveTab("q", from_=0, to=1)
    assert stub.requests[0].args["from"].number_value == 0


def test_create_position_accepts_anchor_values():
    assert create_position(Anchor.CENTER) == {"anchor": 0}


# plausible args per action (wire names, as recorded by the server)
SAMPLE_ARGS = {
    "click": {}, "setChecked": {"checked": True}, "setCurrentIndex": {"index": 2},
    "setValue": {"value": 7}, "setText": {"text": "hi"}, "setSelection": {"start": 2, "length": 5},
    "setDateTime": {"value": "2026-01-02T03:04:05"}, "pressReturn": {}, "trigger": {"checked": True},
    "selectItem": {"row": 1, "column": 2, "parent": "0:0", "extend": True},
    "editItem": {"row": 1, "column": 2, "text": "x", "parent": ""},
    "checkItem": {"row": 1, "column": 0, "checked": False, "parent": ""},
    "expandItem": {"row": 0, "column": 0, "parent": ""},
    "collapseItem": {"row": 0, "column": 0, "parent": ""},
    "doubleClickItem": {"row": 0, "column": 0, "parent": ""},
    "clickHeader": {"orientation": "horizontal", "section": 3, "modifiers": "ctrl"},
    "doubleClickHeader": {"orientation": "vertical", "section": 0},
    "resizeSection": {"orientation": "horizontal", "section": 1, "size": 120},
    "moveSection": {"orientation": "horizontal", "section": 2, "to": 0},
    "closeTab": {"index": 1}, "moveTab": {"from": 0, "to": 1},
    "dragDrop": {"target": "42", "item": "a/b", "target_item": "c"},
    "moveSplitter": {"index": 1, "position": 50}, "openContextMenu": {"x": 3, "y": 4},
    "setWindowState": {"state": "maximized"}, "closeWindow": {},
    "mousePress": {"x": 1, "y": 2, "button": "right", "modifiers": "ctrl"},
    "mouseRelease": {"x": 1, "y": 2, "button": "left", "modifiers": ""},
    "mouseMove": {"x": 1, "y": 2, "button": "none", "modifiers": ""},
    "mouseDoubleClick": {"x": 1, "y": 2, "button": "left", "modifiers": ""},
    "mouseClick": {"x": 1, "y": 2, "button": "middle", "modifiers": "ctrl+shift"},
    "drag": {"x1": 1, "y1": 2, "x2": 30, "y2": 40, "button": "left", "modifiers": "", "steps": 5},
    "wheel": {"x": 1, "y": 2, "dx": 0, "dy": 120, "modifiers": ""},
    "keyPress": {"key": 65, "modifiers": "", "text": "a"},
    "keyRelease": {"key": 65, "modifiers": "", "text": "a"},
    "keyClick": {"key": 16777220, "modifiers": "", "text": ""},
    "typeText": {"text": "hello"},
    "clickGraphicsItem": {"type": 3, "name": "node", "index": 0, "x": 1.5, "y": 2, "button": "left", "modifiers": ""},
    "doubleClickGraphicsItem": {"type": 3, "name": "", "index": 2, "x": 1, "y": 2, "button": "left", "modifiers": "ctrl"},
    "dragGraphicsItem": {"type": 3, "name": "node", "index": 0, "x": 1, "y": 2, "dx": 30, "dy": -4.5, "button": "left",
                         "modifiers": ""},
}


def test_arguments_that_older_applications_do_not_know_are_sent_only_when_they_say_something():
    m, stub = make()
    m.click("plus")
    m.click("plus", times=4)
    m.click("run", modifiers="ctrl")
    m.trigger("grid")
    m.trigger("grid", checked=False)
    m.keyClick("plus", key=65, times=2)
    m.selectItem("people", "Alice", x=180, y=0)
    m.doubleClickItem("people", "Alice")
    assert [{k: MessageToDict(v) for k, v in r.args.items()} for r in stub.requests] == [
        {}, {"times": 4}, {"modifiers": "ctrl"}, {}, {"checked": False}, {"key": 65, "modifiers": "", "text": "", "times": 2}, {"item": "Alice", "x": 180, "y": 0}, {"item": "Alice"}]


def test_a_context_menu_is_opened_at_an_entry_or_at_a_place():
    m, stub = make()
    m.openContextMenu("people", "Alice", column="Age")
    m.openContextMenu("people", x=3, y=4)
    assert [{k: MessageToDict(v) for k, v in r.args.items()} for r in stub.requests] == [{"item": "Alice", "column": "Age"}, {"x": 3, "y": 4}]
    for wrong in ({}, {"x": 3}, {"item": "Alice", "x": 3, "y": 4}):
        with pytest.raises(TypeError, match="openContextMenu: "):
            m.openContextMenu("people", **wrong)


def test_sample_args_cover_all_known_actions():
    assert set(SAMPLE_ARGS) == set(KNOWN_ACTIONS)


@pytest.mark.parametrize("action", sorted(KNOWN_ACTIONS))
def test_emitted_call_round_trips_through_helper(action):
    query = '{"path":"w"}'
    event = Event(1, 1, action, ObjectRef(query, {}), SAMPLE_ARGS[action], False)
    line = _line(event, {query: "sym", "42": "other"})
    assert line.startswith("m."), line
    m, stub = make()
    exec(line, {"m": m, "names": SimpleNamespace(sym=query, other="target")})
    req = stub.requests[0]
    assert req.action == action
    assert req.object_id.id == "42"
    sent = {}
    for key, value in req.args.items():
        kind = value.WhichOneof("kind")
        sent[key] = getattr(value, kind)
    expected = {k: (float(v) if not isinstance(v, (bool, str)) else v)
                for k, v in SAMPLE_ARGS[action].items()}
    assert sent == expected


def test_helper_keywords_are_all_sent_on_the_wire():
    # defaults are forwarded explicitly, so omitted optional args reach the server
    m, stub = make()
    m.drag("q", x1=0, y1=0, x2=5, y2=5)
    assert set(stub.requests[0].args) == {"x1", "y1", "x2", "y2", "button", "modifiers", "steps"}


class FakeRpcError(grpc.RpcError):
    def code(self):
        return grpc.StatusCode.UNAVAILABLE

    def details(self):
        return "server gone"


def test_rpc_error_is_wrapped_in_replay_error():
    m, stub = make()

    def boom(request, timeout=None):
        raise FakeRpcError()

    stub.Perform = boom
    with pytest.raises(ReplayError, match="click q failed: The connection to the application was lost."):
        m.click("q")


def test_perform_has_a_deadline():
    m, stub = make()
    m.click("q")
    m.perform("q", "click", timeout=60)
    assert stub.timeouts == [30.0, 60.0]


class FakeDeadlineError(grpc.RpcError):
    def code(self):
        return grpc.StatusCode.DEADLINE_EXCEEDED

    def details(self):
        return "Deadline Exceeded"


def test_deadline_exceeded_is_a_replay_error():
    m, stub = make()

    def slow(request, timeout=None):
        raise FakeDeadlineError()

    stub.Perform = slow
    with pytest.raises(ReplayError, match="click q failed: the application does not answer within 30 s"):
        m.click("q")
