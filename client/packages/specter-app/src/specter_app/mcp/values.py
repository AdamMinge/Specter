"""Values as an assistant writes them, and as Qt has them."""
from __future__ import annotations

import json
from typing import Any

from specter.scripts.items import path_of
from specter_app.errors import AppError, Missing

MAX_SHOWN = 200
_TIMES = ("dateTime", "date", "time")
HIDDEN = "(hidden text)"
SECRETS = ("text", "selectedText")  # of a password field
_TRUE, _FALSE = ("true", "yes", "on", "checked"), ("false", "no", "off", "unchecked")


def shown(value: Any, limit: int = MAX_SHOWN) -> str:
    """One line for a value."""
    if isinstance(value, dict) and "type" in value:
        rest = {k: v for k, v in value.items() if k != "type"}
        if rest.get("keys"):  # an enum
            return str(rest["keys"])
        if len(rest) == 1 and isinstance(only := next(iter(rest.values())), (str, int, float)):
            return str(only)
        return f"{value['type']} " + " ".join(f"{k}={v}" for k, v in rest.items())
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else f"{text[:limit]}… ({len(text)} characters)"


def like(value: Any, present: Any) -> Any:
    """What was meant, judged by the value that is there: "42" is a number beside a number, 42 a text beside a text, and a
    date a date."""
    if isinstance(present, str):
        return as_text(value)
    if not isinstance(value, str):
        return value
    text = value.strip()
    if isinstance(present, bool):
        return truth(text) if text.lower() in _TRUE + _FALSE else value
    if isinstance(present, (int, float)):
        return number(text, value)
    if isinstance(present, dict) and "type" in present:
        rest = [k for k in present if k != "type"]
        if len(rest) == 1 and isinstance(present[rest[0]], str):  # a date, a colour, a key sequence
            return {"type": present["type"], rest[0]: text}
    if isinstance(present, (dict, list)):
        try:
            return json.loads(text)
        except ValueError:
            return value
    return value


def as_text(value: Any) -> Any:
    """A number as it stands in a text."""
    return json.dumps(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else value


def number(text: str, otherwise: Any) -> Any:
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return otherwise


def truth(value: Any) -> bool:
    if isinstance(value, str):
        if value.strip().lower() in _TRUE:
            return True
        if value.strip().lower() in _FALSE:
            return False
        raise AppError(f"{value} is neither true nor false.")
    return bool(value)


def is_secret(properties: dict[str, Any]) -> bool:
    """Whether a field shows dots in place of what is in it."""
    mode = properties.get("echoMode")
    return (mode.get("value") if isinstance(mode, dict) else mode) not in (None, 0)


def without_secrets(properties: dict[str, Any]) -> dict[str, Any]:
    """What may be told: a password belongs into no answer, and into no test."""
    if not is_secret(properties):
        return properties
    return {name: HIDDEN if name in SECRETS and value else value for name, value in properties.items()}


def content(properties: dict[str, Any]) -> str:
    """What a person sees in a widget beside its label: the text in a field, the choice in a box."""
    p = properties
    if p.get("checkable") and "checked" in p:
        return "checked" if p["checked"] else "unchecked"
    if "rowCount" in p and "columnCount" in p:
        return f"{p['rowCount']} rows, {p['columnCount']} columns"
    if "currentText" in p:
        return shown(p["currentText"])
    if is_secret(p):
        return HIDDEN if p.get("text") else '""'
    for name in ("plainText", *_TIMES, "value"):
        if p.get(name) is not None:
            return shown(p[name])
    if "readOnly" in p and "text" in p:
        return shown(p["text"])
    return ""


def inside(values: dict[str, Any], name: str) -> Any:
    """The value of a property; "geometry.width" goes into it."""
    if name in values:
        return values[name]
    first, *rest = name.split(".")
    value = values.get(first, KeyError)
    for part in rest:
        value = value.get(part, KeyError) if isinstance(value, dict) else KeyError
    if value is KeyError:
        raise Missing(f"The object has no property {name}. describe_object tells which it has.")
    return value


def how_to_set(properties: dict[str, Any], value: Any, items: list[str] | None) -> tuple[str, dict[str, Any]]:
    """The recorder's action, with its arguments, that gives a widget this value as a person would."""
    p = properties
    if p.get("checkable") and "checked" in p:
        return "setChecked", {"checked": truth(value)}
    if "currentIndex" in p:
        if isinstance(value, str) and items is not None and value in items:
            if value and items.count(value) == 1:  # as it is recorded: the text goes on being right when an entry is added
                return "selectItem", {"item": path_of([value])}
            return "setCurrentIndex", {"index": items.index(value)}
        if isinstance(value, str) and p.get("editable") and "currentText" in p:
            return "setText", {"text": value}
        index = number(value.strip(), None) if isinstance(value, str) else value
        if isinstance(index, bool) or not isinstance(index, int):
            choices = f" It has: {', '.join(map(repr, items))}." if items else " Give the number of the entry, from 0."
            raise AppError(f"It has no entry {value!r}.{choices}")
        return "setCurrentIndex", {"index": index}
    for name in _TIMES:
        if name in p:
            return "setDateTime", {"value": value["iso"] if isinstance(value, dict) and "iso" in value else str(value)}
    if "value" in p and not isinstance(p["value"], str):
        result = number(value.strip(), value) if isinstance(value, str) else value
        if isinstance(result, bool) or not isinstance(result, (int, float)):
            raise AppError(f"It takes a number, not {value!r}.")
        return "setValue", {"value": result}
    if "plainText" in p or ("text" in p and "readOnly" in p):
        return "setText", {"text": value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}
    raise AppError("It has no value that a person could set. For a property there is set_property, for the entries of a "
                   "list or a table use_item.")
