"""The entries of the widgets that have some: tables, lists, trees, combo boxes, menus. One way to look at all of them."""
from __future__ import annotations

import itertools
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from specter.scripts.items import path_of, texts_of
from specter_fake.model import FakeObject

HEADERS = {"peopleTable": ["Name", "Age", "Role"], "teamTree": ["Name", "Role"]}
VIEWS = ("QTableWidget", "QListWidget", "QTreeWidget")
MENUS = ("QMenuBar", "QMenu")
ITEM_ACTIONS = ("selectItem", "editItem", "checkItem", "expandItem", "collapseItem", "doubleClickItem")
ROW_HEIGHT, COLUMN_WIDTH, HEADER_HEIGHT = 22, 80, 25
Way = tuple[int, ...]  # the rows from the top down to an entry


class ItemMissing(Exception):
    """No entry is like this."""


class ItemNotUnique(Exception):
    """Several are."""


class ColumnMissing(Exception):
    """There is no such column; the text is the server's."""


@dataclass
class Row:
    """An entry of a list, a row of a table, a branch of a tree."""

    texts: list[str]  # one for every column
    children: list[Row] = field(default_factory=list)
    checked: bool | None = None  # None: there is nothing to check
    expanded: bool = False


def has_items(obj: FakeObject) -> bool:
    return obj.kind in (*VIEWS, "QComboBox", *MENUS)


def header(obj: FakeObject) -> list[str]:
    return HEADERS.get(obj.name, [])


def rows(obj: FakeObject) -> list[Row]:
    """The entries on top. Those of a table share its lists of texts, so that a change of one is a change of the table."""
    if obj.kind == "QTableWidget":
        return [Row(cells) for cells in obj.items]
    if obj.kind == "QComboBox":
        return [Row([text]) for text in obj.items]
    if obj.kind in MENUS:
        return [Row([str(c.properties.get("title") or c.properties.get("text") or "")], rows(c) if c.kind == "QMenu" else [])
                for c in obj.children]
    return [r for r in obj.items if isinstance(r, Row)]


def row_at(obj: FakeObject, way: Way) -> Row:
    found, level = None, rows(obj)
    for n in way:
        if not 0 <= n < len(level):
            raise ItemMissing
        found = level[n]
        level = found.children
    if found is None:
        raise ItemMissing
    return found


def parent_text(way: Way) -> str:
    """The way to the parent of an entry, as the recorder writes it."""
    return "/".join(f"{n}:0" for n in way[:-1])


def way_of(parent: str) -> Way:
    """The other way round: the entry that such a text leads to."""
    try:
        return tuple(int(part.split(":")[0]) for part in parent.split("/") if part)
    except ValueError:
        raise ItemMissing from None


def text_path(obj: FakeObject, way: Way) -> str:
    return path_of([row_at(obj, way[:n]).texts[0] for n in range(1, len(way) + 1)])


def by_text(obj: FakeObject, path: str, column: int = 0) -> Way:
    """The row with these texts in its first column; when there is none, the one with the text in `column`."""
    try:
        return _by_first_column(obj, path)
    except ItemMissing:
        text = texts_of(path)[-1]
        found = [way for way in walk(obj) if column and text in row_at(obj, way).texts[column:column + 1]]
        if len(found) > 1:
            raise ItemNotUnique from None
        if not found:
            raise
        return found[0]


def _by_first_column(obj: FakeObject, path: str) -> Way:
    way: Way = ()
    level = rows(obj)
    for text in texts_of(path):
        found = [n for n, row in enumerate(level) if row.texts[0] == text]
        if not found:
            raise ItemMissing
        if len(found) > 1:
            raise ItemNotUnique
        way = (*way, found[0])
        level = level[found[0]].children
    return way


def column_of(obj: FakeObject, column: Any) -> int:
    """A number, or the text of a header."""
    if column is None:
        return 0
    names = header(obj)
    if obj.kind not in VIEWS and column != 0:
        raise ColumnMissing(f"{obj.kind} has no columns.")
    if isinstance(column, str):
        if column not in names:
            raise ColumnMissing(f"There is no column '{column}'. There are: {', '.join(names)}.")
        return names.index(column)
    if not 0 <= column < max(1, len(names)):
        raise ColumnMissing(f"There is no column {column:g}. There are {max(1, len(names))}, counted from 0.")
    return int(column)


def entry_of(obj: FakeObject, args: dict[str, Any]) -> tuple[Way, int]:
    """Which entry the arguments of an action mean: by its texts, or by rows and columns."""
    column = column_of(obj, args.get("column"))
    if "item" in args:
        return by_text(obj, args["item"], column), column
    way = (*way_of(args.get("parent") or ""), args.get("row", -1))
    row_at(obj, way)
    return way, column


def walk(obj: FakeObject, parent: Way = ()) -> Iterator[Way]:
    """Everything below an entry, parents before their children."""
    level = row_at(obj, parent).children if parent else rows(obj)
    for n in range(len(level)):
        yield (*parent, n)
        yield from walk(obj, (*parent, n))


def shown(obj: FakeObject) -> Iterator[Way]:
    """The entries of a view from the top to the bottom, without those in closed branches."""
    return (way for way in walk(obj) if all(row_at(obj, way[:n]).expanded for n in range(1, len(way))))


def bounds(obj: FakeObject, way: Way, column: int) -> tuple[int, int, int, int] | None:
    """Where the entry is inside the object; None when it cannot be seen."""
    if obj.kind not in VIEWS:
        return None
    _, _, width, height = obj.rect()
    begin = HEADER_HEIGHT if header(obj) else 1
    seen = list(itertools.islice(shown(obj), max(0, (height - begin) // ROW_HEIGHT)))
    if way not in seen:
        return None
    return (column * COLUMN_WIDTH + 1, begin + seen.index(way) * ROW_HEIGHT, COLUMN_WIDTH if header(obj) else width - 2, ROW_HEIGHT)
