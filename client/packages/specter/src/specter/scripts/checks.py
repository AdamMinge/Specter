"""What a script reads from the application and checks, and what it writes into the results."""
from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable, Sequence
from types import FunctionType, MethodType, TracebackType
from typing import Any, NoReturn

import grpc

from specter.client.client import rpc_message
from specter.client.utils import is_too_long
from specter.proto.specter_pb2 import GrabRequest, ItemRequest, ItemsPage, ItemsRequest, ObjectId
from specter.scripts import data, pictures, report
from specter.scripts.base import Missing, ScriptBase
from specter.scripts.errors import ReplayError, TestSkipped, not_found, symbol_of
from specter.scripts.items import Item, Rows, Table, differences, is_place, is_text, item_of, place_below, same_number

PICTURE_TIMEOUT_S = 3.0
NO_OBJECT = ("", "0")  # as the parent of an object that has none
ROWS_AT_ONCE = 1000


def equal(actual: Any, expected: Any) -> bool:
    """Equal as a test means it: 0.1 + 0.2 is 0.3, True is not 1."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual is expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return same_number(actual, expected)
    if isinstance(actual, str) and isinstance(expected, int):
        return is_too_long(expected) and actual == str(expected)  # see `convert_to_value`
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(equal(actual[k], expected[k]) for k in actual)
    if isinstance(actual, (list, tuple)) and isinstance(expected, (list, tuple)):
        return len(actual) == len(expected) and all(map(equal, actual, expected))
    return bool(actual == expected)


def contains(actual: Any, expected: Any) -> bool:
    """A part of a text, or one of the values of a list."""
    if isinstance(actual, str):
        return str(expected) in actual
    return isinstance(actual, (list, tuple)) and any(equal(value, expected) for value in actual)


# How `checkProperty` compares: the function, and the words for the results when it is so and when it is not.
COMPARISONS: dict[str, tuple[Callable[[Any, Any], bool], str, str]] = {
    "equals": (equal, "is", "is not"),
    "differs": (lambda actual, expected: not equal(actual, expected), "differs from", "does not differ from"),
    "contains": (contains, "contains", "does not contain"),
    "matches": (lambda actual, expected: isinstance(actual, str) and re.search(expected, actual) is not None,
                "matches", "does not match"),
}


def holds(condition: Any) -> bool:
    """A method that was not called is true for ever, and the check with it could not fail."""
    if isinstance(condition, (FunctionType, MethodType)):
        raise TypeError("The condition is a method that was not called: write () after it.")
    return bool(condition)


class Case:
    """See `Checks.case`. A class of its own rather than a generator, so that the script's line is found in errors."""

    def __init__(self, name: str):
        self.name = name
        self._before = ""

    def __enter__(self) -> Case:
        reporter = report.current()
        self._before = reporter.case
        reporter.case = f"{self._before} / {self.name}" if self._before else self.name
        reporter.add("section", self.name)
        return self

    def __exit__(self, kind: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> bool:
        reporter = report.current()
        try:
            if not isinstance(exc, Exception):  # none, or one that has to end the script
                return False
            reporter.error(exc, report.location_of(exc))
            return True
        finally:
            reporter.case = self._before


class Checks(ScriptBase):
    """A check that fails is reported and the script goes on, as in Squish; the test has failed when it ends."""

    def compare(self, actual: Any, expected: Any, message: str = "") -> bool:
        """Check that two values are equal."""
        ok = equal(actual, expected)
        report.current().add("pass" if ok else "fail", message or f"{actual!r} is {'' if ok else 'not '}{expected!r}",
                             "" if ok else f"expected: {expected!r}\nactual:   {actual!r}")
        return ok

    def verify(self, condition: Any, message: str = "") -> bool:
        """Check that a condition holds."""
        ok = holds(condition)
        report.current().add("pass" if ok else "fail", message or f"the condition is {ok}")
        return ok

    def checkProperty(self, query: str, name: str, expected: Any, timeout: float | None = None, *,
                      how: str = "equals") -> bool:
        """Check a property of an object, waiting until it has the value. `name` may go into a value: "geometry.width".

            m.checkProperty(names.statusLabel, "text", "Added", how="contains")

        `how`: "equals", "differs", "contains" (a part of a text) or "matches" (a regular expression, for a part of a text).
        """
        if how not in COMPARISONS:
            raise ValueError(f"how={how!r}: there are {', '.join(map(repr, COMPARISONS))}.")
        if how == "matches":
            re.compile(expected)  # says what is wrong with it at once
        compared, is_so, is_not = COMPARISONS[how]
        symbol, actual = symbol_of(query), self._read_until(query, name, expected, self._seconds(timeout), compared)
        ok = not isinstance(actual, Missing) and compared(actual, expected)
        shown = actual.why if isinstance(actual, Missing) else repr(actual)
        wanted = repr(expected) if how == "equals" else f"{is_so} {expected!r}"
        report.current().add("pass" if ok else "fail", f"{symbol}.{name} {is_so if ok else is_not} {expected!r}",
                             "" if ok else f"expected: {wanted}\nactual:   {shown}",
                             missing=actual.query if isinstance(actual, Missing) else "")
        return ok

    def checkExists(self, query: str, timeout: float | None = None) -> bool:
        """Check that an object matches the query, waiting for it."""
        ok = self._wait_until(lambda: bool(self._find(query)), self._seconds(timeout))
        report.current().add("pass" if ok else "fail", f"{symbol_of(query)} {'exists' if ok else 'does not exist'}",
                             missing="" if ok else query)
        return ok

    def checkMissing(self, query: str, timeout: float | None = None) -> bool:
        """Check that no object matches the query, waiting until none does."""
        ok = self._wait_until(lambda: not self._find(query), self._seconds(timeout))
        report.current().add("pass" if ok else "fail", f"{symbol_of(query)} {'does not exist' if ok else 'still exists'}")
        return ok

    # ---- waiting ---------------------------------------------------------------------

    def waitForProperty(self, query: str, name: str, expected: Any, timeout: float | None = None) -> None:
        """Wait until a property has the value; raises TimeoutError when it does not in time."""
        seconds = self._seconds(timeout)
        actual = self._read_until(query, name, expected, seconds)
        if isinstance(actual, Missing) or not equal(actual, expected):
            shown = f"cannot be read ({actual.why})" if isinstance(actual, Missing) else f"is still {actual!r}"
            message = f"{symbol_of(query)}.{name} {shown} after {seconds:g} seconds (waited for {expected!r})."
            raise not_found(message, query) if isinstance(actual, Missing) and actual.query else TimeoutError(message)

    def waitFor(self, condition: Callable[[], Any], timeout: float | None = None, message: str = "",
                required: bool = True) -> bool:
        """Wait until `condition()` is true. Raises TimeoutError when it is not in time; `message` then says what was
        waited for. With `required=False` it returns False instead."""
        seconds = self._seconds(timeout)
        if self._wait_until(lambda: holds(condition()), seconds):
            return True
        if not required:
            return False
        raise TimeoutError(f"{message}: not within {seconds:g} seconds." if message
                           else f"The condition was not met within {seconds:g} seconds.")

    def wait(self, seconds: float) -> None:
        """Do nothing for a while. Waiting for an object or a property is usually better."""
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0:
            report.current().checkpoint()
            time.sleep(min(left, 0.05))

    def _read_until(self, query: str, name: str, expected: Any, timeout: float,
                    compared: Callable[[Any, Any], bool] = equal) -> Any:
        actual: Any = None

        def matches() -> bool:
            nonlocal actual
            found = self._find_one(query)
            actual = found if isinstance(found, Missing) else self._read_property(found, name)
            return not isinstance(actual, Missing) and compared(actual, expected)

        self._wait_until(matches, timeout)
        return actual

    # ---- what goes into the results -----------------------------------------------------

    def passed(self, message: str) -> None:
        """Report something that is as it should be."""
        report.current().add("pass", message)

    def failed(self, message: str) -> None:
        """Report something that is not as it should be. The script goes on, and the test has failed."""
        report.current().add("fail", message)

    def log(self, message: Any, detail: str = "") -> None:
        """Write a line into the results."""
        report.current().add("log", str(message), detail)

    def section(self, title: str) -> None:
        """A heading for what follows in the results."""
        report.current().add("section", title)

    def skip(self, why: str = "") -> NoReturn:
        """End the test here, as skipped: for what only shows while it runs, such as a printer that is not there.

            if sys.platform != "win32":
                m.skip("only for Windows")
        """
        report.current().add("log", f"Skipped: {why}" if why else "Skipped")
        raise TestSkipped(why)

    def case(self, name: str) -> Case:
        """One of several cases of a test. What fails inside is reported for this case, also an error, and the test goes on
        after it, with the next case:

            for person in m.dataset("people.csv"):
                with m.case(person["name"]):
                    m.setText(names.nameEdit, person["name"])
        """
        return Case(str(name))

    def dataset(self, name: str) -> list[dict[str, Any]]:
        """The rows of a csv, tsv or json file beside the test, as dicts. The first line of a csv or tsv file has the names,
        and its values are texts; a json file is a list of objects, whose values stay what they are."""
        return data.read(name, report.script_folder())

    # ---- entries of lists, tables, trees, combo boxes, tab bars and menus ---------------------

    def items(self, query: str, parent: str | Item = "") -> list[Item]:
        """The entries of a list, a table, a tree, a combo box, a tab bar or a menu, as they are now.

        Of a tree these are the ones at the top, or those below `parent`: an item, or its texts ("Development/Ada").
        Each has `text`, `row`, `column`, `path`, `checked`, `selected`, `children`; a table has one for every cell.
        """
        self._client.need("items")
        found = self._wait_for_id(query, self._seconds(None))
        try:
            return [item_of(item) for page in self._pages(found, self._place(found, parent)) for item in page.items]
        except grpc.RpcError as e:
            if e.code() is grpc.StatusCode.NOT_FOUND:
                shown = parent.path if isinstance(parent, Item) else parent
                raise ReplayError(f"there is no item {shown!r} in {symbol_of(query)}") from None
            raise self._items_error(e, query) from None

    def table(self, query: str) -> list[list[str]]:
        """The texts of a table, row by row, as they are now. Of a tree these are the rows at the top."""
        self._client.need("items")
        found = self._wait_for_id(query, self._seconds(None))
        try:
            return self._table(found).texts()
        except grpc.RpcError as e:
            raise self._items_error(e, query) from None

    def cell(self, query: str, row: int | str, column: int | str = 0, timeout: float | None = None) -> str:
        """The text of one cell, waiting until it is there. `row` is a number from 0 or the text of the row's first column,
        `column` a number or the text of its header: `m.cell(names.peopleTable, "Alice", "Age")`."""
        self._client.need("items")
        seconds, text, header = self._seconds(timeout), "", list[str]()

        def there() -> bool:
            nonlocal text
            found = self._find_one(query)
            if isinstance(found, Missing):
                return False
            try:
                page = self._row(found, row)
            except grpc.RpcError as e:
                if e.code() is grpc.StatusCode.NOT_FOUND:
                    return False
                raise
            header[:] = page.columns
            wanted = column if isinstance(column, int) else header.index(column) if column in header else -1
            cells = [item.text for item in page.items if item.column == wanted]
            text = cells[0] if cells else ""
            return bool(cells)

        try:
            if self._wait_until(there, seconds):
                return text
        except grpc.RpcError as e:
            raise self._items_error(e, query) from None
        columns = f" Its columns are: {', '.join(header)}." if any(header) and column not in header else ""
        raise TimeoutError(f"{symbol_of(query)} has no cell {row!r}, {column!r} after {seconds:g} seconds.{columns}")

    def checkCell(self, query: str, row: int | str, column: int | str, expected: Any, timeout: float | None = None) -> bool:
        """Check the text of one cell of a table, or of an entry of a list, waiting until it is as expected.

            m.checkCell(names.peopleTable, "Alice", "Age", 42)

        `row` and `column` are as for `cell`.
        """
        self._client.need("items")
        symbol, seconds, actual = symbol_of(query), self._seconds(timeout), ""
        deadline = time.monotonic() + seconds

        def same() -> bool:
            nonlocal actual
            actual = self.cell(query, row, column, timeout=max(0.0, deadline - time.monotonic()))
            return is_text(actual, expected)

        detail, missing = "", ""
        try:
            ok = self._wait_until(same, seconds)
            detail = "" if ok else f"expected: {expected!r}\nactual:   {actual!r}"
        except TimeoutError as e:  # there is no such cell
            ok, detail = False, str(e)
            found = self._find_one(query)
            missing = found.query if isinstance(found, Missing) else ""
        report.current().add("pass" if ok else "fail", f"{symbol}[{row!r}, {column!r}] is {'' if ok else 'not '}{expected!r}",
                             detail, missing=missing)
        return ok

    def checkTable(self, query: str, expected: Rows | str, columns: Sequence[str | int] | None = None,
                   timeout: float | None = None) -> bool:
        """Check the rows of a table (or of a list, or at the top of a tree), waiting until they are as expected.

            m.checkTable(names.peopleTable, [["Alice", 42], ["Bob", 7]], columns=["Name", "Age"])
            m.checkTable(names.peopleTable, "people.csv")

        `expected`: rows of values, dicts by the texts of the header, or the name of a csv, tsv or json file beside the test,
        whose names say which columns count. `columns`: which ones do, by text or number; all without it.
        """
        self._client.need("items")
        rows: Rows = self.dataset(expected) if isinstance(expected, str) else expected
        lines: list[str] = []
        missing = ""

        def same() -> bool:
            nonlocal missing
            found = self._find_one(query)
            missing = found.query if isinstance(found, Missing) else ""
            if isinstance(found, Missing):
                lines[:] = [found.why]
                return False
            try:
                lines[:] = differences(self._table(found), rows, columns)
            except grpc.RpcError as e:
                if e.code() is not grpc.StatusCode.INVALID_ARGUMENT:
                    raise
                lines[:] = [str(self._items_error(e, query))]
            return not lines

        ok = self._wait_until(same, self._seconds(timeout))
        many = {0: "no rows, as expected", 1: "the expected row"}.get(len(rows), f"the {len(rows)} expected rows")
        report.current().add("pass" if ok else "fail",
                             f"{symbol_of(query)} {f'has {many}' if ok else 'does not have the expected rows'}", "\n".join(lines),
                             missing=missing)
        return ok

    def _pages(self, object_id: str, parent: str = "") -> list[ItemsPage]:
        pages, first = list[ItemsPage](), 0
        while True:
            report.current().checkpoint()
            page = self._client.object_stub.GetItems(ItemsRequest(
                object_id=ObjectId(id=object_id), parent=parent, first_row=first, rows=ROWS_AT_ONCE))
            pages.append(page)
            # Hidden rows are missing in a page, so it may end early or be empty.
            first = max((item.row for item in page.items), default=first + ROWS_AT_ONCE - 1) + 1
            if first >= page.row_count:
                return pages

    def _place(self, object_id: str, parent: str | Item) -> str:
        if isinstance(parent, Item):
            return place_below(parent)
        if is_place(parent):
            return parent
        return place_below(self._client.object_stub.FindItem(ItemRequest(object_id=ObjectId(id=object_id), path=parent)))

    def _row(self, object_id: str, row: int | str) -> ItemsPage:
        stub, owner = self._client.object_stub, ObjectId(id=object_id)
        if isinstance(row, str):
            found = stub.FindItem(ItemRequest(object_id=owner, path=row))
            return stub.GetItems(ItemsRequest(object_id=owner, parent=found.parent, first_row=found.row, rows=1))
        return stub.GetItems(ItemsRequest(object_id=owner, first_row=row, rows=1)) if row >= 0 else ItemsPage()

    def _table(self, object_id: str) -> Table:
        pages = self._pages(object_id)
        rows: dict[int, dict[int, str]] = {}
        for page in pages:
            for item in page.items:
                rows.setdefault(item.row, {})[item.column] = item.text
        return Table(list(pages[0].columns), [rows[n] for n in sorted(rows)])

    def _items_error(self, error: grpc.RpcError, query: str) -> Exception:
        code = error.code()
        if code is grpc.StatusCode.FAILED_PRECONDITION:
            return ReplayError(f"{symbol_of(query)}: {error.details()}")
        if code is grpc.StatusCode.INVALID_ARGUMENT and "object" not in (error.details() or ""):
            return ReplayError(f"{symbol_of(query)} has no items")
        return error if isinstance(error, Exception) and code is grpc.StatusCode.UNAVAILABLE else ReplayError(
            f"{symbol_of(query)}: {rpc_message(error)}")

    # ---- pictures --------------------------------------------------------------------------------

    def screenshot(self, title: str = "Screenshot", query: str | None = None) -> bool:
        """Put a picture of an object (of the window in use without `query`) into the results."""
        image = self._picture(self._wait_for_id(query, self._seconds(None))) if query else self._failure_picture()
        if image is None:
            report.current().add("log", f"{title}: there was nothing to picture")
            return False
        report.current().add("screenshot", title, image=image)
        return True

    def checkPicture(self, query: str, name: str, tolerance: float = 0.0, ignore: Sequence[str | pictures.Area] = (),
                     timeout: float | None = None, colorTolerance: int = 0) -> bool:
        """Check that an object looks like the picture `pictures/<name>.png` of the suite, waiting until it does.

            m.checkPicture(names.personForm, "empty form", ignore=[names.clockLabel, (10, 10, 80, 20)])

        `tolerance` is the share of pixels that may differ: 0.01 for one in a hundred. `ignore`: what does not count, as
        objects or as areas of the picture (x, y, width, height). `colorTolerance`: how far red, green and blue of a pixel may be
        off, from 0 to 255; 2 or 3 for a computer that rounds them another way. When there is no picture of this name yet, the
        check fails and the results offer the actual one.
        """
        if not 0 <= colorTolerance <= 255:
            raise ValueError(f"colorTolerance={colorTolerance}: it is a difference between two colours, from 0 to 255.")
        if not 0 <= tolerance <= 1:
            raise ValueError(f"tolerance={tolerance:g}: it is a share of the pixels, from 0 to 1. 0.05 means five in a hundred.")
        path = pictures.path_of(name, report.script_folder())
        expected = path.read_bytes() if path.is_file() else None
        update = os.environ.get(pictures.UPDATE_ENV) == "1"
        before: bytes | None = None
        actual: bytes | None = None
        missing = ""
        result = pictures.Comparison()

        def same() -> bool:
            nonlocal before, actual, result, missing
            before, actual = actual, None
            found = self._find_one(query)
            missing = found.query if isinstance(found, Missing) else ""
            if isinstance(found, Missing):
                result = pictures.Comparison(found.why)
                return False
            grabbed = self._grab(found)
            if grabbed is None:
                result = pictures.Comparison("there is nothing to see: the object is hidden, or it has no size")
                return False
            actual, scale = grabbed
            if expected is None:
                result = pictures.Comparison("there is no such picture yet")
            else:
                areas, unseen = self._areas(found, ignore)
                result = pictures.compare(expected, actual, tolerance, areas, scale, colorTolerance)
                if result.problem and unseen:
                    result.problem += f"\nnot found, so not ignored: {', '.join(unseen)}"
            # One that is to be kept has to stand still: an animation may be under way.
            return not result.problem or (before == actual if update else expected is None)

        self._wait_until(same, self._seconds(timeout))
        symbol, reporter = symbol_of(query), report.current()
        if not result.problem:
            reporter.add("pass", f"{symbol} looks like the picture '{name}'", picture_name=name)
            return True
        if update and actual is not None:
            pictures.write(path, actual)
            reporter.add("log", f"The picture '{name}' of {symbol} was written", str(path), image=actual, picture_name=name)
            return True
        if expected is None and actual is not None:
            reporter.add("fail", f"There is no picture '{name}' of {symbol} yet",
                         f"Look at the one of now. If it is right, take it in the results, or run the tests once with "
                         f"renewed pictures (specter run --update-pictures).\nIt belongs into {path}", image=actual, picture_name=name)
            return False
        reporter.add("fail", f"{symbol} does not look like the picture '{name}'", result.problem, image=actual,
                     expected=expected, difference=result.difference, picture_name=name, missing=missing)
        return False

    def _areas(self, object_id: str, ignore: Sequence[str | pictures.Area]) -> tuple[list[pictures.Area], list[str]]:
        """What does not count in the picture of an object, and the names of what was not found."""
        areas, missing = list[pictures.Area](), list[str]()
        origin = None
        for one in ignore:
            if not isinstance(one, str):
                areas.append(one)
                continue
            self._client.need("bounds")
            stub = self._client.object_stub
            origin = origin or stub.GetBounds(ObjectId(id=object_id)).rect
            ids = self._find(one)
            if not ids:
                missing.append(symbol_of(one))
            for found in ids:
                rect = stub.GetBounds(ObjectId(id=found)).rect
                areas.append((rect.x - origin.x, rect.y - origin.y, rect.width, rect.height))
        return areas, missing

    def _grab(self, object_id: str) -> tuple[bytes, float] | None:
        """A picture of an object and its pixels for one logical pixel; None when there is nothing to see."""
        if self._client.has("grab"):
            try:
                found = self._client.preview_stub.Grab(GrabRequest(object_id=ObjectId(id=object_id)), timeout=PICTURE_TIMEOUT_S)
            except grpc.RpcError:
                return None
            return (bytes(found.image), found.scale or 1.0) if found.image else None
        stream = self._client.preview_stub.ListenPreview(ObjectId(id=object_id), timeout=PICTURE_TIMEOUT_S)
        try:
            return next(((bytes(message.image), 1.0) for message in stream if message.image), None)
        except grpc.RpcError:
            return None
        finally:
            stream.cancel()

    def _picture(self, object_id: str) -> bytes | None:
        grabbed = self._grab(object_id)
        return None if grabbed is None else grabbed[0]

    def _failure_picture(self) -> bytes | None:
        """The window a person would look at: an open modal dialog, else the window of the object used last.

        An application that does not answer (which may be why the script failed) is not waited for a second time.
        """
        modal = self._find(json.dumps({"properties": {"modal": True, "visible": True}}), PICTURE_TIMEOUT_S)
        for candidate in (*reversed(modal), self._window_of_last_object()):
            if candidate and (image := self._picture(candidate)):
                return image
        for window in self._find(json.dumps({"path": "^[^/]*$", "properties": {"visible": True}}), PICTURE_TIMEOUT_S):
            if image := self._picture(window):
                return image
        return None

    def _window_of_last_object(self) -> str | None:
        current = self._last_object
        for _ in range(200):  # no object tree is this deep
            if current is None:
                return None
            try:
                parent = self._client.object_stub.GetParent(ObjectId(id=current), timeout=PICTURE_TIMEOUT_S).id
            except grpc.RpcError:
                return None
            if parent in NO_OBJECT:
                return current
            current = parent
        return None


