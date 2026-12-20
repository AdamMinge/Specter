"""The connection and the attaching, over the fake application as a process of its own."""
import os
import socket
import subprocess
import sys
import time

import grpc
import psutil
import pytest
from google.protobuf.empty_pb2 import Empty

from specter.client import (
    AttachException,
    Client,
    ConnectionLost,
    attach,
    attach_to_existing_process,
    attach_to_new_process,
    choose_port,
    claim_port,
    reach,
    rpc_message,
)
from specter.client.attach import start_and_attach
from specter.client.hosts import address, host_text, ip_address
from specter.client.ports import listener_of, port_of_process
from specter.client.process import ProcessMonitor
from specter.proto.specter_pb2 import ObjectSearchQuery
from specter_fake import FakeServer
from specter_fake.testing import wait_for

HOST = "127.0.0.1"


def no_injection(pid, library):
    """The fake has its server without one."""


def launch(*args, port=0, **options):
    return attach_to_new_process(HOST, port or choose_port(HOST, 0), sys.executable, None,
                                 args=["-m", "specter_fake", *args], inject=no_injection, **options)


@pytest.fixture
def running():
    """Starts fakes that end with the test; each gives (process, port)."""
    processes = []

    def start(*args, port=None):
        port = port or choose_port(HOST, 0)
        process = subprocess.Popen([sys.executable, "-m", "specter_fake", "--port", str(port), *args],
                                   env={**os.environ, "SPECTER_SERVER_PORT": str(port)})
        processes.append(process)
        wait_for(lambda: listener_of(port) or process.poll() is not None)
        return process, port

    yield start
    for process in processes:
        process.kill()
        process.wait()


class QtLikeAddress:
    def toString(self):
        return "::1"


def test_addresses_from_text_and_from_qt():
    assert address("127.0.0.1", 5010) == "127.0.0.1:5010"
    assert address(QtLikeAddress(), 1) == "[::1]:1" and address("[::1]", 1) == "[::1]:1"
    assert host_text(QtLikeAddress()) == "::1"


def test_a_taken_port_is_replaced_by_a_free_one():
    with socket.socket() as taken:
        taken.bind((HOST, 0))
        taken.listen()
        port = taken.getsockname()[1]
        assert choose_port(HOST, port) != port
        assert listener_of(port).pid == os.getpid()
    assert choose_port(HOST, port) == port
    assert listener_of(port) is None


def test_a_claimed_port_is_left_alone_until_it_is_given_back():
    with claim_port(HOST, 0) as first, claim_port(HOST, first.port) as second, claim_port("0.0.0.0", first.port) as third:
        assert len({first.port, second.port, third.port}) == 3
        with socket.socket() as application:
            application.bind((HOST, first.port))  # it is free for the application it was claimed for
            application.listen()
            first.close()
            assert choose_port(HOST, first.port) != first.port
    assert choose_port(HOST, second.port) == second.port


def test_no_port_on_a_host_that_is_not_this_computer():
    with pytest.raises(OSError):
        claim_port("192.0.2.1", 0)  # an address for documentation, nobody's


def test_connecting_and_losing_the_connection_is_told(server):
    told = []
    client = Client()
    client.connected.connect(lambda: told.append("connected"))
    client.disconnected.connect(lambda: told.append("disconnected"))
    client.connect_to_host(HOST, server.port)
    assert client.wait_for_connected(5) and client.is_connected()
    wait_for(lambda: told == ["connected"])
    server.stop()
    wait_for(lambda: told == ["connected", "disconnected"])
    assert not client.is_connected()
    client.close()


def test_nobody_there_is_not_connected():
    client = Client()
    client.connect_to_host(HOST, choose_port(HOST, 0))
    assert not client.wait_for_connected(0.3)
    client.close()


def test_a_script_run_by_specter_is_sent_to_its_application(server, monkeypatch):
    monkeypatch.setenv("SPECTER_CONNECT_TO", f"{HOST}:{server.port}")
    client = Client()
    client.connect_to_host(HOST, 5010)  # what every old script says
    assert client.wait_for_connected(5)
    client.close()


