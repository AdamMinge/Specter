from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from app_helpers import connect_to, watch
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from specter.suite import Results
from specter_app.app import CloseGuard, RunningServer, Shutdown, start_server
from specter_app.context import AppContext, fake_context, make_context
from specter_app.server import token_cookie
from specter_app.settings import SettingsStore
from specter_fake import FakeServer
from specter_fake.testing import wait_for


@pytest.fixture
def server(ctx: AppContext) -> Iterator[RunningServer]:
    running = start_server(ctx)
    yield running
    running.stop()


@pytest.fixture
def http(server: RunningServer) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=server.url) as client:
        assert client.get(server.window_url).status_code == 200  # sets the cookie
        yield client


def messages(server: RunningServer) -> dict[str, Any]:
    """The state a page gets when it connects."""
    found = {}
    with connect(f"ws://127.0.0.1:{server.port}/api/events",
                 additional_headers={"Cookie": f"{token_cookie(server.port)}={server.token}"}) as socket:
        while (message := json.loads(socket.recv(10)))["type"] != "ready":
            found[message["type"]] = message
    return found


@pytest.mark.parametrize("headers, status", [
    ({}, 403),
    ({"X-Specter-Token": "wrong"}, 403),
    ({"X-Specter-Token": "TOKEN"}, 200),
    ({"X-Specter-Token": "TOKEN", "Host": "evil.example"}, 403),
    ({"X-Specter-Token": "TOKEN", "Origin": "http://evil.example"}, 403),
    ({"X-Specter-Token": "TOKEN", "Origin": "null"}, 403),
    ({"X-Specter-Token": "TOKEN", "Origin": "SELF"}, 200),
    ({"Cookie": "COOKIE=TOKEN"}, 200),
    ({"Cookie": "COOKIE=other"}, 403),
])
def test_who_is_let_in(server: RunningServer, headers: dict[str, str], status: int) -> None:
    cookie = token_cookie(server.port)
    headers = {k: v.replace("TOKEN", server.token).replace("SELF", server.url).replace("COOKIE", cookie)
               for k, v in headers.items()}
    assert httpx.get(f"{server.url}/api/about", headers=headers).status_code == status


def test_the_token_in_the_address_only_opens_the_page(server: RunningServer) -> None:
    assert httpx.get(f"{server.url}/api/about?token={server.token}").status_code == 403
    assert httpx.get(f"{server.url}/?token=wrong").status_code == 403
    answer = httpx.get(server.window_url)
    assert answer.status_code == 200 and "httponly" in answer.headers["set-cookie"].lower()


def test_the_socket_is_guarded_too(server: RunningServer) -> None:
    for headers in ({}, {"Cookie": f"{token_cookie(server.port)}={server.token}", "Origin": "http://evil.example"}):
        with pytest.raises(InvalidStatus):
            connect(f"ws://127.0.0.1:{server.port}/api/events?token={server.token}", additional_headers=headers)


def test_two_specters_in_one_browser(server: RunningServer, tmp_path: Path) -> None:
    context = make_context(tmp_path / "other")
    other = start_server(context)
    try:
        with httpx.Client() as browser:  # its cookies do not look at the port
            for url in (server.window_url, other.window_url):
                assert browser.get(url).status_code == 200
            for url in (server.url, other.url):
                assert browser.get(f"{url}/api/about").status_code == 200
    finally:
        other.stop()
        for closer in context.closers:
            closer()


def test_after_a_restart_no_picture_has_the_address_of_an_older_one(tmp_path: Path, fake: FakeServer) -> None:
    addresses: list[int] = []
    found: list[int] = []
    for start in ("one", "two"):
        context = make_context(tmp_path / start)
        page = watch(context)
        for _ in range(3):
            context.console.add("screenshot", "x", image=b"a picture")
            context.inspector._picture(0, "1", "1", b"a picture")
            addresses.append(page.state["preview"]["seq"])
        context.console._flush()
        addresses += [line["image"] for line in page.lines]
        connect_to(context, fake)
        wait_for(lambda page=page: page.has("addButton"))
        found.append(context.finder.look('{"type":"^QPushButton$"}')["picture"]["seq"])
        for closer in context.closers:
            closer()
    assert len(set(addresses[:3] + addresses[6:9])) == 6 and len(set(addresses[3:6] + addresses[9:])) == 6
    assert found[0] != found[1]
    assert max(addresses + found) < 2 ** 53  # whole numbers in JavaScript


