"""What a query finds in the application: for the one who writes it, or mends it."""
from __future__ import annotations

import json
import struct
from typing import Any

import grpc

from specter.record.queries import dump
from specter_app.errors import AppError, Missing
from specter_app.events import numbers
from specter_app.services.connection import ConnectionService
from specter_app.services.contents import Contents
from specter_app.services.objects import ObjectService
from specter_app.services.places import Places

MAX_SHOWN = 50  # objects that are told of one by one


class Finder:
    def __init__(self, connection: ConnectionService, objects: ObjectService, contents: Contents):
        self._connection, self._objects, self._contents = connection, objects, contents
        self._picture: tuple[int, bytes] = (0, b"")
        self._numbers = numbers()

    def look(self, query: str) -> dict[str, Any]:
        """The objects a query finds: how many (`count`), the first of them (`ids`), and a picture of the window where the
        first one that can be seen is, with their places in it (`frames`). When it finds none, `without` tells what it would
        find if one of its conditions were left out."""
        conditions = _conditions(query)
        ids = self._find(query)
        if not ids:
            return {"count": 0, "ids": [], "picture": None, "frames": {},
                    "without": [{"part": part, "count": len(self._find(dump(rest)))} for part, rest in conditions]}
        picture, frames = self._shown(ids[:MAX_SHOWN])
        return {"count": len(ids), "ids": ids[:MAX_SHOWN], "picture": picture, "frames": frames, "without": []}

    def picture(self, seq: int) -> bytes:
        if seq != self._picture[0] or not self._picture[1]:
            raise Missing("There is no such picture any more.")
        return self._picture[1]

    def _find(self, query: str) -> list[str]:
        try:
            return self._objects.find(query)
        except grpc.RpcError as e:
            if e.code() is grpc.StatusCode.INVALID_ARGUMENT:
                raise AppError(f"The application does not understand this query: {e.details()}") from e
            raise

    def _shown(self, ids: list[str]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        seen = [i for i in ids if (node := self._objects.node(i)) is not None and node.widget and node.visible]
        if not seen:
            return None, {}
        places = Places(self._connection, self._objects)
        window = places.window_of(seen[0])
        try:
            image, _ = self._contents.picture(window)
            width, height = struct.unpack(">II", image[16:24]) if len(image) > 24 else (0, 0)
            if not width:
                return None, {}
            frames = {i: places.frame(i, window, width)[0] for i in seen if places.window_of(i) == window}
        except (grpc.RpcError, AppError):  # it is gone, or about to be
            return None, {}
        self._picture = (next(self._numbers), image)
        return {"seq": self._picture[0], "width": width, "height": height}, {i: f for i, f in frames.items() if f is not None}


def _conditions(query: str) -> list[tuple[str, dict[str, Any]]]:
    """Every condition of the query ("type", "path", a property, …) with the query that does without it."""
    try:
        data = json.loads(query)
    except ValueError:
        data = None
    if not isinstance(data, dict) or not data:
        raise AppError('This is not a query. A query looks like {"type": "^QPushButton$"}.')
    properties = data.get("properties") or {}
    if not isinstance(properties, dict):
        raise AppError("The properties of a query are a name and a value each.")
    found = []
    for key in data:
        if key != "properties":
            found.append((key, {k: v for k, v in data.items() if k != key}))
    for name in properties:
        rest = {k: v for k, v in properties.items() if k != name}
        found.append((name, {**{k: v for k, v in data.items() if k != "properties"}, **({"properties": rest} if rest else {})}))
    return [(part, rest) for part, rest in found if rest]
