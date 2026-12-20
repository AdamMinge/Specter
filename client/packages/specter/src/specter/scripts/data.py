"""Files with test data beside a test: csv, tsv and json."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

KINDS = (".csv", ".tsv", ".json")


def read(name: str, folder: str) -> list[dict[str, Any]]:
    """The rows of a file, each with the names from the first line (or from the objects of a JSON file)."""
    path = Path(folder, name)
    if path.suffix.lower() not in KINDS:
        raise ValueError(f"{name}: data comes from a file that ends with csv, tsv or json.")
    if not path.is_file():
        raise FileNotFoundError(f"There is no file {name} beside the test, in {path.parent}.")
    try:
        text = path.read_text(encoding="utf-8-sig")  # spreadsheets write that mark at the start
    except UnicodeDecodeError:
        raise ValueError(f"{name} is not UTF-8 text. In Excel, save it as: CSV UTF-8.") from None
    rows = _objects(name, text) if path.suffix.lower() == ".json" else _rows(name, text, path.suffix.lower() == ".tsv")
    if not rows:
        raise ValueError(f"{name} has no rows, so nothing would be tested with it.")
    return rows


def _objects(name: str, text: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"{name} is not JSON: {e}") from None
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise ValueError(f'{name} has to be a list of objects: [{{"name": "Alice"}}, {{"name": "Bob"}}]')
    return data


def _rows(name: str, text: str, tabs: bool) -> list[dict[str, Any]]:
    first = text.split("\n", 1)[0]
    # Spreadsheets write semicolons where the comma is the decimal sign.
    delimiter = "\t" if tabs else ";" if first.count(";") > first.count(",") else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter, restval="")
    reader.fieldnames = names = [field.strip() for field in reader.fieldnames or ()]
    if twice := [field for n, field in enumerate(names) if field and field in names[:n]]:
        raise ValueError(f"{name} has two columns that are called {twice[0]!r}.")
    rows = []
    for row in reader:
        if None in row:
            raise ValueError(f"{name}, line {reader.line_num}: there are more values than names in the first line.")
        rows.append(dict(row))
    return rows
