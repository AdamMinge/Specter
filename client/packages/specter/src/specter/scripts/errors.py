"""What a script's `m` raises, and how it names the objects of the application."""
from __future__ import annotations

import json
import sys


class ReplayError(Exception):
    """The application did not do what the script asked for; the text says what and why."""


class TestSkipped(SystemExit):
    """The test ends itself with `m.skip`: a script that was started by hand ends well."""

    __test__ = False  # not a test of pytest

    def __init__(self, why: str):
        super().__init__(0)
        self.why = why


def not_found(message: str, query: str) -> TimeoutError:
    """For a query that no object, or more than one, matched in time. The error knows the query: see `missing_query`."""
    error = TimeoutError(message)
    vars(error)["query"] = query
    return error


def missing_query(error: BaseException) -> str:
    """The query that did not lead to an object, when that is why the script failed."""
    return str(getattr(error, "query", "")) if isinstance(error, TimeoutError) else ""


def symbol_of(query: str) -> str:
    """The name of a query in the script's object map (`names.py`), else something readable from the query itself."""
    names = sys.modules.get("names")
    for name, value in vars(names).items() if names is not None else ():
        if value == query and not name.startswith("__"):
            return name
    try:
        data = json.loads(query)
        return str(data.get("properties", {}).get("objectName") or data.get("path") or data.get("type") or query)
    except (json.JSONDecodeError, AttributeError):
        return query


def how_many(found: int) -> str:
    """Why a query did not lead to an object."""
    if not found:
        return "the object was not found"
    return f"{found} objects match the query, and it must match exactly one"
