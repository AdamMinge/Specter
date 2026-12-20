"""Property values and arguments: JSON-like Python values to protobuf's `Value` and back.

Values of Qt types are dicts with the type's name under "type": {"type": "QRect", "x": 0, "y": 0, "width": 9, "height": 9}.
The protocol's numbers have 53 bits. A whole number that they cannot hold goes as a text, in both directions.
"""
from __future__ import annotations

from typing import Any

from google.protobuf.struct_pb2 import Value


def convert_from_value(value: Value) -> Any:
    """The protocol has one kind of number; a whole one is given as an int."""
    kind = value.WhichOneof("kind")
    if kind is None or kind == "null_value":
        return None
    if kind == "list_value":
        return [convert_from_value(v) for v in value.list_value.values]
    if kind == "struct_value":
        return {k: convert_from_value(v) for k, v in value.struct_value.fields.items()}
    if kind == "number_value":
        number = value.number_value
        return int(number) if number.is_integer() else number
    return getattr(value, kind)


def is_too_long(number: int) -> bool:
    """Whether a float would have other last digits."""
    try:
        return int(float(number)) != number
    except OverflowError:
        return True


def convert_to_value(value: Any) -> Value:
    """None, and anything else JSON has no word for, becomes an empty Value; inside containers it is left out."""
    result = Value()
    if isinstance(value, bool):
        result.bool_value = value
    elif isinstance(value, int) and is_too_long(value):
        result.string_value = str(value)
    elif isinstance(value, (int, float)):
        result.number_value = float(value)
    elif isinstance(value, str):
        result.string_value = value
    elif isinstance(value, (list, tuple)):
        result.list_value.SetInParent()  # an empty list is a list, not nothing
        result.list_value.values.extend(convert_to_value(v) for v in value if v is not None)
    elif isinstance(value, dict):
        result.struct_value.SetInParent()
        fields = result.struct_value.fields
        for key, item in value.items():
            if item is not None:
                fields[str(key)].CopyFrom(convert_to_value(item))
    return result
