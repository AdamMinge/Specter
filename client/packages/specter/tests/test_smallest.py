"""The smallest query that finds one object, and the name an object has already."""
import json

import pytest

from specter.record import smallest
from specter.record.emit import generate, line_of, symbols_of
from specter.record.model import Event, ObjectRef
from specter.record.names_file import known, merge
from specter.record.normalise import normalise
from specter.record.queries import canonical
from specter.record.smallest import description, find, lasting_query, matches, name_for, smallest_query
from specter_fake import FakeApp
from specter_fake.model import FakeObject


def described(kind, name="", path="", order=0, **properties):
    return {"type": kind, "path": path or f"w/{name or kind}", "order_index": order,
            "properties": {"objectName": name, "visible": True, "enabled": True, **properties}}


def data(query):
    return json.loads(query)


@pytest.fixture
def app():
    return FakeApp()


def all_of(app):
    return [description(app.query(o)) for o in app.objects()]


def test_a_description_is_the_same_from_both_kinds_of_queries(app):
    for obj in app.objects():
        assert description(app.recorded(obj)) == description(app.query(obj))
    odd = FakeObject("QWidget", "a.b[1]", app.window)
    assert description(app.recorded(odd))["path"] == "personForm/a.b[1]"
    assert description("no json") == description("[1]") == {}


def test_matching_is_what_the_server_does(app):
    queries = [app.recorded(app.named(n)) for n in ("addButton", "menubar", "actionAbout", "emailEdit")] + [
        '{"type":"Button"}', '{"type":"^Button"}', '{"path":"central.*Edit$"}', '{"order_index":0}',
        '{"properties":{"enabled":false}}', '{"properties":{"enabled":0}}', '{"properties":{"text":"Add"}}',
        '{"properties":{"windowTitle":"Teams"}}', '{"type":"QLabel","order_index":2}', '{"type":"QLabel","occurrence":3}']
    everything = app.objects()
    descriptions = all_of(app)
    for query in queries:
        wanted = [o.id for o in app.find(query)]
        found = [everything[i].id for i in range(len(descriptions)) if descriptions[i] in find(query, descriptions)]
        if "windowTitle" in query:  # a description does not have every property
            assert found == []
        else:
            assert found == wanted, query
    assert not matches("no json", descriptions[0])


def test_every_object_of_an_application_is_found_by_its_smallest_query(app):
    for title in ("One", "Two"):  # alike in everything, and in alike places
        box = FakeObject("QWidget", "", app.window)
        FakeObject("QCheckBox", "", box, text="Active")
        assert title
    descriptions = all_of(app)
    for obj, wanted in zip(app.objects(), descriptions, strict=True):
        query = smallest_query(wanted, descriptions, True)
        assert app.find(query) == [obj], query
        assert "enabled" not in query and "visible" not in query


def test_only_what_is_needed_is_in_the_query():
    ok = described("QPushButton", "ok", text="OK")
    label = described("QLabel", "label", text="OK")
    assert data(smallest_query(ok, [ok, label], True)) == {"type": "^QPushButton$", "properties": {"objectName": "ok"}}

    again = described("QPushButton", "ok", path="dialog/ok", text="OK")
    assert data(smallest_query(ok, [ok, again, label], True)) == {  # the text does not tell them apart, so it is left out
        "type": "^QPushButton$", "path": "^w/ok$", "properties": {"objectName": "ok"}}
    renamed = described("QPushButton", "ok", path="dialog/ok", text="Go")
    assert data(smallest_query(ok, [ok, renamed], True)) == {"type": "^QPushButton$", "properties": {"objectName": "ok", "text": "OK"}}


def test_an_object_without_a_name():
    unnamed = described("QPushButton", text="OK")
    assert data(smallest_query(unnamed, [unnamed], True)) == {"type": "^QPushButton$", "properties": {"text": "OK"}}
    inner = described("QLineEdit", "qt_spinbox_lineedit", path="w/ageSpin/qt_spinbox_lineedit")
    assert data(smallest_query(inner, [inner], True)) == {"type": "^QLineEdit$"}
    twin = described("QLineEdit", "qt_spinbox_lineedit", path="w/sizeSpin/qt_spinbox_lineedit")
    assert data(smallest_query(inner, [twin, inner], True)) == {"type": "^QLineEdit$", "path": "^w/ageSpin/qt_spinbox_lineedit$"}
    menu = described("QMenu", title="File")
    assert data(smallest_query(menu, [menu, described("QMenu", title="Edit")], True)) == {
        "type": "^QMenu$", "properties": {"title": "File"}}


