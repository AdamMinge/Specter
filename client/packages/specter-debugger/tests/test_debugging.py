"""Breakpoints that move and have conditions, the first line of a test, and looking at values."""
import pytest
from helpers import Run

from specter_debugger.breakpoints import lines_with_code, moved, placed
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


TEST = """\
import time
from specter import run


def setup(m):
    m.log('setup')


def main(m):
    m.log('main')
    m.log('second')


def teardown(m):
    m.log('teardown')


run(main)
"""


@pytest.mark.parametrize("source", [TEST, TEST.replace("run(main)\n", "")])
def test_stepping_begins_at_the_first_line_of_the_test(run, source):
    one = run(source, stop_on_entry=True)
    assert one.paused() == ("step", "<test>", 6)
    one.process.control("next")
    assert one.paused(2) == ("step", "<test>", 10)
    one.process.control("next")
    assert one.paused(3) == ("step", "<test>", 11)
    one.process.control("next")
    assert one.paused(4) == ("step", "<test>", 15)
    one.process.control("resume")
    assert one.end()["outcome"] == "passed"


def test_stepping_into_a_test_without_setup(run):
    one = run("import time\n\ndef main(m):\n    '''What it does.'''\n    x = 1\n    m.log(x)\n", stop_on_entry=True)
    assert one.paused()[2] == 5
    one = run("from specter import run\ndef main(m):\n    pass\ndef other(m):\n    m.log(1)\nrun(other)\n", stop_on_entry=True)
    assert one.paused()[2] == 5


# ---- where breakpoints are ---------------------------------------------------------------------


def test_lines_with_code():
    text = "# a\nimport os\n\ndef f(a,\n      b):\n    '''doc'''\n    # b\n    return a\n\nclass C:\n    x = [\n        1,\n    ]\n"
    assert {2, 4, 8, 10, 11} <= set(lines_with_code(text, "x")) and not {1, 3, 6, 7, 9} & set(lines_with_code(text, "x"))
    assert lines_with_code("def (", "x") == []
    assert [placed(line, [2, 4, 8]) for line in (1, 2, 3, 5, 9)] == [2, 2, 4, 8, 0]


def test_lines_of_an_edited_text():
    old = ["a", "b", "c", "d", "e"]
    assert [moved(line, old, ["new", *old]) for line in (1, 5)] == [2, 6]
    assert [moved(line, ["a", "c", "d!", "e"], old) for line in (1, 2, 3, 4)] == [1, 3, 4, 5]
    assert moved(2, ["a", "new", "b"], ["a", "b"]) == 2


def test_a_breakpoint_moves_to_the_next_line_with_code_and_tells(run):
    one = run("a = 1\n\n# a word\nb = 2\nprint(b)\n\n# the end\n", breakpoints={"<test>": [2, 5, 7]})
    assert one.paused()[2] == 4
    assert one.of("breakpoints") == [{"file": "<test>", "breakpoints": [
        {"asked": 2, "line": 4, "running": 4, "condition": "", "error": ""},
        {"asked": 5, "line": 5, "running": 5, "condition": "", "error": ""},
        {"asked": 7, "line": 0, "running": 0, "condition": "", "error": ""}]}]
    one.process.control("resume")
    assert one.paused(2)[2] == 5


def test_breakpoints_of_an_edited_file_stay_at_their_code(run, tmp_path):
    running = "one = 1\ntwo = 2\nthree = 3\nfour = 4\nfive = 5\nprint(five)\n"
    one = run(running, breakpoints={"<test>": [1, 5]})
    assert one.paused()[2] == 1
    edited = "one = 1\nfour = 4\nfive = 5\nnew = 6\nprint(five)\n"  # two lines are gone, one is new
    one.process.set_breakpoints("<test>", [3, 4], text=edited)
    wait_for(lambda: len(one.of("breakpoints")) == 2)
    assert [(b["asked"], b["line"], b["running"]) for b in one.of("breakpoints")[1]["breakpoints"]] == [(3, 3, 5), (4, 5, 6)]
    one.process.control("resume")
    assert one.paused(2)[2] == 5
    one.process.control("resume")
    assert one.paused(3)[2] == 6


def test_a_helper_that_was_changed_while_it_runs(run, tmp_path):
    helper = tmp_path / "helper.py"
    helper.write_text("def f():\n    a = 1\n    return a\n")
    one = run("import helper\nx = 1\nhelper.f()\n", paths=[str(tmp_path)], breakpoints={"<test>": [2]})
    one.paused()
    text = "# new\n# new\n" + helper.read_text()
    helper.write_text(text)
    one.process.set_breakpoints(str(helper), [5], text=text)
    one.process.control("resume")
    assert one.paused(2) == ("breakpoint", str(helper), 3)


# ---- conditions ------------------------------------------------------------------------------------


def test_a_condition(run):
    one = run("for i in range(5):\n    x = i * 2\nprint('end')\n", breakpoints={"<test>": [{"line": 2, "condition": "i == 3"}]})
    assert one.paused()[2] == 2 and one.evaluate("i") == (True, "3", "int") and one.of("paused")[0]["message"] == ""
    one.process.control("resume")
    one.end()
    assert len(one.of("paused")) == 1


