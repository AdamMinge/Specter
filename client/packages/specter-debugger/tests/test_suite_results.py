"""What a run of a suite makes of its tests: outcomes, notes, attempts, files."""
import json
import os
import sys
import threading
import time
from pathlib import Path

import psutil
import pytest
from helpers import TalkingServer, running
from PIL import Image

from specter.client import Program
from specter.suite import AppConfig, Results, RunSettings, Suite, to_junit
from specter_debugger.suite_run import SuiteRun, _Lane
from specter_debugger.targets import LaunchedApp, describe_app
from specter_fake import FakeServer

QUITTING = str(Path(__file__).parents[2] / "specter" / "tests" / "quitting_app.py")


@pytest.fixture(scope="module")
def server():
    server = FakeServer()
    server.start()
    yield server
    server.stop()


@pytest.fixture
def suite(tmp_path):
    suite = Suite.create(tmp_path / "people")
    suite.write("names.py", 'nameEdit = \'{"properties": {"objectName": "nameEdit"}}\'\n')
    return suite


@pytest.fixture
def play(suite, server):
    """Run these tests ({name: lines of main, or a whole file}); the result."""
    def start(tests, target=None, on_event=None, **options):
        for name, text in tests.items():
            suite.add_test(name, text if "def " in text else f"import names\n\ndef main(m):\n    {text}\n", overwrite=True)
        run = start.run = SuiteRun(suite, [f"test_{name}" for name in tests],
                                   target or running(server.port), on_event or (lambda e, d: None), **options)
        return run.run()

    return start


def no_injection(pid, library):
    pass


def launched(*args, close_timeout=5, **options):
    program = Program(sys.executable, " ".join(args or ("-m specter_fake",)), close_timeout=close_timeout)
    return LaunchedApp(program, None, inject=no_injection, **options)


def outcomes(result):
    return [t.outcome for t in result.tests]


# ---- results one can trust --------------------------------------------------------------------


def test_a_test_without_the_footer_is_run(play):
    result = play({"a": "m.verify(False, 'reached')"})
    assert outcomes(result) == ["failed"] and result.tests[0].checks == 1


def test_nothing_done_and_nothing_checked(play):
    result = play({"a": "pass", "b": "m.setText(names.nameEdit, 'x')"})
    assert outcomes(result) == ["error", "passed"] and result.tests[1].notes == ["Nothing was checked"]
    result = play({"b": "m.log('x')", "c": "m.verify(True)"}, strict=True)
    assert outcomes(result) == ["failed", "passed"] and result.tests[0].message == "Nothing was checked."


@pytest.mark.skipif(os.name == "nt", reason="links")
def test_a_test_that_is_a_link_out_of_the_suite_does_not_end_the_run(server, suite, tmp_path):
    (tmp_path / "shared.py").write_text("def main(m):\n    m.log('x')\n")
    (suite.path / "test_a.py").symlink_to(tmp_path / "shared.py")
    suite.add_test("b", "def main(m):\n    m.verify(True)\n")
    run = SuiteRun(suite, suite.tests(), running(server.port))
    assert run.run().tests[0].outcome == "error" and "link to a file outside" in run.result.tests[0].message
    assert run.result.tests[1].outcome == "passed"


def test_an_error_of_specter_itself_ends_one_test_only(play, monkeypatch):
    real = _Lane._script

    def broken(self, test, *args):
        if test is not None and test.name == "test_a":
            raise RuntimeError("a mistake")
        return real(self, test, *args)

    monkeypatch.setattr(_Lane, "_script", broken)
    result = play({"a": "m.verify(True)", "b": "m.verify(True)"})
    assert outcomes(result) == ["error", "passed"] and "a mistake" in result.tests[0].message


def test_tests_that_do_not_get_their_turn(play):
    result = play({"a": "m.wait(30)", "b": "m.verify(True)"},
                  on_event=lambda event, data: threading.Timer(0.3, play.run.stop).start() if not play.run.stopped.is_set() else None)
    assert outcomes(result) == ["stopped", "stopped"] and "turn" in result.tests[1].message and result.tests[1].started == 0
    assert result.outcome == "stopped" and 'skipped="2"' in to_junit(result)