def test_a_launched_application_gets_the_port_and_its_end_is_explained():
    client = launch("--crash-after", "1.5")
    reasons = []
    client.process_exited.connect(reasons.append)
    assert client.is_connected() and client.process_exit_reason() is None
    wait_for(lambda: reasons)
    if os.name == "posix":
        assert reasons[0].endswith("was terminated by SIGKILL.")
    assert client.process_exit_reason() == reasons[0]
    client.close()


def test_a_slow_start_is_waited_for():
    client = launch("--start-after", "1.5")
    client.terminate_process()
    wait_for(client.process_exit_reason)
    client.close()


def test_an_application_that_ends_at_once_is_explained():
    with pytest.raises(AttachException, match="exit code 3"):
        launch("--exit", "3")
    with pytest.raises(AttachException, match="could not be started"):
        attach_to_new_process(HOST, 1, "/no/such/app", None, inject=no_injection)
    with pytest.raises(AttachException, match="library is not set"):
        attach_to_new_process(HOST, 1, sys.executable, None)


def test_attaching_twice_uses_the_server_that_is_there(running):
    process, port = running()
    injected = []
    client = attach_to_existing_process(HOST, port, process.pid, None, inject=lambda pid, lib: injected.append(pid))
    assert client.is_connected() and injected == []
    assert port_of_process(process.pid) == port
    client.close()


def test_the_wrong_application_is_never_connected_to(running):
    _, port = running()
    other, _ = running()
    with pytest.raises(AttachException, match=f"Port {port} is already used by .* \\(PID"):
        attach_to_existing_process(HOST, port, other.pid, None, inject=no_injection)


def test_a_failed_injection_says_whether_the_application_survived(running):
    process, _ = running()
    port = choose_port(HOST, 0)

    def refuse(pid, library):
        raise RuntimeError("no permission")

    def crash(pid, library):
        process.kill()
        process.wait()
        raise RuntimeError("remote thread failed")

    with pytest.raises(AttachException, match="no permission"):
        attach_to_existing_process(HOST, port, process.pid, None, inject=refuse)
    with pytest.raises(AttachException, match="exited while"):
        attach_to_existing_process(HOST, port, process.pid, None, inject=crash)
    with pytest.raises(AttachException, match="is not running"):
        attach_to_existing_process(HOST, port, 2**22 + 5, None, inject=no_injection)


def test_the_process_watch_needs_no_event_loop(running):
    process, port = running()
    client = Client()
    client.connect_to_host(HOST, port)
    client.watch_process(ProcessMonitor(process.pid))
    reasons = []
    client.process_exited.connect(reasons.append)
    process.kill()
    process.wait()
    wait_for(lambda: reasons)
    client.close()


def test_the_library_works_without_pyside6():
    code = ("import sys\n"
            "class Block:\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if name.split('.')[0] in ('PySide6', 'shiboken6'): raise ImportError(name)\n"
            "sys.meta_path.insert(0, Block())\n"
            "import specter, specter.record, specter.client, specter.scripts\n"
            "print('ok')\n")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout == "ok\n"


def test_a_call_without_a_deadline_gets_one_and_says_so(server, client, monkeypatch):
    import specter.client.client as module
    monkeypatch.setattr(module, "CALL_DEADLINE_S", 0.3)
    with server.app.lock:  # the application hangs
        started = time.monotonic()
        with pytest.raises(grpc.RpcError) as failed:
            client.object_stub.Find(ObjectSearchQuery(query="{}"))
        assert time.monotonic() - started < 5
    assert "does not answer" in rpc_message(failed.value)


LAUNCHER = "import subprocess, sys, time; {first}; time.sleep({stay})"


@pytest.mark.skipif(os.name == "nt", reason="links need a right there")
def test_the_process_of_a_launcher_is_not_one_the_user_had_already(tmp_path, monkeypatch):
    name = f"specter-{os.getpid()}"  # nobody else's on this computer: these tests may run several times at once
    os.symlink(sys.executable, tmp_path / name)
    old = subprocess.Popen([str(tmp_path / name), "-c", "import time; time.sleep(60)"])
    try:
        wait_for(lambda: psutil.Process(old.pid).name() == name)
        time.sleep(0.05)  # the system's clock for processes ticks every 10 ms
        with pytest.raises(AttachException, match="exit code 0|started no process"):
            start_and_attach(HOST, choose_port(HOST, 0), sys.executable, None, name, args=["-c", "pass"],
                             inject=no_injection, timeout=1)
        assert old.poll() is None
        since = psutil.Process(old.pid).create_time()
        assert attach._find_process_by_name(name, since) == old.pid
        second = subprocess.Popen([str(tmp_path / name), "-c", "import time; time.sleep(60)"])
        try:
            wait_for(lambda: psutil.Process(second.pid).name() == name)
            with pytest.raises(AttachException, match="cannot tell"):
                attach._find_process_by_name(name, since)
        finally:
            second.kill()
            second.wait()
    finally:
        old.kill()
        old.wait()


