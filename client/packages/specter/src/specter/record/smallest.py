"""Queries that last: the smallest one that finds an object, and the name that an object has already.

The recorder asks for everything at once: type, path, place among the siblings, visible, enabled and text. Such a query
finds nothing any more when a widget is added beside its object, or when the object is disabled. Here the objects of the
application are compared as descriptions, so that only what tells one from the others goes into its query.

A description is what `GetObjectQuery` answers, as a dict: `type`, `path`, `order_index` and `properties`. Where several
are given, they are in the order of the tree, parents before their children, as `Find` answers them.
"""
from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from functools import lru_cache
from typing import Any

from specter.record.queries import canonical, dump, exact_pattern

# Qt's own names for the inner parts of its widgets: there is one in every widget of the kind.
QT_INTERNAL_PREFIXES = ("qt_", "_q_")
STATE = ("enabled", "visible")  # what changes while the application is used
TEXTS = ("text", "title", "placeholderText")
_PATTERNS = ("type", "path")


@lru_cache(maxsize=4096)
def _parsed(query: str) -> dict[str, Any] | None:
    """The query's content (not to be changed), or None when it is not a query."""
    try:
        data = json.loads(query)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def description(query: str) -> dict[str, Any]:
    """What a query of one object says, with plain values: from a recorded query, or from what `GetObjectQuery` answers."""
    data = dict(_parsed(query) or {})
    for key in _PATTERNS:
        if key in data:
            data[key] = _plain(str(data[key]))
    if "properties" in data:
        data["properties"] = dict(data["properties"] or {})
    return data


def _plain(pattern: str) -> str:
    text = re.sub(r"\\(.)", r"\1", pattern[1:-1], flags=re.DOTALL)
    return text if exact_pattern(text) == pattern else pattern


def matches(query: str, description: Mapping[str, Any]) -> bool:
    """Whether the server would find the described object with this query.

    An `occurrence` in the query says which of several it means; one description cannot tell, so it is left out here.
    """
    data = _parsed(query)
    if data is None:
        return False
    for key in _PATTERNS:
        if key in data:
            try:
                if key not in description or re.search(str(data[key]), str(description[key])) is None:
                    return False
            except re.error:
                return False
    properties = description.get("properties") or {}
    return (all(name in properties and properties[name] == value for name, value in (data.get("properties") or {}).items())
            and ("order_index" not in data or data["order_index"] == description.get("order_index")))