def test_the_page_says_what_is_not_saved(ctx: AppContext, http: httpx.Client, suite: Path, tmp_path: Path) -> None:
    other = {"path": str(tmp_path / "other"), "create": True}
    assert http.post("/api/ui/unsaved", json={"unsaved": True, "files": ["names.py"]}).status_code == 200
    refused = http.post("/api/suite/open", json=other)
    assert refused.status_code == 409 and refused.json()["code"] == "not_now" and "names.py" in refused.json()["message"]
    assert http.post("/api/suite/close").status_code == 409
    assert http.post("/api/suite/close", json={"anyway": True}).status_code == 200
    assert http.post("/api/ui/unsaved", json={"unsaved": True}).status_code == 200 and ctx.unsaved  # the recording
    assert http.post("/api/suite/open", json=other).status_code == 200


def test_a_session_over_http(ctx: AppContext, server: RunningServer, http: httpx.Client, tmp_path: Path) -> None:
    answer = http.post("/api/connection/launch", json={"path": sys.executable, "args": "-m specter_fake"}, timeout=30)
    assert answer.json()["state"] == "connected"
    wait_for(lambda: len(messages(server)["tree"]["changes"]) > 10)
    nodes = {c["node"]["name"]: c["node"] for c in messages(server)["tree"]["changes"]}
    edit = nodes["nameEdit"]["id"]
    assert http.put(f"/api/objects/{edit}/properties/text", json={"value": "Eve"}).status_code == 200
    selected = http.post("/api/selection", json={"id": edit}).json()
    assert {p["name"]: p["value"] for p in selected["properties"]}["text"] == "Eve"
    wait_for(lambda: (messages(server)["preview"]["preview"] or {}).get("object") == edit)
    seq = messages(server)["preview"]["preview"]["seq"]
    assert http.get(f"/api/preview/{seq}.png").headers["content-type"] == "image/png"
    assert http.post("/api/suite/open", json={"path": str(tmp_path / "s"), "create": True}).status_code == 200
    state = messages(server)
    assert state["suite"]["suite"]["name"] == "s" and state["connection"]["connection"]["state"] == "connected"


@pytest.mark.parametrize("method, path, body, status, text", [
    ("POST", "/api/selection", {"id": "1"}, 409, "not connected"),
    ("POST", "/api/connection/attach", {"pid": "x"}, 422, "pid"),
    ("POST", "/api/connection/attach", {"pid": 1, "more": 1}, 422, "more"),
    ("GET", "/api/suite/files/names.py", None, 409, "No suite"),
    ("GET", "/api/preview/7.png", None, 404, "picture"),
    ("POST", "/api/dialog", {"kind": "app"}, 400, "window"),
    ("PUT", "/api/settings", {"library": "", "host": "127.0.0.1", "port": 70000}, 422, "port"),
    ("PUT", "/api/settings", {"library": "", "host": "my-computer", "port": 5010}, 400, "my-computer is not an IP address"),
])
def test_errors_are_written_for_the_user(http: httpx.Client, method: str, path: str, body: Any, status: int,
                                         text: str) -> None:
    answer = http.request(method, path, json=body)
    assert answer.status_code == status and text in answer.json()["message"]


def test_no_way_out_of_the_suite(http: httpx.Client, tmp_path: Path) -> None:
    (tmp_path / "secret.py").write_text("secret")
    http.post("/api/suite/open", json={"path": str(tmp_path / "s"), "create": True})
    for name in ("..%2Fsecret.py", "%2Fetc%2Fpasswd", "..%5Csecret.py", "suite.json"):
        for answer in (http.get(f"/api/suite/files/{name}"), http.put(f"/api/suite/files/{name}", json={"text": "x"})):
            assert answer.status_code in (400, 404, 405) and "secret" not in answer.text.replace("secret.py", "")
    assert http.get("/api/suite/results/..%2F..%2Fx").status_code == 404
    assert (tmp_path / "secret.py").read_text() == "secret"


