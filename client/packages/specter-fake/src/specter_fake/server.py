"""The real protocol (`specter.proto`) over the fake application, with the real server's behaviour and error texts."""
from __future__ import annotations

import os
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import grpc
from google.protobuf.empty_pb2 import Empty

from specter.client.ports import TOKEN_ENV, TOKEN_KEY
from specter.client.utils import convert_from_value, convert_to_value
from specter.proto import specter_pb2 as pb
from specter.proto import specter_pb2_grpc as rpc
from specter_fake.app import FakeApp
from specter_fake.items import (
    ColumnMissing,
    ItemMissing,
    ItemNotUnique,
    Way,
    bounds,
    by_text,
    column_of,
    has_items,
    header,
    parent_text,
    row_at,
    rows,
    text_path,
    walk,
    way_of,
)
from specter_fake.model import FakeObject, Refused, place
from specter_fake.paint import picture

POLL_S = 0.05
VERSION = "0.2.0"
CAPABILITIES = ("items", "method-results", "grab", "object-at", "bounds", "get-property", "occurrence", "quit", "messages",
                "item-text", "drag-drop", "real-input")
ITEMS_AT_ONCE = 1000


def _ids(objects: list[FakeObject]) -> pb.ObjectIds:
    return pb.ObjectIds(ids=[pb.ObjectId(id=o.id) for o in objects])


def _rect(where: tuple[int, int, int, int]) -> pb.Rect:
    return pb.Rect(x=where[0], y=where[1], width=where[2], height=where[3])


class Recorder:
    """The queue between the user of the application and the one client that listens."""

    def __init__(self, app: FakeApp, old: bool = False):
        self.app = app
        self.old = old
        self.lock = threading.Lock()
        self.events: deque[pb.RecordedEvent] = deque()
        self.recording = False
        self.session = 0  # a new Start, or a new listener, makes the streams before it end
        self.listener = 0
        self._seq = 0
        self._started = 0.0

    def start(self) -> None:
        with self.lock:
            if not self.recording:
                self.recording, self.session, self._seq, self._started = True, self.session + 1, 0, time.monotonic()
                self.events.clear()

    def record(self, obj: FakeObject | None, action: str, args: dict[str, Any], raw: bool = False) -> None:
        """Note what the user is about to do; call it before the application reacts, as the real recorder does."""
        ref = pb.RecordedObjectRef()
        if obj is not None:
            if not self.old:
                args = self.app.described(obj, action, args)
            text = next((str(obj.get(k)) for k in ("text", "title", "windowTitle", "placeholderText")
                         if obj.get(k) and not (k == "text" and obj.kind == "QLineEdit")), "")
            ref = pb.RecordedObjectRef(query=self._query(obj), context={
                "type": obj.kind, "objectName": obj.name, "text": text, "windowTitle": "Person form"})
        with self.lock:
            if not self.recording:
                return
            self._seq += 1
            event = pb.RecordedEvent(seq=self._seq, t_ms=int((time.monotonic() - self._started) * 1000), action=action,
                                     object=ref, raw=raw)
            for key, value in args.items():
                event.args[key].CopyFrom(convert_to_value(value))
            self.events.append(event)

    def _query(self, obj: FakeObject) -> str:
        query = self.app.recorded(obj)
        alike = self.app.find(query)
        if self.old or len(alike) == 1 or obj not in alike:
            return query
        return f'{{"occurrence":{alike.index(obj) + 1},{query[1:]}'


