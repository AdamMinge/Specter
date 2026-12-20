from __future__ import annotations

import pytest

from specter.record.names_use import count_uses, rename_uses


@pytest.mark.parametrize(("text", "uses"), [
    ("import names\nm.click(names.add)\nm.click(names.add)  # names.add\n", 3),
    ("import names as n\nm.click(n.add)\n", 1),
    ("from names import add\nm.click(add)\nm.click(add)\n", 2),
    ("from names import add as plus, other\nm.click(plus)\n", 1),
    ("from names import add\n", 1),
    ("from names import *\nm.click(add)\n", 1),
    ("import names\nm.click(names.address)\nmy.names.add\nadd = 3\nprint(add)\n", 0),
    ("import names\nm.click(names.add\n", 1),  # it is being written
])
def test_every_form_of_import_counts(text: str, uses: int) -> None:
    assert count_uses(text)["add"] == uses


@pytest.mark.parametrize(("before", "after"), [
    ("import names as n\nm.click(n.add)\n", "import names as n\nm.click(n.plus)\n"),
    ("from names import add, other\nm.click(add)\nf'ä{add}'\n", "from names import plus, other\nm.click(plus)\nf'ä{plus}'\n"),
    ("from names import (\n    add as a,\n)\nm.click(a)\n", "from names import (\n    plus as a,\n)\nm.click(a)\n"),
    ("from names import *\nm.click(add)\n", "from names import *\nm.click(plus)\n"),
    # `add` is something else in the function, and `plus` is taken: the line of the import is enough.
    ("from names import add\ndef f(add): return add\nm.click(add)\n",
     "from names import plus as add\ndef f(add): return add\nm.click(add)\n"),
    ("from names import add\nplus = 1\nm.click(add)\n", "from names import plus as add\nplus = 1\nm.click(add)\n"),
    ("m.click(names.add  # names.add\n", "m.click(names.plus  # names.plus\n"),
    ("add = 1\nprint(add, names.address)\n", "add = 1\nprint(add, names.address)\n"),
])
def test_renaming_follows_every_form_of_import(before: str, after: str) -> None:
    assert rename_uses(before, "add", "plus") == after