def test_the_nth_of_alike_ones_or_its_place_for_an_old_server():
    twins = [described("QSpinBox", order=n) for n in (3, 5)]
    assert data(smallest_query(twins[1], twins, True)) == {"type": "^QSpinBox$", "occurrence": 2}
    assert data(smallest_query(twins[1], twins, False)) == {"type": "^QSpinBox$", "order_index": 5}
    same = [described("QSpinBox"), described("QSpinBox")]
    assert data(smallest_query(same[1], same, True)) == {"type": "^QSpinBox$", "occurrence": 2}
    assert data(smallest_query({**described("QSpinBox"), "occurrence": 2}, same, True)) == {"type": "^QSpinBox$", "occurrence": 2}


def test_the_state_is_only_asked_for_when_nothing_else_helps():
    shown, hidden = described("QWidget"), {**described("QWidget")}
    hidden["properties"] = {**hidden["properties"], "visible": False}
    assert data(smallest_query(shown, [shown, hidden], False)) == {"type": "^QWidget$", "properties": {"visible": True}}


def test_what_is_checked_is_not_looked_for():
    label = described("QLabel", text="Ready")
    other = described("QLabel", path="x/QLabel", text="Name")
    assert data(smallest_query(label, [label, other], True, without=("text",))) == {"type": "^QLabel$", "path": "^w/QLabel$"}


def test_an_object_that_has_changed_since_is_still_itself():
    before = described("QPushButton", "go", text="Start")
    now = described("QPushButton", "go", text="Stop")
    assert data(smallest_query(before, [now], True)) == {"type": "^QPushButton$", "properties": {"objectName": "go"}}


BY_HAND = '{"type":"Button","path":"central.*/addButton$"}'


def test_the_name_an_object_has_already(app):
    add, descriptions = description(app.recorded(app.named("addButton"))), all_of(app)
    assert name_for(add, {'{"type":"QLabel"}': "label", BY_HAND: "plus"}) == "plus"
    assert name_for(add, {BY_HAND: "plus"}, descriptions) == "plus"
    for too_many in ('{"type":"QPushButton"}', "{}", '{"path":"^personForm"}', '{"type":"QPushButton","occurrence":1}'):
        assert name_for(add, {too_many: "any"}) is None, too_many
    # With the other objects one need not guess.
    assert name_for(add, {'{"type":"QPushButton"}': "any"}, descriptions) is None
    assert name_for(add, {'{"type":"QPushButton","occurrence":1}': "first"}, descriptions) == "first"
    assert name_for(add, {'{"type":"QPushButton","occurrence":2}': "second"}, descriptions) is None
    unnamed = described("QPushButton", text="OK")
    assert name_for(unnamed, {'{"properties":{"text":"OK"}}': "ok"}) == "ok"


def event(app, name, action="click", **args):
    obj = app.named(name)
    return Event(1, 1, action, ObjectRef(app.recorded(obj), {"objectName": name, "type": obj.kind}), args)


def test_a_recording_makes_small_queries(app):
    events = [event(app, "addButton"), event(app, "emailEdit", "setText", text="a@b")]
    script = generate(events, others=all_of(app), occurrence=True)
    assert script.names_py.splitlines()[1:] == [
        """addButton = '{"properties":{"objectName":"addButton"},"type":"^QPushButton$"}'""",
        """emailEdit = '{"properties":{"objectName":"emailEdit"},"type":"^QLineEdit$"}'"""]
    alone = generate(events).names_py
    assert "enabled" not in alone and "visible" not in alone and "^personForm/centralwidget/addButton$" in alone


def test_an_object_that_was_disabled_once_has_one_name(app):
    before = event(app, "addButton")
    app.set_property(app.named("addButton"), "enabled", False)
    events = [before, event(app, "addButton", "checkExists")]
    assert len({e.object.query for e in events}) == 2
    assert set(symbols_of(events).values()) == {"addButton"}
    assert generate(events).names_py.count("addButton =") == 1


def test_the_object_map_keeps_the_queries_a_person_wrote(app):
    recorded = app.recorded(app.named("addButton"))
    text = f"plus = {BY_HAND!r}\n"
    assert symbols_of([event(app, "addButton")], known=known(text)) == {recorded: "plus"}
    merged = merge(text, {recorded: "addButton"})
    assert merged.text == text and merged.symbols == {recorded: "plus"}

    ageing = app.recorded(app.named("ageSpin"))
    merged = merge(text, {ageing: "ageSpin"}, others=all_of(app), occurrence=True)
    assert merged.text == text + """ageSpin = '{"properties":{"objectName":"ageSpin"},"type":"^QSpinBox$"}'\n"""
    again = merge(merged.text, {ageing: "age"}, others=all_of(app), occurrence=True)
    assert again.text == merged.text and again.symbols == {ageing: "ageSpin"}


