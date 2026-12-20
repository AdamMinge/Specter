"""How the files of a suite use the names of its object map, however they import it.

`import names`, `import names as n`, `from names import addButton`, `from names import addButton as button`.
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass, field

MODULE = "names"


@dataclass
class _Imports:
    modules: set[str] = field(default_factory=lambda: {MODULE})  # what the file calls the object map
    names: list[ast.alias] = field(default_factory=list)  # of `from names import …`
    everything: bool = False  # from names import *


def _imports(tree: ast.Module | None) -> _Imports:
    found = _Imports()
    for node in ast.walk(tree) if tree is not None else ():
        if isinstance(node, ast.Import):
            found.modules |= {alias.asname for alias in node.names if alias.name == MODULE and alias.asname}
        elif isinstance(node, ast.ImportFrom) and node.module == MODULE and not node.level:
            found.names += [alias for alias in node.names if alias.name != "*"]
            found.everything |= any(alias.name == "*" for alias in node.names)
    return found


def _tree(text: str) -> ast.Module | None:
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):  # it is being written
        return None


def _attribute(modules: Collection[str], symbol: str) -> re.Pattern[str]:
    """`names.addButton`, also in a comment, so that a comment does not tell of a name that is gone."""
    return re.compile(rf"(?<![\w.])({'|'.join(map(re.escape, sorted(modules)))})\.{symbol}(?!\w)")


def count_uses(text: str) -> Counter[str]:
    """{name: how often the file uses it}. A name that is only imported counts once, as the file needs it."""
    tree = _tree(text)
    imports = _imports(tree)
    found = Counter(m[2] for m in _attribute(imports.modules, r"([^\W\d]\w*)").finditer(text))
    if tree is None or not (imports.names or imports.everything):
        return found
    read = Counter(node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load))
    for alias in imports.names:
        found[alias.name] += max(1, read[alias.asname or alias.name])
    if imports.everything:  # whoever asks knows which of them are names of the map
        found += read
    return found


def rename_uses(text: str, old: str, new: str) -> str:
    """The file with another name for an object, wherever it uses it."""
    tree = _tree(text)
    imports = _imports(tree)
    text = _attribute(imports.modules, re.escape(old)).sub(rf"\1.{new}", text)
    tree = _tree(text) if imports.names or imports.everything else None
    if tree is None:
        return text
    edits: list[tuple[int, int, str]] = []  # (line, column in UTF-8 bytes, what stands there instead of the old name)
    aliases = [alias for alias in _imports(tree).names if alias.name == old]
    plain = [alias for alias in aliases if alias.asname is None]
    edits += [(alias.lineno, alias.col_offset, new) for alias in aliases if alias.asname is not None]
    if plain or imports.everything:
        if _free(tree, old, new):
            edits += [(alias.lineno, alias.col_offset, new) for alias in plain]
            edits += [(node.lineno, node.col_offset, new) for node in ast.walk(tree)
                      if isinstance(node, ast.Name) and node.id == old]
        else:  # the name means something else in places: the file goes on calling the object what it did
            edits += [(alias.lineno, alias.col_offset, f"{new} as {old}") for alias in plain]
    lines = text.split("\n")
    for line, column, instead in sorted(edits, reverse=True):
        data = lines[line - 1].encode("utf-8")
        assert data[column:].startswith(old.encode())
        lines[line - 1] = (data[:column] + instead.encode() + data[column + len(old.encode()):]).decode("utf-8")
    return "\n".join(lines)


def _free(tree: ast.Module, old: str, new: str) -> bool:
    """Whether the old name only ever means the object, and the new one nothing yet."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if node.id == new or node.id == old and not isinstance(node.ctx, ast.Load):
                return False
        elif (isinstance(node, ast.arg) and node.arg in (old, new)
              or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name in (old, new)
              or isinstance(node, (ast.Global, ast.Nonlocal)) and {old, new} & set(node.names)
              or isinstance(node, ast.ExceptHandler) and node.name in (old, new)
              or isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name in (old, new)
              or isinstance(node, ast.alias) and (node.asname or node.name) == new):
            return False
    return True
