"""The fake application, which the client is tested with, answers as the real server does: the same questions to both."""
from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any

import grpc
import pytest
from conftest import APP, LIBRARY
from google.protobuf.empty_pb2 import Empty

from specter.client import Client, StartedApplication, convert_from_value, convert_to_value
from specter.proto import specter_pb2 as pb
from specter_fake import FakeServer


class Asked:
    """One of the two. `words` is what the same thing is called in it; in questions and answers it stands as {name}."""

    def __init__(self, client: Client, **words: str):
        self.client, self.words = client, words
        self.objects = client.object_stub

    def said(self, text: str) -> str:
        for name, word in self.words.items():
            text = text.replace("{%s}" % name, word)
        return text

    def id(self, name: str) -> pb.ObjectId:
        """A name in the application, or an id that nothing has."""
        if name.isdecimal():
            return pb.ObjectId(id=name)
        query = json.dumps({"properties": {"objectName": self.said("{%s}" % name) if name in self.words else name}})
        return pb.ObjectId(id=self.objects.Find(pb.ObjectSearchQuery(query=query), timeout=10).ids[0].id)

    def answer(self, question: Callable[[Asked], Any]) -> str:
        try:
            answer = str(question(self))
        except grpc.RpcError as e:
            answer = f"{e.code().name}: {e.details()}"
        for name, word in self.words.items():
            answer = answer.replace(word, "{%s}" % name)
        return answer


# ---- the questions ------------------------------------------------------------------------------------------------
def find(query: str) -> Callable[[Asked], Any]:
    def ask(a: Asked) -> str:
        found = len(a.objects.Find(pb.ObjectSearchQuery(query=a.said(query)), timeout=10).ids)
        return str(found) if found < 2 else "several"
    return ask


def refused(query: str) -> Callable[[Asked], Any]:
    """Only that it is, and for what: what exactly is wrong with a pattern the two say in other words."""
    return lambda a: a.answer(find(query)).rpartition(":")[0]


def get(name: str, of: str) -> Callable[[Asked], Any]:
    def ask(a: Asked) -> str:
        value = a.objects.GetProperty(pb.PropertyRequest(object_id=a.id(of), property_name=name), timeout=10).value
        return json.dumps(convert_from_value(value), sort_keys=True, ensure_ascii=False)
    return ask


def put(of: str, name: str, value: Any) -> Callable[[Asked], Any]:
    def ask(a: Asked) -> Any:
        a.objects.UpdateProperty(pb.PropertyUpdate(object_id=a.id(of), property_name=name, value=convert_to_value(value)), timeout=10)
        return get(name, of)(a)
    return ask


def call(of: str, name: str, *arguments: Any) -> Callable[[Asked], Any]:
    def ask(a: Asked) -> Any:
        result = a.objects.CallMethod(pb.MethodCall(object_id=a.id(of), method_name=name,
                                                    arguments=[convert_to_value(v) for v in arguments]), timeout=10)
        return result.finished, convert_from_value(result.value)
    return ask


def perform(of: str, action: str, **arguments: Any) -> Callable[[Asked], Any]:
    def ask(a: Asked) -> str:
        request = pb.RecorderPerformRequest(object_id=a.id(of), action=action)
        for name, value in arguments.items():
            request.args[name].CopyFrom(convert_to_value(a.said(value) if isinstance(value, str) else value))
        answer = a.client.recorder_stub.Perform(request, timeout=10)
        return "ok" if answer.ok else answer.error
    return ask


def items(of: str, **more: Any) -> Callable[[Asked], Any]:
    def ask(a: Asked) -> str:
        page = a.objects.GetItems(pb.ItemsRequest(object_id=a.id(of), **more), timeout=10)
        return f"{page.row_count} rows, columns {page.column_count} {list(page.columns)}, {len(page.items)} items"
    return ask


def item(of: str, path: str, column: Any = None) -> Callable[[Asked], Any]:
    def ask(a: Asked) -> str:
        request = pb.ItemRequest(object_id=a.id(of), path=a.said(path))
        if column is not None:
            request.column.CopyFrom(convert_to_value(column))
        found = a.objects.FindItem(request, timeout=10)
        return f"{found.row}:{found.column} {found.text}"
    return ask


def about(method: str, of: str) -> Callable[[Asked], Any]:
    """What is asked about an object that is not there, or not a widget."""
    def ask(a: Asked) -> str:
        getattr(a.objects, method)(a.id(of), timeout=10)
        return "ok"
    return ask


def first(stream: Callable[[Asked], Iterator[Any]]) -> Callable[[Asked], Any]:
    return lambda a: "something" if next(stream(a), None) is not None else "nothing"


def grab(a: Asked, of: str) -> str:
    return "a picture" if a.client.preview_stub.Grab(pb.GrabRequest(object_id=a.id(of)), timeout=10).image else "nothing"


def told(method: str, service: str = "recorder_stub") -> Callable[[Asked], Any]:
    def ask(a: Asked) -> str:
        answer = getattr(getattr(a.client, service), method)(Empty(), timeout=5)
        return getattr(answer, "error", "") or "ok"
    return ask


