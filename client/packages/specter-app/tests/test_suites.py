from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest
from app_helpers import Page, connect_to, launch, watch, write_test

from specter.suite import AppConfig, FileChanged, SuiteError
from specter.suite import suite as suite_module
from specter_app.context import AppContext, make_context
from specter_app.errors import AppError, Exists, Missing, NotNow
from specter_fake import FakeServer
from specter_fake.testing import wait_for


def test_files_changed_by_another_editor_are_noticed(ctx: AppContext, page: Page, suite: Path) -> None:
    read = ctx.suites.read("names.py")
    (suite / "test_new.py").write_text("x = 1\n")
    wait_for(lambda: "test_new" in page.state["suite"]["tests"])
    (suite / "names.py").write_text("# other\n")
    with pytest.raises(FileChanged):
        ctx.suites.write("names.py", "mine", read["etag"])
    assert (suite / "names.py").read_text() == "# other\n"


def test_the_suite_is_open_again_after_a_restart(ctx: AppContext, suite: Path, tmp_path: Path) -> None:
    again = make_context(tmp_path / "home")
    assert again.suites.suite.path == suite
    for closer in again.closers:
        closer()


@pytest.mark.parametrize("damage", ["the folder cannot be entered", "another user's application", "no parser can read a test",
                                    "the folder is gone", "links in a circle"])
def test_specter_starts_whatever_became_of_the_suite(ctx: AppContext, suite: Path, tmp_path: Path, damage: str) -> None:
    closed = None
    if damage == "the folder cannot be entered":
        if os.name == "nt" or os.geteuid() == 0:
            pytest.skip("nothing is closed to this user")
        closed = tmp_path / "closed"
        closed.mkdir()
        ctx.suites.open(str(closed / "suite"), create=True)
        closed.chmod(0)
    elif damage == "another user's application":
        ctx.suites.suite.set_app(AppConfig("~nobody-of-this-name/app"))
    elif damage == "no parser can read a test":
        (suite / "test_deep.py").write_text("x = " + "-" * 100_000 + "1")
    elif damage == "links in a circle":
        if os.name == "nt":
            pytest.skip("links need a right there")
        shutil.rmtree(suite)
        suite.symlink_to(suite)
    else:
        def gone() -> bool:
            shutil.rmtree(suite, ignore_errors=True)  # on Windows not while Specter looks at a file in it
            return not suite.exists()

        wait_for(gone)
    try:
        again = make_context(tmp_path / "home")
    finally:
        if closed:
            closed.chmod(0o700)
    page = watch(again)
    again.console._flush()
    try:
        told = [line["text"] for line in page.lines if line["stream"] == "note"]
        if damage in ("another user's application", "no parser can read a test"):
            assert again.suites.suite.path == suite and told == []
        else:
            assert again.suites.current is None and "The suite opened last is not open now." in told[0]
            assert again.settings.value.suite, "it may be there again the next time"
    finally:
        for closer in again.closers:
            closer()


def test_text_that_is_not_saved_is_not_lost_for_another_suite(ctx: AppContext, suite: Path, tmp_path: Path) -> None:
    other = str(tmp_path / "other")
    ctx.suites.unsaved = ["names.py", "test_a.py"]
    with pytest.raises(NotNow, match="The changes in names.py and test_a.py are not saved"):
        ctx.suites.open(other, create=True)
    with pytest.raises(NotNow, match="names.py and test_a.py"):
        ctx.suites.close_suite()
    assert not Path(other).exists() and ctx.suites.suite.path == suite
    ctx.suites.open(str(suite))  # it stays the same one
    ctx.suites.unsaved = ["names.py"]
    ctx.suites.open(other, create=True, anyway=True)
    assert ctx.suites.suite.path == Path(other)
    ctx.suites.close_suite()  # what was not saved belonged to the other one


