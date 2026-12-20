"""What a test script can do since round 2: waiting, entries of views, data, cases, pictures."""
import csv
import io
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from PIL import Image

from specter import Client, ClientException, ScriptModule
from specter.client import ConnectionLost
from specter.record.actions import KNOWN_ACTIONS
from specter.scripts import report
from specter.scripts.module import Item, ReplayError
from specter_fake import FakeServer
from specter_fake.testing import wait_for

PEOPLE = [("Alice", 42, "Engineer"), ("Bob", 7, "Designer"), ("Eve", 30, "Manager")]


@pytest.fixture
def people(server):
    for person in PEOPLE:
        server.app.add_person(*person)
    return server.app.named("peopleTable")


@pytest.fixture
def folder(tmp_path, entries):
    """Where the script has its files."""
    report.current().folder = str(tmp_path)
    return tmp_path


def later(seconds, what, *args):
    threading.Timer(seconds, what, args).start()


# ---- waiting ---------------------------------------------------------------------


def test_waiting_in_vain_is_an_error(m):
    assert m.waitFor(lambda: True) is True
    with pytest.raises(TimeoutError, match="the file is written: not within 0.1 seconds"):
        m.waitFor(lambda: False, 0.1, "the file is written")
    with pytest.raises(TimeoutError, match="The condition was not met within 0 seconds"):
        m.waitFor(lambda: False, timeout=0)
    assert m.waitFor(lambda: False, 0, required=False) is False


def test_one_waiting_time_for_everything(m, q):
    m.timeout = 0.1
    for wait in (lambda: m.waitForObject('{"type":"Nope"}'), lambda: m.click('{"type":"Nope"}'), lambda: m.waitFor(lambda: False)):
        began = time.monotonic()
        with pytest.raises(TimeoutError, match="0.1 seconds"):
            wait()
        assert time.monotonic() - began < 3
    assert not m.checkProperty(q.nameEdit, "text", "x") and not m.checkExists('{"type":"Nope"}')


def test_every_action_takes_a_timeout():
    import inspect
    for action in (*KNOWN_ACTIONS, "setItemChecked", "perform"):
        assert "timeout" in inspect.signature(getattr(ScriptModule, action)).parameters, action


def test_an_action_waits_until_the_widget_is_enabled(m, q, server):
    button = server.app.named("addButton")
    by_name = '{"properties":{"objectName":"addButton"}}'
    server.app.set_property(button, "enabled", False)
    later(0.5, server.app.set_property, button, "enabled", True)
    m.click(by_name)
    assert server.app.named("statusLabel").properties["text"] == "Enter a name first"
    server.app.set_property(button, "enabled", False)
    with pytest.raises(ReplayError, match="click addButton failed: widget is disabled, also after 0.3 seconds"):
        m.click(by_name, timeout=0.3)


def test_what_a_dialog_is_in_the_way_of_waits_for_it(m, q, server):
    q.aboutDialog = '{"path":"aboutDialog$"}'
    m.click(q.actionAbout)  # the entry of a menu
    with pytest.raises(ReplayError, match="click addButton failed: widget is blocked by the dialog 'About', also after 0.2"):
        m.click(q.addButton, timeout=0.2)
    m.whenAppears(q.aboutDialog, lambda m: m.closeWindow(q.aboutDialog))
    m.click(q.addButton)
    assert not m.exists(q.aboutDialog)


def test_anything_can_be_clicked(m, q, server):
    m.click(q.nameEdit)
    assert server.app.performed[-1][:2] == ("nameEdit", "mouseClick")
    place = server.app.named("nameEdit").properties["geometry"]
    assert server.app.performed[-1][2]["x"] == place["width"] // 2
    m.trigger(q.actionAbout)


def test_an_error_names_the_object_by_its_name(m, q):
    q.okButton = '{"type":"^Nope$","path":"a"}'
    with pytest.raises(TimeoutError, match=r'okButton was not found within 0 seconds: no object matches .*"\^Nope\$"'):
        m.click(q.okButton, timeout=0)
    q.anyButton = '{"type":"QPushButton"}'
    with pytest.raises(TimeoutError, match="anyButton was not found within 0 seconds: 2 objects match"):
        m.waitForObject(q.anyButton, timeout=0)