# raise() of the C library only ends the program on Windows
CRASH = "_raise_exception(faulthandler._EXCEPTION_ACCESS_VIOLATION)" if os.name == "nt" else "_sigsegv()"


@pytest.mark.parametrize(("code", "blamed"), [(0, False), (3, False), ("segfault", True)])
def test_only_a_crash_is_blamed_on_the_injection(code, blamed):
    ends = "import os, time; time.sleep(1); " + (
        f"import faulthandler; faulthandler.{CRASH}" if code == "segfault" else f"os._exit({code})")
    with pytest.raises(AttachException) as error:
        attach_to_new_process(HOST, choose_port(HOST, 0), sys.executable, None, args=["-c", ends], inject=no_injection)
    said = str(error.value)
    assert ("most likely crashed it" in said) is blamed
    assert blamed or f"exit code {code}" in said and "before the Specter server accepted a connection" in said


def test_what_is_a_crash(monkeypatch):
    from specter.client.process import is_crash
    assert not is_crash(None) and not is_crash(0) and not is_crash(3)
    if os.name != "nt":
        assert is_crash(-11) and is_crash(-6) and not is_crash(-15) and not is_crash(-9)
    monkeypatch.setattr("specter.client.process.os.name", "nt")
    assert is_crash(0xC0000005) and is_crash(-1073741819) and not is_crash(1)


def test_only_addresses_for_the_server():
    assert ip_address(" localhost ") == "127.0.0.1" and ip_address("[::1]") == "::1" and ip_address("10.0.0.7") == "10.0.0.7"
    for wrong in ("my-computer", "", "127.0.0"):
        with pytest.raises(ValueError, match="not an IP address"):
            ip_address(wrong)


def test_a_wait_has_the_patience_it_was_given(monkeypatch):
    """The application is busy for longer than one call may usually take, and the script waits for longer than that."""
    from specter.scripts import ScriptModule, base
    monkeypatch.setattr(base, "CALL_DEADLINE_S", 0.2)
    server, client = FakeServer(), Client()
    client.connect_to_host("127.0.0.1", server.start())
    assert client.wait_for_connected(5)
    m, query = ScriptModule(client), '{"properties":{"objectName":"ageSpin"}}'
    asked, find = [], client.object_stub.Find
    client.object_stub.Find = lambda request, timeout=None: asked.append(timeout) or find(request, timeout=timeout)
    assert m.checkProperty(query, "minimum", 0, timeout=90) and 80 < asked[-1] <= 90
    assert m.exists(query) and asked[-1] == 0.2
    client.close()
    server.stop()


# ---- why nobody answers ------------------------------------------------------------------------

SLEEPS = ["-c", "import time; time.sleep(60)"]


def test_an_application_gets_the_time_it_was_given():
    began = time.monotonic()
    with pytest.raises(AttachException, match="no Specter server answered on .* within 0.5 seconds"):
        start_and_attach(HOST, choose_port(HOST, 0), sys.executable, None, args=SLEEPS, inject=no_injection, timeout=0.5)
    assert time.monotonic() - began < 4


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads what a process has loaded")
def test_a_program_without_qt_is_told_apart_from_a_server_that_does_not_answer():
    process = subprocess.Popen([sys.executable, *SLEEPS])
    try:
        with pytest.raises(AttachException, match="has not loaded Qt 6 with its widgets within 0.3 seconds"):
            attach._wait_for_qt(process.pid, time.monotonic() + 0.3, 0.3)
    finally:
        process.kill()
        process.wait()
    attach._wait_for_qt(process.pid, time.monotonic() - 1, 0.3)  # it has ended: the caller says how


