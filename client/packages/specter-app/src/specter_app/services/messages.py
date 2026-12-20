"""What the application says of itself (qWarning, qCritical), in the console. A script tells it itself while it runs."""
from __future__ import annotations

from typing import Any

from google.protobuf.empty_pb2 import Empty

from specter.client import Client, StreamReader
from specter.scripts.run import level_of
from specter_app.services.activity import SCRIPT, TESTS, Activity
from specter_app.services.connection import ConnectionService
from specter_app.services.console import ConsoleService


class AppMessages:
    def __init__(self, connection: ConnectionService, console: ConsoleService, activity: Activity):
        self._console, self._activity = console, activity
        self._reader: StreamReader | None = None
        connection.on_connected.append(self._connected)
        connection.on_lost.append(lambda reason: self._stop())

    def _connected(self, client: Client) -> None:
        self._stop()
        # A server without messages ends the stream at once, with an error that says nothing to the user.
        self._reader = StreamReader(client.application_stub.ListenMessages(Empty()), self._told)

    def _told(self, message: Any) -> None:
        if self._activity.current not in (SCRIPT, TESTS):
            self._console.add("app", message.text, detail=level_of(message))

    def _stop(self) -> None:
        reader, self._reader = self._reader, None
        if reader is not None:
            reader.stop()
