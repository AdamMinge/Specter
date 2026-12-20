"""What is called for a test, in which order, and what its result says."""
import os
import subprocess
import sys
import time

import pytest
from helpers import Run, TalkingServer

from specter_fake import FakeServer
from specter_fake.testing import wait_for


@pytest.fixture(scope="module")
def server():
    server = FakeServer()
    server.start()
    yield server
    server.stop()


@pytest.fixture
def run(server):
    runs = []

    def start(source, **options):
        runs.append(Run(source, **{"port": server.port, **options}))
        return runs[-1]

    yield start
    for one in runs:
        one.process.stop(0)
        one.process.wait(5)


@pytest.fixture
def suite_run(run, tmp_path):
    """A test in a folder with a `hooks.py`."""
    def start(test, hooks="", **options):
        (tmp_path / "hooks.py").write_text(hooks)
        return run(test, file=str(tmp_path / "test_a.py"), paths=[str(tmp_path)], **options)

    return start


HOOKS = "def before_test(m):\n    m.log('before_test')\n\ndef after_test(m):\n    m.log('after_test')\n"
ALL = """
def setup(m):
    m.log('setup')

def main(m):
    m.log('main')
    {}

def teardown(m):
    m.log('teardown')
"""
FOOTER = "\nif __name__ == '__main__':\n    from specter import run\n    run(main)\n"


@pytest.mark.parametrize("footer", ["", FOOTER, "\nfrom specter import run\nrun(main)\n"])
def test_everything_is_called_once_and_in_order(suite_run, footer):
    one = suite_run(ALL.format("m.verify(True, 'fine')") + footer, HOOKS)
    end = one.end()
    assert (end["outcome"], end["checks"], end["notes"]) == ("passed", 1, [])
    assert one.entries() == ["before_test", "setup", "main", "fine", "teardown", "after_test"]


@pytest.mark.parametrize("footer", ["", FOOTER])
def test_what_fails_is_told_before_the_test_is_put_away(suite_run, footer):
    one = suite_run(ALL.format("raise ValueError('no')") + footer, HOOKS)
    end = one.end()
    assert (end["outcome"], end["message"], end["line"]) == ("error", "ValueError: no", 7)
    assert one.entries() == ["before_test", "setup", "main", "ValueError: no", "teardown", "after_test"]
    error = one.of("entry")[3]
    assert error["line"] == 7 and "raise ValueError('no')" in error["detail"] and "run.py" not in error["detail"]
    assert error["image"][:4] == b"\x89PNG"


def test_a_traceback_has_the_lines_of_the_suite_and_not_those_of_specter(run):
    one = run("def act(m):\n    m.setText('{\"properties\": {\"objectName\": \"nameLabel\"}}', 'x')\n\ndef main(m):\n    act(m)\n")
    one.end()
    detail = one.of("entry")[-1]["detail"]
    assert "line 5, in main" in detail and "line 2, in act" in detail and "module.py" not in detail
    assert detail.startswith("Traceback") and detail.rstrip().endswith("is not supported by QLabel")


def test_a_lost_connection_has_no_page_of_grpc_in_its_traceback():
    server = FakeServer()
    one = Run("import time\ndef main(m):\n    print('there', flush=True)\n    while True:\n"
              "        m.setText('{\"properties\": {\"objectName\": \"nameEdit\"}}', 'x')\n        time.sleep(0.02)\n", port=server.start())
    wait_for(lambda: one.output())
    server.stop()
    one.end()
    detail = one.of("entry")[-1]["detail"]
    assert "_InactiveRpcError" not in detail and "grpc/_channel.py" not in detail and "line 5, in main" in detail


def test_a_setup_that_fails(suite_run):
    one = suite_run("def setup(m):\n    m.oops()\n\ndef main(m):\n    m.log('main')\n\ndef teardown(m):\n    m.log('teardown')\n")
    end = one.end()
    assert end["outcome"] == "error" and end["message"].startswith("setup failed: AttributeError") and end["line"] == 2
    assert one.entries("log") == ["teardown"]


def test_a_teardown_that_fails_too_does_not_hide_the_first_error(suite_run):
    one = suite_run("def main(m):\n    1 / 0\n\ndef teardown(m):\n    raise ValueError('late')\n", HOOKS)
    assert one.end()["message"] == "ZeroDivisionError: division by zero"
    assert one.entries("error", "log") == ["before_test", "ZeroDivisionError: division by zero", "teardown failed: ValueError: late",
                                           "after_test"]


def test_hooks_that_are_no_python(suite_run):
    end = suite_run("def main(m):\n    m.log('x')\n", "def before_test(m:\n").end()
    assert end["outcome"] == "error" and "SyntaxError" in end["message"] and end["file"].endswith("hooks.py")


def test_exit_in_main_puts_away_too(run):
    one = run("import sys\ndef main(m):\n    sys.exit(0)\ndef teardown(m):\n    m.log('teardown')\n")
    end = one.end()
    assert end["outcome"] == "passed" and one.entries() == ["teardown"]


