"""An application that Specter started: what belongs to it, and how it ends."""
import json
import os
import sys
import time
from pathlib import Path

import psutil
import pytest

from specter.client import AttachException, Program, StartedApplication, split_arguments
from specter_fake.testing import wait_for

QUITTING = str(Path(__file__).with_name("quitting_app.py"))


def no_injection(pid, library):
    pass


def running(pid):
    return psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE


# Of this run alone: the tests of another working copy may start theirs at the same moment.
CHILD = f"child{os.getpid()}"

@pytest.fixture
def start():
    started = []

    def begin(*args, path=sys.executable, **options):
        started.append(StartedApplication.start(path, list(args), library=None, inject=no_injection, **options))
        return started[-1]

    yield begin
    for app in started:
        app.kill()


@pytest.fixture
def launcher(tmp_path):
    """A program that starts the application and stays, as a supervisor or a shell does. `launcher(*command)`: its file."""
    child = tmp_path / CHILD
    child.symlink_to(os.path.realpath(sys.executable))  # a name of its own, to be found by
    path = os.pathsep.join(p for p in sys.path if p)

    def make(*command, then="time.sleep(120)"):
        file = tmp_path / "launcher.py"
        file.write_text(f"import os, subprocess, sys, time\nos.environ['PYTHONPATH'] = {path!r}\n"
                        f"child = subprocess.Popen({[str(child), *command]!r})\n{then}\n")
        return str(file)

    return make


def test_it_runs_where_and_with_what_was_asked_for(tmp_path, monkeypatch):
    monkeypatch.setenv("MINE", "mine")
    program = Program(sys.executable, "-m specter_fake", folder=str(tmp_path), environment={"THEIRS": "a:${MINE}", "NONE": "[${NO_SUCH}]"})
    app = StartedApplication.of(program, library=None, inject=no_injection)
    try:
        process = psutil.Process(app.pid)
        assert process.cwd() == os.path.realpath(tmp_path)
        assert {name: process.environ().get(name) for name in ("MINE", "THEIRS", "NONE")} == {"MINE": "mine", "THEIRS": "a:mine", "NONE": "[]"}
    finally:
        app.close()
    with pytest.raises(AttachException, match="there is no such folder"):
        StartedApplication.of(Program(sys.executable, folder=str(tmp_path / "gone")), library=None, inject=no_injection)
    with pytest.raises(AttachException, match="'A=B' cannot be the name"):
        StartedApplication.of(Program(sys.executable, environment={"A=B": ""}), library=None, inject=no_injection)


def test_its_number_is_free_when_it_was_ended(tmp_path):
    """With many threads it counts as ended a moment before the system gives the number back."""
    file = tmp_path / "busy.py"
    file.write_text("import runpy, threading, time\nkeep = bytearray(50_000_000)\n"
                    "for _ in range(60):\n    threading.Thread(target=time.sleep, args=(120,), daemon=True).start()\n"
                    "runpy.run_module('specter_fake', run_name='__main__')\n")
    for _ in range(3):
        app = StartedApplication.start(sys.executable, [str(file)], library=None, inject=no_injection)
        app.kill()
        assert not psutil.pid_exists(app.pid) and app.exit_reason()


def test_an_application_is_started_connected_and_ended(start):
    app = start("-m", "specter_fake")
    assert app.alive() and app.exit_reason() == "" and app.client.is_connected() and app.port
    assert psutil.Process(app.pid).is_running() and app.name.startswith("python")
    assert app.close() == ""  # this server cannot be asked to quit: that is not the application's fault
    assert not app.alive() and not running(app.pid) and app.close() == ""


def test_arguments_may_be_one_text(start):
    app = StartedApplication.start(sys.executable, "-m specter_fake --objects 3", library=None, inject=no_injection)
    assert len(app.client.object_stub.Find(__import__("specter.proto.specter_pb2", fromlist=["x"]).ObjectSearchQuery(
        query='{"path": "manyObjects/extra"}')).ids) == 3
    app.kill()
    assert not running(app.pid)


