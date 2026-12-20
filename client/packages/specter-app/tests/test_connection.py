from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil
import pytest
from app_helpers import Page, connect_to, launch, watch

from specter.client import Client, Program, choose_port
from specter.client.programs import forget_environment, remember_environment
from specter_app.context import AppContext, make_context
from specter_app.errors import AppError, Cancelled, NotNow
from specter_app.services import connection
from specter_app.services.connection import ConnectionService, Link, processes
from specter_fake import FakeApp, FakeServer
from specter_fake.testing import wait_for


def test_launch_shows_the_application_and_its_tree(ctx: AppContext, page: Page) -> None:
    launch(ctx.connection)
    state = page.state["connection"]
    assert state["state"] == "connected" and state["app"]["launched"] and psutil.pid_exists(state["app"]["pid"])
    wait_for(lambda: page.has("nameEdit"))
    node = page.nodes[page.id_of("nameEdit")]
    assert node["type"] == "QLineEdit" and page.nodes[node["parent"]]["type"] != ""
    assert ctx.settings.value.recent_apps[0]["args"] == "-m specter_fake"


def test_a_page_that_connects_later_has_the_same_tree(ctx: AppContext, page: Page) -> None:
    launch(ctx.connection, "--objects", "300")
    wait_for(lambda: len(page.nodes) > 300)
    ctx.objects.call(page.id_of("actionAbout"), "trigger", [])
    wait_for(lambda: page.has("aboutDialog"))
    assert watch(ctx).nodes == page.nodes


def test_disconnect_leaves_the_application_running_and_one_can_attach_again(ctx: AppContext, page: Page) -> None:
    launch(ctx.connection)
    pid = page.state["connection"]["app"]["pid"]
    ctx.connection.disconnect()
    assert page.state["connection"]["state"] == "idle" and psutil.pid_exists(pid)
    wait_for(lambda: not page.nodes)
    ctx.connection.attach(pid)
    assert page.state["connection"]["app"]["pid"] == pid and not page.state["connection"]["app"]["launched"]
    wait_for(lambda: page.has("nameEdit"))
    ctx.connection.disconnect(stop_app=True)
    wait_for(lambda: not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE)


@pytest.mark.skipif(os.name == "nt", reason="signals")
def test_an_application_that_dies_says_why(ctx: AppContext, page: Page) -> None:
    launch(ctx.connection)
    wait_for(lambda: page.nodes)
    os.kill(page.state["connection"]["app"]["pid"], signal.SIGSEGV)
    wait_for(lambda: page.state["connection"]["state"] == "lost")
    assert "SIGSEGV" in page.state["connection"]["message"]
    wait_for(lambda: not page.nodes)
    with pytest.raises(NotNow):
        _ = ctx.connection.client
    launch(ctx.connection)  # and it can be started again
    wait_for(lambda: page.has("nameEdit"))


def test_two_specters_start_an_application_at_the_same_moment(ctx: AppContext, tmp_path: Path) -> None:
    other = make_context(tmp_path / "other", inject=lambda pid, library: None)
    both, port = (ctx, other), choose_port("127.0.0.1", 0)
    try:
        for context in both:
            context.settings.value.port = port
        with ThreadPoolExecutor(2) as pool:
            for launching in [pool.submit(launch, context.connection) for context in both]:
                launching.result()
        ports = [context.connection.endpoint()[1] for context in both]
        assert port in ports and ports[0] != ports[1]
    finally:
        for closer in other.closers:
            closer()