class _Services(rpc.ObjectServiceServicer, rpc.PreviewerServiceServicer, rpc.MarkerServiceServicer,
                rpc.RecorderServiceServicer, rpc.MouseServiceServicer, rpc.KeyboardServiceServicer):
    def __init__(self, app: FakeApp, recorder: Recorder):
        self.app = app
        self.recorder = recorder
        self.old = recorder.old
        self.marking = False
        self.picked: list[str] = []
        self.on_marking: Callable[[], None] | None = None
        self.on_recording: Callable[[], None] | None = None

    def _object(self, object_id: str, context: grpc.ServicerContext) -> FakeObject:
        found = self.app.by_id(object_id)
        if found is None:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "There is not object for passed id")
        assert found is not None
        return found

    # ---- objects ------------------------------------------------------------------

    def GetTree(self, request: Any, context: Any) -> pb.ObjectTree:
        def node(obj: FakeObject) -> pb.ObjectNode:
            return pb.ObjectNode(object_id=pb.ObjectId(id=obj.id), children=[node(c) for c in obj.children])

        with self.app.lock:
            roots = [self._object(request.id, context)] if request.HasField("id") else self.app.roots
            return pb.ObjectTree(roots=[node(r) for r in roots])

    def Find(self, request: Any, context: Any) -> pb.ObjectIds:
        try:
            return _ids(self.app.find(request.query, self.old))
        except Refused as e:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        raise AssertionError  # `abort` has raised

    def GetObjectQuery(self, request: Any, context: Any) -> pb.ObjectSearchQuery:
        return pb.ObjectSearchQuery(query=self.app.query(self._object(request.id, context)))

    def GetParent(self, request: Any, context: Any) -> pb.ObjectId:
        parent = self._object(request.id, context).parent
        return pb.ObjectId(id=parent.id if parent else "0")  # as the real server says it

    def GetChildren(self, request: Any, context: Any) -> pb.ObjectIds:
        return _ids(self._object(request.id, context).children)

    def CallMethod(self, request: Any, context: Any) -> pb.MethodResult:
        obj = self._object(request.object_id.id, context)
        try:
            args = self.app.arguments(obj, request.method_name, [convert_from_value(v) for v in request.arguments])
            if self.old:  # it is queued there: the answer comes before the method runs
                threading.Timer(0.01, self.app.call, (obj, request.method_name, args)).start()
                return pb.MethodResult()
            value = self.app.call(obj, request.method_name, args)
        except Refused as e:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        return pb.MethodResult(value=convert_to_value(value), finished=True)

    def UpdateProperty(self, request: Any, context: Any) -> Empty:
        obj = self._object(request.object_id.id, context)
        try:
            self.app.set_property(obj, request.property_name, convert_from_value(request.value))
        except Refused as e:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        return Empty()

    def GetMethods(self, request: Any, context: Any) -> pb.Methods:
        obj = self._object(request.id, context)
        return pb.Methods(methods=[pb.Method(method_name=name, parameters=[
            pb.Parameter(parameter_name=p, default_value=convert_to_value(default)) for p, default in parameters])
            for name, parameters in obj.methods.items()])

    def _properties(self, obj: FakeObject) -> dict[str, Any]:
        with self.app.lock:
            return {name: obj.get(name) for name in sorted(obj.properties)}

    def GetProperties(self, request: Any, context: Any) -> pb.Properties:
        obj = self._object(request.id, context)
        return pb.Properties(properties=[
            pb.Property(property_name=name, value=convert_to_value(value), read_only=name in obj.read_only)
            for name, value in self._properties(obj).items()])

    def GetProperty(self, request: Any, context: Any) -> pb.Property:
        self._new(context)
        obj, name = self._object(request.object_id.id, context), request.property_name
        values = self._properties(obj)
        if name not in values:
            context.abort(grpc.StatusCode.NOT_FOUND, f"Property '{name}' was not found.")
        return pb.Property(property_name=name, value=convert_to_value(values[name]), read_only=name in obj.read_only)

    def _new(self, context: Any) -> None:
        """Called first by what an old server does not have."""
        if self.old:
            context.abort(grpc.StatusCode.UNIMPLEMENTED, "Method not implemented!")

    # ---- entries of tables, lists, trees, combo boxes and menus ------------------------

    def _view(self, object_id: str, context: Any) -> FakeObject:
        self._new(context)
        obj = self._object(object_id, context)
        if not has_items(obj):
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"{obj.kind} has no items.")
        return obj

    def _item(self, obj: FakeObject, way: Way, column: int) -> pb.Item:
        row = row_at(obj, way)
        text = row.texts[column] if column < len(row.texts) else ""
        current = way == ((obj.properties["currentIndex"],) if obj.kind == "QComboBox" else obj.current)
        item = pb.Item(row=way[-1], column=column, parent=parent_text(way), text=text, path=text_path(obj, way),
                       selected=way in obj.selection, current=current, enabled=bool(obj.get("enabled")), expanded=row.expanded,
                       children=len(row.children) if column == 0 else 0)
        if column == 0 and row.checked is not None:
            item.check = pb.Item.CHECKED if row.checked else pb.Item.UNCHECKED
        if text.isdigit():
            item.value.CopyFrom(convert_to_value(int(text)))
        if (where := bounds(obj, way, column)) is not None:
            item.bounds.CopyFrom(_rect(where))
        return item

    def GetItems(self, request: Any, context: Any) -> pb.ItemsPage:
        obj = self._view(request.object_id.id, context)
        with self.app.lock:
            try:
                parent = way_of(request.parent)
                level = row_at(obj, parent).children if parent else rows(obj)
            except ItemMissing:
                context.abort(grpc.StatusCode.NOT_FOUND, f"There is no item '{request.parent}'.")
            columns = max(1, len(header(obj)))
            last = request.first_row + min(request.rows or ITEMS_AT_ONCE, ITEMS_AT_ONCE)
            ways: list[Way] = []
            for n in range(request.first_row, min(last, len(level))):
                ways.append((*parent, n))
                if request.below:
                    ways.extend(walk(obj, (*parent, n)))
            return pb.ItemsPage(row_count=len(level), column_count=columns, columns=header(obj),
                                items=[self._item(obj, way, column) for way in ways for column in range(columns)])

    def FindItem(self, request: Any, context: Any) -> pb.Item:
        obj = self._view(request.object_id.id, context)
        with self.app.lock:
            try:
                column = column_of(obj, convert_from_value(request.column) if request.HasField("column") else None)
                return self._item(obj, by_text(obj, request.path, column), column)
            except ItemMissing:
                context.abort(grpc.StatusCode.NOT_FOUND, f"There is no item '{request.path}'.")
            except ItemNotUnique:
                context.abort(grpc.StatusCode.FAILED_PRECONDITION, f"Several items are called '{request.path}'.")
            except ColumnMissing as e:
                context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        raise AssertionError  # `abort` has raised

    # ---- places on the screen -----------------------------------------------------------

    def ObjectAt(self, request: Any, context: Any) -> pb.ObjectId:
        self._new(context)
        found = self.app.at(request.x, request.y)
        return pb.ObjectId(id=found.id if found is not None else "")

    def GetBounds(self, request: Any, context: Any) -> pb.Bounds:
        self._new(context)
        obj = self._object(request.id, context)
        where = place(obj)
        if where is None:  # an entry of a menu has a place as long as the menu is open, and menus do not open here
            if obj.kind == "QAction":
                return pb.Bounds()
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "There is not widget for passed id")
        assert where is not None
        return pb.Bounds(rect=_rect(where), visible=bool(obj.get("visible")))

    def ListenPropertiesChanges(self, request: Any, context: Any) -> Iterator[pb.PropertyChange]:
        obj = self._object(request.id, context)
        known = self._properties(obj)
        while context.is_active():
            time.sleep(POLL_S)
            now = self._properties(obj)
            for name in known.keys() - now.keys():
                yield pb.PropertyChange(removed=pb.PropertyRemoved(property_name=name))
            for name, value in now.items():
                if name not in known:
                    yield pb.PropertyChange(added=pb.PropertyAdded(
                        property_name=name, value=convert_to_value(value), read_only=name in obj.read_only))
                elif known[name] != value:
                    yield pb.PropertyChange(updated=pb.PropertyUpdated(
                        property_name=name, old_value=convert_to_value(known[name]), new_value=convert_to_value(value)))
            known = now

    def ListenTreeChanges(self, request: Any, context: Any) -> Iterator[pb.TreeChange]:
        known: dict[str, tuple[str, str]] = {}  # id: (parent id, query)
        while context.is_active():
            with self.app.lock:
                now = {o.id: (o.parent.id if o.parent else "0", self.app.query(o)) for o in self.app.objects()}
            for gone in reversed([i for i in known if i not in now]):  # children before their parents
                yield pb.TreeChange(removed=pb.ObjectRemoved(object_id=pb.ObjectId(id=gone)))
                del known[gone]
            for object_id, (parent, query) in now.items():
                before = known.get(object_id)
                known[object_id] = (parent, query)
                if before is None:
                    yield pb.TreeChange(added=pb.ObjectAdded(object_id=pb.ObjectId(id=object_id),
                                                             parent_id=pb.ObjectId(id=parent)))
                if before is None or before[1] != query:
                    yield pb.TreeChange(renamed=pb.ObjectRenamed(object_id=pb.ObjectId(id=object_id),
                                                                 object_query=pb.ObjectSearchQuery(query=query)))
                if before is not None and before[0] != parent:
                    yield pb.TreeChange(reparented=pb.ObjectReparented(object_id=pb.ObjectId(id=object_id),
                                                                       parent_id=pb.ObjectId(id=parent)))
            time.sleep(POLL_S)

    # ---- pictures and picking -----------------------------------------------------------

    def ListenPreview(self, request: Any, context: Any) -> Iterator[pb.PreviewImage]:
        obj = self._object(request.id, context)
        last: bytes | None = None
        while context.is_active():
            with self.app.lock:
                image = picture(obj) if self.app.by_id(obj.id) is obj else b""
            if image != last:
                last = image
                yield pb.PreviewImage(image=image)
            time.sleep(POLL_S)

    def Grab(self, request: Any, context: Any) -> pb.Picture:
        self._new(context)
        obj, part = self._object(request.object_id.id, context), request.part
        if not obj.is_widget:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "There is not widget for passed id")
        with self.app.lock:
            image = picture(obj, (part.x, part.y, part.width, part.height) if request.HasField("part") else None)
        return pb.Picture(image=image, scale=1.0)

    def ListenSelectionChanges(self, request: Any, context: Any) -> Iterator[pb.ObjectId]:
        seen = len(self.picked)
        while context.is_active():
            while seen < len(self.picked):
                seen += 1
                yield pb.ObjectId(id=self.picked[seen - 1])
            time.sleep(POLL_S)

    # `Start` and `Stop` exist in two services: see _Marker.

    # ---- recording and replaying ----------------------------------------------------------

    def ListenEvents(self, request: Any, context: Any) -> Iterator[pb.RecordedEvent]:
        recorder = self.recorder
        with recorder.lock:
            if not recorder.recording:
                context.abort(grpc.StatusCode.FAILED_PRECONDITION, "recorder is not recording")
            recorder.listener += 1
            listener, session = recorder.listener, recorder.session
        context.send_initial_metadata(())
        while context.is_active():
            with recorder.lock:
                if (listener, session) != (recorder.listener, recorder.session):
                    return
                events, ended = list(recorder.events), not recorder.recording
                recorder.events.clear()
            yield from events
            if ended:
                return
            time.sleep(POLL_S)

    def Perform(self, request: Any, context: Any) -> pb.RecorderAck:
        args = {key: convert_from_value(value) for key, value in request.args.items()}
        if self.old and ("item" in args or request.action == "dragDrop"):
            return pb.RecorderAck(ok=False, error=f"action '{request.action}' is not supported by the object")
        try:
            self.app.perform(self.app.by_id(request.object_id.id), request.action, args)
        except Refused as e:
            return pb.RecorderAck(ok=False, error=str(e))
        except (KeyError, TypeError, ValueError) as e:
            return pb.RecorderAck(ok=False, error=f"invalid arguments for '{request.action}': {e}")
        return pb.RecorderAck(ok=True)

    # ---- mouse and keyboard ----------------------------------------------------------------------

    def ClickOnObject(self, request: Any, context: Any) -> Empty:
        self.app.call(self._object(request.object_id.id, context), "click", [])
        return Empty()

    def HoverOverObject(self, request: Any, context: Any) -> Empty:
        self._object(request.object_id.id, context)
        return Empty()

    def EnterTextIntoObject(self, request: Any, context: Any) -> Empty:
        self.app.perform(self._object(request.object_id.id, context), "typeText", {"text": request.text})
        return Empty()

    def ClickButton(self, request: Any, context: Any) -> Empty:
        if not self.old and request.button == pb.LEFT:
            self.app.click_at(request.offset.x, request.offset.y)
        return Empty()

    def EnterText(self, request: Any, context: Any) -> Empty:
        if not self.old:
            self.app.type_text(request.text)
        return Empty()

    def TapKey(self, request: Any, context: Any) -> Empty:
        if not self.old and not (request.ctrl or request.alt or request.meta):
            self.app.press_key(request.key_code, request.shift)
        return Empty()

    def _nothing(self, request: Any, context: Any) -> Empty:
        return Empty()

    PressButton = ReleaseButton = MoveCursor = ScrollWheel = PressKey = ReleaseKey = _nothing

    def Start(self, request: Any, context: Any) -> pb.RecorderAck:
        self.recorder.start()
        if self.on_recording:
            self.on_recording()
        return pb.RecorderAck(ok=True)

    def Stop(self, request: Any, context: Any) -> pb.RecorderAck:
        self.recorder.recording = False
        return pb.RecorderAck(ok=True)


