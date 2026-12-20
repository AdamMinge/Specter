"""The checks of a test script and what they report."""
import subprocess
import sys

import grpc
import pytest

from specter import Client
from specter.scripts import report
from specter.scripts.items import is_text
from specter.scripts.module import ReplayError, equal
from specter.scripts.wrappers import ObjectWrapper


def kinds(entries):
    return [e.kind for e in entries if e.kind != "step"]


def test_equality_is_what_a_test_means():
    assert equal(0.1 + 0.2, 0.3) and equal(3.0, 3) and equal({"x": 1.0}, {"x": 1}) and equal([1, "a"], [1.0, "a"])
    assert not equal(True, 1) and not equal(1, 2) and not equal("1", 1) and not equal({"x": 1}, {}) and not equal([1], [1, 2])


@pytest.mark.parametrize("one, other", [(4900000001, 4900000002), (4900000001.0, 4900000002), (2 ** 60, 2 ** 60 + 1)])
def test_of_whole_numbers_every_digit_counts(one, other):
    assert not equal(one, other) and equal(one, one) and not is_text(str(int(one)), other) and is_text(str(int(one)), one)
    assert equal(1e20 / 3, 1e20 / 3 * (1 + 1e-12)) and is_text("0.3", 0.1 + 0.2) and is_text("42.0", 42) and not is_text("x", 0)


def test_a_check_that_could_not_fail_is_refused(m, q, entries):
    box = m.waitForObject(q.addButton)
    for use in (lambda: m.verify(box.isEnabled), lambda: m.waitFor(lambda: box.isEnabled), lambda: m.verify(box.click)):
        with pytest.raises(TypeError, match=r"write \(\) after it"):
            use()
    assert m.verify(box.isEnabled()) and m.verify(box.text)  # a text can be called too, and is one
    with pytest.raises(ValueError, match="from 0 to 1"):
        m.checkPicture(q.addButton, "button", tolerance=5)
    assert kinds(entries) == ["pass", "pass"]


def test_a_check_reports_the_line_of_the_script_and_goes_on(m, entries):
    line = sys._getframe().f_lineno
    assert m.compare(1, 1) is True
    assert m.compare("a", "b", "the title") is False
    assert m.verify([], "has people") is False
    assert kinds(entries) == ["pass", "fail", "fail"]
    assert [e.line for e in entries] == [line + 1, line + 2, line + 3] and entries[0].file == __file__
    assert entries[1].text == "the title" and "expected: 'b'" in entries[1].detail and "actual:   'a'" in entries[1].detail
    assert report.current().failures == 2 and report.current().passes == 1


def test_properties_are_waited_for_and_looked_into(m, q, server, entries):
    import threading
    threading.Timer(0.4, server.app.set_property, (server.app.named("nameEdit"), "text", "Alice")).start()
    assert m.checkProperty(q.nameEdit, "text", "Alice", timeout=5)
    assert m.checkProperty(q.nameEdit, "geometry.width", 180)
    assert not m.checkProperty(q.nameEdit, "text", "Bob", timeout=0)
    assert not m.checkProperty(q.nameEdit, "geometry.depth", 1, timeout=0)
    assert entries[0].text == "nameEdit.text is 'Alice'"
    assert entries[2].text == "nameEdit.text is not 'Bob'" and "actual:   'Alice'" in entries[2].detail
    assert "not found" in entries[3].detail
    with pytest.raises(TimeoutError, match="nameEdit.text is still 'Alice'"):
        m.waitForProperty(q.nameEdit, "text", "Bob", timeout=0)


def test_existence(m, q, entries):
    assert m.checkExists(q.addButton) and m.checkMissing('{"type":"QDialog"}')
    assert not m.checkExists('{"type":"QDialog"}', timeout=0) and not m.checkMissing(q.addButton, timeout=0)
    assert [e.text for e in entries] == ["addButton exists", "QDialog does not exist", "QDialog does not exist", "addButton still exists"]


def test_whole_numbers_keep_all_their_digits():
    from specter.client import convert_from_value, convert_to_value
    from specter.scripts.checks import equal
    for number in (2 ** 53 + 1, -(2 ** 63), 2 ** 64 - 1, 10 ** 400, 7, 2 ** 60):
        sent = convert_to_value(number)
        assert (sent.WhichOneof("kind") == "string_value") is (number not in (7, 2 ** 60, -(2 ** 63)))
        assert equal(convert_from_value(sent), number)
    assert not equal("7", 7) and not equal(str(2 ** 53 + 1), 2 ** 53 + 3)


