"""A script that starts applications of its own, and ends them."""
import json
import os
import subprocess
import sys

import psutil
import pytest

from specter import Client, ClientException, ReplayError, ScriptModule
from specter.client import ConnectionLost, choose_port
from specter.scripts import report
from specter.scripts.applications import end_started_applications
from specter_fake.testing import wait_for

NAME = '{"properties":{"objectName":"nameEdit"}}'


@pytest.fixture
def app(monkeypatch):
    """What the runner tells the script's process about the suite's application."""
    def tell(*args, path=sys.executable, **more):
        monkeypatch.setenv("SPECTER_APP", json.dumps({"path": path, "args": ["-m", "specter_fake", *args], "subprocess": "",
                                                      "library": "", "host": "127.0.0.1", "fake": True, **more}))
    tell()
    yield tell
    end_started_applications()


def test_a_second_application_beside_the_first(m, server, app, entries):
    m.timeout = 7
    other = m.startApplication()
    assert isinstance(other, ScriptModule) and other.timeout == 7
    other.setText(NAME, "Bob")
    assert other.checkProperty(NAME, "text", "Bob") and m.checkProperty(NAME, "text", "")
    assert entries[0].kind == "step" and entries[0].text.startswith("startApplication ")
    pid = other._client.info().pid
    assert pid != os.getpid() and psutil.pid_exists(pid)
    assert other.close() == ""
    wait_for(lambda: not psutil.pid_exists(pid))
    assert report.current().camera == m._failure_picture
    with pytest.raises(ConnectionLost):
        other.exists(NAME)
    assert other.close() == "" and m.exists(NAME)


def test_another_application_with_its_own_arguments(m, app, tmp_path):
    app(path="/nowhere")
    other = m.startApplication(sys.executable, ["-m", "specter_fake", "--objects", "3"])
    assert other.exists('{"properties":{"objectName":"extra2"}}')
    other.close()
    other = m.startApplication(sys.executable, "-m specter_fake --old")
    assert other.exists(NAME) and other.close() == ""  # an old server cannot be asked to end, and is ended


def test_what_does_not_start_says_why(m, app, monkeypatch):
    with pytest.raises(ReplayError, match="startApplication failed: .*there is no such folder"):
        m.startApplication(sys.executable, "-m specter_fake", folder="nowhere")
    with pytest.raises(ReplayError, match="startApplication failed: .*nowhere.* could not be started"):
        m.startApplication("/nowhere")
    app(fake=False)
    with pytest.raises(ReplayError, match="startApplication failed: The Specter server library is not set"):
        m.startApplication()
    monkeypatch.delenv("SPECTER_APP")
    with pytest.raises(ReplayError, match="which application"):
        m.startApplication()


def test_an_unclean_end_is_told(m, app, entries):
    app("--on-quit", "crash")
    reason = m.startApplication().close()
    assert "while it was closing" in reason and entries[-1].kind == "log" and reason in entries[-1].detail


def test_what_was_started_ends_with_the_script(m, app):
    pids = [m.startApplication()._client.info().pid for _ in range(2)]
    assert end_started_applications() == [] and not any(map(psutil.pid_exists, pids))
    assert end_started_applications() == []


def test_it_ends_when_the_connection_of_the_test_is_closed(m, app):
    """That is what every runner does at the end; a process that then ends at once runs nothing of `atexit`."""
    first = m.startApplication()
    second = first.startApplication()
    pids = [one._client.info().pid for one in (first, second)]
    m._client.close()
    assert not any(map(psutil.pid_exists, pids)) and end_started_applications() == []


def test_also_after_a_script_started_by_hand(server, app, tmp_path, monkeypatch):
    (tmp_path / "test_x.py").write_text(
        "from specter import run\n\n\ndef main(m):\n    print('pid', m.startApplication()._client.info().pid)\n    1 / 0\n\n\nrun(main)\n")
    monkeypatch.setenv("SPECTER_SERVER_PORT", str(server.port))
    done = subprocess.run([sys.executable, "test_x.py"], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    pid = int(done.stdout.split("pid ")[1].split()[0])
    assert done.returncode == 1 and "ZeroDivisionError" in done.stderr
    wait_for(lambda: not psutil.pid_exists(pid))


@pytest.mark.parametrize(("on_quit", "said"), [("end", ""), ("stay", "still runs after 0.5 seconds")])
def test_closing_the_application_under_test(entries, on_quit, said):
    port = choose_port("127.0.0.1", 0)
    process = subprocess.Popen([sys.executable, "-m", "specter_fake", "--port", str(port), "--on-quit", on_quit])
    client = Client()
    client.connect_to_host("127.0.0.1", port)
    try:
        assert client.wait_for_connected(10)
        m = ScriptModule(client)
        assert said in m.close(0.5 if said else 10)
        if not said:
            assert process.wait(5) == 0 and m.close() == ""
            with pytest.raises(ConnectionLost):
                m.exists(NAME)
    finally:
        process.kill()
        process.wait()
        client.close()


def test_an_old_server_cannot_be_asked(m, server, monkeypatch):
    monkeypatch.setattr(m._client, "has", lambda capability: False)
    with pytest.raises(ClientException, match="too old to ask the application to end"):
        m.close()


def run_by(script, server, tmp_path):
    (tmp_path / "test_x.py").write_text(script + "\nfrom specter import run\nrun(main)\n")
    return subprocess.run([sys.executable, str(tmp_path / "test_x.py")], capture_output=True, text=True, timeout=30,
                          env={**os.environ, "SPECTER_SERVER_PORT": str(server.port), "SPECTER_SERVER_HOST": "127.0.0.1"})


@pytest.mark.skipif(os.name == "nt", reason="ends it with a signal")
def test_the_crash_of_a_second_application_is_an_error(server, app, tmp_path):
    crash = "import os, signal\ndef main(m):\n    other = m.startApplication()\n    os.kill(other._client.info().pid, signal.{})\n    m.verify(True)\n"
    crashed = run_by(crash.format("SIGSEGV"), server, tmp_path)
    assert crashed.returncode == 1 and "An application that the test had started ended during it." in crashed.stderr
    assert "SIGSEGV" in crashed.stderr
    ended = run_by(crash.format("SIGTERM"), server, tmp_path)
    assert ended.returncode == 0 and "SIGTERM" in ended.stdout, "somebody ended it: that is told, and no error"
