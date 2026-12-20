from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path

import pytest
from app_helpers import Page, launch, write_test

from specter_app.context import AppContext
from specter_app.errors import AppError, NotNow
from specter_fake.testing import wait_for


def lines_of(page: Page, stream: str) -> list[str]:
    return [line["text"] for line in page.lines if line["stream"] == stream]


def ended(page: Page) -> bool:
    return page.state["script"]["state"] == "idle" and page.state["script"]["outcome"] != ""


@pytest.fixture
def form(ctx: AppContext, page: Page) -> Page:
    launch(ctx.connection, "--user", "--pace", "0.05")
    wait_for(lambda: page.has("nameEdit") and page.has("statusLabel"))
    return page


def test_the_recording_can_be_replayed(ctx: AppContext, form: Page) -> None:
    ctx.recorder.start()
    wait_for(lambda: len(form.events) == 5)
    ctx.recorder.stop()
    ctx.recorder.add("checkProperty", form.id_of("statusLabel"), {"name": "text", "expected": "nonsense"})
    ctx.scripts.run_recording()
    wait_for(lambda: ended(form), 20)
    assert form.state["script"]["outcome"] == "failed" and "1 check failed" in form.state["script"]["message"]
    failure = next(line for line in form.lines if line["stream"] == "fail")
    assert failure["file"] == "<recording>" and ctx.console.picture(failure["image"]).startswith(b"\x89PNG")
    replay = form.state["recorder"]["replay"]
    assert replay["outcome"] == "failed" and len(replay["failures"]) == 1
    wrong = replay["failures"][0]
    assert wrong["seq"] == form.events[-1]["seq"] and "expected: 'nonsense'" in wrong["detail"]
    ctx.recorder.remove([form.events[0]["seq"], wrong["seq"]])  # the steps keep their marks, whatever goes before them
    ctx.scripts.run_recording()
    wait_for(lambda: form.state["recorder"]["replay"]["outcome"] == "passed", 20)
    assert form.state["recorder"]["replay"]["failures"] == []
    ctx.recorder.clear()
    assert form.state["recorder"]["replay"] is None


def test_without_an_application_there_is_no_replay(ctx: AppContext, form: Page) -> None:
    ctx.recorder.add("comment", args={"text": "x"})
    ctx.connection.disconnect(stop_app=True)
    with pytest.raises(NotNow, match="not connected"):
        ctx.scripts.run_recording()
    ctx.recorder._flush()
    assert form.state["recorder"]["replay"] is None


def test_a_replay_that_cannot_go_on_names_its_step(ctx: AppContext, form: Page) -> None:
    ctx.recorder.start()
    wait_for(lambda: len(form.events) == 5)
    ctx.recorder.stop()
    ctx.objects.set_property(form.id_of("ageSpin"), "enabled", False)
    ctx.scripts.run_recording()
    wait_for(lambda: ended(form), 20)
    replay, script = form.state["recorder"]["replay"], form.state["script"]
    assert replay["outcome"] == "error" and replay["message"] == script["message"]
    assert [f["seq"] for f in replay["failures"]] == [form.events[1]["seq"]] == [replay["step"]]
    assert form.events[1]["line"].startswith("m.setValue(names.ageSpin")


def test_a_failed_test_names_its_lines(ctx: AppContext, form: Page, suite: Path) -> None:
    write_test(suite, "test_a", "m.verify(False, 'first')", "m.verify(True)", "m.compare(1, 2)", "raise ValueError('end')")
    ctx.suites.refresh()
    ctx.scripts.run_test("test_a")
    wait_for(lambda: ended(form), 20)
    failures = form.state["script"]["failures"]
    assert [(f["file"], f["line"]) for f in failures] == [("test_a.py", 7), ("test_a.py", 9), ("test_a.py", 10)]
    assert failures[1]["detail"] == "expected: 2\nactual:   1" and failures[2]["text"] == "ValueError: end"
    ctx.scripts.run_test("test_a")
    assert form.state["script"]["failures"] == []
    wait_for(lambda: ended(form), 20)


def test_what_became_of_a_test_is_not_said_of_one_in_another_suite(ctx: AppContext, form: Page, suite: Path,
                                                                   tmp_path: Path) -> None:
    write_test(suite, "test_a", "m.verify(False, 'first')")
    ctx.suites.refresh()
    ctx.scripts.run_test("test_a")
    wait_for(lambda: ended(form), 20)
    ctx.suites.refresh()  # the same suite: it is still so
    assert form.state["script"]["failures"]
    ctx.suites.open(str(tmp_path / "other"), create=True)  # it may have a test_a too, which never ran
    script = form.state["script"]
    assert (script["name"], script["outcome"], script["message"], script["failures"]) == ("", "", "", [])