def test_a_check_says_what_is_missing(m, q, entries):
    m.checkProperty(q.nameEdit, "txet", "x", timeout=0)
    m.checkProperty('{"type":"QPushButton"}', "text", "x", timeout=0)
    m.checkProperty('{"type":"Nope"}', "text", "x", timeout=0)
    assert [e.detail.split("actual:")[1].strip() for e in entries] == [
        "the property 'txet' was not found", "2 objects match the query, and it must match exactly one", "the object was not found"]


# ---- an application that comes to an end ---------------------------------------------


def test_the_end_of_the_application_is_named(q, entries, server):
    process = subprocess.Popen([sys.executable, "-m", "specter_fake", "--port", "0"])
    process.kill()
    process.wait()
    from specter.client import attach_to_new_process, choose_port
    client = attach_to_new_process("127.0.0.1", choose_port("127.0.0.1", 0), sys.executable, None,
                                   args=["-m", "specter_fake"], inject=lambda pid, library: None)
    m = ScriptModule(client)
    m.setText(q.nameEdit, "x")
    client.terminate_process()
    with pytest.raises(ReplayError, match=r"click addButton failed: The application has ended: .*\(PID \d+\)"):
        m.click(q.addButton)
    with pytest.raises(ConnectionLost, match="has ended"):
        m.exists(q.addButton)
    client.close()


def test_a_script_of_its_own_knows_why_the_application_ended(q):
    """Such a script did not start the application: it has to find the process by itself."""
    from specter.client import choose_port
    port = choose_port("127.0.0.1", 0)
    for old in ((), ("--old",)):
        process = subprocess.Popen([sys.executable, "-m", "specter_fake", "--port", str(port), *old])
        client = Client()
        client.connect_to_host("127.0.0.1", port)
        try:
            assert client.wait_for_connected(10)
            m = ScriptModule(client)
            process.kill()  # and nobody has asked for its exit code yet
            with pytest.raises(ConnectionLost, match=rf"The application has ended: .*\(PID {process.pid}\)"):
                m.waitForObject('{"type":"Nope"}', 5)
        finally:
            process.kill()
            process.wait()
            client.close()


# ---- what comes by itself ---------------------------------------------------------------


def test_a_dialog_that_comes_now_and_then(m, q, server):
    came = []

    def later_please(m):
        came.append(1)
        m.click('{"properties":{"objectName":"laterButton"}}')

    m.whenAppears('{"path":"updateDialog$"}', later_please)
    m.click(q.addButton)
    assert came == []
    later(0.2, server.app.offer_update)
    later(0.8, server.app.set_property, server.app.named("nameEdit"), "text", "Zoe")
    assert m.checkProperty(q.nameEdit, "text", "Zoe", timeout=5)
    assert came == [1] and m.checkMissing('{"path":"updateDialog$"}', timeout=0)
    server.app.offer_update()
    assert not m.checkProperty(q.nameEdit, "text", "Bob", timeout=0)  # also before it gives up at once
    assert came == [1, 1]
    m.whenAppears('{"path":"updateDialog$"}', None)
    server.app.offer_update()
    assert not m.checkProperty(q.nameEdit, "text", "Bob", timeout=0) and came == [1, 1]


def test_a_handler_that_does_not_help_is_not_called_for_ever(m, server):
    came = []
    m.whenAppears('{"path":"updateDialog$"}', came.append)
    server.app.offer_update()
    with pytest.raises(TimeoutError):
        m.waitForObject('{"type":"Nope"}', timeout=0.8)
    assert came == [m]
    server.app.named("updateDialog").properties["visible"] = False
    m.waitFor(lambda: not m.exists('{"type":"Nope"}') and len(came) == 1)
    with pytest.raises(ValueError, match="not a query"):
        m.whenAppears("updateDialog", came.append)


# ---- entries of views -------------------------------------------------------------------


def test_entries_are_read(m, q, people):
    top = m.items(q.teamTree)
    assert [(i.text, i.row, i.children) for i in top if i.column == 0] == [("Development", 0, 2), ("Research/Design", 1, 1), ("Sales", 2, 0)]
    for parent in ("Development", "0:0", top[0]):
        below = [i for i in m.items(q.teamTree, parent) if i.column == 0]
        assert [(i.text, i.path, i.checked) for i in below] == [("Ada", "Development/Ada", False), ("Grace", "Development/Grace", False)]
    assert m.table(q.peopleTable) == [["Alice", "42", "Engineer"], ["Bob", "7", "Designer"], ["Eve", "30", "Manager"]]
    assert m.cell(q.peopleTable, 1, 2) == m.cell(q.peopleTable, "Bob", "Role") == "Designer"
    assert [i.text for i in m.items(q.roleCombo)] == ["Engineer", "Designer", "Manager"]
    with pytest.raises(TimeoutError, match=r"peopleTable has no cell 9, 'Role' after 0 seconds"):
        m.cell(q.peopleTable, 9, "Role", timeout=0)
    with pytest.raises(ReplayError, match="nameEdit has no items"):
        m.items(q.nameEdit)
    with pytest.raises(ReplayError, match="there is no item 'Nope' in teamTree"):
        m.items(q.teamTree, "Nope")


