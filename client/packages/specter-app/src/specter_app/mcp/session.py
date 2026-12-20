"""What all the tools of one assistant share, and how a tool is marked."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, TypeVar

import grpc

from specter.client.client import Client
from specter.record.model import ObjectRef
from specter.scripts import ScriptModule, report
from specter.suite import FileChanged
from specter_app.context import AppContext
from specter_app.errors import AppError
from specter_app.mcp.lookup import Lookup, Target
from specter_app.mcp.steps import Steps
from specter_app.mcp.values import is_secret
from specter_app.mcp.waiting import go_on, holding
from specter_app.services.activity import RECORDING, SCRIPT, TESTS
from specter_app.services.objects import Node

# How long a tool waits for something long (a run of tests, a person) before it answers that it goes on. Some assistants
# give a tool a minute.
PATIENCE_S = 45.0
MAX_SAID = 10

F = TypeVar("F", bound=Callable[..., Any])
# A name of the recorder's actions that is not a name in Python, and what the method of `m` calls it.
KEYWORDS = {"from": "from_"}


@dataclass(frozen=True)
class ToolInfo:
    title: str
    reads: bool  # it changes nothing, in the application, in Specter or in a file
    destroys: bool  # it can lose something that nobody gets back, so a person may want to be asked
    anything: bool  # it can do anything, also beyond the application and the suite


def tool(title: str, reads: bool = False, destroys: bool = False, anything: bool = False) -> Callable[[F], F]:
    """Marks a method of a `Group` as a tool: its name, parameters and docstring are what the assistant gets."""
    def mark(method: F) -> F:
        method.tool = ToolInfo(title, reads, destroys, anything)  # type: ignore[attr-defined]
        return method

    return mark


@dataclass(frozen=True)
class Before:
    windows: dict[str, Node]  # by id
    line: int  # the newest one of the console


class Session:
    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.lookup = Lookup(ctx)
        self.steps = Steps(ctx)
        self._seen: dict[tuple[str, str], str] = {}  # the etag of each file of a suite as the assistant knows it

    @property
    def client(self) -> Client:
        return self.ctx.connection.client

    def read_file(self, name: str) -> str:
        """The text of a file of the suite, which the assistant knows from now on."""
        file = self.ctx.suites.read(name)
        self._seen[str(self.ctx.suites.suite.path), name] = file["etag"]
        return str(file["text"])

    def write_file(self, name: str, text: str, there: bool) -> None:
        """Write a file of the suite; one that is there only as the assistant knows it: the user works in it too."""
        key = str(self.ctx.suites.suite.path), name
        if there and key not in self._seen:
            raise AppError(f"{name} is there already. Read it first (read_file), then write what it shall be.")
        try:
            self._seen[key] = self.ctx.suites.write(name, text, self._seen[key] if there else None)["etag"]
        except FileChanged:
            raise AppError(f"{name} was changed since you read it, by the user or by one of your tools. Read it again "
                           "(read_file), and put your change into what is there now.") from None

    @contextmanager
    def script(self) -> Iterator[tuple[ScriptModule, list[report.Entry]]]:
        """`m`, the same as in a script, and what it reports. For one tool at a time, and not while something runs."""
        with holding(self.ctx.assistant.doing):
            self.ctx.activity.must_not_run(RECORDING, SCRIPT, TESTS)
            client = self.client
            entries: list[report.Entry] = []
            before = report.current()
            reporter = report.Reporter(entries.append)
            reporter.folder = self.ctx.suites.folder  # where data and pictures are
            reporter.checkpoint = go_on
            report.install(reporter)
            try:
                yield ScriptModule(client), entries
            finally:
                report.install(before)

    def act(self, target: Target, action: str, args: dict[str, Any] | None = None, timeout: float = 5) -> str:
        """Do what a script's `m.<action>(…)` does, keep it as a step, and tell what came of it."""
        args = args or {}
        with self.script() as (m, _):
            before = self.look()
            event = self.steps.event(action, self.lookup.reference(target), args)
            if args.get("text") and is_secret(self.ctx.objects.values(target.id)):
                event = self.steps.masked(event)
            m.timeout = timeout
            getattr(m, action)(event.object.query, **{KEYWORDS.get(k, k): v for k, v in args.items()})
            number = self.steps.keep(event)
            line = self.steps.line(event)
            self.ctx.assistant.did(line)
            return "\n".join([f"Done (step {number}): {line}", *self.consequences(before)])

    def look(self) -> Before:
        """How things are now, for `consequences`."""
        return Before({n.id: n for n in self.lookup.windows()}, self.ctx.console.last())

    def consequences(self, before: Before) -> list[str]:
        """What became of an action: windows that came and went, what the application said, and its end."""
        self.ctx.objects.settle()
        said = [f"The application says ({line['detail']}): {line['text']}" for line in self.ctx.console.since(before.line)
                if line["stream"] == "app"][:MAX_SAID]
        state = self.ctx.connection.state()
        if state["state"] != "connected":
            return [*said, f"The application is gone. {state['message']}".strip()]
        now = {n.id: n for n in self.lookup.windows()}
        for node in (n for i, n in now.items() if i not in before.windows):
            self._remember(node)
        return [*(f"Opened: {self.lookup.line(n)}" for i, n in now.items() if i not in before.windows),
                *(f"Closed: {n.type} {n.name or n.label}".rstrip() for i, n in before.windows.items() if i not in now),
                *said]

    def _remember(self, node: Node) -> None:
        """Know the query of a window that opened, for a check that it is closed again."""
        try:
            self.lookup.reference(Target(node.id, node))
        except (grpc.RpcError, AppError):  # it is gone already
            pass

    def reference(self, target: Target, without: tuple[str, ...] = ()) -> ObjectRef:
        return self.lookup.reference(target, without)


class Group:
    """Tools that belong together. Their errors are told to the assistant as they are, so they say what to do next."""

    def __init__(self, session: Session):
        self.session = session
        self.ctx = session.ctx
        self.lookup = session.lookup


def one_of(value: str, choices: tuple[str, ...], what: str) -> str:
    if value not in choices:
        raise AppError(f"There is no {what} {value!r}. Choose one of: {', '.join(choices)}.")
    return value