def test_skipped_tests_and_tags(play, suite):
    result = play({"a": "SKIP = 'needs a printer'\nTAGS = ['slow']\ndef main(m):\n    raise ValueError\n",
                   "b": "TAGS = ['smoke']\ndef main(m):\n    m.verify(True)\n"})
    a, b = result.tests
    assert (a.outcome, a.message, a.tags, a.attempts) == ("skipped", "needs a printer", ["slow"], 0)
    assert b.tags == ["smoke"] and result.outcome == "passed"


# ---- the time limit, and trying again --------------------------------------------------------------


def test_a_test_that_hangs_does_not_hold_the_others(play):
    began = time.monotonic()
    result = play({"a": "m.wait(60)", "b": "m.verify(True)"}, timeout=1)
    assert outcomes(result) == ["error", "passed"] and time.monotonic() - began < 8
    assert "longer than 1 second" in result.tests[0].message and result.tests[0].line == 4


def test_settings_of_the_suite_count(suite, play):
    suite.set_settings(RunSettings(timeout=0.5, retries=1))
    result = play({"a": "m.wait(60)"})
    assert result.tests[0].attempts == 2 and "0.5 seconds" in result.tests[0].message


def test_a_test_that_passes_at_the_second_attempt(play, tmp_path):
    marker = tmp_path / "there"
    events = []
    result = play({"a": f"import os\ndef main(m):\n    there = os.path.exists({str(marker)!r})\n    open({str(marker)!r}, 'w')\n"
                        "    m.verify(there, 'it is there')\n"}, retries=2, on_event=lambda e, d: events.append((e, d)))
    test = result.tests[0]
    assert (test.outcome, test.attempts, test.checks, test.message) == ("passed", 2, 1, "")
    assert test.notes == ["Passed at attempt 2 of 3. Before that: 1 check failed"]
    assert [(e["kind"], e["attempt"]) for e in test.entries] == [("fail", 1), ("section", 2), ("pass", 2)]
    assert ("attempt", {"test": "test_a", "attempt": 2, "attempts": 3}) in events and test.problems() == []
    assert Results(play.run.suite).history()["test_a"][0]["attempts"] == 2


def test_a_test_that_never_passes(play):
    test = play({"a": "m.verify(False, 'no')"}, retries=1).tests[0]
    assert (test.outcome, test.attempts, test.notes, len(test.problems())) == ("failed", 2, [], 1)


# ---- hooks -------------------------------------------------------------------------------------------


def test_hooks_of_the_suite(play, suite):
    suite.write("hooks.py", "def before_suite():\n    print('first')\n\ndef after_suite():\n    print('last')\n\n"
                            "def before_test(m):\n    m.log('before')\n")
    result = play({"a": "m.verify(True)"})
    assert [e["text"] for e in result.entries] == ["first\n", "last\n"] and result.outcome == "passed"
    assert [e["text"] for e in result.tests[0].entries][0] == "before"
    assert Results(suite).load(result.id) == result


def test_a_before_suite_that_fails_keeps_the_tests_from_running(play, suite):
    suite.write("hooks.py", "def before_suite():\n    raise ValueError('no database')\n\ndef after_suite():\n    print('last')\n")
    result = play({"a": "m.verify(True)"})
    assert outcomes(result) == ["stopped"] and "before_suite failed: ValueError: no database" in result.tests[0].message
    assert result.outcome == "error" and "no database" in result.message and result.entries[-1]["text"] == "last\n"


def test_an_after_suite_that_fails(play, suite):
    suite.write("hooks.py", "def after_suite():\n    raise ValueError('x')\n")
    result = play({"a": "m.verify(True)"})
    assert outcomes(result) == ["passed"] and result.outcome == "error" and result.entries[0]["line"] == 2


def test_a_run_that_is_stopped_puts_away_too_but_not_for_long(play, suite):
    suite.write("hooks.py", "import time\ndef after_suite():\n    print('last')\n    time.sleep(30)\n")
    began = time.monotonic()
    result = play({"a": "m.log('there')\n    m.wait(30)"},
                  on_event=lambda event, data: threading.Timer(0.1, play.run.stop).start() if data.get("index") == 0 and data["test"] else None)
    assert outcomes(result) == ["stopped"] and result.entries[0]["text"] == "last\n" and time.monotonic() - began < 12
    assert result.message == ""


