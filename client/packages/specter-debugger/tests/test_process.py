"""One script in its own process: output, breakpoints, steps, variables, stopping, crashes."""
import json
import os
import textwrap
import time

import pytest

from specter_debugger import Job, ScriptProcess
from specter_fake import FakeServer
from specter_fake.testing import wait_for

NAMES = {"names": {"file": "<names>", "source": "X = 'hello'\n\n\ndef twice(n):\n    result = n * 2\n    return result\n"}}


class Run:
    def __init__(self, source, **options):
        self.events = []
        self.process = ScriptProcess(Job("<test>", textwrap.dedent(source), **options),
                                     lambda event, data: self.events.append((event, data)))

    def of(self, event):
        return [data for name, data in self.events if name == event]

    def output(self, stream="stdout"):
        return "".join(o["text"] for o in self.of("output") if o["stream"] == stream)

    def end(self, timeout=15):
        finished = self.process.wait(timeout)
        assert finished is not None, "it still runs"
        assert self.events[-1][0] == "finished"
        return finished

    def paused(self, count=1):
        wait_for(lambda: len(self.of("paused")) >= count or not self.process.running)
        assert len(self.of("paused")) == count, self.events
        stop = self.of("paused")[-1]
        return stop["reason"], stop["stack"][0]["file"], stop["stack"][0]["line"]

    def variables(self, frame=0):
        return {v["name"]: v["value"] for v in self.of("paused")[-1]["stack"][frame]["variables"]}


@pytest.fixture
def run():
    runs = []

    def start(source, **options):
        runs.append(Run(source, **options))
        return runs[-1]

    yield start
    for one in runs:
        one.process.stop(0)
        one.process.wait(5)


def test_output_and_given_modules(run):
    one = run("import names, sys\nprint('a', end=''); print('é')\nprint(names.X)\nprint('bad', file=sys.stderr)\nprint('no newline', end='')",
              modules=NAMES)
    assert one.end() == {"outcome": "passed", "message": "", "file": "", "line": 0, "checks": 0, "notes": ["Nothing was checked"]}
    assert one.output() == "aé\nhello\nno newline" and one.output("stderr") == "bad\n"
    assert [e for e, _ in one.events][0] == "started"


def test_an_exception_is_told_with_the_line_of_the_script(run):
    one = run("import json\n\ndef go():\n    json.loads('{')\n\ngo()\n")
    end = one.end()
    assert (end["outcome"], end["file"], end["line"]) == ("error", "<test>", 4) and end["message"].startswith("JSONDecodeError")
    entry = one.of("entry")[0]
    assert entry["kind"] == "error" and "json.loads('{')" in entry["detail"] and "tracer.py" not in entry["detail"]


def test_a_script_that_is_not_python(run):
    end = run("x = 1\nif x\n").end()
    assert (end["outcome"], end["line"]) == ("error", 2) and end["message"].startswith("SyntaxError")


@pytest.mark.parametrize(("source", "outcome"), [
    ("raise SystemExit(0)", "passed"), ("raise SystemExit", "passed"), ("raise SystemExit(3)", "error"), ("raise SystemExit('no app')", "error")])
def test_exit_codes(run, source, outcome):
    assert run(source).end()["outcome"] == outcome


def test_failed_checks_make_the_script_fail(run):
    with_server = FakeServer()
    port = with_server.start()
    source = """
        from specter import run

        def main(m):
            m.compare(1, 1)
            m.compare(1, 2)
            m.screenshot("The form", '{"type":"QMainWindow"}')
            m.log("the end")

        if __name__ == "__main__":
            run(main)
    """
    one = run(source, port=port)
    end = one.end()
    assert (end["outcome"], end["message"]) == ("failed", "1 check failed")
    entries = one.of("entry")
    assert [(e["kind"], e["line"]) for e in entries] == [("pass", 5), ("fail", 6), ("screenshot", 7), ("log", 8)]
    assert entries[1]["image"][:4] == b"\x89PNG"
    with_server.stop()


def test_breakpoint_steps_and_variables(run):
    one = run("""\
        import names
        class Odd:
            def __repr__(self):
                raise ValueError("no")
        odd = Odd()
        total = 1
        total = names.twice(total)
        print(total)
        print('end')
        """, modules=NAMES, breakpoints={"<test>": [7]})
    assert one.paused() == ("breakpoint", "<test>", 7)
    assert one.variables()["total"] == "1" and one.variables()["odd"].startswith("<Odd")
    one.process.control("step")
    assert one.paused(2) == ("step", "<names>", 5)
    one.process.control("next")
    assert one.paused(3) == ("step", "<names>", 6)
    assert one.variables() == {"n": "1", "result": "2"}
    assert [f["function"] for f in one.of("paused")[-1]["stack"]] == ["twice", "<module>"]
    one.process.control("finish")
    assert one.paused(4) == ("step", "<test>", 8)
    one.process.set_breakpoints("<test>", [9])
    one.process.control("next")
    assert one.paused(5)[2] == 9
    one.process.control("resume")
    assert one.end()["outcome"] == "passed" and one.output() == "2\nend\n"