def test_the_log_of_the_server_says_why_it_does_not_answer(tmp_path):
    from specter.client.server_log import why_no_server
    process = subprocess.Popen([sys.executable, *SLEEPS], env={**os.environ, "SPECTER_LOG_DIR": str(tmp_path)})
    try:
        wait_for(lambda: psutil.Process(process.pid).environ().get("SPECTER_LOG_DIR"))
        assert "may not have been loaded" in why_no_server(process.pid)
        log = tmp_path / f"specter-{process.pid}.log"
        log.write_text("2026-12-19 10:00:00.000 [INFO ] [1] [runtime] loaded\n")
        assert "has not started" in (said := why_no_server(process.pid)) and str(log) in said
        with log.open("a") as file:
            file.write("2026-12-19 10:00:01.000 [WARN ] [1] [runtime] Port 5010 is in use.\n"
                       "2026-12-19 10:00:01.000 [ERROR] [1] [runtime] The server cannot listen.\n")
        assert "The server says: Port 5010 is in use. The server cannot listen." in why_no_server(process.pid)
        os.utime(log, (1, 1))  # of an older process that had this number
        assert "may not have been loaded" in why_no_server(process.pid)
    finally:
        process.kill()
        process.wait()


# ---- an application that hangs -------------------------------------------------------------------


def test_an_application_that_hangs_is_told_from_one_that_answers(server, client):
    assert client.answers(5)
    import threading
    said = []
    with server.app.lock:
        assert not client.answers(0.2)
        asking = threading.Thread(target=lambda: said.append(failure(client)))
        asking.start()
        time.sleep(0.2)
        began = time.monotonic()
        client.give_up()
        asking.join(5)
    assert time.monotonic() - began < 1 and isinstance(said[0], ConnectionLost)
    assert isinstance(failure(client), ConnectionLost) and not client.answers(1), "nor does any later call wait"


def failure(client):
    try:
        client.object_stub.Find(ObjectSearchQuery(query="{}"))
    except grpc.RpcError as e:
        return e
    return None


# ---- the token of a server -----------------------------------------------------------------------


@pytest.fixture
def closed_server():
    server = FakeServer(token="secret")
    server.start()
    yield server
    server.stop()


def test_a_server_with_a_token_answers_only_those_who_know_it(closed_server, monkeypatch):
    with pytest.raises(AttachException, match="asks for its token, the SPECTER_SERVER_TOKEN of the application's environment"):
        reach(HOST, closed_server.port, token="wrong")
    for how in ("given", "from the environment"):
        if how != "given":
            monkeypatch.setenv("SPECTER_SERVER_TOKEN", "secret")
        client = reach(HOST, closed_server.port, token="secret" if how == "given" else "")
        assert client.info().application and client.answers(5) and failure(client) is None
        stream = client.recorder_stub.ListenSelectionChanges(Empty()) if hasattr(client.recorder_stub, "ListenSelectionChanges") else None
        if stream is not None:
            stream.cancel()
        client.close()


@pytest.mark.skipif(sys.platform == "darwin", reason="the environment of another process cannot be read")
def test_a_system_that_does_not_tell_who_listens(monkeypatch):
    """psutil raises a RuntimeError where Windows refuses its table. The token is then still that of the started application."""
    def refused(kind):
        raise RuntimeError("GetExtendedTcpTable failed")
    monkeypatch.delenv("SPECTER_SERVER_TOKEN", raising=False)
    monkeypatch.setattr("specter.client.ports.psutil.net_connections", refused)
    port = choose_port(HOST, 0)
    assert listener_of(port) is None
    process, client = start_and_attach(HOST, port, sys.executable, None, args=["-m", "specter_fake"], inject=no_injection,
                                       env={"SPECTER_SERVER_TOKEN": "its own"})
    try:
        assert failure(client) is None and client.token == "its own"
        client.close()
    finally:
        process.kill()
        process.wait()


def test_the_token_of_an_application_on_this_computer_is_found(monkeypatch):
    monkeypatch.delenv("SPECTER_SERVER_TOKEN", raising=False)
    port = choose_port(HOST, 0)
    application = subprocess.Popen([sys.executable, "-m", "specter_fake", "--port", str(port)],
                                   env={**os.environ, "SPECTER_SERVER_TOKEN": "its own"})
    try:
        client = reach(HOST, port)
        assert client.token == "its own" and failure(client) is None
        client.close()
    finally:
        application.kill()
        application.wait()
