"""What is in an object: the entries of lists, tables, trees and menus, and how it looks."""
from __future__ import annotations

import struct
from collections.abc import Sequence
from typing import Any

import grpc

from specter.client import convert_to_value
from specter.proto.specter_pb2 import GrabRequest, Item, ItemRequest, ItemsPage, ItemsRequest, ObjectId
from specter.scripts.items import Table, item_of, place_below
from specter_app.errors import AppError, Missing
from specter_app.services.connection import ConnectionService
from specter_app.services.objects import CALL_TIMEOUT_S, ObjectService, jsonable

PICTURE_TIMEOUT_S = 5.0
ROWS_AT_ONCE = 500
MAX_TABLE_ROWS = 2000  # of a table that becomes a check


class Contents:
    def __init__(self, connection: ConnectionService, objects: ObjectService):
        self._connection, self._objects = connection, objects

    def page(self, object_id: str, parent: str = "", first_row: int = 0, rows: int = ROWS_AT_ONCE, below: bool = False) -> ItemsPage:
        """Some rows of entries; `parent`: the place of an entry, as entries have it ("0:0/2:0"), for those below it."""
        client = self._connection.client
        client.need("items")
        try:
            return client.object_stub.GetItems(ItemsRequest(object_id=ObjectId(id=object_id), parent=parent, first_row=first_row,
                                                            rows=max(1, rows), below=below), timeout=CALL_TIMEOUT_S)
        except grpc.RpcError as e:
            if e.code() is grpc.StatusCode.INVALID_ARGUMENT and "no items" in (e.details() or ""):
                raise Missing("This object has no entries.") from e
            raise

    def items(self, object_id: str, parent: str = "", first_row: int = 0, rows: int = ROWS_AT_ONCE) -> dict[str, Any]:
        """The same for the page."""
        page = self.page(object_id, parent, first_row, rows)
        return {"row_count": page.row_count, "column_count": page.column_count, "columns": list(page.columns),
                "items": [{"text": i.text, "row": i.row, "column": i.column, "parent": i.parent, "below": place_below(i),
                           "path": i.path, "checked": i.checked, "selected": i.selected, "enabled": i.enabled,
                           "children": i.children, "value": jsonable(i.value)} for i in map(item_of, page.items)]}

    def item(self, object_id: str, path: str, column: int | str | None = None) -> Item:
        """The entry with these texts."""
        request = ItemRequest(object_id=ObjectId(id=object_id), path=path)
        if column is not None:
            request.column.CopyFrom(convert_to_value(column))
        try:
            return self._connection.client.object_stub.FindItem(request, timeout=CALL_TIMEOUT_S)
        except grpc.RpcError as e:
            if e.code() is grpc.StatusCode.NOT_FOUND:
                raise Missing(f"It has no entry {path!r}.") from e
            if e.code() is grpc.StatusCode.FAILED_PRECONDITION:
                raise AppError(f"Several entries are called {path!r}. Say which by its row.") from e
            raise

    def table(self, object_id: str) -> Table:
        """All rows of a table, or those of a list or at the top of a tree."""
        rows: dict[int, dict[int, str]] = {}
        columns: list[str] = []
        first = 0
        while True:
            page = self.page(object_id, "", first)
            if page.row_count > MAX_TABLE_ROWS:
                raise AppError(f"It has {page.row_count} rows; a check can have {MAX_TABLE_ROWS}. Check single cells of it.")
            columns = columns or list(page.columns)
            for item in page.items:
                rows.setdefault(item.row, {})[item.column] = item.text
            first = max((item.row for item in page.items), default=first + ROWS_AT_ONCE - 1) + 1  # hidden rows are missing
            if first >= page.row_count:
                return Table(columns, [rows[n] for n in sorted(rows)])

    def rows(self, object_id: str, columns: Sequence[int | str] = ()) -> list[list[str]]:
        """What a table shows now, of all columns or of these, for `checkTable`."""
        table = self.table(object_id)
        if not columns:
            return table.texts()
        places = [table.column(wanted) for wanted in columns]
        if None in places:
            there = ", ".join(table.name_of(column) for column in table.shown)
            raise Missing(f"The table has no column {columns[places.index(None)]!r}. Its columns are: {there}.")
        return [[row.get(place or 0, "") for place in places] for row in table.rows]

    def picture(self, object_id: str) -> tuple[bytes, float]:
        """A picture of the object as PNG (empty when there is nothing to see), and how many pixels one point of it has."""
        client = self._connection.client
        if client.has("grab"):
            picture = client.preview_stub.Grab(GrabRequest(object_id=ObjectId(id=object_id)), timeout=CALL_TIMEOUT_S)
            return bytes(picture.image), picture.scale or 1.0
        stream = client.preview_stub.ListenPreview(ObjectId(id=object_id), timeout=PICTURE_TIMEOUT_S)
        try:
            image = next((bytes(message.image) for message in stream if message.image), b"")
        except grpc.RpcError:
            image = b""
        finally:
            stream.cancel()
        width = (self._objects.values(object_id).get("geometry") or {}).get("width") if image else 0
        return image, struct.unpack(">I", image[16:20])[0] / width if width else 1.0
