"""Specter for Python: what a test script needs, and what connects to an application."""
from specter.client import (
    Client,
    ClientException,
    ConnectionLost,
    attach_to_existing_process,
    attach_to_new_process,
)
from specter.proto.specter_pb2 import Anchor
from specter.scripts import Item, ReplayError, ScriptModule, run
from specter.scripts.qt_compat import QPoint, Qt

__version__ = "0.2.0"

__all__ = [
    "Anchor",
    "Client",
    "ClientException",
    "ConnectionLost",
    "Item",
    "QPoint",
    "Qt",
    "ReplayError",
    "ScriptModule",
    "attach_to_existing_process",
    "attach_to_new_process",
    "run",
]