@pytest.mark.skipif(os.name == "nt", reason="links")
def test_the_launcher_ends_with_the_application(start, launcher):
    app = start(launcher("-m", "specter_fake"), subprocess=CHILD)
    assert app.launcher_pid != app.pid and running(app.launcher_pid)
    assert app.name == CHILD
    assert app.close() == ""
    assert not running(app.pid) and not running(app.launcher_pid)


@pytest.mark.skipif(os.name == "nt", reason="links")
def test_a_launcher_that_has_gone_leaves_its_application_to_specter(start, launcher):
    app = start(launcher("-m", "specter_fake", then=""), subprocess=CHILD)
    wait_for(lambda: not running(app.launcher_pid))
    assert app.alive()
    app.close()
    assert not running(app.pid)


def test_an_application_that_ends_when_it_is_asked(start, tmp_path):
    app = start(QUITTING, "ends", output=tmp_path / "out.txt")
    began = time.monotonic()
    assert app.close() == "" and time.monotonic() - began < 3
    assert "asked to quit" in (tmp_path / "out.txt").read_text()


def test_an_application_that_is_gone_before_it_answers(start):
    assert start(QUITTING, "dies before it answers").close() == ""


@pytest.mark.skipif(os.name == "nt", reason="links")
def test_an_application_with_a_launcher_is_asked_too(start, launcher, tmp_path):
    app = start(launcher(QUITTING, "ends"), subprocess=CHILD, output=tmp_path / "out.txt")
    assert app.close() == "" and "asked to quit" in (tmp_path / "out.txt").read_text()
    assert not running(app.launcher_pid)


@pytest.mark.skipif(os.name == "nt", reason="signals")
def test_a_crash_while_it_closes_is_told(start):
    app = start(QUITTING, "crashes")
    assert "terminated by SIGSEGV" in (told := app.close()) and "while it was closing" in told


def test_an_exit_code_while_it_closes_is_told(start):
    assert "exit code 3" in start(QUITTING, "fails").close()


@pytest.mark.parametrize("behaviour", ["stays", "hangs"])
def test_closing_takes_no_longer_than_its_grace_time(start, behaviour):
    app = start(QUITTING, behaviour)
    began = time.monotonic()
    told = app.close(grace_s=0.5)
    assert time.monotonic() - began < 1.5 and "0.5 seconds" in told and not running(app.pid)


def test_how_long_it_has_to_quit_is_said_when_it_starts(start):
    assert "still ran after 0.3 seconds" in start(QUITTING, "stays", close_timeout=0.3).close()


WITH_HELPER = """
import runpy, subprocess, sys
helper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session={apart})
print(helper.pid, flush=True)
sys.argv = ["fake"]
runpy.run_module("specter_fake", run_name="__main__")
"""


@pytest.mark.parametrize(("for_tests", "apart", "stays"), [(True, False, False), (False, False, True), (True, True, True)])
def test_what_the_application_has_started_ends_with_it_when_it_is_for_tests(start, tmp_path, for_tests, apart, stays):
    if os.name == "nt" and apart:
        pytest.skip("there are no sessions")
    app = start("-c", WITH_HELPER.format(apart=apart), output=tmp_path / "out.txt", for_tests=for_tests)
    helper = psutil.Process(int((tmp_path / "out.txt").read_text().split()[0]))
    try:
        assert app.close() == "" and not running(app.pid)
        if stays:
            time.sleep(0.2)
            assert running(helper.pid)
        else:
            wait_for(lambda: not running(helper.pid))
    finally:
        helper.kill() if running(helper.pid) else None


def test_a_job_of_windows_has_the_size_the_system_expects():
    import ctypes

    from specter.client.windows_job import _Limits
    assert ctypes.sizeof(_Limits) == (144 if ctypes.sizeof(ctypes.c_void_p) == 8 else 112)