def test_names(ctx: AppContext, suite: Path) -> None:
    write_test(suite, "test_a", "m.click(names.addButton)", "m.click(names.addButton); other.names.addButton", "names.addButton2")
    names = {n["symbol"]: n for n in ctx.suites.names()}
    assert names["addButton"]["uses"] == 2 and names["statusLabel"]["uses"] == 0
    ctx.suites.change_name("addButton", new_symbol="add")
    text = (suite / "test_a.py").read_text()
    assert text.count("names.add)") == 2 and "other.names.addButton" in text and "names.addButton2" in text
    ctx.suites.change_name("add", query='{"type":"^QPushButton$"}')
    assert next(n for n in ctx.suites.names() if n["symbol"] == "add")["query"] == '{"type":"^QPushButton$"}'
    for nonsense in ("", "{", "[]", "{}"):
        with pytest.raises(AppError):
            ctx.suites.change_name("add", query=nonsense)
    for bad in ("statusLabel", "class", "a b"):
        with pytest.raises(AppError):
            ctx.suites.change_name("add", new_symbol=bad)
    with pytest.raises(Missing):
        ctx.suites.change_name("nobody", query="{}")
    ctx.suites.remove_name("statusLabel")
    assert "statusLabel" not in (suite / "names.py").read_text()


def test_names_checked_against_the_application(ctx: AppContext, page: Page, suite: Path) -> None:
    launch(ctx.connection)
    with (suite / "names.py").open("a") as file:
        file.write("gone = '{\"properties\":{\"objectName\":\"gone\"}}'\nbuttons = '{\"type\":\"^QPushButton$\"}'\nbroken = '{'\n")
    found = ctx.suites.check_names()
    assert found["addButton"] == 1 and found["gone"] == 0 and found["buttons"] == 2 and found["broken"] == -1


def test_tests_are_added_and_deleted(ctx: AppContext, page: Page, suite: Path) -> None:
    assert ctx.suites.add_test("one") == "test_one"
    assert page.state["suite"]["tests"] == ["test_one"]
    with pytest.raises(Exists):
        ctx.suites.add_test("one")
    with pytest.raises(SuiteError):
        ctx.suites.add_test("../one")
    ctx.suites.delete_test("test_one")
    assert page.state["suite"]["tests"] == []


def test_a_helper_that_is_not_text_does_not_hide_the_object_map(ctx: AppContext, suite: Path) -> None:
    write_test(suite, "test_one", "m.click(names.addButton)")
    (suite / "zz_old.py").write_bytes(b"# gr\xfc\xdfe\n")
    before = (suite / "test_one.py").read_text()
    assert {n["symbol"]: n["uses"] for n in ctx.suites.names()}["addButton"] == 1
    with pytest.raises(SuiteError, match="zz_old.py is not UTF-8"):
        ctx.suites.change_name("addButton", new_symbol="plus")
    assert (suite / "test_one.py").read_text() == before and "plus" not in (suite / "names.py").read_text()