def test_a_long_table_comes_in_pieces(m, q, server, monkeypatch):
    monkeypatch.setattr("specter_fake.server.ITEMS_AT_ONCE", 100)
    for i in range(250):
        server.app.add_person(f"P{i}", i, "x")
    table = m.table(q.peopleTable)
    assert len(table) == 250 and table[249] == ["P249", "249", "x"]


def test_actions_on_an_entry(m, q, server, people):
    m.selectItem(q.peopleTable, "Bob")
    assert people.selection == {(1,)}
    m.selectItem(q.peopleTable, item="Eve", mode="range")
    assert people.selection == {(1,), (2,)}
    m.selectItem(q.peopleTable, row=0, column=0)
    assert people.selection == {(0,)} and server.app.performed[-1][2] == {"row": 0, "column": 0, "parent": "", "extend": False}
    m.editItem(q.peopleTable, "Bob", text="8", column="Age")
    assert people.items[1][1] == "8"
    tree = server.app.named("teamTree")
    m.setItemChecked(q.teamTree, "Development/Ada")
    m.checkItem(q.teamTree, row=1, column=0, parent="0:0", checked=True)
    assert [r.checked for r in tree.items[0].children] == [True, True]
    m.setItemChecked(q.teamTree, next(i for i in m.items(q.teamTree, "Development") if i.text == "Ada"), False)
    assert tree.items[0].children[0].checked is False
    m.expandItem(q.teamTree, "Research\\/Design")
    assert tree.items[1].expanded
    m.collapseItem(q.teamTree, "Development")
    m.doubleClickItem(q.teamTree, "Sales")
    assert not tree.items[0].expanded and tree.current == (2,)
    m.selectItem(q.menubar, "File/About")
    assert m.exists('{"path":"aboutDialog$"}')


def test_an_entry_is_waited_for_and_missed_by_name(m, q, server, people):
    later(0.4, server.app.add_person, "Zoe", 1, "x")
    m.selectItem(q.peopleTable, "Zoe", timeout=5)
    with pytest.raises(ReplayError, match="selectItem peopleTable failed: there is no item 'Max'.*'Alice', 'Bob', 'Eve', 'Zoe'"):
        m.selectItem(q.peopleTable, "Max", timeout=0)
    server.app.add_person("Bob", 9, "x")
    with pytest.raises(ReplayError, match="several items are called 'Bob'"):
        m.selectItem(q.peopleTable, "Bob")
    with pytest.raises(TypeError, match="which item"):
        m.selectItem(q.peopleTable)
    with pytest.raises(TypeError, match="not both"):
        m.expandItem(q.teamTree, "Sales", row=1)


def test_dragging(m, q, server, entries):
    m.dragDrop(q.availableList, q.chosenList, item="Reports", target_item="Calendar")
    assert [i.text for i in m.items(q.chosenList)] == ["Reports", "Calendar"]
    assert (entries[0].text, entries[0].detail) == ("dragDrop availableList", "target=chosenList, item='Reports', target_item='Calendar'")
    with pytest.raises(ReplayError, match="there is no item 'Nope' in chosenList"):
        m.dragDrop(q.availableList, q.chosenList, "Backup", "Nope", timeout=0)