def test_killing_does_not_wait_for_a_close_that_waits(start):
    import threading
    app = start(QUITTING, "stays")
    said = []
    closing = threading.Thread(target=lambda: said.append(app.close(grace_s=30)))
    closing.start()
    time.sleep(0.2)
    app.kill()
    closing.join(5)
    assert not closing.is_alive() and said == [""]


def test_an_application_that_ended_by_itself(start):
    app = start("-m", "specter_fake", "--crash-after", "0.8")
    wait_for(lambda: not app.alive())
    if os.name != "nt":
        assert "SIGKILL" in app.exit_reason() and "SIGKILL" in app.close() and not app.crashed()


@pytest.mark.skipif(os.name == "nt", reason="signals")
def test_what_is_a_crash(start):
    import signal
    app = start("-m", "specter_fake")
    assert not app.crashed()
    os.kill(app.pid, signal.SIGSEGV)
    wait_for(lambda: not app.alive())
    assert app.crashed()


def test_its_output_is_kept_when_asked(start, tmp_path):
    app = start(QUITTING, "ends", "héllo", output=tmp_path / "out.txt", env={"PYTHONUTF8": "1"})
    wait_for(lambda: "to stderr" in (tmp_path / "out.txt").read_text(encoding="utf-8"))
    assert "ready héllo" in (tmp_path / "out.txt").read_text(encoding="utf-8") and app.output == tmp_path / "out.txt"
    assert start("-m", "specter_fake", output=tmp_path / "no" / "such" / "folder.txt").output is None


def test_what_does_not_start(tmp_path, launcher):
    with pytest.raises(AttachException, match="could not be started"):
        StartedApplication.start("/no/such/app", [], library=None, inject=no_injection)
    with pytest.raises(AttachException, match="exit code 4"):
        StartedApplication.start(sys.executable, ["-m", "specter_fake", "--exit", "4"], library=None, inject=no_injection)
    with pytest.raises(AttachException, match="cannot listen on 203.0.113.1"):
        StartedApplication.start(sys.executable, [], library=None, host="203.0.113.1", inject=no_injection)
    with pytest.raises(AttachException, match="library is not set"):
        StartedApplication.start(sys.executable, [], library=None)
    with pytest.raises(AttachException, match="arguments cannot be read"):
        StartedApplication.start(sys.executable, '"open', library=None, inject=no_injection)


def test_whoever_waits_for_it_can_give_up(tmp_path):
    pids = []

    def refuse(pid):
        pids.append(pid)
        raise AttachException("The run was stopped.")

    with pytest.raises(AttachException, match="was stopped"):
        StartedApplication.start(sys.executable, ["-m", "specter_fake"], library=None, inject=no_injection, on_started=refuse)
    wait_for(lambda: not running(pids[0]))


def test_the_environment_can_be_added_to(start, tmp_path):
    out = tmp_path / "env.txt"
    program = tmp_path / "show.py"
    program.write_text("import json, os\nprint(json.dumps(dict(os.environ)), flush=True)\n"
                       "from specter_fake.__main__ import main\nmain([])\n")
    start(str(program), env={"MY_SETTING": "1"}, output=out)
    assert json.loads(out.read_text().splitlines()[0])["MY_SETTING"] == "1"


def test_arguments():
    assert split_arguments('--name "Ann Lee" -v', windows=False) == ["--name", "Ann Lee", "-v"]


@pytest.mark.skipif(sys.platform != "linux", reason="other systems do not tell")
def test_a_crash_under_a_launcher_that_does_not_look_is_seen(start, launcher):
    import signal
    app = start(launcher("-m", "specter_fake"), subprocess=CHILD)
    os.kill(app.pid, signal.SIGSEGV)
    wait_for(lambda: not app.alive())
    assert app.crashed() and "SIGSEGV" in app.exit_reason()


@pytest.mark.skipif(sys.platform != "linux", reason="other systems do not tell")
def test_a_crash_is_one_also_while_the_system_writes_it_down(start):
    import signal
    app = start(QUITTING, "stays")
    os.kill(app.pid, signal.SIGSEGV)
    told = app.close()
    assert "SIGSEGV" in told and "while it was closing" not in told