def test_debugging_a_test(ctx: AppContext, form: Page, suite: Path) -> None:
    write_test(suite, "test_a", "name = 'Bob'", "m.setText(names.nameEdit, name)", "print('after', name)")
    ctx.suites.refresh()
    ctx.scripts.set_breakpoints("test_a.py", [8])
    assert form.state["breakpoints"] == {"test_a.py": [{"line": 8, "condition": "", "at": 8, "error": ""}]}
    ctx.scripts.run_test("test_a")
    wait_for(lambda: form.state["script"]["state"] == "paused")
    script = form.state["script"]
    assert (script["file"], script["line"], script["reason"]) == ("test_a.py", 8, "breakpoint")
    assert {"name": "name", "type": "str", "value": "'Bob'"} in script["stack"][0]["variables"]
    ctx.scripts.control("next")
    wait_for(lambda: form.state["script"]["state"] == "paused" and form.state["script"]["line"] == 9)
    ctx.scripts.control("resume")
    wait_for(lambda: ended(form))
    assert form.state["script"]["outcome"] == "passed"
    wait_for(lambda: "after Bob" in lines_of(form, "stdout"))
    with pytest.raises(NotNow):
        ctx.scripts.control("resume")


def test_stopping_a_script_that_hangs(ctx: AppContext, form: Page, suite: Path) -> None:
    write_test(suite, "test_hang", "while True:", "    try: time.sleep(100)", "    except BaseException: pass")
    ctx.scripts.run_test("test_hang")
    wait_for(lambda: form.state["script"]["line"] is not None)
    with pytest.raises(NotNow):
        ctx.recorder.start()
    began = time.monotonic()
    ctx.scripts.control("stop")
    assert form.state["script"]["state"] == "stopping"
    wait_for(lambda: ended(form))
    assert (form.state["script"]["outcome"], form.state["script"]["message"]) == ("stopped", "")
    assert time.monotonic() - began < 3.5


@pytest.mark.skipif(os.name == "nt", reason="signals")
def test_the_application_dies_under_a_script(ctx: AppContext, form: Page, suite: Path) -> None:
    write_test(suite, "test_gone", "while True:", "    m.setText(names.nameEdit, 'x')", "    time.sleep(0.05)")
    ctx.scripts.run_test("test_gone")
    wait_for(lambda: form.state["script"]["line"] is not None)
    os.kill(form.state["connection"]["app"]["pid"], signal.SIGKILL)
    wait_for(lambda: ended(form), 15)
    assert form.state["script"]["outcome"] in ("error", "stopped")
    wait_for(lambda: any("SIGKILL" in text for text in lines_of(form, "result")))


def test_a_test_starts_the_application_of_its_suite(ctx: AppContext, page: Page, suite: Path) -> None:
    from specter.suite import AppConfig

    write_test(suite, "test_a", "m.checkExists(names.nameEdit)")
    with pytest.raises(NotNow, match="Connect to an application"):
        ctx.scripts.run_test("test_a")
    ctx.suites.set_app(AppConfig(sys.executable, "-m specter_fake"))
    ctx.scripts.run_test("test_a")
    wait_for(lambda: ended(page))
    assert page.state["script"]["outcome"] == "passed" and page.state["connection"]["state"] == "connected"


def test_a_run_of_the_suite(ctx: AppContext, page: Page, suite: Path) -> None:
    from specter.suite import AppConfig

    write_test(suite, "test_good", "m.setText(names.nameEdit, 'a')")
    write_test(suite, "test_wrong", "m.checkProperty(names.statusLabel, 'text', 'no', timeout=0.2)")
    ctx.suites.refresh()
    with pytest.raises(NotNow, match="Connect to an application"):
        ctx.runs.start()
    ctx.suites.set_app(AppConfig(sys.executable, "-m specter_fake"))
    run_id = ctx.runs.start()
    with pytest.raises(NotNow):
        ctx.scripts.run_test("test_good")
    wait_for(lambda: page.state["run"]["state"] == "finished", 30)
    assert [(t["name"], t["outcome"]) for t in page.state["run"]["tests"]] == [("test_good", "passed"), ("test_wrong", "failed")]
    result = ctx.runs.result(run_id)
    failure = next(e for e in result.tests[1].entries if e["kind"] == "fail")
    assert failure["file"] == "test_wrong.py" and failure["line"] == 7
    assert ctx.runs.image(run_id, failure["image"]).startswith(b"\x89PNG")
    assert ctx.runs.results()[0]["counts"]["failed"] == 1
    assert page.state["connection"]["state"] == "idle"  # it used applications of its own


def test_stopping_a_run(ctx: AppContext, page: Page, suite: Path) -> None:
    launch(ctx.connection)
    write_test(suite, "test_1", "time.sleep(60)")
    write_test(suite, "test_2", "pass")
    ctx.runs.start(["test_1", "test_2"])
    wait_for(lambda: page.state["run"]["current"] == "test_1")
    ctx.runs.stop()
    wait_for(lambda: page.state["run"]["state"] == "finished")
    assert [t["outcome"] for t in page.state["run"]["tests"]] == ["stopped", "stopped"]
    ctx.recorder.start()  # the application is free again, and still there
    ctx.recorder.stop()