def test_a_whole_table(m, q, people, folder, entries):
    rows = [["Alice", "42", "Engineer"], ["Bob", 7, "Designer"], ["Eve", "30", "Manager"]]
    assert m.checkTable(q.peopleTable, rows)
    assert m.checkTable(q.peopleTable, [["Alice"], ["Bob"], ["Eve"]], columns=["Name"])
    (folder / "people.csv").write_text("Role;Name\nEngineer;Alice\nDesigner;Bob\nManager;Eve\n", encoding="utf-8-sig")
    assert m.checkTable(q.peopleTable, "people.csv")
    assert m.checkTable(q.chosenList, [["Calendar"]]) and m.checkTable(q.chosenList, [{"whatever": "Calendar"}])
    assert entries[0].text == "peopleTable has the 3 expected rows"

    assert not m.checkTable(q.peopleTable, [rows[0], ["Zoe", "1", "x"], ["Bob", "8", "Designer"], rows[2]], timeout=0)
    assert entries[-1].text == "peopleTable does not have the expected rows"
    assert "row 1 is missing: ['Zoe', '1', 'x']" in entries[-1].detail or "Zoe" in entries[-1].detail
    assert not m.checkTable(q.peopleTable, [rows[0], ["Bob", "8", "Designer"], rows[2]], timeout=0)
    assert entries[-1].detail == "row 1, Age: expected '8', actual '7'"
    assert not m.checkTable(q.peopleTable, rows[1:], timeout=0)
    assert entries[-1].detail == "row 0 is not expected: ['Alice', '42', 'Engineer']"
    assert not m.checkTable(q.peopleTable, rows, columns=["Size"], timeout=0)
    assert "no column 'Size'. Its columns are: Name, Age, Role" in entries[-1].detail
    assert not m.checkTable('{"type":"Nope"}', rows, timeout=0) and "the object was not found" in entries[-1].detail


# ---- data and cases -------------------------------------------------------------------------


def test_data_beside_the_test(m, folder):
    with (folder / "people.csv").open("w", newline="") as file:
        csv.writer(file).writerows([["name", "note"], ["Alice", "a, b"], ["Bob"]])
    (folder / "people.tsv").write_text("name\tage\nAlice\t42\n")
    (folder / "people.json").write_text(json.dumps([{"name": "Alice", "age": 42}]))
    assert m.dataset("people.csv") == [{"name": "Alice", "note": "a, b"}, {"name": "Bob", "note": ""}]
    assert m.dataset("people.tsv") == [{"name": "Alice", "age": "42"}]
    assert m.dataset("people.json") == [{"name": "Alice", "age": 42}]
    (folder / "bad.json").write_text("{}")
    with pytest.raises(FileNotFoundError, match=r"There is no file nope\.csv beside the test"):
        m.dataset("nope.csv")
    with pytest.raises(ValueError, match="list of objects"):
        m.dataset("bad.json")
    with pytest.raises(ValueError, match="csv, tsv or json"):
        m.dataset("people.xlsx")


def test_the_folder_is_the_one_of_the_script(m, tmp_path, monkeypatch):
    monkeypatch.delitem(sys.modules, "names", raising=False)
    (tmp_path / "test_x.py").write_text("def main(m):\n    return m.dataset('d.csv')\n")
    (tmp_path / "d.csv").write_text("a\n1\n")
    import runpy
    assert runpy.run_path(str(tmp_path / "test_x.py"))["main"](m) == [{"a": "1"}]


def test_what_fails_in_a_case_does_not_end_the_test(m, entries):
    seen = []
    for name in ("Alice", "Bob", "Eve"):
        with m.case(name):
            m.log("trying")
            if name == "Bob":
                raise ValueError("no")  # line of the script
            m.compare(name, "Eve")
            seen.append(name)
    m.log("after")
    assert seen == ["Alice", "Eve"]
    assert [(e.kind, e.case) for e in entries] == [
        ("section", "Alice"), ("log", "Alice"), ("fail", "Alice"), ("section", "Bob"), ("log", "Bob"), ("error", "Bob"),
        ("section", "Eve"), ("log", "Eve"), ("pass", "Eve"), ("log", "")]
    error = entries[5]
    assert error.text == "ValueError: no" and error.file == __file__
    assert Path(__file__).read_text().splitlines()[error.line - 1].endswith("# line of the script")
    assert report.current().failures == 2
    with pytest.raises(SystemExit), m.case("x"):
        raise SystemExit(3)
    assert report.current().case == ""


# ---- pictures --------------------------------------------------------------------------------


def size(image):
    return Image.open(io.BytesIO(image)).size


