"""Objects of the application as Python objects: their properties and methods are attributes."""
from __future__ import annotations

import difflib
import json
from collections.abc import Callable
from typing import Any, TypeVar

import grpc

from specter.client.client import Client, ConnectionLost, rpc_message
from specter.client.utils import convert_from_value, convert_to_value
from specter.proto.specter_pb2 import MethodCall, ObjectId, Property, PropertyRequest, PropertyUpdate
from specter.scripts.errors import ReplayError, symbol_of

WrapperT = TypeVar("WrapperT", bound="type[ObjectWrapper]")


class Text(str):
    """The text of a property. It can also be called, because Qt reads it that way: `edit.text` and `edit.text()`."""

    def __call__(self) -> str:
        return str(self)


class ObjectWrapper:
    _type_registry: dict[str, type[ObjectWrapper]] = {}

    def __init__(self, client: Client, object_id: str, object_query: str):
        self._client = client
        self._object_id = object_id
        self._object_query = object_query
        self._symbol = ""  # its name in the object map, when it was found by that
        self._method_names: set[str] | None = None
        self._property_names: set[str] | None = None

    @property
    def id(self) -> str:
        return self._object_id

    @property
    def query(self) -> str:
        return self._object_query

    @property
    def _name(self) -> str:
        return self._symbol or symbol_of(self._object_query)

    def _ask(self, call: Callable[[Any], Any], request: Any) -> Any:
        """One call to the application; what it refuses becomes an error in words."""
        try:
            return call(request)
        except ConnectionLost:
            raise
        except grpc.RpcError as e:
            raise ReplayError(f"{self._name}: {rpc_message(e)}") from None

    # What exists is asked once; values are read from the application every time.

    def _has_method(self, name: str) -> bool:
        if self._method_names is None:
            response = self._ask(self._client.object_stub.GetMethods, ObjectId(id=self._object_id))
            self._method_names = {m.method_name for m in response.methods}
        return name in self._method_names

    def _read_properties(self) -> dict[str, Property]:
        response = self._ask(self._client.object_stub.GetProperties, ObjectId(id=self._object_id))
        properties = {p.property_name: p for p in response.properties}
        self._property_names = set(properties)
        return properties

    def _property(self, name: str) -> Property | None:
        """A property as it is now; None when there is none of this name."""
        if not self._client.has("get-property"):
            return self._read_properties().get(name)
        try:
            found: Property = self._client.object_stub.GetProperty(
                PropertyRequest(object_id=ObjectId(id=self._object_id), property_name=name))
            return found
        except ConnectionLost:
            raise
        except grpc.RpcError as e:
            if e.code() is grpc.StatusCode.NOT_FOUND:
                return None
            raise ReplayError(f"{self._name}: {rpc_message(e)}") from None

    def _unknown(self, what: str, name: str) -> AttributeError:
        """Nothing is called like this; most often a letter is wrong."""
        known = {*(self._read_properties() if self._property_names is None else self._property_names or ())}
        if "method" in what:
            known |= self._method_names or set()
        close = difflib.get_close_matches(name, sorted(known), 1)
        return AttributeError(f"{self._name} has no {what} {name!r}." + (f" Did you mean {close[0]!r}?" if close else ""))

    def properties(self) -> dict[str, Any]:
        """Every property with its value now."""
        return {name: convert_from_value(p.value) for name, p in self._read_properties().items()}

    def _call_remote_method(self, method_name: str, *args: Any) -> Any:
        """What the method returns; None from a server that does not tell, and when it opened a dialog that is still there."""
        if not self._has_method(method_name):
            raise self._unknown("method", method_name)
        result = self._ask(self._client.object_stub.CallMethod, MethodCall(
            object_id=ObjectId(id=self._object_id), method_name=method_name,
            arguments=[convert_to_value(arg) for arg in args]))
        return convert_from_value(result.value)

    def _get_remote_property(self, property_name: str) -> Any:
        found = self._property(property_name)
        if found is None:
            raise self._unknown("property", property_name)
        value = convert_from_value(found.value)
        return Text(value) if isinstance(value, str) else value

    def _set_remote_property(self, property_name: str, value: Any) -> None:
        found = self._property(property_name)
        if found is None:
            raise self._unknown("property", property_name)
        if found.read_only:
            raise AttributeError(f"{property_name!r} of {self._name} is read-only.")
        self._ask(self._client.object_stub.UpdateProperty, PropertyUpdate(
            object_id=ObjectId(id=self._object_id), property_name=property_name, value=convert_to_value(value)))

    def getChildren(self) -> list[ObjectWrapper]:
        """The objects right below this one."""
        response = self._ask(self._client.object_stub.GetChildren, ObjectId(id=self._object_id))
        return [ObjectWrapper.create_wrapper_object(self._client, child.id) for child in response.ids]

    def getParent(self) -> ObjectWrapper | None:
        """The object this one belongs to; None for a window without a parent."""
        parent = self._ask(self._client.object_stub.GetParent, ObjectId(id=self._object_id))
        return ObjectWrapper.create_wrapper_object(self._client, parent.id) if parent.id not in ("", "0") else None

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):  # never a remote name; asking would not end while the object is being made or copied
            raise AttributeError(name)
        if self._has_method(name):
            return lambda *args: self._call_remote_method(name, *args)
        if self._property(name) is not None:
            return self._get_remote_property(name)
        if len(name) > 2 and name.startswith("is") and name[2].isupper():  # isChecked() reads the property `checked`
            found = self._property(name[2].lower() + name[3:])
            if found is not None and found.value.WhichOneof("kind") == "bool_value":
                return lambda: found.value.bool_value
        raise self._unknown("property or method", name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name.startswith("_") or isinstance(getattr(type(self), name, None), property):
            super().__setattr__(name, value)
        else:
            self._set_remote_property(name, value)

    def __repr__(self) -> str:
        return f"<{type(self).__name__} id={self.id} query='{self.query}'>"

    @classmethod
    def register_type(cls, type_name: str) -> Callable[[WrapperT], WrapperT]:
        def decorator(wrapper_class: WrapperT) -> WrapperT:
            cls._type_registry[type_name.lower()] = wrapper_class
            return wrapper_class

        return decorator

    @classmethod
    def get_wrapper_class(cls, query: str) -> type[ObjectWrapper]:
        try:
            data = json.loads(query)
            name = str(data.get("type", "qobject")).lower()
            is_widget = "visible" in data.get("properties", {})
        except (json.JSONDecodeError, AttributeError, TypeError):
            name, is_widget = "qobject", False
        # A widget of the application's own, or one that needs nothing of its own here.
        return cls._type_registry.get(name, QWidgetWrapper if is_widget else QObjectWrapper)

    @classmethod
    def create_wrapper_object(cls, client: Client, object_id: str) -> ObjectWrapper:
        query = client.object_stub.GetObjectQuery(ObjectId(id=object_id)).query
        return cls.get_wrapper_class(query)(client, object_id, query)


@ObjectWrapper.register_type("qobject")
class QObjectWrapper(ObjectWrapper):
    pass


@ObjectWrapper.register_type("qwidget")
class QWidgetWrapper(QObjectWrapper):
    def setGeometry(self, x: int, y: int, width: int, height: int) -> None:
        self._set_remote_property("geometry", {"type": "QRect", "x": x, "y": y, "width": width, "height": height})

    def isVisible(self) -> bool:
        return self._get_remote_property("visible")


@ObjectWrapper.register_type("qwindow")
class QWindowWrapper(QWidgetWrapper):
    def setPos(self, x: int, y: int) -> None:
        self._call_remote_method("setPosition", x, y)

    @property
    def title(self) -> str:
        return self._get_remote_property("title")

    @title.setter
    def title(self, value: str) -> None:
        self._set_remote_property("title", value)


@ObjectWrapper.register_type("qlineedit")
class QLineEditWrapper(QWidgetWrapper):
    def setText(self, text: str) -> None:
        self._set_remote_property("text", text)

    def clear(self) -> None:
        self._call_remote_method("clear")


@ObjectWrapper.register_type("qpushbutton")
class QPushButtonWrapper(QWidgetWrapper):
    def click(self) -> None:
        self._call_remote_method("click")
