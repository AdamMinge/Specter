from __future__ import annotations

import os
import signal
from pathlib import Path

import pytest
from app_helpers import NAMES, Page, launch, watch
from google.protobuf.empty_pb2 import Empty

from specter.proto import specter_pb2 as pb
from specter.record.ingest import RecordingError, RecordingSession
from specter_app.context import AppContext
from specter_app.errors import AppError, Exists, Missing, NotNow
from specter_fake import FakeServer
from specter_fake.testing import wait_for


@pytest.fixture
def form(ctx: AppContext, page: Page) -> Page:
    launch(ctx.connection, "--user", "--pace", "0.05")
    wait_for(lambda: page.has("nameEdit") and page.has("statusLabel"))
    return page


def record(ctx: AppContext, page: Page) -> None:
    ctx.recorder.start()
    wait_for(lambda: any("addButton" in line for line in page.script_lines))
    ctx.recorder.stop()


def test_a_recording_makes_a_script(ctx: AppContext, form: Page) -> None:
    record(ctx, form)
    assert form.script_lines[0] == "m.setText(names.nameEdit, 'Alice')"
    assert form.script_lines[-1] == "m.click(names.addButton)"
    assert form.state["recorder"]["state"] == "stopped" and form.state["recorder"]["count"] == 5
    assert "m.setValue(names.ageSpin, 42)" in ctx.recorder.script()["script"]
    assert watch(ctx).events == form.events


def test_checks_go_where_they_are_put(ctx: AppContext, form: Page) -> None:
    record(ctx, form)
    first = form.events[0]["seq"]
    ctx.recorder.add("checkProperty", form.id_of("nameEdit"), {"name": "text"}, after=first)
    ctx.recorder.add("checkExists", form.id_of("addButton"))
    ctx.recorder.add("comment", args={"text": "done"})
    assert form.script_lines[1] == "m.checkProperty(names.nameEdit, 'text', 'Alice')"
    assert form.script_lines[-2:] == ["m.checkExists(names.addButton)", "# done"]
    assert form.events[1]["query"] == form.events[0]["query"]  # the object is not in the object map twice
    ctx.recorder.remove([form.events[1]["seq"]])
    assert form.script_lines[1] == "m.setValue(names.ageSpin, 42)"


def test_a_check_does_not_look_for_the_value_it_checks(ctx: AppContext, form: Page) -> None:
    ctx.recorder.add("checkProperty", form.id_of("statusLabel"), {"name": "text", "expected": "1 person"})
    assert form.script_lines == ["m.checkProperty(names.statusLabel, 'text', '1 person')"]
    assert '"text"' not in form.events[0]["query"]
    ctx.recorder.add("checkProperty", form.id_of("emailEdit"), {"name": "enabled"})
    assert '"enabled"' not in form.events[1]["query"]


def test_a_check_waits_for_typing_that_is_still_on_its_way(ctx: AppContext, form: Page) -> None:
    ctx.recorder._hold = 0.6
    ctx.recorder.start()
    ctx.recorder.add("checkExists", form.id_of("statusLabel"))  # before the fake user's first event has arrived
    wait_for(lambda: len(form.events) >= 3)
    assert form.script_lines[:2] == ["m.setText(names.nameEdit, 'Alice')", "m.setValue(names.ageSpin, 42)"]
    assert form.script_lines[2] == "m.checkExists(names.statusLabel)"
    ctx.recorder.stop()


def test_a_held_check_is_not_lost_when_the_recording_stops(ctx: AppContext, form: Page) -> None:
    ctx.recorder._hold = 60
    record_lines = form.script_lines
    assert record_lines == []
    ctx.recorder.start()
    wait_for(lambda: any("addButton" in line for line in form.script_lines))
    ctx.recorder.add("checkExists", form.id_of("statusLabel"))
    assert form.state["recorder"]["held"] == 1
    ctx.recorder.stop()
    assert form.script_lines[-1] == "m.checkExists(names.statusLabel)" and form.state["recorder"]["held"] == 0


@pytest.mark.skipif(os.name == "nt", reason="signals")
def test_the_recording_survives_the_application(ctx: AppContext, form: Page) -> None:
    ctx.recorder.start()
    wait_for(lambda: len(form.events) >= 2)
    os.kill(form.state["connection"]["app"]["pid"], signal.SIGKILL)
    wait_for(lambda: form.state["recorder"]["state"] == "stopped")
    assert len(form.events) >= 2 and form.state["recorder"]["problem"] and form.state["recorder"]["truncated"]
    launch(ctx.connection)
    ctx.recorder.start(keep=True)  # nothing is in its way
    ctx.recorder.stop()
    assert len(form.events) >= 2