def test_a_picture_is_compared(m, q, server, folder, entries, monkeypatch):
    kept = folder / "pictures" / "form.png"
    assert not m.checkPicture(q.personForm, "form", timeout=0)
    first = entries[-1]
    assert "no picture 'form'" in first.text and first.picture_name == "form" and first.expected is None
    assert size(first.image) == (560, 420) and not kept.exists()

    monkeypatch.setenv("SPECTER_UPDATE_PICTURES", "1")
    assert m.checkPicture(q.personForm, "form") and size(kept.read_bytes()) == (560, 420)
    assert entries[-1].kind == "log" and "form" in entries[-1].text
    written = kept.stat().st_mtime_ns
    assert m.checkPicture(q.personForm, "form") and entries[-1].kind == "pass" and kept.stat().st_mtime_ns == written
    monkeypatch.delenv("SPECTER_UPDATE_PICTURES")

    assert m.checkPicture(q.personForm, "form")
    server.app.set_property(server.app.named("ageSpin"), "value", 77)
    assert not m.checkPicture(q.personForm, "form", timeout=0)
    failed = entries[-1]
    assert failed.expected == kept.read_bytes() and size(failed.image) == size(failed.difference) == (560, 420)
    assert "%" in failed.detail and failed.picture_name == "form"
    assert m.checkPicture(q.personForm, "form", tolerance=0.01)
    assert m.checkPicture(q.personForm, "form", ignore=[q.ageSpin]) and m.checkPicture(q.personForm, "form", ignore=[(104, 76, 80, 26)])
    assert not m.checkPicture(q.personForm, "form", ignore=[(0, 0, 50, 50)], timeout=0)


def test_a_color_that_is_a_little_off_can_be_forgiven(m, q, folder, entries):
    from specter.scripts import pictures
    white, nearly = (_png(Image.new("RGB", (10, 10), color)) for color in ((255, 255, 255), (255, 253, 255)))
    assert "by more than 2 of 255" in pictures.compare(white, nearly).problem
    assert not pictures.compare(white, nearly, color_tolerance=2).problem and pictures.compare(white, nearly, color_tolerance=1).problem
    with pytest.raises(ValueError, match="from 0 to 255"):
        m.checkPicture(q.nameEdit, "x", colorTolerance=300)


def _png(image):
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def test_a_picture_of_another_size_or_of_nothing(m, q, folder, entries):
    (folder / "pictures").mkdir()
    image = io.BytesIO()
    Image.new("RGB", (10, 10)).save(image, "PNG")
    (folder / "pictures" / "form.png").write_bytes(image.getvalue())
    assert not m.checkPicture(q.personForm, "form", timeout=0) and "560 × 420" in entries[-1].detail and "10 × 10" in entries[-1].detail
    assert not m.checkPicture(q.fileMenu, "form", timeout=0) and "nothing to see" in entries[-1].detail
    assert not m.checkPicture('{"type":"Nope"}', "form", timeout=0) and "not found" in entries[-1].detail
    (folder / "pictures" / "form.png").write_bytes(b"no picture")
    assert not m.checkPicture(q.personForm, "form", timeout=0) and "cannot be read" in entries[-1].detail
    for name in ("../form", "a/b", "", "c:x"):
        with pytest.raises(ValueError, match="name of a picture"):
            m.checkPicture(q.personForm, name)


# ---- objects ---------------------------------------------------------------------------------


def test_methods_give_back_what_they_return(m, q, people):
    table = m.waitForObject(q.peopleTable)
    assert table.rowsWith("Engineer") == 1 and table.clearSelection() is None


def test_a_misspelt_property_is_an_error(m, q, server):
    edit = m.waitForObject(q.nameEdit)
    with pytest.raises(AttributeError, match="nameEdit has no property 'txet'. Did you mean 'text'?"):
        edit.txet = "x"
    edit.text = "Alice"
    assert server.app.named("nameEdit").properties["text"] == "Alice"
    with pytest.raises(AttributeError, match="nameEdit has no property or method 'txet'. Did you mean 'text'?"):
        edit.txet  # noqa: B018
    with pytest.raises(AttributeError, match="'modal' of nameEdit is read-only"):
        edit.modal = True


def test_texts_and_states_read_as_in_qt(m, q):
    edit, label, box = m.waitForObject(q.nameEdit), m.waitForObject(q.statusLabel), m.waitForObject(q.newsletterCheck)
    edit.setText("Bob")
    assert edit.text == edit.text() == "Bob" and label.text == label.text() == "Ready"
    assert label.isVisible() is True and box.isChecked() is False and edit.isEnabled() is True
    label.setGeometry(1, 2, 3, 4)
    assert label.geometry["width"] == 3
    with pytest.raises(AttributeError, match="isFlying"):
        label.isFlying()


