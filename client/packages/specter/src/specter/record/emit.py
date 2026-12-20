from __future__ import annotations

import keyword
import math
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from specter.record.actions import CHECK_ACTIONS, ITEM_ACTIONS, KNOWN_ACTIONS, PROGRAM_ACTIONS
from specter.record.model import Event, Recording
from specter.record.names_file import HEADER
from specter.record.naming import assign_names
from specter.record.normalise import normalise
from specter.record.smallest import lasting_query

# Wire arg names that are Python keywords; the generated script uses the mapped name.
PY_KEYWORD_ARGS = {"from": "from_"}
# What the script calls an action when that is not the recorder's word: checkItem sounds like a check.
WRITTEN_AS = {"checkItem": "setItemChecked"}

RUNNER = '''
if __name__ == "__main__":
    from specter import run

    run(main)
'''


@dataclass
class GeneratedScript:
    names_py: str
    script_py: str


def _literal(value: Any) -> str:
    """repr() that stays valid Python for non-finite floats, recursing into containers."""
    if isinstance(value, float) and not math.isfinite(value):
        return "float('nan')" if math.isnan(value) else ("float('inf')" if value > 0 else "float('-inf')")
    if isinstance(value, list):
        return "[" + ", ".join(_literal(v) for v in value) + "]"
    if isinstance(value, tuple):
        return "(" + ", ".join(_literal(v) for v in value) + ("," if len(value) == 1 else "") + ")"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_literal(k)}: {_literal(v)}" for k, v in value.items()) + "}"
    return repr(value)


def _comment(text: str) -> str:
    # Control chars (incl. NUL, which ast.parse rejects) become spaces; split() then
    # collapses every line break so the comment stays one line.
    cleaned = "".join(" " if unicodedata.category(c) == "Cc" else c for c in str(text))
    return "# " + " ".join(cleaned.split())


def _py_name(key: str) -> str:
    return PY_KEYWORD_ARGS.get(key, key)


def line_of(event: Event, symbols: dict[str, str]) -> str:
    if event.action == "error":
        return _comment(f"recorder error: {event.args.get('message', '')}")
    if event.action == "dropped":
        return _comment(f"WARNING: {event.args.get('count', '?')} raw events were dropped here")
    if event.action == "comment":
        return _comment(event.args.get("text", ""))
    if event.action == "screenshot":
        return f"m.screenshot({_literal(event.args.get('title') or 'Screenshot')})"
    if event.action not in KNOWN_ACTIONS and event.action not in CHECK_ACTIONS and event.action not in PROGRAM_ACTIONS:
        return _comment(f"unsupported: {event.action}")
    symbol = symbols.get(event.object.query)
    if symbol is None:
        return _comment(f"unsupported: {event.action} (no object)")
    if event.action in PROGRAM_ACTIONS:
        name = str(event.args.get("name", ""))
        if not name.isidentifier() or keyword.iskeyword(name):
            return _comment(f"unsupported: {event.action} (invalid name)")
        place = f"m.waitForObject(names.{symbol}).{name}"
        if event.action == "setProperty":
            return f"{place} = {_literal(event.args.get('value'))}"
        return f"{place}({', '.join(_literal(a) for a in event.args.get('arguments') or [])})"
    if event.action in CHECK_ACTIONS:
        first = CHECK_ACTIONS[event.action]
        values = [_literal(event.args.get(name)) for name in first]
        values += [f"{name}={_literal(event.args[name])}" for name in sorted(event.args) if name not in first and name.isidentifier()]
        return f"m.{event.action}({', '.join([f'names.{symbol}', *values])})"
    if not all(isinstance(k, str) and _py_name(k).isidentifier() and not keyword.iskeyword(_py_name(k))
               for k in event.args):
        return _comment(f"unsupported: {event.action} (invalid argument name)")

    primary = KNOWN_ACTIONS[event.action]
    parts = [f"names.{symbol}"]
    args = dict(event.args)
    # A field that hides its text: the server never records what was typed.
    to_do = "  # TODO: masked password field, fill in the secret" if args.pop("masked", False) else ""
    if event.action == "dragDrop":
        target = symbols.get(args.pop("target", None) or "")
        if target is None:
            return _comment("unsupported: dragDrop (no target)")
        parts.append(f"names.{target}")
        args = _by_text(_by_text(args, "item", "x", "y"), "target_item", "target_x", "target_y")
    elif event.action in ITEM_ACTIONS:
        args = _by_text(args, "item", "row", "parent")
        if "item" in args:  # what it would be anyway
            args = {k: v for k, v in args.items() if (k, v) not in (("column", 0), ("extend", False), ("mode", "select"))}
    if primary and primary in args:
        parts.append(_literal(args.pop(primary)))
    parts += [f"{_py_name(k)}={_literal(args[k])}" for k in sorted(args)]
    return f"m.{WRITTEN_AS.get(event.action, event.action)}({', '.join(parts)}){to_do}"


def _by_text(args: dict[str, Any], item: str, *place: str) -> dict[str, Any]:
    """The arguments without the place of an entry when its texts are known, and without empty texts."""
    if args.get(item):
        return {k: v for k, v in args.items() if k not in place}
    return {k: v for k, v in args.items() if k != item}


def symbols_of(events: list[Event], name_overrides: Mapping[str, str] | None = None,
               known: Mapping[str, str] | None = None, others: Iterable[dict[str, Any]] | None = None,
               occurrence: bool = False) -> dict[str, str]:
    """query: name, as `generate` uses them."""
    return assign_names(events, known, name_overrides, others, occurrence)


def generate(
    events: list[Event],
    scenario: str = "scenario",
    name_overrides: Mapping[str, str] | None = None,
    known: Mapping[str, str] | None = None,
    others: Iterable[dict[str, Any]] | None = None,
    occurrence: bool = False,
) -> GeneratedScript:
    """The script of normalised events, and the `names.py` it needs when it stands alone.

    `name_overrides` maps an object query to the name to use instead of the assigned one; `known` is the object map of
    the suite the script is for (see `assign_names`). `others`: the descriptions of the application's objects, and
    `occurrence`: whether its server knows this key of a query; with them new objects get the smallest query that finds
    them (see `smallest.smallest_query`). `scenario` is not part of the text.
    """
    others = None if others is None else list(others)
    symbols = symbols_of(events, name_overrides, known, others, occurrence)
    in_the_map = {name: query for query, name in reversed(list((known or {}).items()))}
    queries: dict[str, str] = {}
    for query, name in symbols.items():
        queries.setdefault(name, in_the_map.get(name) or lasting_query(query, others, occurrence))
    names_py = HEADER + "".join(f"{name} = {query!r}\n" for name, query in queries.items())
    body = [f"    {line_of(e, symbols)}" for e in events] or ["    pass"]
    if all(line.lstrip().startswith("#") for line in body):
        body.append("    pass")
    script = (
        "from specter import ScriptModule\nimport names\n\n\n"
        "def main(m: ScriptModule):\n" + "\n".join(body) + "\n\n" + RUNNER
    )
    return GeneratedScript(names_py=names_py, script_py=script)


def generate_scripts(
    recording: Recording,
    scenario: str = "scenario",
    name_overrides: Mapping[str, str] | None = None,
    known: Mapping[str, str] | None = None,
    others: Iterable[dict[str, Any]] | None = None,
    occurrence: bool = False,
) -> GeneratedScript:
    return generate(normalise(recording.events), scenario, name_overrides, known, others, occurrence)