def test_functions_of_an_older_suite_with_these_names(run):
    one = run("def setup():\n    return 5\n\ndef main(m):\n    m.compare(setup(), 5)\n")
    end = one.end()
    assert end["outcome"] == "passed" and end["checks"] == 1 and "setup was not called" in end["notes"][0]


def test_a_main_that_the_file_calls_itself_is_not_called_again(run):
    source = """
        from specter import Client, ScriptModule
        def main(m):
            m.log("once")
        c = Client()
        c.connect_to_host("127.0.0.1", 1)
        assert c.wait_for_connected(5)
        main(ScriptModule(c))
    """
    one = run(source)
    assert one.end()["outcome"] == "passed" and one.entries() == ["once"]


def test_another_function_than_main(run):
    one = run("from specter import run\ndef main(m):\n    m.log('main')\ndef other(m):\n    m.log('other')\nrun(other)\n")
    assert one.end()["outcome"] == "passed" and one.entries() == ["other"]


# ---- did it do anything? -------------------------------------------------------------------


@pytest.mark.parametrize(("source", "line", "words"), [
    ("def main(m):\n    pass\n", 1, "no step and no check"),
    ("x = 1\ndef main(m):\n    pass\n" + FOOTER, 2, "no step and no check"),
    ("def test_login(m):\n    m.verify(False)\n", 1, "no main(m)"),
    ("", 1, "no main(m)"),
])
def test_a_test_that_did_nothing_is_an_error(run, source, line, words):
    one = run(source)
    end = one.end()
    assert (end["outcome"], end["line"]) == ("error", line) and words in end["message"]
    assert one.entries("error") == [end["message"]]


def test_what_hooks_do_is_not_what_the_test_did(suite_run):
    hooks = "def before_test(m):\n    m.verify(True)\n    m.exists('{}')\n    print('x')\n"
    end = suite_run("def main(m):\n    pass\n", hooks).end()
    assert end["outcome"] == "error" and end["checks"] == 0


@pytest.mark.parametrize("line", ["m.log('a')", "print('a')", "m.exists('{}')", "m.wait(0)", "m.waitForObject('{\"type\": \"QMenu$\"}')"])
def test_acting_without_a_check_passes_with_a_note(run, line):
    end = run(f"def main(m):\n    {line}\n").end()
    assert (end["outcome"], end["checks"], end["notes"]) == ("passed", 0, ["Nothing was checked"])


def test_a_script_that_works_with_the_library_itself(run):
    end = run("from specter import Client\nc = Client()\nc.connect_to_host('127.0.0.1', 1)\nassert c.wait_for_connected(5)\n").end()
    assert end["outcome"] == "passed"


# ---- the time limit ------------------------------------------------------------------------------


@pytest.mark.parametrize("body", ["time.sleep(60)", "m.wait(60)", "while True: pass", "m.waitForObject('{\"type\": \"No\"}', 60)"])
def test_a_test_that_takes_too_long(run, body):
    one = run(f"import time\ndef main(m):\n    m.log('begin')\n    {body}\ndef teardown(m):\n    m.log('teardown')\n")
    wait_for(lambda: one.entries("log") == ["begin"])
    assert one.process.wait(0.5) is None
    began = time.monotonic()
    one.process.time_is_up(1)
    end = one.end()
    assert (end["outcome"], end["line"]) == ("error", 4) and "longer than 1 second, its time limit" in end["message"]
    error = next(e for e in one.of("entry") if e["kind"] == "error")
    assert error["line"] == 4 and error["image"][:4] == b"\x89PNG"
    if "sleep" in body:  # it cannot be interrupted, so its process was ended
        assert time.monotonic() - began < 6
    else:
        assert one.entries("log") == ["begin", "teardown"] and time.monotonic() - began < 3


# ---- what else is told -----------------------------------------------------------------------------


def test_messages_of_the_application(run):
    with TalkingServer() as talking:
        one = run("def main(m):\n    m.wait(0.5)\n    m.verify(True)\n", port=talking.port)
        assert one.end()["outcome"] == "passed"
    told = [(e["text"], e["detail"], e["file"]) for e in one.of("entry") if e["kind"] == "app"]
    assert told == [("QObject::connect: no such signal", "warning", ""), ("no more memory", "critical, app.core", "")]


def test_messages_alone_are_not_something_the_test_did(run):
    with TalkingServer() as talking:
        assert run("import time\ndef main(m):\n    time.sleep(0.3)\n", port=talking.port).end()["outcome"] == "error"


