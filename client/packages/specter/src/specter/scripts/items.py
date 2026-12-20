"""Entries of lists, tables, trees, combo boxes, tab bars and menus, as a script sees them."""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from itertools import zip_longest
from typing import Any

from specter.client.utils import convert_from_value
from specter.proto import specter_pb2 as pb

_CHECKED: dict[int, bool | str | None] = {
    pb.Item.NONE: None, pb.Item.UNCHECKED: False, pb.Item.PARTIALLY: "partially", pb.Item.CHECKED: True}
_BEFORE_SLASH, _AT_THE_END = re.compile(r"\\*/"), re.compile(r"\\+$")
_PLACE = re.compile(r"\d+:\d+(/\d+:\d+)*")  # "row:column/row:column", as the recorder writes it
MAX_DIFFERENCES = 20
EXACT = 2 ** 53  # up to here a number with a point can be every whole number


@dataclass(frozen=True)
class Item:
    """One entry: a cell of a table, an entry of a list, a tree, a combo box or a menu, a tab."""

    text: str
    row: int
    column: int = 0
    path: str = ""  # the texts that lead to its row: "Fruit/Apple", with "\/" for a slash inside a text
    checked: bool | str | None = None  # True, False or "partially"; None when there is nothing to check
    selected: bool = False
    children: int = 0  # how many rows are below it
    value: Any = None  # the data behind the text when that is a number, a date or a truth value
    current: bool = False
    enabled: bool = True
    expanded: bool = False
    parent: str = field(default="", repr=False)  # the rows that lead to it: "0:0/2:0"


def item_of(found: pb.Item) -> Item:
    return Item(text=found.text, row=found.row, column=found.column, path=found.path, checked=_CHECKED.get(found.check),
                selected=found.selected, children=found.children, value=convert_from_value(found.value),
                current=found.current, enabled=found.enabled, expanded=found.expanded, parent=found.parent)


def place_below(item: Item | pb.Item) -> str:
    """Where the rows below an entry are, as the protocol wants it: they belong to its first column."""
    return f"{item.parent}/{item.row}:0" if item.parent else f"{item.row}:0"


def is_place(text: str) -> bool:
    return not text or _PLACE.fullmatch(text) is not None


def path_of(texts: Sequence[str]) -> str:
    """The path that leads through these texts, as the server writes it: "\\/" is a slash inside a text. Before a slash two
    backslashes stand for one, so "Users" below "C:\\" is "C:\\\\/Users"; everywhere else a backslash is a letter like others."""
    escaped = [_BEFORE_SLASH.sub(lambda found: found[0][:-1] * 2 + "\\/", text) for text in texts]
    return "/".join([*(_AT_THE_END.sub(lambda found: found[0] * 2, text) for text in escaped[:-1]), *escaped[-1:]])