@pytest.mark.parametrize(("condition", "words"), [("nobody > 3", "NameError"), ("i = 3", "not an expression")])
def test_an_error_in_a_condition_stops_there_and_says_so(run, condition, words):
    one = run("for i in range(2):\n    x = i\n", breakpoints={"<test>": [{"line": 2, "condition": condition}]})
    assert one.paused() == ("breakpoint", "<test>", 2)
    message = one.of("paused")[0]["message"]
    assert condition in message and words in message
    assert bool(one.of("breakpoints")[0]["breakpoints"][0]["error"]) == (words == "not an expression")


def test_a_condition_that_asks_the_application_is_no_check(run):
    one = run("def main(m):\n    a = 1\n    m.log(a)\n",
              breakpoints={"<test>": [{"line": 3, "condition": "m.checkExists('{\"type\": \"Nope\"}', 0)"}]})
    end = one.end()
    assert (end["outcome"], end["checks"]) == ("passed", 0) and one.of("paused") == [] and one.entries() == ["1"]


def test_stepping_over_a_line_with_a_condition_that_does_not_hold(run):
    one = run("a = 1\nb = 2\nc = 3\n", stop_on_entry=True, breakpoints={"<test>": [{"line": 2, "condition": "a == 5"}]})
    one.paused()
    one.process.control("next")
    assert one.paused(2) == ("step", "<test>", 2)


# ---- looking at values ------------------------------------------------------------------------------------


def test_evaluating_while_paused(run):
    one = run("""
        LIMIT = 10
        def f(n):
            here = [n, n + 1]
            return here
        outer = 'o'
        f(1)
        print('end')
        """, breakpoints={"<test>": [5]})
    one.paused()
    assert one.evaluate("here") == (True, "[1, 2]", "list")
    assert one.evaluate("[x + n + LIMIT for x in here if x > n]") == (True, "[13]", "list")
    assert one.evaluate("outer", frame=1) == (True, "'o'", "str") and one.evaluate("n", frame=1)[0] is False
    assert one.evaluate("nobody") == (False, "NameError: name 'nobody' is not defined", "NameError")
    assert one.evaluate("__import__('sys').exit(3)") == (False, "SystemExit: 3", "SystemExit"), "asked, and not meant for the test"
    assert one.evaluate("a b")[0] is False and one.evaluate("n", frame=9)[0] is False
    assert one.evaluate("{'b': 1, 'a': {}}") == (True, "{'b': 1, 'a': {}}", "dict")  # in its own order
    assert one.evaluate("dict.fromkeys(range(501))")[1].endswith("499: None, ...}")
    assert len(one.evaluate("'x' * 5000")[1]) == 5002
    one.evaluate("'a\\n\\'b\\''")
    assert [e["plain"] for e in one.of("evaluated")][-4:] == [None, None, "x" * 5000, "a\n'b'"]
    one.process.control("resume")
    assert one.end()["outcome"] == "passed" and one.output() == "end\n"


def test_evaluating_asks_the_application_and_changes_nothing_in_the_result(run):
    one = run("def main(m):\n    a = 1\n    m.verify(a)\n", breakpoints={"<test>": [3]}, trace=True)
    one.paused()
    assert one.evaluate("m.exists('{\"type\": \"QMainWindow\"}')") == (True, "True", "bool")
    assert one.evaluate("m.checkExists('{\"type\": \"Nope\"}', 0)") == (True, "False", "bool")
    one.process.control("resume")
    end = one.end()
    assert (end["outcome"], end["checks"]) == ("passed", 1) and one.entries("fail") == []


def test_evaluating_while_it_runs_is_refused(run):
    one = run("import time\nprint('there', flush=True)\ntime.sleep(30)\n")
    wait_for(lambda: one.output())
    assert one.evaluate("1") == (False, "The script is not paused.", "")


def test_an_evaluation_that_hangs_can_be_stopped(run):
    one = run("import time\na = 1\n", breakpoints={"<test>": [2]})
    one.paused()
    one.process.evaluate("time.sleep(60)")
    one.process.control("stop")
    assert one.end(5)["outcome"] == "stopped"


def test_the_line_where_a_script_stays_is_told(run):
    """Also when it got there right after other lines: a step that waits long is the one to be shown."""
    one = run("a = 1\nb = 2\nimport time\nc = 3\ntime.sleep(60)\n")
    wait_for(lambda: one.of("line") and one.of("line")[-1]["line"] == 5)
    assert one.of("line")[0]["line"] == 1 and len(one.of("line")) < 5


def test_no_line_is_told_while_a_script_is_paused(run):
    one = run("a = 1\nb = 2\nc = 3\n", breakpoints={"<test>": [3]})
    assert one.paused()[2] == 3
    said = len(one.events)
    with pytest.raises(AssertionError):
        wait_for(lambda: len(one.events) > said, timeout=0.3)
