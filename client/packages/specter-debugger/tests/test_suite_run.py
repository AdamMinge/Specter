"""Tests of a suite, run against the fake application."""
import subprocess
import sys
import threading
import time

import psutil
import pytest
from helpers import running

from specter.client import AttachException, Client, Program, choose_port, split_arguments
from specter.suite import Results, Suite, SuiteError
from specter_debugger import targets
from specter_debugger.suite_run import SuiteRun
from specter_debugger.targets import LaunchedApp, RunningApp
from specter_fake import FakeServer
from specter_fake.testing import wait_for

SCRIPT = "from specter import run\nimport names\n\n\ndef main(m):\n{}\n\n\nrun(main)\n"


@pytest.fixture
def suite(tmp_path):
    from specter_fake import FakeApp
    app = FakeApp()
    suite = Suite.create(tmp_path / "people")
    suite.write("names.py", "".join(f"{o.name} = {app.recorded(o)!r}\n" for o in app.objects() if o.name))
    for name, body in {
        "a_passes": "m.setText(names.nameEdit, 'Alice')\n    m.click(names.addButton)\n    m.checkProperty(names.peopleTable, 'rowCount', 1)",
        "b_fails": "m.checkProperty(names.ageSpin, 'value', 9, timeout=0)\n    print('still here')",
        "c_breaks": "m.setText(names.nameLabel, 'x')",
        "d_quits": "m.trigger(names.actionQuit)",
    }.items():
        suite.add_test(name, SCRIPT.format("    " + body))
    return suite


def no_injection(pid, library):
    pass


def launched(**options):
    return LaunchedApp(Program(sys.executable, "-m specter_fake"), None, inject=no_injection, **options)


def test_every_test_gets_its_verdict_and_a_fresh_application(suite):
    events = []
    run = SuiteRun(suite, ["test_a_passes", "test_b_fails", "test_c_breaks"], launched(), lambda e, d: events.append((e, d)))
    result = run.run()
    assert [(t.name, t.outcome) for t in result.tests] == [
        ("test_a_passes", "passed"), ("test_b_fails", "failed"), ("test_c_breaks", "error")]
    assert result.state == "finished" and result.outcome == "error" and run.current is None
    broken = result.tests[2]
    assert "not supported by QLabel" in broken.message and broken.line == 6 and broken.file.endswith("test_c_breaks.py")
    pictures = [e["image"] for t in result.tests for e in t.entries if e["image"]]
    assert pictures == ["test_b_fails-1.png", "test_c_breaks-1.png"]
    assert (suite.path / "results" / result.id / pictures[0]).read_bytes()[:4] == b"\x89PNG"
    assert {"kind": "output", "text": "still here\n", "detail": "stdout"}.items() <= result.tests[1].entries[-1].items()
    assert Results(suite).load(result.id) == result
    assert [d["test"] for e, d in events if e == "test"][:2] == ["test_a_passes", "test_a_passes"]


def test_one_application_for_all_is_started_again_after_it_ended(suite):
    for name, rows in (("a", 1), ("e", 2)):
        suite.add_test(f"{name}_adds", SCRIPT.format(
            f"    m.setText(names.nameEdit, 'X')\n    m.click(names.addButton)\n    m.checkProperty(names.peopleTable, 'rowCount', {rows})"))
    suite.add_test("f_fresh", SCRIPT.format("    m.checkProperty(names.peopleTable, 'rowCount', 0)"))
    result = SuiteRun(suite, ["test_a_adds", "test_e_adds", "test_d_quits", "test_f_fresh"], launched(restart=False)).run()
    outcomes = {t.name: t.outcome for t in result.tests}
    assert (outcomes["test_a_adds"], outcomes["test_e_adds"], outcomes["test_f_fresh"]) == ("passed", "passed", "passed")


