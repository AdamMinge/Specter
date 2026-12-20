import json

import pytest

from specter.record import Event, ObjectRef, generate
from specter.record.names_file import HEADER, NamesError, known, merge, parse, remove, rename, set_query
from specter.record.naming import assign_names, symbol_problem
from specter.record.normalise import normalise
from specter.record.queries import canonical, exact_query

OK, OK2, EDIT = '{"path":"^w/ok$"}', '{"path":"^dialog/ok$"}', '{"path":"^w/edit$"}'
HAND_EDITED = f"""# my notes
import os

okButton = {OK!r}  # the one of the window
old = (
    'a query over '
    'two lines'
)
TIMEOUT = 5


def helper():
    return os.name
"""


def test_what_is_there_stays_byte_for_byte():
    merged = merge(HAND_EDITED, {OK: "confirm", OK2: "okButton", EDIT: "TIMEOUT"})
    assert merged.text.startswith(HAND_EDITED)
    assert merged.symbols == {OK: "okButton", OK2: "okButton2", EDIT: "TIMEOUT2"}
    assert merged.added == ["okButton2", "TIMEOUT2"]
    assert merged.text[len(HAND_EDITED):] == f"okButton2 = {OK2!r}\nTIMEOUT2 = {EDIT!r}\n"


def test_merging_again_changes_nothing():
    once = merge("", {OK: "ok", EDIT: "edit"})
    assert once.text == f"{HEADER}ok = {OK!r}\nedit = {EDIT!r}\n"
    again = merge(once.text, {OK: "other", EDIT: "names"})
    assert again.text == once.text and again.added == [] and again.symbols == {OK: "ok", EDIT: "edit"}


def test_a_file_without_a_last_newline_and_queries_written_differently():
    assert merge(f"ok = {OK!r}", {EDIT: "edit"}).text == f"ok = {OK!r}\nedit = {EDIT!r}\n"
    spaced = json.dumps({"type": "B", "path": "a"}, indent=1)
    assert merge(f"ok = {spaced!r}\n", {'{"path":"a","type":"B"}': "x"}).added == []


def test_a_broken_file_is_refused_not_overwritten():
    with pytest.raises(NamesError, match=r"not valid Python \(line 2\)"):
        merge("ok = 'x'\nbad = = 1\n", {EDIT: "edit"})


def test_single_entries_are_changed_in_place():
    assert [(e.symbol, e.line) for e in parse(HAND_EDITED)] == [("okButton", 4), ("old", 5)]
    changed = set_query(HAND_EDITED, "old", "new query")
    assert "old = 'new query'\nTIMEOUT = 5\n" in changed and changed.startswith("# my notes\nimport os\n")
    assert f"confirm = {OK!r}  # the one of the window\nold = (" in rename(HAND_EDITED, "okButton", "confirm")
    assert "okButton" not in remove(HAND_EDITED, "okButton")
    with pytest.raises(KeyError):
        remove(HAND_EDITED, "nope")


def event(action, query, name, **args):
    return Event(1, 1, action, ObjectRef(query, {"objectName": name, "type": "QPushButton"}), args)


def test_a_script_for_a_suite_uses_the_names_of_its_object_map():
    events = [event("click", OK, "confirm"), event("click", OK2, "okButton"), event("click", EDIT, "edit")]
    script = generate(events, known=known(HAND_EDITED)).script_py
    assert "m.click(names.okButton)\n    m.click(names.okButton2)\n    m.click(names.edit)" in script
    assert assign_names(events) == {OK: "confirm", OK2: "okButton", EDIT: "edit"}


def test_checks_are_lines_of_the_script_and_keep_edits_apart():
    events = [
        Event(1, 1, "setText", ObjectRef(EDIT, {"objectName": "edit"}), {"text": "a"}),
        Event(0, 2, "checkProperty", ObjectRef(EDIT, {"objectName": "edit"}), {"name": "text", "expected": "a"}),
        Event(2, 3, "setText", ObjectRef(EDIT, {"objectName": "edit"}), {"text": "b"}),
        Event(0, 4, "checkExists", ObjectRef(OK, {"objectName": "ok"})),
        Event(0, 5, "checkMissing", ObjectRef(OK2, {"objectName": "other"})),
        Event(0, 6, "comment", ObjectRef(""), {"text": "now\nthe end"}),
        Event(0, 7, "screenshot", ObjectRef(""), {"title": "It's done"}),
    ]
    script = generate(normalise(events)).script_py
    assert script.split("def main(m: ScriptModule):\n")[1].split("\n\n")[0].splitlines() == [
        "    m.setText(names.edit, 'a')", "    m.checkProperty(names.edit, 'text', 'a')", "    m.setText(names.edit, 'b')",
        "    m.checkExists(names.ok)", "    m.checkMissing(names.other)", "    # now the end", "    m.screenshot(\"It's done\")"]
    assert script.endswith('if __name__ == "__main__":\n    from specter import run\n\n    run(main)\n')


def test_names_that_cannot_be_used():
    assert symbol_problem("okButton") is None and symbol_problem("größe") is None
    for name in ("", "1st", "a b", "class", "__all__", "names", "m", "ﬁx"):
        assert symbol_problem(name), name
    assert "already" in symbol_problem("ok", {"ok"})


def test_an_exact_query_is_written_as_the_recorder_does(server):
    for obj in server.app.objects():
        assert exact_query(server.app.query(obj)) == canonical(server.app.recorded(obj))
    label = server.app.named("statusLabel")
    assert "Ready" not in exact_query(server.app.query(label), without=("text",))


def test_described_is_the_way_back_from_an_exact_query() -> None:
    from specter.record.queries import described, exact_query

    raw = '{"path":"a/b[1].c","properties":{"objectName":"x"},"type":"My::Widget"}'
    assert described(exact_query(raw)) == {"path": "a/b[1].c", "properties": {"objectName": "x"}, "type": "My::Widget"}
    for other in ('{"type":"Widget.*"}', '{"type":3}', "nonsense", "[1]"):
        assert described(other) is None


CRAMPED = f"""a = {OK!r}; b = {OK2!r}  # both
größe = {EDIT!r}  # what it is
\x0cnext = 'x'
"""


def test_what_stands_beside_an_entry_stays():
    assert rename(HAND_EDITED, "okButton", "confirm") == HAND_EDITED.replace("okButton", "confirm")
    assert set_query(HAND_EDITED, "okButton", "new") == HAND_EDITED.replace(repr(OK), "'new'")
    assert rename(HAND_EDITED, "old", "two") == HAND_EDITED.replace("old = (", "two = (")
    assert set_query(CRAMPED, "größe", "new") == CRAMPED.replace(repr(EDIT), "'new'")
    assert rename(CRAMPED, "b", "c") == CRAMPED.replace("; b =", "; c =")
    assert set_query(CRAMPED, "next", "y") == CRAMPED.replace("'x'", "'y'")


def test_removing_takes_the_entry_alone():
    assert remove(CRAMPED, "a").startswith(f"b = {OK2!r}  # both\n")
    assert remove(CRAMPED, "b").startswith(f"a = {OK!r}\ngröße")
    assert "größe" not in remove(CRAMPED, "größe") and "what it is" not in remove(CRAMPED, "größe")
    assert remove(HAND_EDITED, "old") == HAND_EDITED.replace("old = (\n    'a query over '\n    'two lines'\n)\n", "")
    for symbol in ("a", "b", "größe", "next"):
        assert symbol not in {e.symbol for e in parse(remove(CRAMPED, symbol))} and len(parse(remove(CRAMPED, symbol))) == 3
    assert remove("x = '1'", "x") == ""
