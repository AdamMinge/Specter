from __future__ import annotations

import keyword
import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping
from typing import Any

from specter.record.actions import META_ACTIONS
from specter.record.model import Event, ObjectRef
from specter.record.queries import canonical
from specter.record.smallest import QT_INTERNAL_PREFIXES, TEXTS, description, lasting_query, name_for

TYPE_SUFFIX = {
    "QPushButton": "Button", "QToolButton": "Button", "QCheckBox": "CheckBox",
    "QRadioButton": "RadioButton", "QComboBox": "ComboBox", "QSpinBox": "SpinBox",
    "QDoubleSpinBox": "SpinBox", "QSlider": "Slider", "QLineEdit": "Edit",
    "QTextEdit": "TextEdit", "QPlainTextEdit": "TextEdit", "QLabel": "Label",
    "QTabBar": "TabBar", "QAction": "Action", "QMenu": "Menu",
}

# Names a generated script already uses; a symbol never hides them.
RESERVED = frozenset({"m", "main", "perform", "self", "names"})
MAX_TEXT_LEN = 40


def _camel(text: str) -> str:
    # ASCII only: non-ASCII characters act as separators.
    tokens = re.findall(r"[A-Za-z0-9]+", text)
    if not tokens:
        return ""
    first = tokens[0]
    head = first.lower() if first.isupper() else first[0].lower() + first[1:]
    return head + "".join(t[0].upper() + t[1:] for t in tokens[1:])


def _type_name(type_: str) -> str:
    stripped = type_[1:] if type_.startswith("Q") and len(type_) > 1 else type_
    stripped = re.sub(r"[^A-Za-z0-9]", "", stripped)
    return stripped[0].lower() + stripped[1:] if stripped else "object"


def _valid(name: str) -> str:
    if not name:
        name = "object"
    if name[0].isdigit():
        name = "_" + name
    if keyword.iskeyword(name):
        name += "_"
    return name


def _base_name(ctx: dict[str, str]) -> str:
    raw_name = ctx.get("objectName", "")
    object_name = _camel(raw_name)
    if object_name and not raw_name.startswith(QT_INTERNAL_PREFIXES):
        return object_name
    text = _camel(ctx.get("text", ""))[:MAX_TEXT_LEN]
    type_ = ctx.get("type", "")
    if text:
        return text + TYPE_SUFFIX.get(type_, "")
    return _type_name(type_)


def symbol_problem(name: str, taken: Collection[str] = ()) -> str | None:
    """Why `name` cannot be the name of an object, or None when it can."""
    if not name.isidentifier() or unicodedata.normalize("NFKC", name) != name:
        return "A name may only have letters, digits and underscores, and not start with a digit."
    if keyword.iskeyword(name) or name.startswith("__") or name in RESERVED:
        return f"{name} has a meaning of its own in a script."
    if name in taken:
        return f"{name} is already the name of another object."
    return None


def objects_of(event: Event) -> list[ObjectRef]:
    """The objects an event is about: one, or two when something is dragged to another."""
    if event.action in META_ACTIONS:
        return []
    found = [event.object] if event.object.query else []
    target = event.args.get("target") if event.action == "dragDrop" else None
    if target and isinstance(target, str):
        known = description(target)
        properties = known.get("properties") or {}
        text = next((str(properties[name]) for name in TEXTS if properties.get(name)), "")
        found.append(ObjectRef(target, {"type": str(known.get("type") or ""), "text": text,
                                        "objectName": str(properties.get("objectName") or "")}))
    return found


def assign_names(events: list[Event], known: Mapping[str, str] | None = None,
                 given: Mapping[str, str] | None = None, others: Iterable[dict[str, Any]] | None = None,
                 occurrence: bool = False) -> dict[str, str]:
    """query: name, for every object of the events.

    `known`: the object map the script will be used with ({canonical query: name}): its names are kept for the objects its
    queries find and not given to others. `given`: names the user chose ({query: name}); they count before all others.
    `others`, `occurrence`: see `smallest.smallest_query`; without them the recorded queries have to do.
    """
    known = known or {}
    others = None if others is None else list(others)
    references = {reference.query: reference for e in reversed(events) for reference in reversed(objects_of(e))}
    queries = dict.fromkeys(reference.query for e in events for reference in objects_of(e))
    chosen = {query: name for query, name in (given or {}).items() if query in queries}
    mapping: dict[str, str] = {}
    used = {*RESERVED, *known.values(), *chosen.values()}
    new: dict[str, str] = {}  # the query for the object map: the name it got here
    for query in queries:
        if query in chosen:
            mapping[query] = chosen[query]
            continue
        there = known.get(canonical(query)) or name_for(description(query), known, others)
        key = canonical(lasting_query(query, others, occurrence))
        if there is None:  # recorded in another state, it is still the same object
            there = new.get(key)
        if there is not None:
            mapping[query] = there
            continue
        base = _valid(_base_name(references[query].context))
        name, n = base, 2
        while name in used:
            name = f"{base}{n}"
            n += 1
        used.add(name)
        mapping[query] = new[key] = name
    return mapping
