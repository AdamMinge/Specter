"""The selected object: its properties as they change, its picture, and picking another one by pointing at it."""
from __future__ import annotations

import logging
import struct
import threading
import time
from typing import Any

import grpc
from google.protobuf.empty_pb2 import Empty

from specter.client import Client, StreamReader, convert_from_value
from specter.proto.specter_pb2 import ObjectId
from specter_app.errors import AppError, Missing
from specter_app.events import EventHub, Send, Service, numbers
from specter_app.services.connection import ConnectionService
from specter_app.services.objects import CALL_TIMEOUT_S, ObjectService, jsonable
from specter_app.services.places import Places

log = logging.getLogger(__name__)

# Pointing: the widget under the pointer is taken once the pointer has stayed on it this long.
DWELL_S = 1.2
KEPT_PICTURES = 4
LEAVE_TIMEOUT_S = 2.0


class InspectorService(Service):
    def __init__(self, hub: EventHub, connection: ConnectionService, objects: ObjectService, dwell: float = DWELL_S):
        super().__init__(hub)
        self._connection = connection
        self._objects = objects
        self._dwell = dwell
        self._selected: str | None = None
        self._scope = "object"  # or "window": what the picture shows
        self._selection = 0  # grows with every selection: what belongs to an older one is dropped
        self._streams: list[StreamReader] = []
        self._pictures: dict[int, bytes] = {}
        self._numbers = numbers()
        self._places = Places(connection, objects)  # as they are in the picture
        self._preview: dict[str, Any] | None = None
        self._window: str | None = None
        self._marking = False
        self._marker_stream: StreamReader | None = None
        self._marked: Client | None = None  # the application with the marker in it
        self._pointed: tuple[str, float] | None = None
        connection.on_lost.append(self._lost)

    def snapshot(self, send: Send) -> None:
        with self._lock:
            send({"type": "marker", "on": self._marking})
            send({"type": "preview", "preview": self._preview})

    def _lost(self, reason: str) -> None:
        with self._lock:
            marked = self._marked if self._marking and not reason else None
            self._selected, self._marking, self._pointed, self._preview = None, False, None, None
            self._marked, self._places = None, Places(self._connection, self._objects)
            self._selection += 1
            streams, self._streams = self._streams, []
            if self._marker_stream is not None:
                streams.append(self._marker_stream)
                self._marker_stream = None
            self._hub.publish({"type": "marker", "on": False})
            self._hub.publish({"type": "preview", "preview": None})
        for stream in streams:
            stream.stop()
        if marked is not None:  # left on purpose: it runs on, and must not keep the overlay
            try:
                self._marker_call(marked, "Stop", LEAVE_TIMEOUT_S)
            except grpc.RpcError:
                log.warning("the marker could not be taken off the application", exc_info=True)

    # ---- the selected object ------------------------------------------------------

    def select(self, object_id: str | None, scope: str = "object") -> dict[str, Any] | None:
        """Make it the selected object and answer with all about it; changes follow as messages."""
        with self._lock:
            self._selection += 1
            selection = self._selection
            self._selected, self._scope = object_id, scope
            streams, self._streams = self._streams, []
        for stream in streams:
            stream.stop()
        if object_id is None:
            with self._lock:
                self._preview = None
                self._hub.publish({"type": "preview", "preview": None})
            return None
        client = self._connection.client
        answer = self._objects.describe(object_id)  # first: it fails for an object that is gone
        window = self._places.window_of(object_id)
        target = window if scope == "window" else object_id
        streams = [
            StreamReader(client.object_stub.ListenPropertiesChanges(ObjectId(id=object_id)),
                         on_data=lambda change: self._property(selection, object_id, change)),
            StreamReader(client.preview_stub.ListenPreview(ObjectId(id=target)),
                         on_data=lambda message: self._picture(selection, object_id, target, bytes(message.image)),
                         on_error=lambda error: self._picture(selection, object_id, target, b"")),
        ]
        with self._lock:
            if selection == self._selection:
                self._streams, self._window, streams = streams, window, []
        for stream in streams:  # another object was selected meanwhile
            stream.stop()
        # After the stream was opened, so that no change is missed between the two.
        return {**answer, "query": self._objects.lasting_query(object_id), "window": window,
                "properties": self._objects.properties(object_id)}

    def _property(self, selection: int, object_id: str, change: Any) -> None:
        kind = change.WhichOneof("change_type")
        data = getattr(change, kind)
        message: dict[str, Any] = {"op": "remove" if kind == "removed" else "set", "name": data.property_name}
        if kind != "removed":
            value = data.value if kind == "added" else data.new_value
            message["value"] = jsonable(convert_from_value(value))
        if kind == "added":
            message["read_only"] = data.read_only
        with self._lock:
            if selection == self._selection:
                self._hub.publish({"type": "properties", "object": object_id, "changes": [message]})

    # ---- its picture -------------------------------------------------------------------

    def _picture(self, selection: int, object_id: str, target: str, image: bytes) -> None:
        width, height = struct.unpack(">II", image[16:24]) if len(image) > 24 else (0, 0)
        with self._lock:
            last = self._pictures.get(self._preview["seq"]) if self._preview and self._preview["target"] == target else None
            if image != last:  # something moved, perhaps
                self._places = self._places.anew()
            places = self._places
        frame, scale = None, 1.0
        if image and object_id != target:
            try:
                frame, scale = places.frame(object_id, target, width)
            except (grpc.RpcError, AppError):
                pass
        with self._lock:
            if selection != self._selection:
                return
            seq = next(self._numbers)
            self._pictures[seq] = image
            for old in list(self._pictures)[:-KEPT_PICTURES]:
                del self._pictures[old]
            self._preview = {"object": object_id, "target": target, "seq": seq, "empty": not image,
                             "width": width, "height": height, "scale": scale, "frame": frame}
            self._hub.publish({"type": "preview", "preview": self._preview})

    def picture(self, seq: int) -> bytes:
        with self._lock:
            image = self._pictures.get(seq)
        if not image:
            raise Missing("There is no such picture any more.")
        return image

    def pick_at(self, x: float, y: float) -> str:
        """The innermost visible widget at a place of the shown picture (in its pixels)."""
        with self._lock:
            preview, places = self._preview, self._places
        if preview is None or preview["empty"]:
            raise AppError("There is no picture to point at.")
        return places.at(preview["target"], x, y, preview["width"])

    # ---- pointing at the application itself -----------------------------------------------

    def mark(self, on: bool) -> None:
        """While it is on, the widget under the pointer is selected; staying on one ends it."""
        client = self._connection.client
        with self._lock:
            if on == self._marking:
                return
            self._marking, self._pointed = on, None
            stream, self._marker_stream = self._marker_stream, None
        try:
            if on:
                stream = StreamReader(client.marker_stub.ListenSelectionChanges(Empty()),
                                      on_data=lambda m: self._pointing(m.id))
                with self._lock:
                    self._marker_stream, self._marked = stream, client
                self._marker_call(client, "Start")
                threading.Thread(target=self._watch_dwell, args=(stream,), name="specter-pick", daemon=True).start()
                stream = None  # it goes on
            else:
                self._marker_call(client, "Stop")
        except BaseException:
            with self._lock:  # it is off, as far as Specter can tell: so one can try again
                self._marking, self._marker_stream = False, None
            raise
        finally:
            if stream is not None:
                stream.stop()
            with self._lock:
                self._hub.publish({"type": "marker", "on": self._marking})

    @staticmethod
    def _marker_call(client: Client, name: str, timeout: float = CALL_TIMEOUT_S) -> None:
        try:
            getattr(client.marker_stub, name)(Empty(), timeout=timeout)
        except grpc.RpcError as e:
            if e.code() is not grpc.StatusCode.INVALID_ARGUMENT:  # it is in that state already
                raise

    def _pointing(self, object_id: str) -> None:
        with self._lock:
            if not self._marking or object_id in ("", "0"):
                return
            self._pointed = (object_id, time.monotonic())
            self._hub.publish({"type": "picked", "id": object_id, "final": False})

    def _watch_dwell(self, stream: StreamReader) -> None:
        while True:
            time.sleep(0.05)
            with self._lock:
                if not self._marking or self._marker_stream is not stream:
                    return
                pointed = self._pointed
                if pointed is None or time.monotonic() - pointed[1] < self._dwell:
                    continue
            try:
                self.mark(False)
            except (grpc.RpcError, AppError):
                return
            self._hub.publish({"type": "picked", "id": pointed[0], "final": True})
            return
