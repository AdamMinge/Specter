"""Queries that find an object again, written the way the server's recorder writes them."""
from __future__ import annotations

import json
import re
from typing import Any

_META = re.compile(r"([\\^$.|?*+()\[\]{}])")  # the characters the server's resolver escapes


def exact_pattern(text: str) -> str:
    """A pattern that matches exactly this text (`type` and `path` of a query are regular expressions)."""
    return "^" + _META.sub(r"\\\1", text) + "$"


def exact_query(query: str, without: tuple[str, ...] = ()) -> str:
    """The recorder's form of what `GetObjectQuery` answers, leaving out the properties named in `without`."""
    data = json.loads(query)
    for key in ("type", "path"):
        if key in data:
            data[key] = exact_pattern(str(data[key]))
    if "properties" in data:
        data["properties"] = {k: v for k, v in data["properties"].items() if k not in without}
    return dump(data)


def described(query: str) -> dict[str, Any] | None:
    """What an exact query says of its object, with plain texts for the patterns; None for other queries."""
    try:
        data = json.loads(query)
        for key in ("type", "path"):
            if key in data:
                plain = re.sub(r"\\(.)", r"\1", data[key][1:-1])
                if exact_pattern(plain) != data[key]:
                    return None
                data[key] = plain
    except (ValueError, TypeError, AttributeError):
        return None
    return data if isinstance(data, dict) else None


def dump(data: dict[str, Any]) -> str:
    return json.dumps(data, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def canonical(query: str) -> str:
    """Equal for queries that say the same, whatever their spacing and order; other text is itself."""
    try:
        data = json.loads(query)
    except json.JSONDecodeError:
        return query
    return dump(data) if isinstance(data, dict) else query