def test_a_file_is_checked_as_it_is_typed(http: httpx.Client, tmp_path: Path) -> None:
    http.post("/api/suite/open", json={"path": str(tmp_path / "s"), "create": True})
    text = "import names\n\ndef main(m):\n    m.clik(names.ok)\n"
    asked = {"file": "test_a.py", "text": text, "unsaved": {"names.py": "ok = '{}'\n"}}
    found = http.post("/api/suite/check", json=asked).json()
    assert [(f["line"], f["column"], f["end_column"], f["proposal"]) for f in found] == [(4, 6, 10, "click")]
    asked["unsaved"] = {"names.py": "other = '{}'\n"}
    assert [f["message"] for f in http.post("/api/suite/check", json=asked).json()][1:] == ["ok is not in the object map."]
    assert not (tmp_path / "s" / "test_a.py").exists()


class Window:
    def __init__(self, answer: str):
        self.answer, self.destroyed = answer, False

    def evaluate_js(self, script: str, callback: Any) -> None:
        callback(self.answer)

    def destroy(self) -> None:
        self.destroyed = True


@pytest.mark.parametrize("unsaved, answer, closes", [(False, "stay", True), (True, '"stay"', False), (True, "quit", True)])
def test_closing_the_window(ctx: AppContext, unsaved: bool, answer: str, closes: bool) -> None:
    window, done = Window(answer), []
    ctx.unsaved = unsaved
    guard = CloseGuard(window, ctx, lambda: done.append(1))
    if guard.on_closing():
        assert closes and not unsaved
        return
    wait_for(lambda: not guard._asking)
    assert window.destroyed is closes and len(done) == closes
    assert guard.on_closing() is closes


def test_the_shutdown_goes_on_when_a_step_fails(ctx: AppContext) -> None:
    class Broken:
        closers = [lambda: 1 / 0, lambda: done.append(1)]

    done: list[int] = []
    shutdown = Shutdown(Broken())  # type: ignore[arg-type]
    shutdown()
    shutdown()
    assert done == [1]


def test_the_fake_mode_leaves_nothing_behind(tmp_path: Path) -> None:
    made_up = fake_context()
    assert (made_up.home / "people-suite" / "test_add_person.py").is_file()
    Shutdown(made_up)()
    assert not made_up.home.exists()

    given = fake_context(tmp_path)
    Shutdown(given)()
    assert (tmp_path / "people-suite").is_dir()  # a folder somebody named is theirs


def test_how_the_page_looks_is_kept(ctx: AppContext, server: RunningServer, http: httpx.Client) -> None:
    values = {"theme": "light", "pane.files": 250, "panel": "</script><b>"}
    assert http.put("/api/ui/kept", json={"values": values}).status_code == 200
    assert http.put("/api/ui/kept", json={"values": {"Not A Name": 1}}).status_code == 422
    html = http.get("/").text
    found = re.search(r'<script id="kept" type="application/json">(.*?)</script></head>', html)
    assert found and json.loads(found[1]) == values
    assert "page" not in messages(server)["settings"]["settings"]
    assert SettingsStore(ctx.home).value.page == values


def test_the_results_are_written_where_the_user_chooses(ctx: AppContext, http: httpx.Client, tmp_path: Path) -> None:
    ctx.suites.open(str(tmp_path / "s"), create=True)
    results = Results(ctx.suites.suite)
    run = results.new_run(datetime(2026, 1, 2, 3, 4, 5))
    results.save(run)
    assert http.post(f"/api/suite/results/{run.id}/report.xml").status_code == 400  # there is no window

    class Window:
        answer: tuple[str, ...] | None = (str(tmp_path / "out.xml"),)

        def create_file_dialog(self, kind: int, **options: Any) -> tuple[str, ...] | None:
            assert options["save_filename"] == f"{run.id}.xml"
            return self.answer

    ctx.window = Window()
    assert http.post(f"/api/suite/results/{run.id}/report.xml").json() == {"path": str(tmp_path / "out.xml")}
    assert "<testsuites>" in (tmp_path / "out.xml").read_text()
    ctx.window.answer = None
    assert http.post(f"/api/suite/results/{run.id}/report.xml").json() == {"path": None}
    ctx.window = None