def texts_of(path: str) -> list[str]:
    """The other way round."""
    texts, text, at = [], "", 0
    for found in _BEFORE_SLASH.finditer(path):
        backslashes = len(found[0]) - 1
        text += path[at:found.start()] + "\\" * (backslashes // 2)
        at = found.end()
        if backslashes % 2:
            text += "/"
        else:
            texts.append(text)
            text = ""
    return [*texts, text + path[at:]]


# ---- tables ---------------------------------------------------------------------------


@dataclass
class Table:
    columns: list[str]  # the texts of the header; empty when there is none
    rows: list[dict[int, str]]  # for every row the texts by their columns; a hidden column is missing

    @property
    def shown(self) -> list[int]:
        return sorted({column for row in self.rows for column in row}) or list(range(len(self.columns)))

    def texts(self) -> list[list[str]]:
        return [[row.get(column, "") for column in self.shown] for row in self.rows]

    def name_of(self, column: int) -> str:
        named = self.columns[column] if column < len(self.columns) else ""
        return named or f"column {column}"

    def column(self, wanted: str | int) -> int | None:
        """Which column is meant by a number or by the text of its header."""
        if isinstance(wanted, int):
            return wanted if wanted in self.shown else None
        return self.columns.index(wanted) if wanted in self.columns else None


Rows = Sequence[Sequence[Any]] | Sequence[Mapping[str, Any]] | Sequence[str]


def differences(table: Table, expected: Rows, columns: Sequence[str | int] | None = None) -> list[str]:
    """What is not as expected, one line each; nothing when all is well."""
    names: list[str | int] | None = list(columns) if columns is not None else None
    if names is None and expected and all(isinstance(row, Mapping) for row in expected):
        names = list(dict.fromkeys(name for row in expected for name in row))
    wanted = [_values(row, names) for row in expected]
    where = table.shown
    if names is not None:
        if not any(table.columns) and len(names) == len(where) and all(isinstance(n, str) for n in names):
            pass  # there are no names to look for: they stand for the columns as they come
        else:
            found = [table.column(name) for name in names]
            if None in found:
                there = ", ".join(table.name_of(c) for c in table.shown)
                return [f"there is no column {names[found.index(None)]!r}. Its columns are: {there or 'none'}"]
            where = [c for c in found if c is not None]
    for n, row in enumerate(wanted):
        if len(row) != len(where) and (table.rows or where):
            return [f"row {n} is expected with {_count(len(row), 'value')}, and there are {_count(len(where), 'column')}: "
                    "name those that count with columns=[...]"]
    actual = [[row.get(column, "") for column in where] for row in table.rows]
    lines = _compared(actual, wanted, [table.name_of(column) for column in where])
    more = len(lines) - MAX_DIFFERENCES
    return lines if more <= 0 else [*lines[:MAX_DIFFERENCES], f"… and {more} more"]


def _count(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def _values(row: Any, names: list[str | int] | None) -> list[Any]:
    if isinstance(row, Mapping):
        return [row.get(name) for name in names or ()]
    return [row] if isinstance(row, (str, int, float)) or row is None else list(row)


def same_number(actual: float, expected: float) -> bool:
    """0.1 + 0.2 is 0.3, but of whole numbers every digit counts: they may be the numbers of two customers."""
    if all(isinstance(n, int) or n.is_integer() and abs(n) < EXACT for n in (actual, expected)):
        return actual == expected
    return actual == expected or math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-12)


def is_text(text: str, expected: Any) -> bool:
    """A cell is a text; 42 is expected there as well as "42"."""
    if expected is None:
        return not text
    if isinstance(expected, bool):
        return text.lower() == str(expected).lower()
    if isinstance(expected, (int, float)):
        for kind in (int, float):
            try:
                return same_number(kind(text), expected)
            except ValueError:
                continue
        return False
    return text == str(expected)


def _compared(actual: list[list[str]], expected: list[list[Any]], names: list[str]) -> list[str]:
    if len(actual) == len(expected):
        return [line for n, (a, e) in enumerate(zip(actual, expected, strict=True)) for line in _cells(n, a, e, names)]
    found: list[str] = []
    same = SequenceMatcher(None, [tuple("" if v is None else str(v) for v in row) for row in expected],
                           [tuple(row) for row in actual], autojunk=False)
    for _, e1, e2, a1, a2 in (code for code in same.get_opcodes() if code[0] != "equal"):
        a = a1
        for e in range(e1, e2):
            # The row of the same name, when there is one; what lies before it was not expected.
            match = next((n for n in range(a, a2) if actual[n] and expected[e] and is_text(actual[n][0], expected[e][0])), None)
            if match is None:
                found.append(f"row {e} is missing: {expected[e]!r}")
                continue
            found += [f"row {n} is not expected: {actual[n]!r}" for n in range(a, match)]
            found += _cells(match, actual[match], expected[e], names)
            a = match + 1
        found += [f"row {n} is not expected: {actual[n]!r}" for n in range(a, a2)]
    return found


def _cells(n: int, actual: list[str], expected: list[Any], names: list[str]) -> list[str]:
    return [f"row {n}, {name}: expected {e!r}, actual {a!r}"
            for name, a, e in zip_longest(names, actual, expected) if not is_text(a or "", e)]