class _Application(rpc.ApplicationServiceServicer):
    """The application as a whole. An old server does not have this service."""

    def __init__(self, app: FakeApp):
        self.app = app

    def GetInfo(self, request: Any, context: Any) -> pb.ServerInfo:
        return pb.ServerInfo(version=VERSION, qt_version="6.8.0", application="Person form", pid=os.getpid(),
                             capabilities=CAPABILITIES)

    def Quit(self, request: Any, context: Any) -> Empty:
        self.app.quit()
        return Empty()

    def ListenMessages(self, request: Any, context: Any) -> Iterator[pb.AppMessage]:
        told = len(self.app.messages)
        context.send_initial_metadata(())  # so that a client can tell that it is listened to
        while context.is_active():
            while told < len(self.app.messages):
                level, text, t_ms = self.app.messages[told]
                told += 1
                yield pb.AppMessage(level=level, text=text, category="default", t_ms=t_ms)
            time.sleep(POLL_S)


class _Marker(rpc.MarkerServiceServicer):
    def __init__(self, services: _Services):
        self.services = services
        self.ListenSelectionChanges = services.ListenSelectionChanges

    def Start(self, request: Any, context: Any) -> Empty:
        if self.services.marking:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The start cannot be triggered, the marker is already working")
        self.services.marking = True
        if self.services.on_marking:
            self.services.on_marking()
        return Empty()

    def Stop(self, request: Any, context: Any) -> Empty:
        if not self.services.marking:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The stop cannot be triggered, the marker is already stopped")
        self.services.marking = False
        return Empty()


