"""Where objects are in the picture of their window, and what is at a place of it."""
from __future__ import annotations

import re
from typing import Any

import grpc

from specter.proto.specter_pb2 import ObjectId, Offset
from specter_app.errors import AppError
from specter_app.services.connection import ConnectionService
from specter_app.services.objects import CALL_TIMEOUT_S, Node, ObjectService

Place = dict[str, float]  # x, y, width, height
_WINDOW_TYPES = re.compile(r"(Dialog|Window|Wizard|MessageBox)$")


class Places:
    """What was asked for is remembered until something may have moved: make a new one then, with `anew`."""

    def __init__(self, connection: ConnectionService, objects: ObjectService, placeless: set[str] | None = None):
        self._connection, self._objects = connection, objects
        self._known: dict[str, Place | None] = {}  # in the parent
        self._bounds: dict[str, Place | None] = {}  # on the screen
        self._placeless = set() if placeless is None else placeless  # types without a place: actions, layouts, timers, …

    def anew(self) -> Places:
        return Places(self._connection, self._objects, self._placeless)

    def window_of(self, object_id: str) -> str:
        """The window the object is in: the nearest dialog or window around it, else the outermost widget."""
        ancestors = self._objects.ancestors(object_id)
        for node in ancestors:
            if node.parent is None or _WINDOW_TYPES.search(node.type):
                return node.id
        return ancestors[-1].id if ancestors else object_id

    def frame(self, object_id: str, window: str, image_width: int) -> tuple[Place | None, float]:
        """Where the object is in the picture of its window, in the picture's pixels, and how many of those a point has."""
        if self._connection.client.has("bounds"):
            place, around = self._on_screen(object_id), self._on_screen(window)
            scale = image_width / around["width"] if around and around["width"] else 1.0
            if place is None or around is None:
                return None, scale
            x, y = place["x"] - around["x"], place["y"] - around["y"]
            return _scaled(x, y, place["width"], place["height"], scale), scale
        logical = (self._in_parent(window) or {}).get("width") or 0
        scale = image_width / logical if logical else 1.0
        x = y = width = height = 0.0
        for node in self._objects.ancestors(object_id):
            if node.id == window:
                break
            place = self._in_parent(node.id, node.type)
            if place is None:  # not a widget
                return None, scale
            if node.id == object_id:
                width, height = place["width"], place["height"]
            x, y = x + place["x"], y + place["y"]
        return _scaled(x, y, width, height, scale), scale

    def at(self, window: str, x: float, y: float, image_width: int) -> str:
        """The innermost visible widget at a place of the picture of `window` (in its pixels)."""
        if self._connection.client.has("object-at") and (found := self._seen_at(window, x, y, image_width)):
            return found
        logical = (self._in_parent(window) or {}).get("width")
        scale = image_width / logical if logical else 1.0
        x, y, current = x / scale, y / scale, window
        while True:
            hit = None
            for child in reversed(self._objects.children(current)):  # the last one is on top
                inside = self._inside(child, x, y)
                if inside is not None:
                    hit, (x, y) = child.id, inside
                    break
            if hit is None:
                return current
            current = hit

    def _seen_at(self, window: str, x: float, y: float, image_width: int) -> str:
        """What the application says is there; empty when another of its windows lies over this one."""
        around = self._on_screen(window)
        if around is None or not around["width"]:
            return ""
        scale = image_width / around["width"]
        spot = Offset(x=int(around["x"] + x / scale), y=int(around["y"] + y / scale))
        found = str(self._connection.client.object_stub.ObjectAt(spot, timeout=CALL_TIMEOUT_S).id)
        return found if any(node.id == window for node in self._objects.ancestors(found)) else ""

    def _on_screen(self, object_id: str) -> Place | None:
        if object_id in self._bounds:
            return self._bounds[object_id]
        node = self._objects.node(object_id)
        if node is not None and node.type in self._placeless:
            return None
        place: Place | None = None
        try:
            rect = self._connection.client.object_stub.GetBounds(ObjectId(id=object_id), timeout=CALL_TIMEOUT_S).rect
            place = {"x": rect.x, "y": rect.y, "width": rect.width, "height": rect.height}
        except grpc.RpcError as e:
            if e.code() is not grpc.StatusCode.INVALID_ARGUMENT:
                raise
            if node is not None:
                self._placeless.add(node.type)
        self._bounds[object_id] = place
        return place

    def _in_parent(self, object_id: str, kind: str = "") -> Place | None:
        """Where an object is in its parent. Every one is a call that brings all its properties, and a form can have
        hundreds of them: so it is asked for once for every picture, and never for a type that has no place."""
        if object_id in self._known:
            return self._known[object_id]
        if kind in self._placeless:
            return None
        place: Any = self._objects.values(object_id).get("geometry")
        if not isinstance(place, dict):
            place = None
            if kind:
                self._placeless.add(kind)
        self._known[object_id] = place
        return place

    def _inside(self, node: Node, x: float, y: float) -> tuple[float, float] | None:
        if not node.visible or _WINDOW_TYPES.search(node.type):  # a dialog is not part of its parent's picture
            return None
        try:
            place = self._in_parent(node.id, node.type)
        except (grpc.RpcError, AppError):  # it is gone
            return None
        if place is None or not (place["x"] <= x < place["x"] + place["width"]
                                 and place["y"] <= y < place["y"] + place["height"]):
            return None
        return x - place["x"], y - place["y"]


def _scaled(x: float, y: float, width: float, height: float, scale: float) -> Place:
    return {"x": x * scale, "y": y * scale, "width": width * scale, "height": height * scale}