def test_a_picture_after_every_step(run):
    one = run("""
        NAME = '{"properties": {"objectName": "nameEdit"}}'
        def main(m):
            m.setText(NAME, "A")
            m.log("between")
            m.setText(NAME, "B")
        """, trace=True)
    assert one.end()["outcome"] == "passed"
    steps = [e["n"] for e in one.of("entry") if e["kind"] == "step"]
    pictures = one.of("picture")
    assert [p["n"] for p in pictures] == steps and len(steps) == 2
    assert all(p["image"][:4] == b"\x89PNG" for p in pictures) and pictures[0]["image"] != pictures[1]["image"]
    names = [name for name, _ in one.events if name in ("entry", "picture")]
    assert names == ["entry", "picture", "entry", "entry", "picture"]  # before what comes next


def test_the_environment_of_a_test(run):
    app = {"path": "/x/form", "args": "-v", "subprocess": "", "library": "", "host": "127.0.0.1", "fake": True}
    one = run("import json, os\nprint(json.loads(os.environ['SPECTER_APP']) ==", app=None)
    one.process.wait(5)
    one = run(f"import json, os\nprint(json.loads(os.environ['SPECTER_APP']) == {app!r}, os.environ['SPECTER_UPDATE_PICTURES'])\n",
              app=app, update_pictures=True)
    one.end()
    assert one.output() == "True 1\n"


def test_a_function_is_called_alone(run):
    one = run("def before_suite():\n    print('ready')\n\ndef after_suite():\n    raise ValueError('x')\n", call="before_suite")
    assert one.end()["outcome"] == "passed" and one.output() == "ready\n"
    end = run("def after_suite():\n    raise ValueError('x')\n", call="after_suite").end()
    assert (end["outcome"], end["message"], end["line"]) == ("error", "after_suite failed: ValueError: x", 2)
    assert run("x = 1\n", call="before_suite").end()["outcome"] == "passed"


def test_new_fields_of_an_entry_reach_the_other_side(run):
    one = run("""
        from specter.scripts import report
        class Entry(report.Entry):
            pass
        def main(m):
            entry = Entry("fail", "differs", image=b"actual")
            entry.case, entry.expected, entry.difference, entry.picture_name = "Alice", b"expected", b"difference", "form"
            report.current().sink(entry)
        """)
    one.end()
    entry = one.of("entry")[0]
    assert (entry["case"], entry["picture_name"]) == ("Alice", "form")
    assert (entry["image"], entry["expected"], entry["difference"]) == (b"actual", b"expected", b"difference")


def test_by_hand(server, tmp_path):
    (tmp_path / "hooks.py").write_text(HOOKS)
    test = tmp_path / "test_a.py"
    test.write_text(ALL.format("m.verify(False, 'no')") + FOOTER)
    env = {**os.environ, "SPECTER_SERVER_PORT": str(server.port)}

    def by_hand():
        return subprocess.run([sys.executable, str(test)], env=env, capture_output=True, text=True, timeout=30)

    done = by_hand()
    assert done.returncode == 1 and [line.split()[-1] for line in done.stdout.splitlines() if line.startswith("LOG")] == [
        "before_test", "setup", "main", "teardown", "after_test"]
    test.write_text("def main(m):\n    raise ValueError('first')\ndef teardown(m):\n    raise ValueError('second')\n" + FOOTER)
    done = by_hand()
    assert done.returncode == 1 and "ValueError: first" in done.stderr and "ValueError: second" in done.stdout


def test_a_test_can_skip_itself(suite_run):
    one = suite_run(ALL.format("m.skip('no printer')\n    m.verify(False)"), HOOKS)
    end = one.end()
    assert (end["outcome"], end["message"]) == ("skipped", "no printer")
    assert one.entries() == ["before_test", "setup", "main", "Skipped: no printer", "teardown", "after_test"]
    failed = suite_run("def main(m):\n    m.failed('x')\n    with m.case('a'):\n        m.skip()\n").end()
    assert failed["outcome"] == "failed", "what went wrong before counts"


@pytest.mark.parametrize("head, why", [("async def main(m):\n    ", "is async"), ("def main(m):\n    yield\n    ", "has a yield")])
def test_a_main_of_which_nothing_would_run_is_an_error(run, head, why):
    end = run(head + "m.failed('never told')\n").end()
    assert end["outcome"] == "error" and why in end["message"] and end["line"] == 1


def test_an_error_in_a_thread_of_the_test(run):
    one = run("import threading\ndef check():\n    raise ValueError('in there')\n\ndef main(m):\n    m.verify(True)\n"
              "    thread = threading.Thread(target=check)\n    thread.start()\n    thread.join()\n")
    end = one.end()
    assert (end["outcome"], end["message"], end["line"]) == ("error", "A thread failed: ValueError: in there", 3)
    assert one.entries("error") == ["A thread failed: ValueError: in there"]


def test_an_error_that_cannot_say_what_it_is(suite_run):
    one = suite_run("class Odd(Exception):\n    def __str__(self):\n        raise RuntimeError\n\n"
                    "def main(m):\n    with m.case('a'):\n        raise Odd\n    m.log('next')\n    raise Odd\n\ndef teardown(m):\n    m.log('away')\n")
    assert one.end()["message"] == "Odd" and one.entries()[-3:] == ["next", "Odd", "away"]