def test_stepping_over_a_call_stays_in_the_caller(run):
    one = run("import names\nx = names.twice(2)\ny = x\n", modules=NAMES, stop_on_entry=True)
    assert one.paused()[2] == 1
    one.process.control("next")
    assert one.paused(2)[2] == 2
    one.process.control("next")
    assert one.paused(3)[1:] == ("<test>", 3)


def test_pause_in_a_loop_and_while_waiting_for_an_object(run):
    one = run("import time\nn = 0\nwhile True:\n    n += 1\n    time.sleep(0.01)\n")
    wait_for(lambda: one.of("line"))
    one.process.control("pause")
    assert one.paused()[0] == "pause"
    one.process.control("resume")
    wait_for(lambda: one.of("resumed"))
    one.process.control("pause")
    assert one.paused(2)[0] == "pause"

    server = FakeServer()
    waiting = run("from specter import run\ndef main(m):\n    m.waitForObject('{\"type\":\"Nothing\"}', 60)\nrun(main)\n", port=server.start())
    wait_for(lambda: [line for line in waiting.of("line") if line["line"] == 3] or len(waiting.events) > 1)
    time.sleep(0.3)
    waiting.process.control("pause")
    assert waiting.paused() == ("pause", "<test>", 3)
    started = time.monotonic()
    waiting.process.control("stop")
    assert waiting.end()["outcome"] == "stopped" and time.monotonic() - started < 1.5
    server.stop()


@pytest.mark.parametrize("source", [
    "import time\nprint('go')\ntime.sleep(60)",
    "print('go')\nwhile True: pass",
    "print('go')\nwhile True:\n    try:\n        1\n    except BaseException:\n        pass",
    "import threading\nthreading.Thread(target=lambda: __import__('time').sleep(60)).start()\nprint('go')\nthreading.Event().wait()",
])
def test_stop_always_ends_the_script(run, source):
    one = run(source)
    wait_for(lambda: one.output())
    started = time.monotonic()
    one.process.control("stop")
    assert one.end()["outcome"] == "stopped" and time.monotonic() - started < 3


def test_a_crash_of_the_process_is_an_error_with_its_output(run):
    one = run("import os, time\nos.write(1, b'from C\\n')\nos.write(2, b'boom\\n')\ntime.sleep(0.1)\nos._exit(7)\n")
    assert "exit code 7" in one.end()["message"]
    assert one.output("stderr") == "from C\nboom\n"


def test_input_ends_at_once_and_threads_do_not_keep_it_alive(run):
    one = run("import sys, threading, time\nprint(repr(sys.stdin.read()))\nthreading.Thread(target=time.sleep, args=(60,)).start()\n")
    assert one.end()["outcome"] == "passed" and one.output() == "''\n"


def test_files_of_the_folder_are_importable_steppable_and_left_clean(run, tmp_path):
    (tmp_path / "helper.py").write_text("def f():\n    return 5\n")
    one = run("import helper\nprint(helper.f())\n", paths=[str(tmp_path)], breakpoints={str(tmp_path / "helper.py"): [2]})
    assert one.paused() == ("breakpoint", str(tmp_path / "helper.py"), 2)
    one.process.control("resume")
    assert one.end()["outcome"] == "passed"
    assert os.listdir(tmp_path) == ["helper.py"]


def test_a_program_the_script_leaves_behind_does_not_hold_it(run):
    one = run("""
        import subprocess, sys
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        print(child.pid)
        """)
    finished = one.end(timeout=10)
    os.kill(int(one.output()), 9)
    assert finished["outcome"] == "passed"


def test_halves_of_characters_are_replaced(run):
    one = run("print('a\\ud800b')\nraise ValueError('\\udcff')")
    finished = one.end()
    assert one.output() == "a\ufffdb\n" and finished["message"] == "ValueError: \ufffd"
    json.dumps(one.events[-1][1], ensure_ascii=False).encode("utf-8")


def test_a_lost_connection_is_said_in_words(run):
    server = FakeServer()
    port = server.start()
    one = run("""
        import time
        from specter import Client, ScriptModule
        c = Client()
        c.connect_to_host("127.0.0.1", 1)
        assert c.wait_for_connected(5)
        m = ScriptModule(c)
        print("there", flush=True)
        while True:
            m.exists("{}")
            time.sleep(0.02)
        """, port=port)
    wait_for(lambda: one.output())
    server.stop()
    assert one.end()["message"] == "The connection to the application was lost."


@pytest.mark.skipif(os.name == "nt", reason="process groups")
def test_ctrl_c_of_the_terminal_is_not_for_the_script(run):
    one = run("import time\nprint('there', flush=True)\ntime.sleep(30)")
    wait_for(lambda: one.output())
    assert os.getpgid(one.process._process.pid) != os.getpgid(0)


def test_what_expects_a_real_stdout(run):
    one = run("""
        import subprocess, sys
        subprocess.run([sys.executable, "-c", "print('from a program')"], stdout=sys.stdout, check=True)
        sys.stdout.buffer.write("bytes é\\n".encode())
        sys.stderr.buffer.write(b"more\\n")
        """)
    assert one.end()["outcome"] == "passed", one.events
    assert one.output() == "bytes é\n" and "from a program" in one.output("stderr") and "more" in one.output("stderr")