def test_saving_keeps_the_names_of_the_suite(ctx: AppContext, form: Page, suite: Path) -> None:
    hand_made = NAMES.replace("nameEdit =", "who =") + "\n# my own line\nSOMETHING = 4\n"
    (suite / "names.py").write_text(hand_made)
    record(ctx, form)
    ctx.recorder.add("checkProperty", form.id_of("nameEdit"), {"name": "text"})
    assert ctx.recorder.save("login") == "test_login"
    names = (suite / "names.py").read_text()
    assert names.startswith(hand_made) and "roleCombo = " in names
    # The suite's own query finds the same object as the recorder's, so its name is used, and there is no second one.
    script = (suite / "test_login.py").read_text()
    assert "m.setText(names.who, 'Alice')" in script and "run(main)" in script
    assert "nameEdit =" not in names and "addButton2" not in names
    assert form.state["recorder"]["saved"] == "test_login" and "test_login" in form.state["suite"]["tests"]
    assert (suite / "login.recording.json").is_file()
    with pytest.raises(Exists):
        ctx.recorder.save("login")
    ctx.recorder.save("login", overwrite=True)
    assert (suite / "names.py").read_text() == names


def test_a_name_whose_query_finds_more_is_not_used(ctx: AppContext, form: Page, suite: Path) -> None:
    (suite / "names.py").write_text("""anyEdit = '{"type":"^QLineEdit$"}'\nother = '{"properties":{"objectName":"emailEdit"}}'\n""")
    record(ctx, form)
    assert form.script_lines[0] == "m.setText(names.nameEdit, 'Alice')"


def test_a_snippet_for_a_test_that_is_there(ctx: AppContext, form: Page, suite: Path) -> None:
    record(ctx, form)
    text = ctx.recorder.snippet()
    assert text.splitlines()[0].startswith("m.setText(names.nameEdit") and "def main" not in text
    assert "roleCombo = " in (suite / "names.py").read_text()


def test_renaming_an_object(ctx: AppContext, form: Page, suite: Path) -> None:
    record(ctx, form)
    event = next(e for e in form.events if e["object"] == "roleCombo")
    ctx.recorder.rename(event["query"], "role")
    assert "m.selectItem(names.role, item='Designer')" in form.script_lines
    for bad in ("nameEdit", "1st", "class", "with space"):
        with pytest.raises(AppError):
            ctx.recorder.rename(event["query"], bad)


def test_what_is_not_possible_now(ctx: AppContext, form: Page) -> None:
    with pytest.raises(NotNow):
        ctx.recorder.stop()
    with pytest.raises(NotNow):
        ctx.recorder.save("x")  # no suite
    ctx.recorder.start()
    for call in (ctx.recorder.clear, ctx.recorder.start, ctx.scripts.run_recording):
        with pytest.raises(NotNow):
            call()
    ctx.recorder.stop()
    ctx.recorder.clear()
    assert form.events == [] and form.state["recorder"]["state"] == "idle"


def test_going_on_gives_every_event_a_number_of_its_own(ctx: AppContext, form: Page) -> None:
    record(ctx, form)
    first = form.script_lines
    ctx.recorder.start(keep=True)
    wait_for(lambda: len(form.script_lines) > len(first) + 1)
    ctx.recorder.stop()
    numbers = [e["seq"] for e in form.events]
    assert len(set(numbers)) == len(numbers) and form.script_lines[:len(first)] == first
    count = len(form.events)
    ctx.recorder.remove([numbers[0]])
    assert len(form.events) == count - 1