def test_the_editor_knows_what_a_script_can_do() -> None:
    from specter_app.services.scripts import script_api

    calls = {call["name"]: call for call in script_api()}
    assert {"click", "setText", "checkProperty", "waitForObject", "screenshot"} <= calls.keys()
    assert calls["checkProperty"]["signature"].startswith("(query, name, expected") and calls["checkProperty"]["doc"]
    assert not any(name.startswith("_") for name in calls)


def test_breakpoints_go_with_their_file(ctx: AppContext, page: Page, suite: Path) -> None:
    write_test(suite, "test_a", "m.log(1)")
    ctx.suites.refresh()
    ctx.scripts.set_breakpoints("test_a.py", [{"line": 7, "condition": "m"}])
    ctx.scripts.set_breakpoints("names.py", [1])
    there = page.state["breakpoints"]["test_a.py"]
    ctx.suites.rename_test("test_a", "b")
    assert page.state["breakpoints"] == {"names.py": page.state["breakpoints"]["names.py"], "test_b.py": there}
    ctx.suites.rename_test("test_b", "b")
    assert page.state["breakpoints"]["test_b.py"] == there
    ctx.suites.delete_test("test_b")
    assert list(page.state["breakpoints"]) == ["names.py"]


def test_conditions_and_values_while_it_is_paused(ctx: AppContext, form: Page, suite: Path) -> None:
    write_test(suite, "test_a", "for i in range(5):", "    print(i)", "", "print('end')")
    ctx.suites.refresh()
    with pytest.raises(NotNow):
        ctx.scripts.evaluate("1")
    ctx.scripts.set_breakpoints("test_a.py", [{"line": 8, "condition": "i == 3"}, {"line": 9, "condition": "i =="}, 99])
    assert [(b["line"], b["at"], b["error"] != "") for b in form.state["breakpoints"]["test_a.py"]] == [
        (8, 8, False), (9, 10, True), (99, 0, False)]
    ctx.scripts.run_test("test_a")
    wait_for(lambda: form.state["script"]["state"] == "paused")
    assert ctx.scripts.evaluate("i * 2") == {"ok": True, "text": "6", "type": "int", "plain": None}
    assert ctx.scripts.evaluate("'a\\nb'") == {"ok": True, "text": "'a\\nb'", "type": "str", "plain": "a\nb"}
    assert ctx.scripts.evaluate("m.exists(names.nameEdit)")["text"] == "True"
    wrong = ctx.scripts.evaluate("nobody")
    assert not wrong["ok"] and wrong["type"] == "NameError"
    with pytest.raises(AppError, match="no answer after 0.2"):
        ctx.scripts.evaluate("time.sleep(1)", timeout=0.2)
    ctx.scripts.set_breakpoints("test_a.py", [])
    ctx.scripts.control("resume")
    wait_for(lambda: ended(form), 20)
    assert form.state["script"]["outcome"] == "passed"


def test_a_breakpoint_stays_at_its_line_when_the_file_is_edited_meanwhile(ctx: AppContext, form: Page, suite: Path) -> None:
    write_test(suite, "test_a", "time.sleep(0)", "print('one')", "print('two')")
    ctx.scripts.set_breakpoints("test_a.py", [7])
    ctx.scripts.run_test("test_a")
    wait_for(lambda: form.state["script"]["state"] == "paused")
    edited = (suite / "test_a.py").read_text().replace("import time\n", "import time\n\n\n")
    ctx.scripts.set_breakpoints("test_a.py", [11], edited)  # print('two'), which is line 9 of what runs
    ctx.scripts.control("resume")
    wait_for(lambda: form.state["script"]["state"] == "paused" and form.state["script"]["line"] != 7)
    assert form.state["script"]["line"] == 9
    ctx.scripts.control("resume")
    wait_for(lambda: ended(form), 20)


def test_a_failure_names_the_query_that_found_nothing(ctx: AppContext, form: Page, suite: Path) -> None:
    (suite / "names.py").write_text((suite / "names.py").read_text() + "gone = '{\"type\":\"Gone\"}'\n")
    write_test(suite, "test_a", "m.checkExists(names.gone, timeout=0)", "m.click(names.gone, timeout=0)")
    ctx.scripts.run_test("test_a")
    wait_for(lambda: ended(form), 20)
    assert [f["missing"] for f in form.state["script"]["failures"]] == ['{"type":"Gone"}'] * 2


def test_what_a_test_started_ends_when_it_is_stopped(ctx: AppContext, page: Page, suite: Path) -> None:
    import psutil

    from specter.suite import AppConfig

    ctx.suites.set_app(AppConfig(sys.executable, "-m specter_fake"))
    launch(ctx.connection)
    write_test(suite, "test_a", "other = m.startApplication()", "print(other.exists(names.nameEdit), flush=True)", "time.sleep(60)")
    ctx.scripts.run_test("test_a")
    wait_for(lambda: "True" in lines_of(page, "stdout"), 20)
    fakes = {p.pid for p in psutil.Process().children(recursive=True) if "specter_fake" in " ".join(p.cmdline())}
    ctx.scripts.control("stop")
    wait_for(lambda: ended(page), 20)
    left = {pid for pid in fakes if psutil.pid_exists(pid)}
    assert left == {page.state["connection"]["app"]["pid"]}
