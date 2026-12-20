"""Everything the routes work with, put together."""
from __future__ import annotations

import shutil
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from specter.client import Program
from specter.client.attach import Injector
from specter.suite import AppConfig, Suite
from specter_app.events import EventHub, Service
from specter_app.services.activity import Activity
from specter_app.services.assistant import AssistantService
from specter_app.services.connection import ConnectionService
from specter_app.services.console import ConsoleService
from specter_app.services.contents import Contents
from specter_app.services.finding import Finder
from specter_app.services.inspector import InspectorService
from specter_app.services.messages import AppMessages
from specter_app.services.names_search import NamesSearch
from specter_app.services.objects import ObjectService
from specter_app.services.recorder import RecorderService
from specter_app.services.runs import RunService
from specter_app.services.scripts import ScriptService
from specter_app.services.suites import SuiteService
from specter_app.settings import SettingsStore

if TYPE_CHECKING:
    from mcp.server import MCPServer


@dataclass
class AppContext:
    home: Path
    hub: EventHub
    settings: SettingsStore
    connection: ConnectionService
    objects: ObjectService
    inspector: InspectorService
    suites: SuiteService
    names_search: NamesSearch
    contents: Contents
    finder: Finder
    recorder: RecorderService
    console: ConsoleService
    scripts: ScriptService
    runs: RunService
    assistant: AssistantService
    activity: Activity
    fake: bool = False
    home_is_temporary: bool = False
    # The page has something that is not saved (it says so through `POST /api/ui/unsaved`): closing the window asks.
    unsaved: bool = False
    # The app's own window (pywebview), once it exists; None in a browser or a test.
    window: Any = None

    @property
    def services(self) -> list[Service]:
        """In the order a page that connects hears of them."""
        return [self.connection, self.suites, self.names_search, self.objects, self.inspector, self.recorder, self.scripts,
                self.runs, self.console, self.assistant]

    @property
    def closers(self) -> list[Callable[[], None]]:
        """What the shutdown calls, in this order: no script and no application may outlive Specter."""
        return [self.assistant.close, self.names_search.close, self.runs.close, self.scripts.close, self.connection.close,
                self.recorder.close, self.suites.close, self.objects.close, self.console.close, *([self._remove_home] if self.home_is_temporary else [])]

    def _remove_home(self) -> None:
        shutil.rmtree(self.home, ignore_errors=True)


def make_context(home: Path, *, inject: Injector | None = None, fake: bool = False,
                 save_settings: bool = True) -> AppContext:
    """A context over the home folder. `inject` replaces putting the server library into an application."""
    hub, settings, activity = EventHub(), SettingsStore(home, save_settings), Activity()
    connection = ConnectionService(hub, settings, inject)
    objects = ObjectService(hub, connection)
    console = ConsoleService(hub)
    AppMessages(connection, console, activity)
    suites = SuiteService(hub, settings, objects, activity)
    if suites.problem:
        console.add("note", suites.problem)
    contents = Contents(connection, objects)
    recorder = RecorderService(hub, connection, objects, contents, suites, activity)
    context = AppContext(home, hub, settings, connection, objects, InspectorService(hub, connection, objects), suites,
                         NamesSearch(hub, connection, objects, suites, activity), contents, Finder(connection, objects, contents), recorder, console, ScriptService(hub, connection, suites, recorder, settings, console, activity),
                         RunService(hub, connection, suites, settings, console, activity),
                         AssistantService(hub, settings, console, home), activity, fake=fake)
    context.assistant.tools = lambda: _tools(context)
    return context


def _tools(context: AppContext) -> MCPServer:
    from mcp.server import MCPServer  # when an assistant comes: it takes half a second

    from specter_app.mcp.server import make_server
    from specter_app.mcp.session import Session

    return make_server(Session(context), MCPServer)


FAKE_APP_ARGS = "-m specter_fake --user"
DEMO_TEST = '''from specter import ScriptModule
import names


def main(m: ScriptModule):
    m.section("Add a person")
    m.setText(names.nameEdit, "Alice")
    m.setValue(names.ageSpin, 42)
    m.click(names.addButton)
    m.checkProperty(names.statusLabel, "text", "Added Alice")


if __name__ == "__main__":
    from specter import run

    run(main)
'''


def fake_context(home: Path | None = None) -> AppContext:
    """For development and end-to-end tests: a home of its own, with the fake application and a suite for it."""
    temporary = home is None
    home = home or Path(tempfile.mkdtemp(prefix="specter-fake-"))
    context = make_context(home, inject=lambda pid, library: None, fake=True)
    context.home_is_temporary = temporary
    context.settings.remember_app(Program(sys.executable, FAKE_APP_ARGS))
    if context.suites.current is None:
        suite = Suite.create(home / "people-suite")
        suite.set_app(AppConfig(sys.executable, FAKE_APP_ARGS))
        names = "".join(f"{name} = {query!r}\n" for name, query in {
            "nameEdit": '{"properties":{"objectName":"nameEdit"},"type":"^QLineEdit$"}',
            "ageSpin": '{"properties":{"objectName":"ageSpin"},"type":"^QSpinBox$"}',
            "addButton": '{"properties":{"objectName":"addButton"},"type":"^QPushButton$"}',
            "statusLabel": '{"properties":{"objectName":"statusLabel"},"type":"^QLabel$"}'}.items())
        suite.write("names.py", "# Object map generated by Specter. Edit a query here to fix a broken locator.\n" + names)
        suite.add_test("add_person", DEMO_TEST)
        context.suites.open(str(suite.path))
    return context