def test_a_failure_comes_with_a_picture_of_the_window_in_use(m, q, server, entries):
    m.click(q.addButton)
    m.failed("look at this")
    m.trigger(q.actionAbout)
    m.failed("and at the dialog")
    import io

    from PIL import Image
    pictures = [Image.open(io.BytesIO(e.image)).size for e in entries if e.image]
    assert pictures == [(560, 420), (260, 130)]
    assert m.screenshot("the table", q.peopleTable) and Image.open(io.BytesIO(entries[-1].image)).size == (240, 340)
    server.stop()
    m.failed("the application is gone")
    assert entries[-1].image is None


def test_steps_are_reported_with_the_symbol(m, q, entries):
    m.setText(q.nameEdit, "Alice")
    assert (entries[0].kind, entries[0].text, entries[0].detail) == ("step", "setText nameEdit", "text='Alice'")


def test_replaying_really_changes_the_application(m, q, server):
    m.setText(q.nameEdit, "Alice")
    m.setValue(q.ageSpin, 42)
    m.click(q.addButton)
    assert server.app.named("peopleTable").items == [["Alice", "42", "Engineer"]]
    with pytest.raises(ReplayError, match="setText nameLabel failed: action 'setText' is not supported by QLabel"):
        m.setText(q.nameLabel, "x")


def test_an_object_that_is_not_unique_is_explained(m):
    with pytest.raises(TimeoutError, match="2 objects match"):
        m.waitForObject('{"type":"QPushButton"}', timeout=0)


def test_values_of_an_object_are_read_every_time(m, q, server):
    spin = m.waitForObject(q.ageSpin)
    assert spin.value == 0
    server.app.set_property(server.app.named("ageSpin"), "value", 7)
    assert spin.value == 7
    spin.value = 8
    assert server.app.named("ageSpin").properties["value"] == 8
    with pytest.raises(AttributeError, match="read-only"):
        spin.modal = True
    with pytest.raises(AttributeError, match="ageSpin has no property or method 'nope'"):
        spin.nope  # noqa: B018
    assert spin.getParent().objectName == "centralwidget" and spin.getParent().getParent().getParent() is None


OLD_SCRIPT = '''
from specter import ScriptModule
import names


def main(m: ScriptModule):
    m.setText(names.nameEdit, 'Alice')
    m.setValue(names.ageSpin, 42)
    m.click(names.addButton)


if __name__ == "__main__":
    from PySide6.QtNetwork import QHostAddress

    from specter import Client

    client = Client()
    client.connect_to_host(QHostAddress("127.0.0.1"), 5010)
    if not client.wait_for_connected(10):
        raise SystemExit("Could not connect to the Specter server")
    main(ScriptModule(client))
'''


def test_a_script_of_the_old_viewer_runs_without_pyside6(q, server, tmp_path, monkeypatch):
    (tmp_path / "names.py").write_text("\n".join(f"{n} = {getattr(q, n)!r}" for n in ("nameEdit", "ageSpin", "addButton")))
    (tmp_path / "test_old.py").write_text(OLD_SCRIPT)
    monkeypatch.setenv("SPECTER_CONNECT_TO", f"127.0.0.1:{server.port}")
    code = "from specter.scripts import qt_compat; qt_compat.install(); import runpy; runpy.run_path('test_old.py', run_name='__main__')"
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path, check=True, timeout=30)
    assert server.app.named("peopleTable").items == [["Alice", "42", "Engineer"]]


