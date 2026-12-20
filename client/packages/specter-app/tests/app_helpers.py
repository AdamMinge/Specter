"""What the tests of the app share."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from specter.client import Client, Program
from specter_app.context import AppContext
from specter_app.services.connection import ConnectionService, Link
from specter_fake import FakeServer

NAMES = '''nameEdit = '{"properties":{"objectName":"nameEdit"},"type":"^QLineEdit$"}'
addButton = '{"properties":{"objectName":"addButton"},"type":"^QPushButton$"}'
statusLabel = '{"properties":{"objectName":"statusLabel"},"type":"^QLabel$"}'
'''


class Page:
    """What the page knows, built from the messages alone, the way the page does it."""

    def __init__(self) -> None:
        self.state: dict[str, Any] = {}
        self.nodes: dict[str, dict[str, Any]] = {}
        self.events: list[dict[str, Any]] = []
        self.lines: list[dict[str, Any]] = []
        self.properties: dict[str, Any] = {}
        self.picked: list[dict[str, Any]] = []

    def send(self, message: dict[str, Any]) -> None:
        kind = message["type"]
        if kind == "tree":
            if message["reset"]:
                self.nodes = {}
            for change in message["changes"]:
                if change["op"] == "set":
                    self.nodes[change["node"]["id"]] = change["node"]
                else:
                    self.nodes.pop(change["id"], None)
        elif kind == "recorder_events":
            self.events = self.events[:message["start"]] + message["events"]
        elif kind == "console":
            known = set() if message["reset"] else {line["id"] for line in self.lines}
            self.lines = ([] if message["reset"] else self.lines) + [x for x in message["lines"] if x["id"] not in known]
        elif kind == "properties":
            for change in message["changes"]:
                self.properties[change["name"]] = change.get("value")
        elif kind == "picked":
            self.picked.append(message)
        else:
            self.state[kind] = next((v for k, v in message.items() if k != "type"), None)

    def id_of(self, name: str) -> str:
        return next(i for i, n in self.nodes.items() if n["name"] == name)

    def has(self, name: str) -> bool:
        return any(n["name"] == name for n in self.nodes.values())

    @property
    def script_lines(self) -> list[str]:
        return [e["line"] for e in self.events]


def watch(ctx: AppContext) -> Page:
    page = Page()
    ctx.hub.add(page)
    for service in ctx.services:
        service.snapshot(page.send)
    return page


def launch(connection: ConnectionService, *args: str) -> None:
    connection.launch(Program(sys.executable, " ".join(["-m specter_fake", *args])))


def connect_to(ctx: AppContext, server: FakeServer) -> None:
    """Connect to a fake application in this process: a test can look into it, and change it."""
    def connect() -> Link:
        client = Client()
        client.connect_to_host("127.0.0.1", server.port)
        assert client.wait_for_connected(5)
        return Link(client, "127.0.0.1", server.port)

    ctx.connection._connect("form", connect)


def write_test(suite: Path, name: str, *lines: str) -> None:
    body = "".join(f"    {line}\n" for line in lines)
    (suite / f"{name}.py").write_text("import time\nfrom specter import ScriptModule, run\nimport names\n\n\n"
                                      f"def main(m: ScriptModule):\n{body}\n\nrun(main)\n", encoding="utf-8")