def test_a_new_name_is_in_all_files_or_in_none(ctx: AppContext, suite: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("test_one", "test_two"):
        write_test(suite, name, "m.click(names.addButton)")
    before = {file.name: file.read_text() for file in suite.glob("*.py")}
    write = suite_module.write_atomic

    def locked(path: Path, data: bytes) -> None:
        if path.name == "test_two.py":
            raise PermissionError(13, "Permission denied")
        write(path, data)

    monkeypatch.setattr(suite_module, "write_atomic", locked)
    with pytest.raises(SuiteError, match="test_two.py cannot be written"):
        ctx.suites.change_name("addButton", new_symbol="plus")
    assert {file.name: file.read_text() for file in suite.glob("*.py")} == before


def test_settings_that_cannot_be_read_are_shown(ctx: AppContext, page: Page, suite: Path) -> None:
    (suite / "suite.json").write_text("{")
    ctx.suites.refresh()
    assert "suite.json is not valid JSON" in page.state["suite"]["problem"]


def test_another_suite_begins_without_what_belongs_to_the_old_one(ctx: AppContext, page: Page, suite: Path,
                                                                 tmp_path: Path) -> None:
    write_test(suite, "test_one", "m.waitForObject(names.addButton)", "time.sleep(30)")
    ctx.suites.set_app(AppConfig(sys.executable, "-m specter_fake"))
    ctx.scripts.set_breakpoints("names.py", [1])
    ctx.runs.start(["test_one"])
    with pytest.raises(NotNow, match="Tests are running"):
        ctx.suites.open(str(tmp_path / "other"), create=True)
    with pytest.raises(NotNow, match="Tests are running"):
        ctx.suites.close_suite()
    with pytest.raises(NotNow, match="Tests are running"):
        ctx.suites.delete_test("test_one")
    ctx.runs.stop()
    wait_for(lambda: page.state["run"]["state"] == "finished", timeout=20)

    def opened() -> bool:  # the application is free a moment after the run was told to be over
        try:
            ctx.suites.open(str(tmp_path / "other"), create=True)
        except NotNow:
            return False
        return True

    wait_for(opened)
    assert page.state["run"] is None and page.state["breakpoints"] == {}


def test_the_application_stays_while_something_works_with_it(ctx: AppContext, page: Page, suite: Path, fake: FakeServer) -> None:
    connect_to(ctx, fake)
    write_test(suite, "test_one", "time.sleep(30)")
    ctx.runs.start(["test_one"])  # the suite has no application of its own: it is the connected one
    with pytest.raises(NotNow, match="Tests are running"):
        ctx.connection.reach("127.0.0.1", fake.port)
    ctx.runs.stop()
    assert ctx.runs.wait(20)
    ctx.scripts.run_python("import time; time.sleep(30)")
    with pytest.raises(NotNow, match="A script is running"):
        ctx.connection.reach("127.0.0.1", fake.port)
    ctx.scripts.control("stop")
    assert ctx.scripts.wait(20)
    ctx.connection.reach("127.0.0.1", fake.port)
    ctx.suites.set_app(AppConfig(sys.executable, "-m specter_fake"))
    ctx.runs.start(["test_one"])  # in an application of its own
    ctx.connection.reach("127.0.0.1", fake.port)
    ctx.runs.stop()
    assert ctx.runs.wait(20)


def test_every_import_of_the_object_map_counts(ctx: AppContext, suite: Path) -> None:
    (suite / "test_a.py").write_text("from names import addButton as add\nm.click(add)\n")
    (suite / "test_b.py").write_text("import names as n\nm.click(n.addButton)\n")
    assert next(n for n in ctx.suites.names() if n["symbol"] == "addButton")["uses"] == 2
    ctx.suites.change_name("addButton", new_symbol="plus")
    assert "import plus as add" in (suite / "test_a.py").read_text() and "n.plus" in (suite / "test_b.py").read_text()


def test_tags_copies_new_names_and_a_search(ctx: AppContext, page: Page, suite: Path) -> None:
    (suite / "test_a.py").write_text('TAGS = ["smoke"]\nSKIP = "not yet"\n# Über\ndef main(m): m.log("über")\n', encoding="utf-8")
    ctx.suites.refresh()
    assert page.state["suite"]["infos"]["test_a"] == {"tags": ["smoke"], "skip": "not yet", "problems": [], "readable": True}
    assert ctx.suites.copy_test("test_a", "b") == "test_b" and ctx.suites.rename_test("test_b", "c") == "test_c"
    assert page.state["suite"]["tests"] == ["test_a", "test_c"]
    with pytest.raises(Exists):
        ctx.suites.rename_test("test_c", "a")
    found = ctx.suites.search("ÜBER")
    assert [(f["file"], f["line"], f["column"]) for f in found["found"]] == [
        ("test_a.py", 3, 2), ("test_a.py", 4, 20), ("test_c.py", 3, 2), ("test_c.py", 4, 20)]
    assert not found["more"] and ctx.suites.search("")["found"] == []


def test_a_search_counts_lines_and_columns_as_an_editor_does(ctx: AppContext, suite: Path) -> None:
    (suite / "test_a.py").write_text("# a\x0cb \u2028 \nx = 'ßß Here'\n", encoding="utf-8")
    assert [(f["line"], f["column"]) for f in ctx.suites.search("here")["found"]] == [(2, 8)]
    assert ctx.suites.search(".*")["found"] == []


def test_a_file_is_checked_as_it_is_in_the_editor(ctx: AppContext, suite: Path) -> None:
    text = "import names\n\ndef main(m):\n    m.clik(names.addButton)\n    m.click(names.late)\n"
    found = ctx.suites.check("test_new.py", text, {})
    assert [(f["line"], f["column"], f["end_column"], f["proposal"]) for f in found] == [(4, 6, 10, "click"), (5, 18, 22, "")]
    assert found[1]["message"] == "late is not in the object map."
    names = {"names.py": (suite / "names.py").read_text() + "late = '{}'\n"}
    assert [f["line"] for f in ctx.suites.check("test_new.py", text, names)] == [4]
    with pytest.raises(SuiteError):
        ctx.suites.check("../x.py", text, {})


def test_runs_with_tags_traces_history_and_reports(ctx: AppContext, page: Page, suite: Path) -> None:
    from specter.suite import RunSettings

    launch(ctx.connection)
    write_test(suite, "test_a", "m.click(names.addButton)", "m.checkExists(names.addButton)")
    write_test(suite, "test_b", "m.verify(False)")
    (suite / "test_a.py").write_text('TAGS = ["smoke"]\n' + (suite / "test_a.py").read_text())
    ctx.runs.set_settings(RunSettings(timeout=30, retries=1, keep_runs=5))
    assert page.state["suite"]["settings"] == {"timeout": 30, "retries": 1, "keep_runs": 5}
    first = ctx.runs.start(tags=["smoke"], trace=True)
    assert ctx.runs.wait(30)
    run = ctx.runs.result(first)
    assert [t.name for t in run.tests] == ["test_a"] and run.trace
    step = next(e for e in run.tests[0].entries if e["kind"] == "step")
    assert ctx.runs.image(first, step["image"]).startswith(b"\x89PNG")
    second = ctx.runs.start(["test_b"])
    assert ctx.runs.wait(30)
    wait_for(lambda: page.state["run"]["state"] == "finished")
    told = page.state["run"]["tests"][0]
    assert told["attempts"] == 2 and told["started"] > 0
    test = ctx.runs.test_result(second, "test_b")
    assert test == ctx.runs.result(second).tests[0] and test.entries[-1]["file"] == "test_b.py"
    assert [h["outcome"] for h in ctx.runs.history()["test_b"]] == ["failed"]
    assert [r["id"] for r in ctx.runs.results()] == [second, first]
    assert "<testsuites>" in ctx.runs.report(second, "xml") and "<!doctype html>" in ctx.runs.report(second, "html").lower()
    with pytest.raises(SuiteError, match="No test has the tag"):
        ctx.runs.start(tags=["nothing"])
    ctx.runs.start(["test_a"])  # a run that did not begin does not stand in the way
    assert ctx.runs.wait(30)


def test_a_picture_that_is_right_is_accepted(ctx: AppContext, page: Page, suite: Path) -> None:
    launch(ctx.connection)
    write_test(suite, "test_a", "m.checkPicture(names.addButton, 'the button', timeout=0)")
    run = ctx.runs.start()
    assert ctx.runs.wait(30)
    entries = ctx.runs.result(run).tests[0].entries
    at = next(i for i, e in enumerate(entries) if e["kind"] == "fail")
    with pytest.raises(AppError, match="no picture"):
        ctx.runs.accept_picture(run, "test_a", at + 1)
    assert ctx.runs.accept_picture(run, "test_a", at) == "the button"
    run = ctx.runs.start()
    assert ctx.runs.wait(30) and ctx.runs.result(run).outcome == "passed"