def test_tests_run_at_the_same_time_each_in_its_own_application(suite, tmp_path):
    """Each waits for the other to be there: one after the other, both would give up."""
    for name, other in (("g", "h"), ("h", "g")):
        suite.add_test(name, SCRIPT.format(f"""
    from pathlib import Path
    here = Path({str(tmp_path)!r})
    m.setText(names.nameEdit, '{name}')
    (here / '{name}').touch()
    m.waitFor((here / '{other}').exists, timeout=20)
    m.click(names.addButton)
    m.checkProperty(names.peopleTable, 'rowCount', 1)"""))
    suite.write("hooks.py", "def before_suite():\n    print('once')\n\n\ndef after_suite():\n    print('at the end')\n")
    run = SuiteRun(suite, ["test_b_fails", "test_g", "test_h", "test_c_breaks"], launched(), jobs=3)
    result = run.run()
    assert [(t.name, t.outcome) for t in result.tests] == [
        ("test_b_fails", "failed"), ("test_g", "passed"), ("test_h", "passed"), ("test_c_breaks", "error")]
    assert [e["text"] for e in result.entries] == ["once\n", "at the end\n"]
    assert Results(suite).load(result.id) == result and run.current is None


def test_stopping_ends_all_that_run_at_the_same_time(suite):
    for name in "gh":
        suite.add_test(name, SCRIPT.format("    m.log('here')\n    m.wait(60)"))
    began = threading.Barrier(3)
    run = SuiteRun(suite, ["test_g", "test_h", "test_a_passes"], launched(), jobs=2,
                   on_event=lambda event, data: began.wait(20) if event == "entry" and data["entry"]["text"] == "here" else None)
    thread = threading.Thread(target=run.run)
    thread.start()
    began.wait(20)
    run.stop()
    thread.join(20)
    assert not thread.is_alive() and [t.outcome for t in run.result.tests] == ["stopped"] * 3


def test_only_applications_that_are_started_can_be_many(suite):
    with pytest.raises(SuiteError, match="form runs already"):
        SuiteRun(suite, ["test_a_passes", "test_b_fails"], RunningApp("form", "127.0.0.1", 5010, Client()), jobs=2)
    with pytest.raises(SuiteError, match="From 1 to"):
        SuiteRun(suite, ["test_a_passes"], launched(), jobs=0)
    assert not (suite.path / "results").exists()


def test_against_a_running_application_that_goes_away(suite):
    server = FakeServer()
    port = server.start()
    gone = []
    target = running(port)
    target._client.check_process = lambda: gone[0] if gone else None
    assert SuiteRun(suite, ["test_a_passes"], target).run().outcome == "passed"
    gone.append("form crashed.")
    result = SuiteRun(suite, ["test_a_passes"], target).run()
    assert (result.tests[0].outcome, result.tests[0].message) == ("error", "form crashed.")
    server.stop()


def test_an_application_for_all_tests_that_hangs_is_replaced(suite, monkeypatch):
    monkeypatch.setattr(targets, "HANGS_AFTER_S", 0.5)
    suite.add_test("a_waits", SCRIPT.format("    m.log('here')\n    m.wait(3.5)"))
    target = LaunchedApp(Program(sys.executable, "-m specter_fake --hang-after 3"), None, inject=no_injection, restart=False)
    result = SuiteRun(suite, ["test_a_waits", "test_a_passes"], target).run()
    first, second = result.tests
    assert first.outcome == "passed" and "has not answered" in first.notes[-1] and "the next test gets a new one" in first.notes[-1]
    assert second.outcome == "passed"


def test_an_application_that_hangs_at_the_time_limit_does_not_keep_the_test_from_putting_away(suite, tmp_path):
    suite.add_test("a_hangs", SCRIPT.format("    m.log('here')\n    m.wait(1)\n    m.click(names.addButton)").replace(
        "\n\n\nrun(main)", f"\n\n\ndef teardown(m):\n    open({str(tmp_path / 'away')!r}, 'w').close()\n\n\nrun(main)"))
    target = LaunchedApp(Program(sys.executable, "-m specter_fake --hang-after 0.8", close_timeout=0.2), None, inject=no_injection)
    began = time.monotonic()
    test = SuiteRun(suite, ["test_a_hangs"], target, timeout=2).run().tests[0]
    assert test.outcome == "error" and "longer than 2 seconds" in test.message and "did not answer any more" in test.message
    assert (tmp_path / "away").exists() and time.monotonic() - began < 8
    assert not [e for e in test.entries if e["image"]], "there is nobody to ask for a picture"