class _OnlyWithToken(grpc.ServerInterceptor):
    def __init__(self, token: str):
        self._token = token

        def refuse(request: Any, context: grpc.ServicerContext) -> None:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, f"This server asks for its token ({TOKEN_ENV}).")

        self._no = grpc.unary_unary_rpc_method_handler(refuse)

    def intercept_service(self, continuation: Any, details: grpc.HandlerCallDetails) -> Any:
        return continuation(details) if dict(details.invocation_metadata).get(TOKEN_KEY) == self._token else self._no


class FakeServer:
    """`start()` listens on a port of this computer; everything then runs on background threads.

    `old`: behave like a server from before `ServerInfo.capabilities`, without anything that came with them.
    `token`: answer only those who send it.
    """

    def __init__(self, app: FakeApp | None = None, host: str = "127.0.0.1", port: int = 0, old: bool = False, token: str = ""):
        self.app = app or FakeApp()
        self.old = old
        self.recorder = Recorder(self.app, old)
        self.services = _Services(self.app, self.recorder)
        self.host = host
        self.port = port
        self._token = token
        self._server: grpc.Server | None = None

    def start(self) -> int:
        self._threads = ThreadPoolExecutor(max_workers=32)
        server = self._server = grpc.server(self._threads, options=[("grpc.so_reuseport", 0)],
                                            interceptors=[_OnlyWithToken(self._token)] if self._token else [])
        for register in (rpc.add_ObjectServiceServicer_to_server, rpc.add_PreviewerServiceServicer_to_server,
                         rpc.add_RecorderServiceServicer_to_server, rpc.add_MouseServiceServicer_to_server,
                         rpc.add_KeyboardServiceServicer_to_server):
            register(self.services, server)
        rpc.add_MarkerServiceServicer_to_server(_Marker(self.services), server)
        if not self.old:
            rpc.add_ApplicationServiceServicer_to_server(_Application(self.app), server)
        self.port = server.add_insecure_port(f"{self.host}:{self.port}")
        if not self.port:
            raise OSError("the port is in use")
        server.start()
        return self.port

    def stop(self) -> None:
        if self._server is not None:
            self._server.stop(0).wait()
            self._server = None
            self._threads.shutdown(wait=False)  # gRPC leaves that to whoever made it

    def pick(self, name: str) -> None:
        """The pointer moves over a widget while the marker is on."""
        self.services.picked.append(self.app.named(name).id)