def test_an_application_is_reached_by_its_address(ctx: AppContext, page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[int] = []
    fake = FakeServer(FakeApp(quit=asked.append))
    fake.start()
    ctx.connection.reach("localhost", fake.port)
    app = page.state["connection"]["app"]
    assert (app["host"], app["port"], app["launched"], app["elsewhere"]) == ("localhost", fake.port, False, False)
    assert app["pid"] == os.getpid(), "the fake application is in this process"
    assert page.state["settings"]["reached"] == ctx.settings.value.reached == f"localhost:{fake.port}"
    assert ctx.connection.endpoint()[:2] == ("localhost", fake.port)
    wait_for(lambda: page.has("addButton"))
    ctx.connection.disconnect()

    # One that is no process of this computer cannot be ended from here, only be asked to.
    monkeypatch.setattr(Client, "find_process", lambda self, watch=False: None)
    ctx.connection.reach("127.0.0.1", fake.port)
    assert page.state["connection"]["app"]["elsewhere"] is True
    ctx.connection.disconnect(stop_app=True)
    assert asked == [0]
    fake.stop()


def test_a_server_that_asks_for_a_token(ctx: AppContext, page: Page) -> None:
    server = FakeServer(token="secret")
    server.start()
    try:
        with pytest.raises(AppError, match="asks for its token"):
            ctx.connection.reach("127.0.0.1", server.port)
        ctx.connection.reach("127.0.0.1", server.port, "secret")
        assert page.state["connection"]["state"] == "connected" and "secret" not in json.dumps(page.state)
        wait_for(lambda: page.nodes)  # the streams have it too
    finally:
        ctx.connection.disconnect()
        server.stop()
    assert "secret" not in (ctx.home / "settings.json").read_text()


def test_an_address_where_nobody_answers(ctx: AppContext, page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(connection, "REACHING_TIMEOUT", 0.5)
    with pytest.raises(AppError, match="No Specter server answered at 127.0.0.1"):
        ctx.connection.reach("127.0.0.1", choose_port("127.0.0.1"))
    with pytest.raises(AppError, match="Say on which computer"):
        ctx.connection.reach(" ", 5010)
    assert page.state["connection"]["state"] == "idle" and ctx.settings.value.reached == ""


def test_a_launch_that_fails_explains_itself(ctx: AppContext, page: Page) -> None:
    with pytest.raises(AppError, match="exit code 3"):
        launch(ctx.connection, "--exit", "3")
    assert page.state["connection"]["state"] == "idle" and "exit code 3" in page.state["connection"]["message"]
    with pytest.raises(AppError, match="could not be started"):
        ctx.connection.launch(Program("/nowhere/app"))
    with pytest.raises(AppError, match="not running"):
        ctx.connection.attach(2**22 + 1)
    ctx.settings.value.host = "192.0.2.1"  # an address for documentation, nobody's
    with pytest.raises(AppError, match="cannot listen on 192.0.2.1"):
        launch(ctx.connection)


def test_processes_lists_other_programs() -> None:
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        found = {p["pid"] for p in processes()}
        assert other.pid in found and os.getpid() not in found
    finally:
        other.kill()
        other.wait()


def test_programs_with_qt_come_first(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    library = tmp_path / ("Qt6Widgets.dll" if os.name == "nt" else "libQt6Widgets.so.6")
    library.write_bytes(b"not a library, but a file that can be mapped")
    maps = "import mmap, time; f = open(%r, 'rb'); m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ); time.sleep(30)"
    started = [subprocess.Popen([sys.executable, "-c", code]) for code in (maps % str(library), "import time; time.sleep(30)")]
    try:
        with_qt, without = (process.pid for process in started)

        def listed() -> list[int]:
            return [p["pid"] for p in processes() if p["qt"]]

        wait_for(lambda: with_qt in listed())
        found = processes()
        order = [p["pid"] for p in found]
        assert order.index(with_qt) < order.index(without) and not next(p for p in found if p["pid"] == without)["qt"]
    finally:
        for process in started:
            process.kill()
            process.wait()


def test_the_application_gets_the_users_environment(ctx: AppContext, page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QT_STYLE_OVERRIDE", "fusion")
    remember_environment()
    try:
        monkeypatch.setenv("QT_STYLE_OVERRIDE", "")  # as pywebview does when the window opens
        launch(ctx.connection)
    finally:
        forget_environment()
    assert psutil.Process(page.state["connection"]["app"]["pid"]).environ()["QT_STYLE_OVERRIDE"] == "fusion"


def gone(process: psutil.Process) -> bool:
    return not process.is_running() or process.status() == psutil.STATUS_ZOMBIE


def test_every_application_started_here_ends_with_specter(ctx: AppContext, page: Page) -> None:
    started = []
    for _ in range(2):  # the second one while the first is connected
        launch(ctx.connection)
        started.append(psutil.Process(page.state["connection"]["app"]["pid"]))
    launch(ctx.connection)
    kept = psutil.Process(page.state["connection"]["app"]["pid"])
    ctx.connection.disconnect()  # the user leaves this one running
    assert all(not gone(p) for p in started)
    ctx.connection.close()
    try:
        assert all(gone(p) for p in started) and not gone(kept)
    finally:
        kept.kill()


@pytest.mark.parametrize("end", [lambda connection: connection.disconnect(stop_app=True), lambda connection: connection.close()])
def test_an_application_is_asked_to_quit(ctx: AppContext, page: Page, end: Callable[[ConnectionService], None]) -> None:
    """So that it can save its settings: only one that does not quit is killed."""
    launch(ctx.connection)
    wait_for(lambda: page.has("nameEdit"))
    application = ctx.connection._started[0]
    end(ctx.connection)
    assert not application.alive() and "exit code 0" in application.exit_reason()
    assert page.state["connection"]["state"] == "idle" and ctx.connection._started == []


def attached_again(ctx: AppContext, *args: str) -> psutil.Process:
    """An application that runs without Specter, and Specter attached to it."""
    launch(ctx.connection, *args)
    process = psutil.Process(ctx.connection.state()["app"]["pid"])
    ctx.connection.disconnect()
    ctx.connection.attach(process.pid)
    return process


def test_the_users_own_application_is_asked_to_quit(ctx: AppContext, page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    killed: list[bool] = []
    monkeypatch.setattr(Client, "terminate_process", lambda self: killed.append(True))
    process = attached_again(ctx)
    assert ctx.connection.disconnect(stop_app=True) == ""
    assert gone(process) and not killed


def test_the_users_own_application_that_wants_to_stay_is_not_killed(ctx: AppContext, page: Page,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(connection, "CLOSE_WAIT_S", 0.5)
    process = attached_again(ctx, "--on-quit", "stay")
    try:
        told = ctx.connection.disconnect(stop_app=True)
        assert "still runs" in told and not gone(process)
        assert page.state["connection"] == {"state": "idle", "app": None, "message": told}
    finally:
        process.kill()


@pytest.mark.parametrize("cannot_be_asked", ["old", "hangs"])
def test_the_users_own_application_that_cannot_be_asked_is_ended(ctx: AppContext, page: Page, cannot_be_asked: str,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    if cannot_be_asked == "hangs" and os.name == "nt":
        pytest.skip("signals")
    monkeypatch.setattr(connection, "CLOSE_WAIT_S", 0.5)
    process = attached_again(ctx, *(["--old"] if cannot_be_asked == "old" else []))
    if cannot_be_asked == "hangs":
        process.suspend()
    assert ctx.connection.disconnect(stop_app=True) == ""
    assert gone(process)


def test_closing_while_an_application_starts_leaves_nothing_behind(ctx: AppContext, page: Page) -> None:
    failed: list[Exception] = []

    def start() -> None:
        try:
            launch(ctx.connection, "--start-after", "60")
        except AppError as e:
            failed.append(e)

    thread = threading.Thread(target=start)
    thread.start()
    wait_for(lambda: ctx.connection._starting)
    process = ctx.connection._starting
    assert process is not None
    began = time.monotonic()
    ctx.connection.close()
    assert gone(process) and time.monotonic() - began < 4
    thread.join(5)
    assert failed
    with pytest.raises(NotNow, match="closing"):
        launch(ctx.connection)


def test_a_start_can_be_cancelled(ctx: AppContext, page: Page) -> None:
    with ThreadPoolExecutor(1) as pool:
        starting = pool.submit(launch, ctx.connection, "--start-after", "60")
        wait_for(lambda: ctx.connection._starting)
        process = ctx.connection._starting
        assert process is not None
        ctx.connection.disconnect()
        with pytest.raises(Cancelled):
            starting.result(5)
    assert page.state["connection"] == {"state": "idle", "app": None, "message": ""}
    assert gone(process)
    launch(ctx.connection)  # and the next one works
    assert page.state["connection"]["state"] == "connected"


def test_attaching_can_be_cancelled_and_leaves_the_application_alone(ctx: AppContext, page: Page, fake: FakeServer) -> None:
    reached, go_on = threading.Event(), threading.Event()

    def attach() -> Link:  # it cannot be interrupted: what it has made is let go of
        reached.set()
        assert go_on.wait(10)
        client = Client()
        client.connect_to_host("127.0.0.1", fake.port)
        assert client.wait_for_connected(5)
        return Link(client, "127.0.0.1", fake.port)

    with ThreadPoolExecutor(2) as pool:
        attaching = pool.submit(ctx.connection._connect, "form", attach)
        assert reached.wait(5)
        leaving = pool.submit(ctx.connection.disconnect)
        wait_for(lambda: "Cancelling" in page.state["connection"]["message"])
        go_on.set()
        leaving.result(10)
        with pytest.raises(Cancelled):
            attaching.result(5)
    assert page.state["connection"] == {"state": "idle", "app": None, "message": ""} and not page.nodes
    connect_to(ctx, fake)
    assert page.state["connection"]["state"] == "connected"