@pytest.mark.parametrize(("body", "code", "shown"), [
    ("m.checkProperty(names.ageSpin, 'value', 0)", 0, "PASS       ageSpin.value is 0"),
    ("m.compare(1, 2); m.log('after')", 1, "LOG        after"),
])
def test_run_ends_with_the_verdict(q, server, tmp_path, monkeypatch, body, code, shown):
    (tmp_path / "names.py").write_text(f"ageSpin = {q.ageSpin!r}\n")
    (tmp_path / "test_new.py").write_text(
        f"from specter import run\nimport names\n\n\ndef main(m):\n    {body}\n\n\nif __name__ == '__main__':\n    run(main)\n")
    monkeypatch.setenv("SPECTER_SERVER_PORT", str(server.port))
    done = subprocess.run([sys.executable, "test_new.py"], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (done.returncode, shown in done.stdout) == (code, True), done.stdout + done.stderr


def test_the_stand_ins_for_qt():
    from specter import QPoint, Qt
    from specter.proto.specter_pb2 import MouseButton
    from specter.proto.utils import create_key_event, create_mouse_button, create_position

    assert create_mouse_button(Qt.MouseButton.RightButton) == create_mouse_button("right") == MouseButton.RIGHT
    event = create_key_event(Qt.Key.Key_Return, Qt.ControlModifier | Qt.ShiftModifier)
    assert (event.key_code, event.ctrl, event.shift, event.alt) == (0x01000004, True, True, False)
    assert Qt.Key_A == 65 and Qt.Key_F1 == 0x01000030 and Qt.Key_Left == 0x01000012 and Qt.Key_Delete == 0x01000007
    assert create_position(QPoint(3, 4))["offset"].y == create_position((3, 4))["offset"].y == 4
    with pytest.raises(ValueError, match="Unsupported mouse button"):
        create_mouse_button("thumb")
    client = Client()
    client.close()


def test_the_window_of_the_last_object_is_found(m, q, server, client):
    m.waitForObject(q.nameEdit)
    window = m._window_of_last_object()
    assert window == server.app.window.id
    top = ObjectWrapper.create_wrapper_object(client, window)
    assert top.getParent() is None and m.waitForObject(q.nameEdit).getParent().getParent().id == window


def test_an_application_that_hangs_gives_no_picture_and_is_not_waited_for(m, q, server, monkeypatch):
    import time
    m.waitForObject(q.nameEdit)
    monkeypatch.setattr("specter.scripts.checks.PICTURE_TIMEOUT_S", 0.2)
    with server.app.lock:
        started = time.monotonic()
        with pytest.raises(grpc.RpcError):
            m._failure_picture()
        assert time.monotonic() - started < 5


def test_a_property_can_be_compared_in_several_ways(m, q, server, entries):
    server.app.set_property(server.app.named("nameEdit"), "text", "Alice Smith")
    assert m.checkProperty(q.nameEdit, "text", "Smith", how="contains")
    assert m.checkProperty(q.nameEdit, "text", r"^Al\w+ ", how="matches")
    assert m.checkProperty(q.nameEdit, "text", "", how="differs")
    assert not m.checkProperty(q.nameEdit, "text", "Bob", timeout=0, how="contains")
    assert [e.text for e in entries] == ["nameEdit.text contains 'Smith'", r"nameEdit.text matches '^Al\\w+ '",
                                         "nameEdit.text differs from ''", "nameEdit.text does not contain 'Bob'"]
    assert entries[-1].detail == "expected: contains 'Bob'\nactual:   'Alice Smith'" and entries[-1].missing == ""
    with pytest.raises(ValueError, match="'equals', 'differs'"):
        m.checkProperty(q.nameEdit, "text", "Bob", how="like")
    import re
    with pytest.raises(re.error):
        m.checkProperty(q.nameEdit, "text", "(", how="matches")


def test_a_failure_says_which_query_found_nothing(m, q, entries):
    nobody = '{"type":"Nope"}'
    m.checkExists(nobody, timeout=0)
    m.checkProperty(nobody, "text", "", timeout=0)
    m.checkTable(nobody, [], timeout=0)
    m.checkPicture(nobody, "x", timeout=0)
    m.checkCell(nobody, 0, 0, "x", timeout=0)
    assert [e.missing for e in entries] == [nobody] * 5
    with pytest.raises(TimeoutError) as caught:
        m.click(nobody, timeout=0)
    report.current().error(caught.value, ("", 0))
    assert entries[-1].missing == nobody and entries[-1].text.startswith("TimeoutError: Nope was not found")
    m.checkProperty(q.nameEdit, "no such", 1, timeout=0)
    assert entries[-1].missing == ""


def test_one_cell(m, q, server, entries):
    m.setText(q.nameEdit, "Alice")
    m.setValue(q.ageSpin, 42)
    m.click(q.addButton)
    table = '{"type":"^QTableWidget$","properties":{"objectName":"peopleTable"}}'
    assert m.checkCell(table, "Alice", "Age", 42) and m.checkCell(table, 0, 0, "Alice")
    assert not m.checkCell(table, "Alice", "Age", 43, timeout=0)
    assert entries[-1].text == "peopleTable['Alice', 'Age'] is not 43" and "actual:   '42'" in entries[-1].detail
    assert not m.checkCell(table, "Bob", "Age", 43, timeout=0) and "no cell 'Bob'" in entries[-1].detail