NAME_EDIT = '"properties":{"objectName":"nameEdit"}'
# In this order: what one of them changes, the next ones see.
QUESTIONS: dict[str, Callable[[Asked], Any]] = {
    **{f"find {q or 'nothing'}": find(q) for q in (
        "", "not json", "null", "[]", "{}", '{"occurrence":1}',
        "{%s}" % NAME_EDIT, '{%s,"occurrence":1}' % NAME_EDIT, '{%s,"occurrence":2}' % NAME_EDIT, '{%s,"occurrence":0}' % NAME_EDIT,
        '{%s,"occurrence":"1"}' % NAME_EDIT, '{%s,"propertys":1}' % NAME_EDIT, '{%s,"order_index":-1}' % NAME_EDIT,
        '{"properties":"x"}', '{"type":5}', '{"path":"nameEdit$"}', '{"type":"LineEdit"}', '{"type":"qlineedit"}', '{"type":"^QAbstractButton$"}',
        '{"properties":{"nosuch":1}}', '{"properties":{"objectName":null}}', '{"properties":{"objectName":"NAMEEDIT"}}',
        '{"properties":{"objectName":"nameEdit","text":""}}', '{"properties":{"objectName":"nameEdit","text":0}}',
        '{"properties":{"objectName":"nameEdit","visible":"true"}}', '{"properties":{"objectName":"nameEdit","visible":1}}',
        '{"properties":{"objectName":"nameEdit","echoMode":"Normal"}}', '{"properties":{"objectName":"nameEdit","echoMode":0}}',
        '{"properties":{"objectName":"nameEdit","echoMode":{"keys":"Password"}}}', '{"properties":{"objectName":"nameEdit","geometry":null}}',
        '{"properties":{"objectName":"ageSpin","maximum":{maximum}}}', '{"properties":{"objectName":"ageSpin","maximum":{maximum}.0}}',
        '{"properties":{"objectName":"ageSpin","maximum":"{maximum}"}}',
        '{"properties":{"objectName":"ageSpin","maximum":"{maximum}.0"}}', '{"properties":{"objectName":"ageSpin","maximum":true}}',
        '{"properties":{"objectName":"nameEdit","visible":"yes"}}', '{"properties":{"objectName":"nameEdit","visible":"1"}}',
        '{"properties":{"objectName":"nameEdit","visible":"TRUE"}}', '{"properties":{"objectName":"nameEdit","visible":"no"}}',
        '{"properties":{"objectName":"{born}","date":"2000-01-01"}}',
        '{"properties":{"objectName":"{born}","date":{"type":"QDate","iso":"2000-01-01"}}}',
        '{"properties":{"objectName":"{born}","date":{"type":"QDate","iso":"2000-01-02"}}}')},
    "find a pattern that is none": refused('{"type":"["}'),
    "find another pattern that is none": refused('{"path":"(", %s}' % NAME_EDIT),

    **{f"{method} of an object that is not there": about(method, "123") for method in (
        "GetObjectQuery", "GetParent", "GetChildren", "GetProperties", "GetMethods", "GetBounds")},
    "GetBounds of an action": about("GetBounds", "action"),
    "ObjectAt nowhere": lambda a: repr(a.objects.ObjectAt(pb.Offset(x=-9000, y=-9000), timeout=10).id),

    "a property that is not there": get("nosuch", "nameEdit"),
    "an enum": get("echoMode", "nameEdit"),
    "a date": get("date", "born"),
    "set a property that is not there": put("nameEdit", "nosuch", 1),
    "set a read-only property": put("nameEdit", "hasSelectedText", True),
    "a text for a number": put("ageSpin", "value", "many"),
    "a number as a text": put("ageSpin", "value", "5"),
    "a fraction for a whole number": put("ageSpin", "value", 5.5),
    "a number over the maximum": put("ageSpin", "value", 9999),
    "true for a number": put("ageSpin", "value", True),
    "a number for a text": put("nameEdit", "text", 5),
    "a fraction for a text": put("nameEdit", "text", 5.5),
    "true for a text": put("nameEdit", "text", True),
    "a list for a text": put("nameEdit", "text", ["a"]),
    "nothing for a text": put("nameEdit", "text", None),
    "a word for true": put("newsletter", "checked", "yes"),
    "a number for false": put("newsletter", "checked", 0),
    "another number for true": put("newsletter", "checked", 2),
    "another word for true": put("newsletter", "checked", "perhaps"),
    "a date as a text": put("born", "date", "2001-02-03"),
    "a date that is none": put("born", "date", "yesterday"),
    "a date as it is read": put("born", "date", {"type": "QDate", "iso": "2000-01-01"}),

    "call what is not there": call("nameEdit", "fly"),
    "call": call("nameEdit", "clear"),
    "call with too many arguments": call("nameEdit", "clear", 1, 2),
    "call with too few arguments": call("nameEdit", "setText"),
    "call with a number for a text": call("nameEdit", "setText", 5),
    "call with a text for a number": call("ageSpin", "setValue", "many"),
    "call with an object for a number": call("ageSpin", "setValue", {"a": 1}),

    "an action on nothing": perform("123", "click"),
    "an action that is unknown": perform("nameEdit", "fly"),
    "setText": perform("nameEdit", "setText", text="a"),
    "setText without a text": perform("nameEdit", "setText"),
    "and what that left": get("text", "nameEdit"),
    "setText with a number": perform("nameEdit", "setText", text=5),
    "find a text by its number": find('{"properties":{"objectName":"nameEdit","text":5}}'),
    "find a text by another number": find('{"properties":{"objectName":"nameEdit","text":5.5}}'),
    "setText on a label": perform("label", "setText", text="x"),
    "setText with one argument more": perform("nameEdit", "setText", text="a", nosuch=1),
    "setValue over the maximum": perform("ageSpin", "setValue", value=9999),
    "setValue with a fraction": perform("ageSpin", "setValue", value=1.5),
    "setValue with a text": perform("ageSpin", "setValue", value="7"),
    "setValue with a word": perform("ageSpin", "setValue", value="many"),
    "setCurrentIndex after the last": perform("roleCombo", "setCurrentIndex", index=99),
    "setCurrentIndex before the first": perform("roleCombo", "setCurrentIndex", index=-1),
    "setChecked on a field": perform("nameEdit", "setChecked", checked=True),
    "click on a field": perform("nameEdit", "click"),
    "click on a label": perform("label", "click"),
    "trigger a widget": perform("nameEdit", "trigger"),
    "click on an action": perform("action", "click"),
    "select what is not there": perform("table", "selectItem", item="Nobody"),
    "select a row that is not there": perform("table", "selectItem", row=99, column=0),
    "select nothing": perform("table", "selectItem"),
    "select in a button": perform("button", "selectItem", item="x"),
    "select what is not in the box": perform("roleCombo", "selectItem", item="Nobody"),
    "expand in a table": perform("table", "expandItem", row=0, column=0),
    "press a key": perform("nameEdit", "keyClick", key=65, text="a"),

    "the items of a label": items("label"),
    "the items of a button": items("button"),
    "the items of an empty table": items("table"),
    "the items below one that is not there": items("table", parent="9:0"),
    "the items below nonsense": items("table", parent="x"),
    "the items after the last": items("roleCombo", first_row=99),
    "the items of a box": items("roleCombo"),
    "an item": item("roleCombo", "{role}"),
    "an item that is not there": item("roleCombo", "Nobody"),
    "an item without a text": item("roleCombo", ""),
    "an item in a column that is not there": item("roleCombo", "{role}", 9),
    "an item in a column that is not in the table": item("table", "x", 9),
    "an item in a column with a name that is not there": item("table", "x", "Nowhere"),

    "a picture of nothing": lambda a: grab(a, "123"),
    "a picture of a field": lambda a: grab(a, "nameEdit"),
    "a picture of an action": lambda a: grab(a, "action"),
    "look at nothing": first(lambda a: a.client.preview_stub.ListenPreview(a.id("123"), timeout=5)),
    "watch nothing": first(lambda a: a.objects.ListenPropertiesChanges(a.id("123"), timeout=5)),
    "listen before recording": first(lambda a: a.client.recorder_stub.ListenEvents(Empty(), timeout=5)),
    **{f"{what} the recorder{when}": told(what) for what, when in (
        ("Stop", " before it began"), ("Start", ""), ("Start", " again"))},
    "stop the recorder": told("Stop"),
    **{f"{what} the marker{when}": told(what, "marker_stub") for what, when in (
        ("Stop", " before it began"), ("Start", ""), ("Start", " again"))},
    "stop the marker": told("Stop", "marker_stub"),
}


@pytest.fixture(scope="module")
def answers() -> Iterator[tuple[dict[str, str], dict[str, str]]]:
    """Those of the real server and those of the fake."""
    real = StartedApplication.start(APP, [], library=LIBRARY)
    server, fake = FakeServer(), Client()
    try:
        fake.connect_to_host("127.0.0.1", server.start())
        assert fake.wait_for_connected(10)
        both = (Asked(real.client, table="customerTable", action="clearAction", label="stateLabel", newsletter="newsCheck",
                      born="bornEdit", button="offerButton", role="Guest", maximum="130"),
                Asked(fake, table="peopleTable", action="actionAbout", label="statusLabel", newsletter="newsletterCheck",
                      born="birthEdit", button="clearButton", role="Engineer", maximum="120"))
        yield tuple({name: asked.answer(question) for name, question in QUESTIONS.items()} for asked in both)  # type: ignore[misc]
    finally:
        fake.close()
        server.stop()
        real.close()


@pytest.mark.parametrize("question", QUESTIONS)
def test_the_fake_answers_as_the_server_does(answers: tuple[dict[str, str], dict[str, str]], question: str) -> None:
    real, fake = answers
    assert fake[question] == real[question]