@pytest.mark.skipif(sys.platform == "win32", reason="signals")
def test_a_crash_at_the_end_of_a_test_is_told_also_of_an_application_that_runs_already(suite):
    port = choose_port("127.0.0.1", 0)
    application = subprocess.Popen([sys.executable, "-m", "specter_fake", "--port", str(port)])
    suite.add_test("a_crashes", SCRIPT.format("    import os, signal\n    pid = m._client.info().pid\n    m.verify(True)\n    os.kill(pid, signal.SIGSEGV)"))
    try:
        target = running(port)
        first, second = SuiteRun(suite, ["test_a_crashes", "test_a_passes"], target).run().tests
    finally:
        application.kill()
        application.wait()
    assert first.outcome == "error" and "The application ended during the test." in first.message
    assert second.outcome == "error" and "SIGSEGV" in second.message


def test_an_application_that_runs_already_and_hangs(suite, monkeypatch):
    monkeypatch.setattr(targets, "HANGS_AFTER_S", 0.3)
    server = FakeServer()
    target = running(server.start())
    with server.app.lock:
        result = SuiteRun(suite, ["test_a_passes"], target).run()
    assert result.tests[0].outcome == "error" and "has not answered" in result.tests[0].message
    server.stop()


def test_an_application_that_does_not_start_is_an_error_of_the_test(suite):
    result = SuiteRun(suite, ["test_a_passes"], LaunchedApp(Program("/no/such/app"), None, inject=no_injection)).run()
    assert result.tests[0].outcome == "error" and "could not be started" in result.tests[0].message


def test_stopping_stops_the_rest_too(suite):
    suite.add_test("0_waits", SCRIPT.format("    m.wait(60)"))
    run = SuiteRun(suite, ["test_0_waits", "test_a_passes"], launched())
    run.on_event = lambda event, data: threading.Timer(0.5, run.stop).start()
    assert [t.outcome for t in run.run().tests] == ["stopped", "stopped"]


def test_what_cannot_be_run(suite):
    with pytest.raises(SuiteError, match="test_x is not in the suite"):
        SuiteRun(suite, ["test_x"], launched())
    with pytest.raises(SuiteError, match="no tests"):
        SuiteRun(suite, [], launched())


def test_arguments_are_split_as_on_a_command_line(monkeypatch):
    assert split_arguments("""--name "Ann Lee" -v""") == ["--name", "Ann Lee", "-v"]
    with pytest.raises(AttachException):
        split_arguments('"open')


@pytest.mark.parametrize("text, arguments", [
    (r'--config="C:\Program Files\x.ini" -v', [r"--config=C:\Program Files\x.ini", "-v"]),
    (r'C:\dir\ "C:\a b\\" end', ["C:\\dir\\", "C:\\a b\\", "end"]),
    (r'say \"hi\" "a ""b"" c" ""', ["say", '"hi"', 'a "b" c', ""]),
    ("it's  fine\t", ["it's", "fine"]),
    ("", []),
])
def test_arguments_on_windows(text, arguments):
    assert split_arguments(text, windows=True) == arguments
    assert split_arguments(subprocess.list2cmdline(arguments), windows=True) == arguments


def test_arguments_on_windows_with_an_open_quote():
    with pytest.raises(AttachException, match="No closing quotation"):
        split_arguments('"open', windows=True)


def test_results_that_cannot_be_saved_do_not_end_the_run(suite, monkeypatch):
    run = SuiteRun(suite, ["test_b_fails", "test_a_passes"], launched())

    def full(*args):
        raise OSError(28, "No space left on device")

    for what in ("save_test", "save_summary", "save_image", "save_output"):
        monkeypatch.setattr(run.results, what, full)
    result = run.run()
    assert [t.outcome for t in result.tests] == ["failed", "passed"]
    assert run.problem == "The results could not be saved: No space left on device"


def test_stopping_while_the_application_starts(suite):
    target = LaunchedApp(Program(sys.executable, "-c 'import time; time.sleep(60)'"), None, inject=no_injection)
    run = SuiteRun(suite, ["test_a_passes", "test_b_fails"], target)
    thread = threading.Thread(target=run.run)
    thread.start()
    wait_for(lambda: target._starting is not None)
    process = psutil.Process(target._starting)
    run.stop()
    thread.join(3)
    assert not thread.is_alive() and [t.outcome for t in run.result.tests] == ["stopped", "stopped"]
    assert not process.is_running() or process.status() == psutil.STATUS_ZOMBIE