def test_a_start_that_fails_keeps_the_old_recording(ctx: AppContext, form: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    record(ctx, form)
    ctx.recorder.rename(form.events[-1]["query"], "plus")
    events = list(form.events)
    for error in (RecordingError("The application does not answer."), RuntimeError("boom")):
        def fail(*args: object, error: Exception = error, **options: object) -> None:
            raise error

        monkeypatch.setattr(RecordingSession, "start", fail)
        with pytest.raises((AppError, RuntimeError)):
            ctx.recorder.start()
        assert form.state["recorder"]["state"] == "stopped" and form.state["recorder"]["problem"] == str(error)
        assert form.events == events and form.script_lines[-1] == "m.click(names.plus)"
    monkeypatch.undo()
    record(ctx, form)  # and one can try again
    assert form.state["recorder"]["problem"] == ""


def test_a_recording_that_the_application_ends_is_finished(ctx: AppContext, form: Page) -> None:
    ctx.recorder._cut_off_after = 0.2
    ctx.recorder.start()
    wait_for(lambda: form.script_lines)
    ctx.connection.client.recorder_stub.Stop(Empty())
    wait_for(lambda: form.state["recorder"]["state"] == "stopped")
    assert "has ended" in form.state["recorder"]["problem"] and form.state["recorder"]["truncated"] and form.script_lines
    record(ctx, form)


def test_an_event_that_cannot_be_read_does_not_lock_the_recorder(ctx: AppContext, inside: Page, fake: FakeServer) -> None:
    ctx.recorder.start()
    odd = [pb.RecordedEvent(seq=n, action=action, raw=True, object=pb.RecordedObjectRef(query="{}"))
           for n, action in enumerate(("mousePress", "mouseRelease"))]  # without the arguments they always have
    with fake.recorder.lock:
        fake.recorder.events.extend(odd)
    wait_for(lambda: len(inside.events) == 2)  # as they are
    ctx.recorder.stop()
    assert inside.state["recorder"]["state"] == "stopped" and len(inside.events) == 2
    ctx.recorder.clear()
    ctx.recorder.start()  # and it can go on
    ctx.recorder.stop()


def test_leaving_the_application_ends_the_recording_in_it(ctx: AppContext, inside: Page, fake: FakeServer) -> None:
    ctx.recorder.start()
    fake.recorder.record(fake.app.named("addButton"), "click", {})  # on its way when the user disconnects
    ctx.connection.disconnect()
    assert not fake.recorder.recording
    wait_for(lambda: inside.state["recorder"]["state"] == "stopped")
    assert len(inside.events) == 1 and not inside.state["recorder"]["problem"] and not inside.state["recorder"]["truncated"]


def test_infinity_is_a_value(ctx: AppContext, inside: Page, fake: FakeServer, suite: Path) -> None:
    fake.app.named("ageSpin").properties["singleStep"] = float("inf")
    spin = inside.id_of("ageSpin")
    ctx.recorder.add("checkProperty", spin, {"name": "singleStep"})
    ctx.recorder.add("checkProperty", spin, {"name": "singleStep", "expected": "inf"})  # as the page has it
    for line in inside.script_lines:
        assert line == "m.checkProperty(names.ageSpin, 'singleStep', float('inf'))"
    assert [event["args"]["expected"] for event in inside.events] == ["inf", "inf"]  # JSON has no word for it
    ctx.recorder.save("endless")
    assert "float('inf')" in (suite / "test_endless.py").read_text()


def test_editing_can_be_undone_and_done_again(ctx: AppContext, form: Page, suite: Path) -> None:
    record(ctx, form)
    ctx.recorder.save("login")
    before = form.script_lines
    assert form.state["recorder"]["undo"] == "" == form.state["recorder"]["redo"]
    with pytest.raises(NotNow, match="nothing to undo"):
        ctx.recorder.undo()
    ctx.recorder.remove([form.events[0]["seq"]])
    ctx.recorder.add("comment", args={"text": "new"}, after=form.events[0]["seq"])
    query = next(e["query"] for e in form.events if e["object"] == "roleCombo")
    with pytest.raises(AppError):  # it has its name in the suite now
        ctx.recorder.rename(query, "role")
    after = form.script_lines
    assert after[1] == "# new" and form.state["recorder"]["undo"] == "add the comment"
    ctx.recorder.undo()
    assert form.script_lines == before[1:] and form.state["recorder"]["redo"] == "add the comment"
    assert form.state["recorder"]["undo"] == "remove the step" and form.state["recorder"]["saved"] == ""
    ctx.recorder.undo()
    assert form.script_lines == before and form.state["recorder"]["saved"] == "test_login"  # as it was saved
    ctx.recorder.redo()
    ctx.recorder.redo()
    assert form.script_lines == after
    with pytest.raises(NotNow, match="nothing to do again"):
        ctx.recorder.redo()
    ctx.recorder.undo()
    ctx.recorder.remove([form.events[0]["seq"]])  # something else is done: the other way is closed
    assert form.state["recorder"]["redo"] == ""


def test_a_name_and_a_discarded_recording_come_back(ctx: AppContext, form: Page) -> None:
    record(ctx, form)
    before = form.script_lines
    ctx.recorder.rename(form.events[-1]["query"], "plus")
    assert form.script_lines[-1] == "m.click(names.plus)" and form.state["recorder"]["undo"] == "rename addButton"
    ctx.recorder.undo()
    assert form.script_lines == before
    ctx.recorder.clear()
    assert form.events == [] and form.state["recorder"]["undo"] == "discard the recording"
    ctx.recorder.undo()
    assert form.script_lines == before and form.state["recorder"]["state"] == "stopped"
    record(ctx, form)  # a new recording has a past of its own
    assert form.state["recorder"]["undo"] == ""


def test_nothing_is_undone_while_recording(ctx: AppContext, form: Page) -> None:
    record(ctx, form)
    ctx.recorder.remove([form.events[0]["seq"]])
    ctx.recorder.start(keep=True)
    with pytest.raises(NotNow, match="Stop the recording first"):
        ctx.recorder.undo()
    ctx.recorder.stop()


def test_steps_are_moved_and_changed(ctx: AppContext, form: Page, suite: Path) -> None:
    record(ctx, form)
    seqs = [e["seq"] for e in form.events]
    ctx.recorder.move([seqs[3], seqs[1]], after=None)
    assert [e["seq"] for e in form.events] == [seqs[1], seqs[3], seqs[0], seqs[2], seqs[4]]
    assert form.state["recorder"]["undo"] == "move 2 steps"
    ctx.recorder.undo()
    ctx.recorder.move([seqs[0]], after=seqs[4])
    assert [e["seq"] for e in form.events] == [*seqs[1:], seqs[0]]
    with pytest.raises(Missing):
        ctx.recorder.move([seqs[0]], after=seqs[0])
    ctx.recorder.change(seqs[0], {"text": "Bob"})
    assert form.script_lines[-1] == "m.setText(names.nameEdit, 'Bob')" and form.state["recorder"]["undo"] == "change the step"
    with pytest.raises(AppError, match="do not fit setText"):
        ctx.recorder.change(seqs[0], {"txt": "Bob"})
    ctx.recorder.change(seqs[0], object_id=form.id_of("emailEdit"))
    assert form.script_lines[-1] == "m.setText(names.emailEdit, 'Bob')"


def test_several_checks_are_one_edit(ctx: AppContext, form: Page) -> None:
    record(ctx, form)
    before = list(form.script_lines)
    ctx.recorder.add_all([("checkProperty", {"name": "text", "expected": "Al", "how": "contains"}),
                          ("checkProperty", {"name": "enabled"})], form.id_of("nameEdit"), after=form.events[0]["seq"])
    assert form.script_lines[1:3] == ["m.checkProperty(names.nameEdit, 'text', 'Al', how='contains')",
                                      "m.checkProperty(names.nameEdit, 'enabled', True)"]
    ctx.recorder.undo()
    assert form.script_lines == before
    for wrong in ({"name": "text", "how": "like"}, {"name": "text", "how": "matches", "expected": "("}):
        with pytest.raises(AppError):
            ctx.recorder.add("checkProperty", form.id_of("nameEdit"), wrong)
    assert form.script_lines == before


def test_checks_of_tables_cells_and_pictures(ctx: AppContext, form: Page, suite: Path) -> None:
    record(ctx, form)
    wait_for(lambda: len(ctx.contents.table(form.id_of("peopleTable")).rows) == 1)
    table = form.id_of("peopleTable")
    ctx.recorder.add("checkTable", table, {"columns": ["Name", "Age"]})
    ctx.recorder.add("checkCell", table, {"row": "Alice", "column": "Age", "expected": "42"})
    ctx.recorder.add("checkPicture", form.id_of("addButton"), {"name": "the button"})
    assert form.script_lines[-3:] == [
        "m.checkTable(names.peopleTable, [['Alice', '42']], columns=['Name', 'Age'])",
        "m.checkCell(names.peopleTable, 'Alice', 'Age', '42')", "m.checkPicture(names.addButton, 'the button')"]
    assert (suite / "pictures" / "the button.png").read_bytes().startswith(b"\x89PNG")
    with pytest.raises(Exists):
        ctx.recorder.add("checkPicture", form.id_of("addButton"), {"name": "the button"})
    ctx.recorder.add("checkPicture", form.id_of("addButton"), {"name": "the button", "overwrite": True})
    ctx.recorder.remove([e["seq"] for e in form.events if not e["action"].startswith("check")])
    ctx.scripts.run_recording()
    wait_for(lambda: form.state["recorder"]["replay"]["outcome"] != "", 20)
    assert form.state["recorder"]["replay"] == {"outcome": "passed", "message": "", "step": form.state["recorder"]["replay"]["step"],
                                                  "failures": []}


def test_a_cell_is_named_by_its_text_only_when_that_is_its_alone(ctx: AppContext, inside: Page, fake: FakeServer) -> None:
    for age in (42, 43):
        fake.app.add_person("Alice", age, "Engineer")
    table = inside.id_of("peopleTable")
    cell = {"row": "Alice", "column": "Age", "expected": "43"}
    with pytest.raises(AppError, match="Several entries"):
        ctx.recorder.add("checkCell", table, cell)
    with pytest.raises(Missing):
        ctx.recorder.add("checkCell", table, {**cell, "row": "Bob"})
    assert inside.events == []
    ctx.recorder.add("checkCell", table, {**cell, "number": 1})
    fake.app.named("peopleTable").items.pop(0)
    ctx.recorder.add("checkCell", table, {**cell, "number": 0})
    assert inside.script_lines == ["m.checkCell(names.peopleTable, 1, 'Age', '43')", "m.checkCell(names.peopleTable, 'Alice', 'Age', '43')"]
