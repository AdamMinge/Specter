"""What an AI assistant can do: the tools, used through the protocol, on the fake application."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import anyio
import httpx
import psutil
import pytest
from app_helpers import Page, connect_to, launch, write_test
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters
from mcp.server import MCPServer

from specter.suite import Suite
from specter_app import __version__
from specter_app.app import RunningServer, start_server
from specter_app.context import AppContext
from specter_app.errors import AppError
from specter_app.mcp import bridge, debugging
from specter_app.mcp.acting import key_of
from specter_app.mcp.bridge import find_window
from specter_app.mcp.command import AssistantServer
from specter_app.mcp.server import make_server
from specter_app.mcp.session import Session
from specter_app.mcp.values import how_to_set, like, shown
from specter_app.services import connection
from specter_fake import FakeServer
from specter_fake.items import Row
from specter_fake.model import FakeObject
from specter_fake.testing import wait_for

Call = Callable[..., Awaitable[str]]


def caller(client: Client) -> Call:
    async def call(tool: str, /, *, fails: bool = False, **arguments: Any) -> str:
        result = await client.call_tool(tool, arguments)
        text = "\n".join(c.text if c.type == "text" else f"<{c.type}>" for c in result.content)
        assert bool(result.is_error) == fails, text
        return text

    return call


def tools_for(ctx: AppContext) -> Call:
    server = make_server(Session(ctx), MCPServer)

    async def call(tool: str, /, **arguments: Any) -> str:
        async with Client(server) as client:  # what is kept is in the session, not in the connection
            return await caller(client)(tool, **arguments)

    return call


@pytest.fixture
def call(ctx: AppContext) -> Call:
    return tools_for(ctx)


@pytest.fixture
def form(ctx: AppContext, call: Call) -> Call:
    """With the form connected."""
    launch(ctx.connection)
    ctx.objects.settle(quiet=0.3)
    return call


async def test_the_user_hears_that_unsaved_text_keeps_a_suite_open(ctx: AppContext, page: Page, call: Call, suite: Path,
                                                                   tmp_path: Path) -> None:
    ctx.suites.unsaved = ["test_a.py"]
    told = await call("open_suite", path=str(tmp_path / "other"), create=True, fails=True)
    assert "test_a.py" in told and ctx.suites.suite.path == suite
    last = page.state["assistant"]["last"]
    assert last["text"].startswith("could not open") and "test_a.py" in last["refused"]
    ctx.suites.unsaved = []
    assert "other" in await call("open_suite", path=str(tmp_path / "other"), create=True)


# ---- the application ---------------------------------------------------------------------


async def test_start_look_act_check_and_leave(ctx: AppContext, call: Call, suite: Path) -> None:
    assert "Not connected" in await call("status")
    assert "Not connected" not in await call("start_application", path=sys.executable, arguments="-m specter_fake")
    outline = await call("show_objects")
    assert 'QPushButton addButton "Add" #' in outline and 'nameEdit #' in outline and "qt_scrollarea_viewport" not in outline
    assert await call("set_value", object="nameEdit", value="Alice") == "Done (step 1): m.setText(names.nameEdit, 'Alice')"
    assert "(step 2)" in await call("click", object="Add")  # by the text on it
    assert (await call("check_property", object="statusLabel", name="text", expected="Added Alice")).startswith("PASSED")
    assert "= \"Alice\"" in await call("show_objects", object="nameEdit")
    assert "echoMode: Normal" in await call("describe_object", object="nameEdit")
    assert "Connected to" in (status := await call("status")) and "Your steps: 3" in status
    assert "was ended" in await call("leave_application")
    assert ctx.connection.state()["state"] == "idle"


async def test_without_an_application_every_tool_says_so(call: Call) -> None:
    for tool, arguments in (("show_objects", {}), ("click", {"object": "x"}), ("take_picture", {}), ("find_objects", {"text": "a"})):
        assert "not connected to an application" in await call(tool, fails=True, **arguments)
    assert "open_suite" in await call("status")
    assert "Say which program" in await call("start_application", fails=True)


async def test_an_application_with_the_server_in_it_is_reached_by_its_address(call: Call, fake: FakeServer) -> None:
    assert "Connected" in await call("attach_to_application", address=f"127.0.0.1:{fake.port}")
    for wrong in ("127.0.0.1", "127.0.0.1:http", ":5010", "127.0.0.1:99999"):
        assert "is no address, like" in await call("attach_to_application", address=wrong, fails=True)
    assert "either the process or the address" in await call("attach_to_application", fails=True)


async def test_an_application_that_stays_is_not_said_to_have_ended(ctx: AppContext, call: Call, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(connection, "CLOSE_WAIT_S", 0.5)
    launch(ctx.connection, "--on-quit", "stay")
    process = psutil.Process(ctx.connection.state()["app"]["pid"])
    ctx.connection.disconnect()
    try:
        await call("attach_to_application", process=str(process.pid))
        told = await call("leave_application", end=True)
        assert "still runs" in told and "was ended" not in told and process.is_running()
    finally:
        process.kill()


async def test_an_application_that_ends_is_told(ctx: AppContext, form: Call) -> None:
    answer = await form("click", object="Quit")
    assert "The application is gone." in answer and "exited" in answer
    assert "Not connected" in await form("status")


async def test_what_the_application_says_is_told(ctx: AppContext, inside: Page, fake: FakeServer, call: Call) -> None:
    perform = fake.app.perform

    def complaining(*arguments: Any) -> None:
        perform(*arguments)
        fake.app.warn("QLayout: something is odd")

    fake.app.perform = complaining  # type: ignore[method-assign]
    wait_for(lambda: len(fake.app.messages) == 0 and ctx.objects.node(inside.id_of("addButton")) is not None)
    assert "The application says (warning): QLayout: something is odd" in await call("click", object="addButton")
    wait_for(lambda: any(line["stream"] == "app" for line in inside.lines))


# ---- which object is meant -----------------------------------------------------------------


async def test_the_ways_to_name_an_object(ctx: AppContext, form: Call, suite: Path) -> None:
    ref = (await form("find_objects", text="addButton")).split("#")[1].split()[0]
    for given in (f"#{ref}", ref, "addButton", "names.addButton", "add", '{"type":"^QPushButton$","properties":{"text":"Add"}}'):
        assert f"#{ref}" in (await form("describe_object", object=given)).splitlines()[0]
    assert "similar" in (wrong := await form("click", object="adButton", fails=True)) and f"#{ref}" in wrong
    assert "must be one" in await form("click", object='{"type":"^QLineEdit$"}', timeout=0, fails=True)
    assert "not a query" in await form("click", object='{"type":', fails=True)
    assert "There is no #999" in await form("click", object="#999", fails=True)


async def test_a_number_on_an_object_is_not_taken_for_a_ref(ctx: AppContext, inside: Page, fake: FakeServer, call: Call) -> None:
    for text in ("7", "8"):
        FakeObject("QPushButton", f"key{text}", fake.app.named("centralwidget"), text=text)
    wait_for(lambda: inside.has("key8"))
    await call("show_objects", all=True)  # so that #7 and #8 are other objects
    told = await call("click", object="7", fails=True)
    assert "7 can mean several objects" in told and "key7" in told and " #7" in told
    assert "key7" in await call("describe_object", object="key7")
    assert "key7" not in (await call("describe_object", object="#7")).splitlines()[0]
    fresh = tools_for(ctx)  # an assistant that has seen nothing yet
    assert "key8" in await fresh("describe_object", object="8")


async def test_a_ref_never_means_another_object(form: Call) -> None:
    opened = await form("click", object="About")
    assert "Opened: QDialog aboutDialog" in opened
    ref = "#" + (await form("find_objects", text="closeButton")).split("#")[1].split()[0]
    assert "Closed: QDialog aboutDialog" in await form("click", object=ref)
    assert "does not exist any more" in await form("click", object=ref, fails=True)
    assert "PASSED" in await form("check_exists", object="aboutDialog", exists=False)
    steps = await form("show_steps")
    assert "m.checkMissing(names.aboutDialog)" in steps  # known from when it was there


# ---- acting -----------------------------------------------------------------------------------


@pytest.mark.parametrize("object, value, line", [
    ("ageSpin", 42, "m.setValue(names.ageSpin, 42)"), ("ageSpin", "42", "m.setValue(names.ageSpin, 42)"),
    ("roleCombo", "Designer", "m.selectItem(names.roleCombo, item='Designer')"), ("roleCombo", 2, "m.setCurrentIndex(names.roleCombo, 2)"),
    ("newsletterCheck", True, "m.setChecked(names.newsletterCheck, True)"),
    ("newsletterCheck", "on", "m.setChecked(names.newsletterCheck, True)"),
    ("birthEdit", "1990-02-03", "m.setDateTime(names.birthEdit, '1990-02-03')"),
    ("notesEdit", "a\nb", "m.setText(names.notesEdit, 'a\\nb')"), ("nameEdit", 5, "m.setText(names.nameEdit, '5')"),
])
async def test_set_value_does_what_fits_the_widget(form: Call, object: str, value: Any, line: str) -> None:
    assert line in await form("set_value", object=object, value=value)


async def test_set_value_says_what_is_possible(form: Call) -> None:
    assert "'Engineer', 'Designer', 'Manager'" in await form("set_value", object="roleCombo", value="Boss", fails=True)
    assert "takes a number" in await form("set_value", object="ageSpin", value="many", fails=True)
    assert "set_property" in await form("set_value", object="nameLabel", value="x", fails=True)


async def test_items(ctx: AppContext, form: Call) -> None:
    for name in ("Alice", "Bob"):
        await form("set_value", object="nameEdit", value=name)
        await form("click", object="addButton")
    table = await form("read_items", object="peopleTable")
    assert "2 rows, 3 columns" in table and "Name | Age | Role" in table and "1  Bob | 0 | Engineer" in table
    assert "… 1 more rows: first_row=1" in await form("read_items", object="peopleTable", rows=1)
    assert "m.selectItem(names.peopleTable, " in await form("use_item", object="peopleTable", item="Bob")
    assert 'm.openContextMenu(names.peopleTable, ' in await form("use_item", object="peopleTable", do="context_menu", item="Bob")
    assert "name the entry by its text" in await form("use_item", object="peopleTable", do="context_menu", row=0, fails=True)
    assert "no entry 'Carl'" in await form("use_item", object="peopleTable", item="Carl", fails=True)
    assert "Say which entry" in await form("use_item", object="peopleTable", fails=True)
    assert "There is no use of an entry 'eat'" in await form("use_item", object="peopleTable", do="eat", item="Bob", fails=True)


async def test_what_lies_in_the_containers_of_qt_is_shown(ctx: AppContext, call: Call, fake: FakeServer) -> None:
    stack = FakeObject("QWidget", "qt_tabwidget_stackedwidget", FakeObject("QWidget", "tabs", fake.app.named("centralwidget")))
    FakeObject("QLabel", "onThePage", FakeObject("QWidget", "page", stack))
    FakeObject("QLabel", "onTheOther", FakeObject("QWidget", "other", stack, visible=False))
    connect_to(ctx, fake)
    ctx.objects.settle(quiet=0.3)
    lines = (await call("show_objects")).splitlines()
    depth = [len(line) - len(line.lstrip()) for name in (" tabs", " page", " onThePage") for line in lines if name in line]
    assert depth == [depth[0], depth[0] + 2, depth[0] + 4]
    assert "qt_tabwidget" not in "".join(lines) and "onTheOther" not in "".join(lines)
    assert "qt_tabwidget" in await call("show_objects", all=True)


async def test_the_menus_of_a_window_are_named(form: Call) -> None:
    assert "QMenuBar menubar" in (outline := await form("show_objects")) and "= menus File (read_items" in outline
    assert "Quit" in await form("read_items", object="menubar", below=True)


async def test_the_target_of_a_drop_is_named_like_any_object(ctx: AppContext, form: Call) -> None:
    told = await form("perform", object="availableList", action="dragDrop", arguments={"item": "Reports", "target": "chosenList"})
    assert 'm.dragDrop(names.availableList, ' in told and "chosenList" in told
    assert "Reports" in await form("read_items", object="chosenList")
    assert "No object is called nowhere" in await form("perform", object="availableList", action="dragDrop", fails=True, timeout=0,
                                                       arguments={"item": "Backup", "target": "nowhere"})


async def test_answers_have_an_end(ctx: AppContext, inside: Page, fake: FakeServer, call: Call, suite: Path) -> None:
    fake.app.named("availableList").items = [Row([f"Person {n}"]) for n in range(600)]
    read = await call("read_items", object="availableList", rows=100_000)
    assert len(read.splitlines()) < 510 and "more rows: first_row=500" in read
    assert len(await call("check_table", object="availableList")) < 1000
    assert len(await call("show_steps")) < 1000
    assert "Person 599" in await call("save_steps_as_test", name="all"), "the test has all of it"


async def test_keys_the_mouse_and_what_only_a_program_can(ctx: AppContext, form: Call) -> None:
    assert "m.keyClick(names.nameEdit, key=83, modifiers='ctrl')" in await form("press_key", key="Ctrl+S", object="nameEdit")
    assert "mouseClick(names.colorSwatch, x=30, y=29)" in await form("click", object="colorSwatch")
    assert "openContextMenu(names.nameEdit, x=5, y=13)" in await form("click", object="nameEdit", button="right", x=5)
    assert "wheel(" in await form("perform", object="peopleTable", action="wheel", arguments={"x": 1, "y": 1, "dx": 0, "dy": -120})
    assert "arguments of wheel are wrong" in await form("perform", object="peopleTable", action="wheel", fails=True)
    assert "windowTitle is \"Hi\" now" in await form("set_property", object="personForm", name="windowTitle", value="Hi")
    assert "windowTitle" in await form("show_steps")
    assert "clear" in await form("call_method", object="nameEdit", method="clear")
    assert "no method fly" in await form("call_method", object="nameEdit", method="fly", fails=True)
    assert "no property txet" in await form("set_property", object="nameEdit", name="txet", value="", fails=True)


@pytest.mark.parametrize("text, key, modifiers, typed", [
    ("a", 65, "", "a"), ("A", 65, "shift", "A"), ("Return", 0x01000004, "", ""), ("ctrl+shift+s", 83, "ctrl+shift", ""),
    ("F5", 0x01000034, "", ""), ("Ctrl++", 0x2B, "ctrl", ""), ("+", 0x2B, "", "+"), ("Space", 0x20, "", " "),
    ("Esc", 0x01000000, "", ""), ("7", 55, "", "7"),
])
def test_names_of_keys(text: str, key: int, modifiers: str, typed: str) -> None:
    assert key_of(text) == {"key": key, "modifiers": modifiers, "text": typed}


def test_wrong_keys_are_explained() -> None:
    for wrong in ("Hyper+a", "Foo"):
        with pytest.raises(AppError, match="There is no"):
            key_of(wrong)


def test_values_are_taken_as_meant() -> None:
    assert like("42", 1) == 42 and like("1.5", 1) == 1.5 and like("x", 1) == "x" and like("42", "a") == "42"
    assert like("false", True) is False and like("2026-01-02", {"type": "QDate", "iso": ""}) == {"type": "QDate", "iso": "2026-01-02"}
    assert like('{"type":"QSize","width":1,"height":2}', {"type": "QSize", "width": 0, "height": 0})["width"] == 1
    assert shown({"type": "QDate", "iso": "2026-01-02"}) == "2026-01-02" and shown("x" * 500).endswith("(502 characters)")
    assert how_to_set({"currentIndex": 0, "currentText": "", "editable": True}, "new", ["old"]) == ("setText", {"text": "new"})
    entries = ["Read/write", "Same", "Same", ""]
    assert how_to_set({"currentIndex": 0}, "Read/write", entries) == ("selectItem", {"item": "Read\\/write"})
    assert how_to_set({"currentIndex": 0}, "Same", entries) == ("setCurrentIndex", {"index": 1})
    assert how_to_set({"currentIndex": 0}, "", entries) == ("setCurrentIndex", {"index": 3})


# ---- checks and steps ------------------------------------------------------------------------


async def test_numbers_and_texts_are_compared_as_they_look(form: Call) -> None:
    await form("set_value", object="nameEdit", value="42")
    assert (await form("check_property", object="nameEdit", name="text", expected=42)).startswith("PASSED")
    assert (await form("check_property", object="nameEdit", name="text", expected=4, how="contains")).startswith("PASSED")
    assert "expected='42'" in (steps := await form("show_steps")) or "'text', '42')" in steps


async def test_a_password_is_never_told(ctx: AppContext, inside: Page, fake: FakeServer, call: Call, suite: Path) -> None:
    FakeObject("QLineEdit", "passwordEdit", fake.app.named("centralwidget"),
               echoMode={"type": "QLineEdit::EchoMode", "keys": "Password", "value": 2})
    wait_for(lambda: inside.has("passwordEdit"))
    answers = [await call("set_value", object="passwordEdit", value="geheim"),
               await call("type_text", object="passwordEdit", text="nis"),
               await call("press_key", object="passwordEdit", key="x"),
               await call("set_property", object="passwordEdit", name="text", value="geheim"),
               await call("call_method", object="passwordEdit", method="setText", arguments=["geheim"])]
    assert fake.app.named("passwordEdit").properties["text"] == "geheim"
    for tool, arguments in (("show_objects", {}), ("describe_object", {}), ("describe_object", {"properties": ["text"]}),
                            ("check_property", {"name": "text", "expected": "", "timeout": 0}),
                            ("check_property", {"name": "text", "expected": "", "how": "differs"})):
        answers.append(await call(tool, **{"object": "passwordEdit", **arguments}))
    assert answers[-2].startswith("FAILED") and answers[-1].startswith("PASSED")
    answers.append(await call("check_property", object="passwordEdit", name="text", expected="geheim", fails=True))
    answers += [await call("show_steps"), await call("save_steps_as_test", name="login")]
    assert answers[-2].count("masked password field") == 1, "typed in several goes, it is one thing to fill in"
    told = "\n".join([*answers, *(str(line) for line in inside.lines), (suite / "test_login.py").read_text()])
    assert not [word for word in ("geheim", "nis", "'x'") if word in told]


async def test_steps_become_a_test_that_passes(ctx: AppContext, form: Call, suite: Path) -> None:
    ctx.suites.suite.set_app(type(ctx.suites.suite.app())(sys.executable, "-m specter_fake", "", True))
    await form("set_value", object="nameEdit", value="Alice")
    await form("set_value", object="roleCombo", value="Manager")
    await form("click", object="clearButton")
    await form("set_value", object="nameEdit", value="Bob")
    await form("click", object="addButton")
    failed = await form("check_property", object="statusLabel", name="text", expected="nothing", timeout=0)
    assert failed.startswith("FAILED") and "actual:   'Added Bob'" in failed and "not kept" in failed
    await form("check_property", object="statusLabel", name="text", expected="Added Bob")
    assert "There is no step 99" in await form("remove_steps", numbers=[99], fails=True)
    assert "4 steps are left" in await form("remove_steps", numbers=[1, 3])
    text = await form("save_steps_as_test", name="bob")
    assert "m.selectItem(names.roleCombo, item='Manager')" in text and "Alice" not in text
    assert (suite / "test_bob.py").is_file()
    assert "overwrite=true" in await form("save_steps_as_test", name="bob", fails=True)
    roles = [line for line in (suite / "names.py").read_text().splitlines() if line.startswith("roleCombo")]
    assert roles == ['roleCombo = \'{"properties":{"objectName":"roleCombo"},"type":"^QComboBox$"}\'']  # the smallest query
    await form("leave_application")
    assert "passed     test_bob" in await form("run_tests", names=["test_bob"])


async def test_the_suite(ctx: AppContext, form: Call, suite: Path) -> None:
    assert "line 1 is not Python" in await form("write_file", name="test_x.py", text="def", fails=True)
    test = "import names\n\n\ndef main(m):\n    m.checkProperty(names.statusLabel, 'text', 'no', timeout=0)\n\n\nfrom specter import run\nrun(main)\n"
    assert await form("write_file", name="test_x", text=test) == "Wrote test_x.py."
    assert await form("read_file", name="test_x.py") == test
    (suite / "test_x.py").write_text("# the user's\n" + test)
    assert "was changed since you read it" in await form("write_file", name="test_x", text=test, fails=True)
    (suite / "helpers.py").write_text("A = 1\n")
    assert "Read it first" in await form("write_file", name="helpers", text="B = 1\n", fails=True)
    assert "A = 1" in await form("read_file", name="helpers")
    assert await form("write_file", name="helpers", text="B = 1\n") == await form("write_file", name="helpers", text="C = 1\n") == "Changed helpers.py."
    assert "test_x" in await form("show_suite")
    assert "failed" in (ran := await form("run_tests")) and "test_results" in ran
    told = await form("test_results", test="x")
    assert "fail" in told and "expected: 'no'" in told and "<image>" in told
    assert "has no test nope" in await form("test_results", test="nope", fails=True)
    assert "finds it" in await form("show_object_map")
    assert "names.role is" in await form("name_object", object="roleCombo", name="names.role")
    for name in ("the role", "class", "names.a.b"):
        assert "name" in await form("name_object", object="ageSpin", name=name, fails=True)
    assert "role" in await form("show_object_map"), "names.py can still be read"
    assert "means QPushButton clearButton" in await form("name_object", object="clearButton", name="addButton")
    assert "is called clear now" in await form("rename_object", name="addButton", new_name="clear")
    assert await form("remove_object", name="clear") == "Removed clear."


async def test_python(ctx: AppContext, form: Call, suite: Path) -> None:
    code = "for n in ['Ann', 'Bob']:\n    m.setText(names.nameEdit, n)\n    m.click(names.addButton)\nprint('é')\nm.waitForObject(names.statusLabel).text"
    answer = await form("run_python", code=code)
    assert answer.startswith("é\n") and "Added Bob" in answer
    wrong = await form("run_python", code="x = 1\n\n1 / 0")
    assert "It failed at line 3: ZeroDivisionError" in wrong and "run.py" not in wrong
    assert "SyntaxError" in await form("run_python", code="x = (")
    assert await form("run_python", code="x = 1") == "Done. It printed nothing."
    checked = await form("run_python", code="m.compare(1, 2, 'sums')")
    assert "FAIL: sums" in checked and "Some checks failed." in checked
    assert "waitForObject(" in await form("scripting_help") and "m.click(" in await form("scripting_help", name="m.click")


async def test_what_a_run_says_beside_its_tests(ctx: AppContext, form: Call, suite: Path) -> None:
    write_test(suite, "test_nothing", "m.log('hello')")
    (suite / "hooks.py").write_text("def after_suite():\n    raise RuntimeError('the cleaning failed')\n")
    for told in (await form("run_tests"), await form("test_results", run=ctx.runs.results()[0]["id"])):
        assert "the cleaning failed" in told and "note: Nothing was checked" in told


async def test_tests_are_copied_renamed_and_set_up(ctx: AppContext, form: Call, suite: Path) -> None:
    write_test(suite, "test_a", "m.log('hello')")
    assert "test_b" in await form("copy_test", name="test_a", new_name="b")
    assert "test_c" in await form("copy_test", name="test_b", new_name="c", keep=False)
    assert sorted(f.name for f in suite.glob("test_*.py")) == ["test_a.py", "test_c.py"]
    assert "already in the suite" in await form("copy_test", name="test_a", new_name="c", fails=True)
    assert "20 seconds, is run 2 times again" in await form("set_run_settings", timeout=20, retries=2)
    assert "less than 0" in await form("set_run_settings", retries=-1, fails=True)
    assert ctx.suites.suite.settings().timeout == 20
    await form("write_file", name="people.csv", text="name,age\nAda,36\n")
    assert "people.csv" in await form("show_suite") and "Ada" in await form("read_file", name="people.csv")
    for name in ("suite.json", "../people.csv", "a/b.csv"):
        assert "not the name of a file of the suite" in await form("write_file", name=name, text="{}", fails=True)
    await form("run_tests", names=["test_a"])
    assert "Wrote" in await form("save_report", path="report.html") and "<html" in (suite / "report.html").read_text()
    assert "is there already" in await form("save_report", path="report.html", fails=True)
    assert "end with .html or .xml" in await form("save_report", path="report.pdf", fails=True)
    assert "log: hello" in await form("show_console")
    assert "Nothing was recorded" in await form("show_recording", fails=True)


async def test_what_is_dangerous_is_marked(ctx: AppContext) -> None:
    async with Client(make_server(Session(ctx), MCPServer)) as client:
        marks = {tool.name: tool.annotations for tool in (await client.list_tools()).tools}
    destroys = {name for name, marked in marks.items() if marked and marked.destructive_hint}
    assert {"delete_test", "write_file", "run_python", "leave_application", "remove_object"} <= destroys
    assert not destroys & {"click", "set_value", "check_property", "run_tests", "status"}
    assert [name for name, marked in marks.items() if marked and marked.open_world_hint] == ["run_python"]
    assert not [name for name in destroys if (marked := marks[name]) and marked.read_only_hint]


async def test_no_tool_waits_for_ever(form: Call) -> None:
    assert "timeout can be up to 120 seconds" in await form("check_exists", object="nameEdit", timeout=1000, fails=True)


async def test_record_what_the_user_does(ctx: AppContext, call: Call, suite: Path) -> None:
    launch(ctx.connection, "--user", "--pace", "0.05")
    await call("start_recording")
    assert "A recording is running" in await call("click", object="addButton", fails=True)
    wait_for(lambda: any("addButton" in e["line"] for e in ctx.recorder._rows))
    assert "m.click(names.addButton)" in await call("stop_recording")
    assert "is not saved as a test" in await call("start_recording", fails=True)
    assert "Saved as test_made.py" in await call("save_recording_as_test", name="made")
    assert "Recording." in await call("start_recording")
    await call("stop_recording")


async def test_a_recording_that_the_user_ended_is_there(ctx: AppContext, call: Call, suite: Path) -> None:
    launch(ctx.connection, "--user", "--pace", "0.05")
    assert "Nothing is being recorded" in await call("stop_recording", fails=True)
    await call("start_recording")
    wait_for(lambda: any("addButton" in e["line"] for e in ctx.recorder._rows))
    ctx.connection.disconnect(stop_app=True)
    assert "is not saved yet" in await call("status")
    assert "had ended already" in (told := await call("stop_recording")) and "m.click(names.addButton)" in told
    await call("save_recording_as_test", name="made")
    assert "not saved" not in await call("status")


async def test_an_assistant_does_not_lose_the_users_text(ctx: AppContext, call: Call, suite: Path, tmp_path: Path) -> None:
    ctx.suites.unsaved = ["names.py"]
    assert "names.py are not saved" in await call("open_suite", path=str(tmp_path / "other"), create=True, fails=True)


async def test_the_user_points(ctx: AppContext, form: Call) -> None:
    ctx.inspector._dwell = 0.05
    original = ctx.inspector.mark

    def mark(on: bool) -> None:
        original(on)
        if on:
            ctx.inspector._pointing(next(n.id for n in ctx.objects.tree()[None] if n.name == "personForm"))

    ctx.inspector.mark = mark  # type: ignore[method-assign]
    assert "QMainWindow personForm" in await form("let_user_point", seconds=5)


# ---- in the window -------------------------------------------------------------------------------


@pytest.fixture
def window(ctx: AppContext) -> Iterator[RunningServer]:
    running = start_server(ctx)
    yield running
    running.stop()


def invitation(ctx: AppContext) -> Path:
    return ctx.home / f"assistant-{os.getpid()}.json"


def ask(window: RunningServer, ctx: AppContext, session: str, tool: str, **arguments: Any) -> str:
    """What `specter mcp` asks of a window."""
    answer = httpx.post(f"{window.url}/api/assistant/call", headers={"X-Specter-Token": ctx.assistant.token}, timeout=30, json={
        "session": session, "name": session, "tool": tool, "arguments": arguments, "call": f"{session}-{tool}"})
    return str(answer.json()["content"][0]["text"])


def test_nobody_is_let_in_unless_the_user_says_so(ctx: AppContext, window: RunningServer) -> None:
    assert not invitation(ctx).exists()
    body = {"session": "s", "name": "n", "tool": "status", "arguments": {}}
    assert httpx.post(f"{window.url}/api/assistant/call", json=body).status_code == 403
    assert httpx.post(f"{window.url}/api/assistant/call", json=body, headers={"X-Specter-Token": ""}).status_code == 403


def test_the_invitation_opens_nothing_else(ctx: AppContext, window: RunningServer, page: Page) -> None:
    ctx.assistant.allow(True)
    token = {"X-Specter-Token": json.loads(invitation(ctx).read_text())["token"]}
    if os.name == "posix":
        assert stat.S_IMODE(invitation(ctx).stat().st_mode) == 0o600
    body = {"session": "s", "name": "Robot", "tool": "status", "arguments": {}}
    answer = httpx.post(f"{window.url}/api/assistant/call", json=body, headers=token)
    assert answer.status_code == 200 and "Not connected" in answer.json()["content"][0]["text"]
    assert page.state["assistant"]["names"] == ["Robot"] and page.state["assistant"]["enabled"]
    for method, path in (("GET", "/api/about"), ("PUT", "/api/settings"), ("PUT", "/api/assistant"), ("GET", "/api/assistant"), ("GET", "/")):
        assert httpx.request(method, window.url + path, headers=token).status_code == 403
    assert httpx.post(f"{window.url}/api/assistant/leave", json={"session": "s"}, headers=token).status_code == 200
    assert page.state["assistant"]["names"] == []
    ctx.assistant.allow(False)
    assert not invitation(ctx).exists()
    assert httpx.post(f"{window.url}/api/assistant/call", json=body, headers=token).status_code == 403


def write_invitation(home: Path, name: str, process: psutil.Process, url: str, token: str = "t", since: float = 0) -> Path:
    file = home / name
    file.write_text(json.dumps({"url": url, "token": token, "version": __version__, "pid": process.pid,
                                "began": process.create_time(), "since": since}))
    return file


def test_every_window_invites_for_itself(ctx: AppContext, window: RunningServer) -> None:
    ended = psutil.Popen([sys.executable, "-c", ""])
    began = ended.create_time()
    ended.wait()
    ctx.home.mkdir()
    crashed = ctx.home / f"assistant-{ended.pid}.json"
    crashed.write_text(json.dumps({"url": "http://127.0.0.1:1", "token": "c", "version": __version__, "pid": ended.pid, "began": began}))
    parent = psutil.Process().parent()
    other = write_invitation(ctx.home, f"assistant-{parent.pid}.json", parent, "http://127.0.0.1:2", "other", since=1)
    first = find_window(ctx.home)
    assert first is not None and first.token == "other"
    ctx.assistant.allow(True)
    assert not crashed.exists() and other.exists()
    newest = find_window(ctx.home)
    assert newest is not None and newest.url == window.url
    stays = find_window(ctx.home, first)
    assert stays is first, "an assistant does not change its window while it is there"
    ctx.assistant.allow(False)
    assert other.exists() and not invitation(ctx).exists()
    left = find_window(ctx.home, newest)
    assert left is not None and left.token == "other"


def test_every_assistant_has_steps_of_its_own(ctx: AppContext, window: RunningServer, inside: Page, suite: Path) -> None:
    ctx.assistant.allow(True)
    assert "step 1" in ask(window, ctx, "one", "click", object="addButton")
    assert "Your steps" not in ask(window, ctx, "two", "status")
    assert "step 1" in ask(window, ctx, "two", "click", object="clearButton")
    ctx.assistant._not_here("one")  # it was quiet for long, and goes on
    assert "addButton" in (steps := ask(window, ctx, "one", "show_steps")) and "clearButton" not in steps
    ctx.assistant.leave("one")
    assert "no steps" in ask(window, ctx, "one", "show_steps")


def test_a_call_that_was_given_up_keeps_nobody_waiting(ctx: AppContext, window: RunningServer, inside: Page) -> None:
    ctx.assistant.allow(True)
    told: list[str] = []
    waiting = threading.Thread(target=lambda: told.append(
        ask(window, ctx, "one", "check_property", object="statusLabel", name="text", expected="never", timeout=60)))
    waiting.start()
    wait_for(lambda: not free(ctx.assistant.doing))
    began = time.monotonic()
    httpx.post(f"{window.url}/api/assistant/cancel", headers={"X-Specter-Token": ctx.assistant.token},
               json={"session": "one", "call": "one-check_property"})
    assert "Done (step 1)" in ask(window, ctx, "two", "click", object="clearButton")
    waiting.join(5)
    assert told == ["It was given up."] and time.monotonic() - began < 5


def free(lock: Any) -> bool:
    if got := lock.acquire(blocking=False):
        lock.release()
    return bool(got)


async def test_an_assistant_that_cancels_frees_the_window(ctx: AppContext, window: RunningServer, inside: Page) -> None:
    ctx.assistant.allow(True)
    async with Client(program(ctx.home)) as client:
        call = caller(client)
        await call("status")
        with anyio.move_on_after(1.5):
            await call("check_property", object="statusLabel", name="text", expected="never", timeout=60)
        with anyio.fail_after(5):
            while not free(ctx.assistant.doing):  # noqa: ASYNC110 - it is a lock of threads
                await anyio.sleep(0.05)


async def test_a_window_that_is_slow_is_not_said_to_be_closed(ctx: AppContext, window: RunningServer, inside: Page,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bridge, "ANSWER_S", 1.0)
    ctx.assistant.allow(True)
    session = Session(ctx)
    server = make_server(session, AssistantServer)
    server.session, server.home = session, ctx.home
    monkeypatch.setattr(server, "_look", lambda: find_window(ctx.home, server._window))
    async with Client(server) as client:
        call = caller(client)
        await call("status")
        told = await call("check_property", object="statusLabel", name="text", expected="never", timeout=30, fails=True)
        assert "did not answer" in told and "closed" not in told
        with anyio.fail_after(5):
            assert "Done" in await call("click", object="addButton")


def test_the_window_works_while_the_application_hangs(ctx: AppContext, window: RunningServer, inside: Page, fake: FakeServer,
                                                      suite: Path) -> None:
    headers = {"X-Specter-Token": window.token}
    with fake.app.lock, ThreadPoolExecutor(60) as pool:  # it answers nothing
        asked = [pool.submit(httpx.post, f"{window.url}/api/find", json={"query": '{"type":"x"}'}, headers=headers, timeout=30)
                 for _ in range(60)]
        time.sleep(0.5)
        began = time.monotonic()
        read = httpx.get(f"{window.url}/api/suite/files/names.py", headers=headers, timeout=30)
        took = time.monotonic() - began
        fake.app.lock.release()  # the others are let go
        for one in asked:
            one.result()
        fake.app.lock.acquire()
    assert read.status_code == 200 and took < 1


def test_how_to_connect_one(window: RunningServer) -> None:
    told = httpx.get(f"{window.url}/api/assistant", headers={"X-Specter-Token": window.token}).json()
    assert told["claude"].startswith("claude mcp add specter -- ") and told["claude"].endswith(" mcp")
    assert json.loads(told["json"])["mcpServers"]["specter"]["args"][-1] == "mcp"


def program(home: Path, *arguments: str) -> StdioServerParameters:
    return StdioServerParameters(command=sys.executable, args=["-m", "specter_app", "mcp", *arguments],
                                 env={**os.environ, "SPECTER_HOME": str(home), "SPECTER_VIEWER_SERVER_DLL": ""})


async def test_the_program_goes_into_the_window_and_back(ctx: AppContext, window: RunningServer, page: Page) -> None:
    launch(ctx.connection)
    async with Client(program(ctx.home)) as client:
        assert len((await client.list_tools()).tools) > 30
        call = caller(client)
        assert "Not connected" in await call("status")  # alone
        ctx.assistant.allow(True)
        answer = await call("click", object="addButton", fails=True)  # it has not looked at this application yet
        assert "You work in Specter's window now" in answer and "click did nothing yet" in answer and "Connected to" in answer
        assert "m.click(" in await call("click", object="addButton")
        assert "m.click(" in page.state["assistant"]["last"]["text"] and page.state["assistant"]["names"]
        assert "No object is called nope" in await call("click", object="nope", fails=True)
        assert "<image>" in await call("take_picture")
        assert "You share Specter's window" in await call("status")
        ctx.assistant.allow(False)
        assert "Specter's window is closed" in (back := await call("status")) and "Not connected" in back


async def test_another_place_has_another_suite(ctx: AppContext, window: RunningServer, suite: Path, tmp_path: Path) -> None:
    """What was meant for one suite is never done in another: not when a window opens, and not when it closes."""
    own = Suite.create(tmp_path / "own").path
    ctx.assistant.allow(True)
    async with Client(program(ctx.home, "--suite", str(own))) as client:
        call = caller(client)
        told = await call("write_file", name="test_a", text="def main(m): pass\n", fails=True)
        assert "You work in Specter's window now" in told and str(suite) in told
        assert await call("write_file", name="test_a", text="def main(m): pass\n") == "Wrote test_a.py."
        ctx.assistant.allow(False)
        told = await call("delete_test", name="test_a", fails=True)
        assert "Specter's window is closed" in told and str(own) in told
        assert (suite / "test_a.py").is_file() and not (own / "test_a.py").exists()
        assert await call("write_file", name="test_a", text="def main(m): pass\n") == "Wrote test_a.py."
        ctx.assistant.allow(True)  # the same window, and somebody may have opened another suite in it
        assert "did nothing yet" in await call("delete_test", name="test_a", fails=True)


@pytest.mark.parametrize("tool, arguments", [("let_user_point", {"seconds": 40}),
                                             ("check_exists", {"object": '{"type":"^Nothing$"}', "timeout": 40})])
def test_the_program_ends_with_who_started_it(tmp_path: Path, tool: str, arguments: dict[str, Any]) -> None:
    """Also while a tool waits, and the application it has started with it."""
    running = psutil.Popen([sys.executable, "-m", "specter_app", "mcp", "--alone"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True, env={**os.environ, "SPECTER_HOME": str(tmp_path), "SPECTER_FAKE": "1"})

    def send(**message: Any) -> None:
        running.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        running.stdin.flush()

    try:
        send(id=1, method="initialize", params={"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "x", "version": "1"}})
        send(method="notifications/initialized")
        send(id=2, method="tools/call", params={"name": "start_application", "arguments": {"path": sys.executable, "arguments": "-m specter_fake"}})
        while json.loads(running.stdout.readline()).get("id") != 2:
            pass
        applications = running.children(recursive=True)
        assert applications
        send(id=3, method="tools/call", params={"name": tool, "arguments": arguments})
        time.sleep(0.5)  # it is at work
        began = time.monotonic()
        running.stdin.close()
        assert running.wait(15) == 0 and time.monotonic() - began < 8
        assert not [a for a in applications if a.is_running() and a.status() != psutil.STATUS_ZOMBIE]
    finally:
        if running.is_running():
            running.kill()


async def test_a_window_that_breaks_off_is_not_asked_twice(tmp_path: Path) -> None:
    asked = []

    class Breaking(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))["tool"])
            self.connection.close()

        def log_message(self, *_: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Breaking)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    write_invitation(tmp_path, "assistant-1.json", psutil.Process(), f"http://127.0.0.1:{server.server_port}")
    own = Suite.create(tmp_path / "own").path
    try:
        async with Client(program(tmp_path)) as client:
            call = caller(client)
            told = await call("open_suite", path=str(own), fails=True)
            assert "Whether it was done is not known" in told and asked == ["open_suite"]
            assert "Not connected" in await call("status"), "what only reads is done here"
    finally:
        server.shutdown()
        server.server_close()


async def test_the_program_leaves_nothing_behind(tmp_path: Path, suite: Path) -> None:
    home = tmp_path / "another"
    async with Client(program(home, "--suite", str(suite), "--library", str(tmp_path / "none.so"))) as client:
        call = caller(client)
        assert str(suite) in await call("status")
        assert "library was not found" in await call("start_application", path=sys.executable, fails=True)
    assert not (home / "settings.json").exists()  # the settings are the user's


# ---- tables, pictures, debugging ------------------------------------------------------------


async def test_checks_of_texts_tables_and_pictures(ctx: AppContext, form: Call, suite: Path) -> None:
    await form("set_value", object="nameEdit", value="Alice")
    await form("click", object="addButton")
    told = await form("check_property", object="statusLabel", name="text", expected="ed Al", how="contains")
    assert told.startswith("PASSED: statusLabel.text contains 'ed Al'")
    assert "equals, differs, contains, matches" in await form("check_property", fails=True, object="statusLabel", name="text",
                                                              expected="x", how="like")
    assert (await form("check_table", object="peopleTable", columns=["Name"])).startswith("PASSED")
    failed = await form("check_table", object="peopleTable", rows=[["Bob"]], columns=["Name"], timeout=0)
    assert failed.startswith("FAILED") and "Alice" in failed and "not kept" in failed
    assert (await form("check_cell", object="peopleTable", row="Alice", column="Name", expected="Alice")).startswith("PASSED")
    first = await form("check_picture", object="addButton", name="add")
    assert first.startswith("PASSED") and "from now on" in first and "<image>" in first
    assert "<image>" not in await form("check_picture", object="addButton", name="add")
    other = await form("check_picture", object="clearButton", name="add", timeout=0)
    assert other.startswith("FAILED") and "Now:" in other
    steps = await form("show_steps")
    assert "m.checkTable(names.peopleTable, [['Alice']], columns=['Name'])" in steps
    assert "m.checkPicture(names.addButton, 'add')" in steps and "clearButton" not in steps
    saved = await form("save_steps_as_test", name="people")
    assert "how='contains'" in saved


async def test_tags_history_and_a_picture_that_is_right(ctx: AppContext, form: Call, suite: Path) -> None:
    text = ("from specter import ScriptModule\nimport names\n\nTAGS = ['look']\n\n\ndef main(m: ScriptModule):\n"
            "    m.checkPicture(names.addButton, 'add', timeout=0)\n")
    await form("write_file", name="test_look", text=text)
    await form("write_file", name="test_other", text=text.replace("'look'", "'other'").replace("m.checkPicture(names.addButton, "
                                                                                              "'add', timeout=0)", "m.verify(True)"))
    ran = await form("run_tests", tags=["look"], retries=1)
    assert "test_other" not in ran and "failed" in ran
    assert "2 attempts" in await form("test_results", test="look")
    assert "No check of a picture" in await form("accept_picture", fails=True, test="look", picture="nothing")
    assert "pictures/add.png" in await form("accept_picture", test="look", picture="add")
    assert "passed" in await form("run_tests", names=["test_look"])
    assert await form("test_results", run="history") == "test_look: passed failed(2 attempts)"


async def test_debugging(ctx: AppContext, form: Call, suite: Path) -> None:
    await form("write_file", name="test_loop", text="import names\n\n\ndef twice(n):\n    return 2 * n\n\n\ndef main(m):\n"
               "    for i in range(5):\n        n = twice(i)\n    print('end', n)\n    m.verify(True)\n")
    assert "Paused at test_loop.py:9 in main" in await form("debug_test", name="loop")
    assert "Paused at test_loop.py:10" in await form("debug_step")
    assert "Paused at test_loop.py:5 in twice" in (told := await form("debug_step", how="into"))
    assert "n = 0  (int)" in told and "->    5      return 2 * n" in told and "called from test_loop.py:10 in main" in told
    assert await form("debug_value", expression="i + 1", frame=1) == "1  (int)"
    assert "NameError" in await form("debug_value", expression="nobody")
    assert (ended := await form("debug_step", how="resume")).endswith("The test has ended: passed") and "stdout: end 8" in ended
    told = await form("debug_test", name="loop", breakpoints=["10: i == 3"])
    assert "i = 3  (int)" in told and "(breakpoint)" in told
    await form("stop")
    assert "no code" in await form("debug_test", fails=True, name="loop", breakpoints=[99])
    assert "not an expression" in await form("debug_test", fails=True, name="loop", breakpoints=["10: i =="])
    assert "Values can be asked for" in await form("debug_value", fails=True, expression="1")


async def test_a_test_that_runs_on_is_waited_for(ctx: AppContext, form: Call, suite: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """After "It runs on" the next step does not skip the line where it has paused meanwhile, or its end."""
    await form("write_file", name="test_slow", text="import time\n\n\ndef main(m):\n    time.sleep(0.6)\n    a = 1\n    time.sleep(0.6)\n    m.verify(a == 1)\n")
    monkeypatch.setattr(debugging, "PATIENCE_S", 0.1)
    assert "It runs on" in await form("debug_test", name="slow", breakpoints=[6])
    wait_for(lambda: ctx.scripts.state()["state"] == "paused")
    assert "Paused at test_slow.py:6" in await form("debug_step")
    assert "It runs on" in await form("debug_step", how="resume")
    wait_for(lambda: ctx.scripts.state()["state"] == "idle")
    assert "The test has ended: passed" in await form("debug_step", how="resume")