def test_a_query_that_is_not_the_recorders_stays_as_it_is():
    for query in (BY_HAND, '{"properties": {"enabled": true, "objectName": "x"}}', "q1", "{}"):
        assert lasting_query(query) == query


def test_an_object_that_is_gone_keeps_all_that_is_known_of_it():
    """Nothing tells whether there was another one like it, in the dialog that was closed since."""
    canvas = json.dumps({"type": "^Canvas$", "path": "^dialog/Canvas$", "order_index": 4, "properties": {"visible": True}})
    assert data(lasting_query(canvas, [described("QLabel")], True)) == {
        "type": "^Canvas$", "path": "^dialog/Canvas$", "order_index": 4, "properties": {}}


def test_typing_goes_on_when_the_field_changes_its_state(app):
    first = event(app, "nameEdit", "setText", text="A")
    app.set_property(app.named("nameEdit"), "placeholderText", "Your name")
    second = event(app, "nameEdit", "setText", text="Al")
    assert first.object.query != second.object.query
    assert [e.args for e in normalise([first, second])] == [{"text": "Al"}]


def test_an_event_without_a_place_does_not_stop_the_others():
    def raw(action, **args):
        return Event(1, 1, action, ObjectRef("{}"), args, raw=True)

    events = [raw("mousePress"), raw("mouseMove"), raw("mouseRelease", button="left"), raw("wheel"), raw("wheel"),
              raw("mousePress", x=1, y=2, button="left"), raw("mouseRelease", x=1, y=2, button="left")]
    assert [e.action for e in normalise(events)] == ["mousePress", "mouseMove", "mouseRelease", "wheel", "wheel", "mouseClick"]


def test_an_entry_is_written_by_its_texts(app):
    table = event(app, "peopleTable", "selectItem", row=1, column=0, parent="", extend=False, item="Bob")
    symbols = symbols_of([table])
    assert line_of(table, symbols) == "m.selectItem(names.peopleTable, item='Bob')"
    table.args = {"row": 1, "column": 2, "parent": "0:0", "item": "A/Bob", "extend": True, "mode": "toggle"}
    assert line_of(table, symbols) == "m.selectItem(names.peopleTable, column=2, extend=True, item='A/Bob', mode='toggle')"
    table.action, table.args = "checkItem", {"row": 1, "column": 0, "parent": "", "checked": True, "item": "Bob"}
    assert line_of(table, symbols) == "m.setItemChecked(names.peopleTable, checked=True, item='Bob')"
    table.action, table.args = "selectItem", {"row": 1, "column": 0, "parent": "", "item": ""}  # no text, or not its alone
    assert line_of(table, symbols) == "m.selectItem(names.peopleTable, column=0, parent='', row=1)"


def test_a_drag_names_both_objects(app):
    target = app.recorded(app.named("chosenList"))
    drag = event(app, "availableList", "dragDrop", item="Backup", x=4, y=5, target=target, target_item="", target_x=9, target_y=80)
    symbols = symbols_of([drag, event(app, "addButton")])
    assert list(symbols.values()) == ["availableList", "chosenList", "addButton"]
    assert line_of(drag, symbols) == "m.dragDrop(names.availableList, names.chosenList, item='Backup', target_x=9, target_y=80)"
    names = generate([drag]).names_py
    assert "availableList = " in names and "chosenList = " in names
    assert line_of(event(app, "availableList", "dragDrop", target=""), symbols).startswith("# unsupported")


def test_checks_of_tables_and_pictures_are_lines_too(app):
    table = event(app, "peopleTable", "checkTable", expected=[["Alice", "42"]], columns=["Name", "Age"])
    symbols = symbols_of([table])
    assert line_of(table, symbols) == "m.checkTable(names.peopleTable, [['Alice', '42']], columns=['Name', 'Age'])"
    table.action, table.args = "checkPicture", {"name": "people", "tolerance": 0.01}
    assert line_of(table, symbols) == "m.checkPicture(names.peopleTable, 'people', tolerance=0.01)"


def test_a_large_application_is_fast_enough():
    """A recording looks for names while it goes on; this must not take seconds."""
    import time
    app = FakeApp(5000)
    descriptions = all_of(app)
    began = time.monotonic()
    for name in ("addButton", "nameEdit", "extra77"):
        smallest_query(description(app.recorded(app.named(name))), descriptions, True)
    assert time.monotonic() - began < 1
    assert smallest.same_object(app.recorded(app.window), canonical(app.recorded(app.window)))