def test_a_hooks_file_of_an_older_suite_is_not_run_for_nothing(play, suite):
    suite.write("hooks.py", "print('imported')\n")
    assert play({"a": "m.verify(True)"}).entries == []


# ---- the files ------------------------------------------------------------------------------------------


def test_everything_is_found_again(play, suite):
    result = play({"a": "m.setText(names.nameEdit, 'x')\n    m.verify(False)\n    print('printed')"}, trace=True)
    assert Results(suite).load(result.id) == result and result.trace
    step, failure, printed = result.tests[0].entries
    assert step["kind"] == "step" and step["image"] and failure["image"] and printed["text"] == "printed\n"
    assert play.run.folder == suite.path / "results" / result.id and (play.run.folder / step["image"]).is_file()
    assert sorted(p.name for p in play.run.folder.iterdir()) == ["summary.json", "test_a-1.png", "test_a-2.png", "test_a.json"]


def test_a_picture_of_a_step_is_told_when_it_is_there(play):
    events = []
    result = play({"a": "m.setText(names.nameEdit, 'x')\n    m.verify(True)"}, trace=True,
                  on_event=lambda e, d: events.append((e, json.loads(json.dumps(d)))))
    assert [e for e, _ in events] == ["test", "entry", "picture", "entry", "test"]
    assert events[1][1]["index"] == 0 and events[1][1]["entry"]["image"] is None
    assert events[2][1] == {"test": "test_a", "index": 0, "image": result.tests[0].entries[0]["image"]}