def find(query: str, descriptions: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The described objects that the server would find, as `Find` answers."""
    found = [d for d in descriptions if matches(query, d)]
    occurrence = (_parsed(query) or {}).get("occurrence")
    return found if occurrence is None else found[occurrence - 1:occurrence] if occurrence > 0 else []


def is_named(description: Mapping[str, Any]) -> bool:
    """Whether the developers gave the object a name of its own."""
    name = (description.get("properties") or {}).get("objectName")
    return bool(name) and not str(name).startswith(QT_INTERNAL_PREFIXES)


def _identity(description: Mapping[str, Any]) -> tuple[Any, ...]:
    """What stays the same of an object while its texts and its state change."""
    return (description.get("type"), description.get("path"), description.get("order_index"),
            (description.get("properties") or {}).get("objectName"))


def _position(wanted: Mapping[str, Any], others: Sequence[Mapping[str, Any]]) -> int | None:
    """Which one of `others` is the wanted object itself; None when it is not among them."""
    for i, other in enumerate(others):
        if other is wanted:
            return i
    plain = {key: value for key, value in wanted.items() if key != "occurrence"}
    alike = [i for i, other in enumerate(others) if other == plain]
    if not alike:  # its text or its state may have changed since it was described
        alike = [i for i, other in enumerate(others) if _identity(other) == _identity(wanted)]
        return alike[0] if len(alike) == 1 else None
    n = wanted.get("occurrence", 1)
    return alike[n - 1] if 0 < n <= len(alike) else None


def smallest_query(wanted: Mapping[str, Any], others: Iterable[dict[str, Any]], occurrence: bool,
                   without: Collection[str] = ()) -> str:
    """The smallest query that finds the wanted object and none of the others.

    `others`: all objects that are known, also the wanted one, in the order of the tree. `occurrence`: whether the server
    knows this key (the capability of that name); else `order_index` has to do. `without`: properties that must not be in
    the query, because a check is about them.
    """
    others = list(others)
    place = _position(wanted, others)
    rest = [(i, other) for i, other in enumerate(others) if i != place]
    own: dict[str, Any] = dict(wanted.get("properties") or {})
    query: dict[str, Any] = {}
    properties: dict[str, Any] = {}

    def ask_for(key: str, always: bool = False) -> None:
        """Put the key into the query when that leaves fewer of the others."""
        nonlocal rest
        if key not in wanted:
            return
        left = [(i, o) for i, o in rest if key in o and o[key] == wanted[key]]
        if always or len(left) < len(rest):
            query[key] = exact_pattern(str(wanted[key])) if key in _PATTERNS else wanted[key]
            rest = left

    def ask_for_property(name: str, always: bool = False) -> None:
        nonlocal rest
        if name not in own or name in without:
            return
        left = [(i, o) for i, o in rest
                if name in (o.get("properties") or {}) and o["properties"][name] == own[name]]
        if always or len(left) < len(rest):
            properties[name] = own[name]
            rest = left

    ask_for("type", always=True)
    named = is_named(wanted) and "objectName" not in without
    if named:
        ask_for_property("objectName", always=True)
    texts = [name for name in TEXTS if own.get(name) and name not in without]
    for name in texts:  # the text is all that tells who an object without a name is
        ask_for_property(name, always=not named and name == texts[0])
    ask_for("path")
    if rest and occurrence and place is not None:
        query["occurrence"] = 1 + sum(i < place for i, _ in rest)
        rest = []
    ask_for("order_index")
    for name in sorted(own, key=lambda n: (n in STATE, n)):
        if name not in properties and name != "objectName":
            ask_for_property(name)
    if properties:
        query["properties"] = properties
    return dump(query)


def lasting_query(query: str, others: Iterable[dict[str, Any]] | None = None, occurrence: bool = False) -> str:
    """The query to keep in the object map for a recorded one: the smallest when the other objects are known, else the
    recorded one without its state. A query that is not the recorder's stays as it is: a person wrote it."""
    if not is_recorded(query):
        return query
    wanted = description(query)
    if others is not None:
        others = list(others)
        if is_named(wanted) or _position(wanted, others) is not None:
            return smallest_query(wanted, others, occurrence)
    data = dict(_parsed(query) or {})
    data["properties"] = {name: value for name, value in (data["properties"] or {}).items() if name not in STATE}
    return dump(data)


def is_recorded(query: str) -> bool:
    """Whether it asks for everything, as the recorder does."""
    data = _parsed(query)
    return (data is not None and all(key in data for key in (*_PATTERNS, "order_index", "properties"))
            and all(exact_pattern(_plain(str(data[key]))) == data[key] for key in _PATTERNS))


def name_for(description: Mapping[str, Any], names: Mapping[str, str],
             others: Iterable[dict[str, Any]] | None = None) -> str | None:
    """The name in the object map whose query finds the described object, or None.

    `names`: {query: name}, as `names_file.known` gives it. With `others` (see `smallest_query`) a query counts only when it
    finds this object and no other. Without them it has to say who the object is: {"type": "QPushButton"} may mean many.
    """
    candidates = [query for query in names if matches(query, description)]
    if not candidates:
        return None
    if others is not None:
        others = list(others)
        place = _position(description, others)
        if place is not None:
            mine = others[place]
            return next((names[q] for q in candidates if (found := find(q, others)) and len(found) == 1 and found[0] is mine), None)
    return next((names[q] for q in candidates if _says_who(_parsed(q) or {}, description)), None)


def _says_who(query: Mapping[str, Any], description: Mapping[str, Any]) -> bool:
    if "occurrence" in query:
        return False
    properties = query.get("properties") or {}
    path = re.search(str(query["path"]), str(description["path"])) if "path" in query else None
    whole_path = path is not None and path.end() == len(str(description["path"]))
    if is_named(description):
        return "objectName" in properties or whole_path
    return any(properties.get(name) for name in TEXTS) or whole_path and "order_index" in query


@lru_cache(maxsize=4096)
def _key(query: str) -> Any:
    if not is_recorded(query):
        return canonical(query)
    return (*_identity(wanted := description(query)), wanted.get("occurrence"))


def same_object(query: str, other: str) -> bool:
    """Whether two recorded queries are about one object, whose texts or state may have changed in between."""
    return query == other or bool(_key(query) == _key(other))