def test_objects_are_clicked_by_query_too(m, q, server):
    m.enterTextIntoObject(q.nameEdit, "Al")
    m.clickObject(q.addButton)
    m.hoverObject(m.waitForObject(q.addButton))
    assert server.app.named("statusLabel").properties["text"] == "Added Al"


# ---- an old server --------------------------------------------------------------------------


def test_an_old_server_can_do_what_it_could(q, entries):
    server = FakeServer(old=True)
    server.start()
    client = Client()
    client.connect_to_host("127.0.0.1", server.port)
    assert client.wait_for_connected(5)
    m = ScriptModule(client)
    names = {o.name: server.app.recorded(o) for o in server.app.objects()}
    try:
        m.setText(names["nameEdit"], "Alice")
        m.click(names["addButton"])
        assert m.checkProperty(names["statusLabel"].replace("Ready", "Added Alice"), "text", "Added Alice")
        m.selectItem(names["peopleTable"], row=0, column=0)
        assert m.waitForObject(names["nameEdit"]).clear() is None
        wait_for(lambda: server.app.named("nameEdit").properties["text"] == "")
        assert m.screenshot("the form")
        for new in (lambda: m.items(names["peopleTable"]), lambda: m.selectItem(names["peopleTable"], "Alice"),
                    lambda: m.table(names["peopleTable"]), lambda: m.checkTable(names["peopleTable"], []),
                    lambda: m.selectItem(names["peopleTable"], row=0, mode="toggle"),
                    lambda: m.dragDrop(names["availableList"], names["chosenList"], "Backup"), m.close):
            with pytest.raises(ClientException, match="too old to"):
                new()
    finally:
        client.close()
        server.stop()


def test_old_pictures_are_compared_as_well(q, entries, folder, monkeypatch):
    server = FakeServer(old=True)
    server.start()
    client = Client()
    client.connect_to_host("127.0.0.1", server.port)
    assert client.wait_for_connected(5)
    m = ScriptModule(client)
    monkeypatch.setenv("SPECTER_UPDATE_PICTURES", "1")
    window = server.app.recorded(server.app.window)
    assert m.checkPicture(window, "form")
    monkeypatch.delenv("SPECTER_UPDATE_PICTURES")
    assert m.checkPicture(window, "form", timeout=0)
    client.close()
    server.stop()


# ---- what an error shows --------------------------------------------------------------------


def test_the_traceback_of_an_error_is_the_scripts(m, q, entries, tmp_path):
    file = tmp_path / "test_x.py"
    file.write_text("def main(m):\n    helper(m)\n\n\ndef helper(m):\n    m.click('{\"type\":\"Nope\"}', timeout=0)\n")
    import runpy
    main = runpy.run_path(str(file))["main"]
    try:
        main(m)
    except TimeoutError as e:
        report.current().error(e, (str(file), 6))
    detail = entries[-1].detail
    assert "helper(m)" in detail and "timeout=0)" in detail and "module.py" not in detail and "grpc" not in detail
    assert detail.strip().splitlines()[-1].startswith("TimeoutError: ")


def test_an_item_can_be_shown():
    assert "Alice" in repr(Item(text="Alice", row=0, column=0, path="Alice"))
    assert os.environ.get("SPECTER_UPDATE_PICTURES") is None


def test_rows_by_number_are_waited_for(m, q, server):
    with pytest.raises(ReplayError, match="also after 0.3 seconds"):
        m.selectItem(q.peopleTable, row=0, timeout=0.3)
    m.setText(q.nameEdit, "Alice")
    threading.Timer(0.5, lambda: server.app.perform(server.app.named("addButton"), "click", {})).start()
    m.selectItem(q.peopleTable, row=0, timeout=5)


def test_data_that_would_test_nothing_is_told(m, tmp_path):
    report.current().folder = str(tmp_path)
    for name, data, why in (("empty.csv", b"name,age\n", "has no rows"), ("empty.json", b"[]", "has no rows"),
                            ("old.csv", "name\nJ\u00fcrgen\n".encode("cp1252"), "old.csv is not UTF-8 text. In Excel"),
                            ("twice.csv", b"name, name\na,b\n", "two columns that are called 'name'")):
        (tmp_path / name).write_bytes(data)
        with pytest.raises(ValueError, match=why):
            m.dataset(name)
    (tmp_path / "spaces.csv").write_bytes(b"name, age\nAlice,42\n")
    assert m.dataset("spaces.csv") == [{"name": "Alice", "age": "42"}]