@pytest.mark.parametrize("after", ["m.checkPicture(names.nameEdit, 'field', timeout=0)", "m.screenshot('Field', names.nameEdit)"])
def test_a_step_is_pictured_with_the_whole_application(play, after):
    """Also when what comes next has a picture of one object only."""
    step, next_ = play({"a": f"m.setText(names.nameEdit, 'x')\n    {after}"}, trace=True).tests[0].entries
    sizes = []
    for entry in (step, next_):
        with Image.open(play.run.folder / entry["image"]) as image:
            sizes.append(image.size)
    assert sizes[0] == (560, 420) and sizes[1][1] < 40


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="permissions")
def test_a_suite_that_cannot_be_written_to(server, suite, tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    suite.add_test("a", "def main(m):\n    m.verify(True)\n")
    suite.path.chmod(0o555)
    try:
        run = SuiteRun(suite, ["test_a"], running(server.port))
        assert "cannot be written into the suite" in run.problem and str(run.results.folder) in run.problem
        run.run()
        assert "cannot be written" in run.problem and run.results.load(run.result.id) == run.result
    finally:
        suite.path.chmod(0o755)


def test_too_many_entries_are_told(play, monkeypatch):
    monkeypatch.setattr("specter_debugger.suite_run.MAX_ENTRIES", 20)
    test = play({"a": "for i in range(50): m.log(i)\n    m.verify(False, 'late')"}).tests[0]
    assert len(test.entries) == 21 and test.entries[-1]["text"] == "late"
    assert test.notes == ["Only the first 20 entries are kept; 30 more are left out."]


# ---- the application ------------------------------------------------------------------------------------------


def test_what_the_application_prints_is_kept_by_test(play, suite, tmp_path):
    result = play({"a": "m.log('x')", "b": "m.log('x')"}, launched(QUITTING, "ends"))
    for test in result.tests:
        text = Results(suite).output(result.id, test.name)
        assert test.output == f"{test.name}.output.txt" and "ready" in text and "to stderr" in text and "asked to quit" in text
    result = play({"a": "m.log('x')", "b": "m.log('x')"}, launched(QUITTING, "ends", restart=False))
    assert "ready" in Results(suite).output(result.id, "test_a") and result.tests[1].output == ""


def test_the_output_of_an_application_that_does_not_start(play, suite):
    target = launched("-c", "\"import sys; print('no display'); sys.exit(3)\"")
    result = play({"a": "m.log('x')"}, target)
    assert "exit code 3" in result.tests[0].message and Results(suite).output(result.id, "test_a") == "no display\n"


@pytest.mark.skipif(os.name == "nt", reason="signals")
def test_an_application_that_crashes_when_it_closes(play):
    test = play({"a": "m.verify(True)"}, launched(QUITTING, "crashes")).tests[0]
    assert test.outcome == "passed" and "SIGSEGV" in test.notes[0] and "while it was closing" in test.notes[0]
    assert test.entries[-1]["kind"] == "app"


@pytest.mark.skipif(os.name == "nt", reason="signals")
@pytest.mark.parametrize("line", ["m.verify(True)", "m.setText(names.nameEdit, 'x')"])
def test_an_application_that_crashes_during_a_test(play, line):
    body = ("import os, signal, time\nimport names\nfrom specter.client.ports import listener_of\ndef main(m):\n"
            "    os.kill(listener_of(int(os.environ['SPECTER_SERVER_PORT'])).pid, signal.SIGSEGV)\n    time.sleep(0.05)\n"
            f"    {line}\n")
    test = play({"a": body}, launched()).tests[0]
    assert test.outcome == "error" and "ended during the test" in test.message and "SIGSEGV" in test.message


def test_messages_of_the_application_are_entries(play):
    with TalkingServer() as talking:
        test = play({"a": "m.wait(0.4)"}, running(talking.port)).tests[0]
    assert [e["text"] for e in test.entries if e["kind"] == "app"] == ["QObject::connect: no such signal", "no more memory"]


@pytest.mark.skipif(os.name == "nt", reason="links")
def test_no_launcher_is_left_behind(suite, tmp_path):
    launcher, child = tmp_path / "launcher.py", tmp_path / f"child{os.getpid()}"
    child.symlink_to(os.path.realpath(sys.executable))
    path = os.pathsep.join(p for p in sys.path if p)
    launcher.write_text(f"import os, subprocess, time\nos.environ['PYTHONPATH'] = {path!r}\n"
                        f"subprocess.Popen([{str(child)!r}, '-m', 'specter_fake'])\ntime.sleep(120)\n")
    started = []
    target = LaunchedApp(Program(sys.executable, str(launcher), child.name), None, inject=no_injection)
    real = target._has_started
    target._has_started = lambda pid: (started.append(pid), real(pid))
    target.prepare()
    target.finish()
    target.prepare()
    target.release()
    assert len(started) == 2
    assert not [p for p in started if psutil.pid_exists(p) and psutil.Process(p).status() != psutil.STATUS_ZOMBIE]


def test_stopping_does_not_wait_for_an_application_that_does_not_close(play):
    began = time.monotonic()
    result = play({"a": "m.verify(True)", "b": "m.verify(True)"}, launched(QUITTING, "stays", close_timeout=30),
                  on_event=lambda event, data: threading.Timer(1, play.run.stop).start() if event == "entry" else None)
    assert time.monotonic() - began < 10 and outcomes(result)[1] == "stopped"


def test_a_test_knows_the_application_of_its_suite(play, suite):
    suite.set_app(AppConfig("bin/form", "-v", "child", "data", {"LANG": "C"}))
    body = "import json, os\ndef main(m):\n    m.log(os.environ['SPECTER_APP'], os.environ.get('SPECTER_UPDATE_PICTURES', ''))\n"
    entry = play({"a": body}, update_pictures=True).tests[0].entries[0]
    assert json.loads(entry["text"]) == describe_app(suite) == {
        "path": str(suite.path / "bin" / "form"), "args": "-v", "subprocess": "child", "folder": str(suite.path / "data"),
        "environment": {"LANG": "C"}, "start_timeout": 30, "close_timeout": 5, "restart": True, "library": "", "host": "127.0.0.1", "fake": False}
    assert entry["detail"] == "1"
    entry = play({"a": body}, launched()).tests[0].entries[0]
    assert json.loads(entry["text"])["fake"] is True and entry["detail"] == ""


def test_a_run_that_is_cut_off_says_so(play, suite):
    wrong = []
    play({"a": "m.verify(True)", "b": "m.verify(True)"},
         on_event=lambda e, d: wrong.append(json.loads((play.run.folder / "summary.json").read_text())))
    cut_off = wrong[-1]  # as it was after the first test
    assert cut_off["state"] == "running"
    cut_off["process"]["pid"] = 2 ** 22 + 1
    (play.run.folder / "summary.json").write_text(json.dumps(cut_off))
    assert Results(suite).load(cut_off["id"]).state == "interrupted"
