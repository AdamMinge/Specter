from __future__ import annotations

import pytest

from specter.scripts.items import path_of, texts_of


@pytest.mark.parametrize(("texts", "path"), [  # the same as in the server's items_tests.cpp
    (["Fruit", "Apple"], "Fruit/Apple"),
    (["Red/Green", "a\\b", ""], r"Red\/Green/a\b/"),
    (["C:\\", "Users"], r"C:\\/Users"),
    (["Drives", "C:\\"], "Drives/C:\\"),
    (["a\\b", r"c\\d"], r"a\b/c\\d"),
    ([r"a\/b"], r"a\\\/b"),
    ([r"\\", "x"], r"\\\\/x"),
    (["", "Child"], "/Child"),
    (["", "", ""], "//"),
])
def test_a_path_keeps_every_text(texts: list[str], path: str) -> None:
    assert path_of(texts) == path
    assert texts_of(path) == texts
