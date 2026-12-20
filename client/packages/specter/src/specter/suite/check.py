"""What cannot work in a file of a suite, told before it runs: `check_file`.

The file is only read, never run. What cannot be known from its text is left out: a warning that is wrong once is the
reason to look at none of them. So only an `m` that is certain to be the script's is looked at, and what the suite itself
gives to it, or to the object map, counts as there.
"""
from __future__ import annotations

import ast
import difflib
import inspect
import re
import warnings
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import cache, lru_cache

from specter.suite.suite import HOOKS_FILE, NAMES_FILE, TestInfo, read_skip, read_tags, set_while_running

# The functions that are called with `m`; see `specter.scripts.run`.
_OF_A_TEST = ("setup", "main", "teardown")
_OF_HOOKS = ("before_test", "after_test")
_MAP = NAMES_FILE.removesuffix(".py")
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
# Who catches these tries out what is there.
_TRIED = {"AttributeError", "ImportError", "ModuleNotFoundError", "TypeError"}
_SETS_ATTRIBUTE = re.compile(r"\.(\w+)\s*(?::[^=\n]+)?=(?!=)")


@dataclass(frozen=True)
class Finding:
    """A place of the file and what is wrong there. Lines count from 1, columns from 0, in characters."""

    line: int
    column: int
    end_line: int
    end_column: int
    message: str
    proposal: str = ""  # what to write there instead, when that is clear


def check_file(file: str, text: str, files: Mapping[str, str]) -> list[Finding]:
    """What cannot work in this text of a file, in the order of its lines. `files`: the texts of the suite, by their
    names, with the object map among them; that of the file itself does not count."""
    tree = _parsed(file, text)
    if isinstance(tree, Finding):
        return [tree]
    given = [_given_attributes(other) for other in {**files, file: text}.values()]
    checker = _Checker(text.split("\n"), tree, None if None in given else {a for some in given if some for a in some})
    if file.startswith("test_"):
        checker.tags()
        checker.script_module(_OF_A_TEST)
    else:
        checker.script_module(_OF_HOOKS if file == HOOKS_FILE else ())
    if file != NAMES_FILE and NAMES_FILE in files:
        checker.names(_defined(files[NAMES_FILE]))
    return sorted(checker.found, key=lambda f: (f.line, f.column))


def _tree(text: str) -> ast.Module | None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _parsed(file: str, text: str) -> ast.Module | Finding:
    """The file as Python has it, or why it has none."""
    try:
        with warnings.catch_warnings():  # about what works all the same
            warnings.simplefilter("ignore")
            compile(text, file, "exec", dont_inherit=True)  # this finds more: `return` outside of a function
            return ast.parse(text, file)
    except SyntaxError as e:
        return _syntax(e, text.split("\n"))
    except (ValueError, RecursionError, MemoryError) as e:
        return Finding(1, 0, 1, len(text.split("\n")[0]), f"Python cannot read this file: {e or type(e).__name__}.")


def _syntax(error: SyntaxError, lines: list[str]) -> Finding:
    number = min(max(error.lineno or 1, 1), len(lines))
    while number > 1 and not lines[number - 1].strip():  # the end of the file: something before it is not finished
        number -= 1
    line = lines[number - 1]
    start, end = (error.offset or 0) - 1, (error.end_offset or 0) - 1
    if number != error.lineno or not 0 <= start < len(line):
        start, end = len(line) - len(line.lstrip()), len(line)
    elif error.end_lineno != error.lineno or end <= start:
        end = start + 1 if error.end_lineno == error.lineno else len(line)
    return Finding(number, start, number, min(end, len(line)), f"This is not Python: {error.msg}.")


# ---- what the files bind and set -------------------------------------------------------------------------------------


def _bindings(node: ast.AST) -> Iterator[str]:
    """The names that this node itself gives a value."""
    if isinstance(node, ast.Name):
        if not isinstance(node.ctx, ast.Load):
            yield node.id
    elif isinstance(node, ast.arg):
        yield node.arg
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        yield from ((alias.asname or alias.name).split(".")[0] for alias in node.names)
    elif isinstance(node, (ast.Global, ast.Nonlocal)):
        yield from node.names
    elif isinstance(node, ast.MatchMapping):
        if node.rest:
            yield node.rest
    elif isinstance(name := getattr(node, "name", None), str) and not isinstance(node, ast.alias):
        yield name  # functions, classes, `except … as`, `case … as`, the parameters of types


def _called(node: ast.AST) -> str:
    """`setattr` of `setattr(…)` and of `monkeypatch.setattr(…)`."""
    function = node.func if isinstance(node, ast.Call) else None
    return function.id if isinstance(function, ast.Name) else function.attr if isinstance(function, ast.Attribute) else ""


@lru_cache(1000)  # a suite may have many files, and one of them is checked again and again
def _given_attributes(text: str) -> frozenset[str] | None:
    """Every attribute that a file sets on anything, as it may be on `m`; None: it can be any."""
    tree = _tree(text)
    if tree is None:  # it is being written
        return frozenset(_SETS_ATTRIBUTE.findall(text))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr == "__dict__":
                return None
            if not isinstance(node.ctx, ast.Load):
                found.add(node.attr)
        elif (called := _called(node)) in ("exec", "vars"):
            return None
        elif called in ("setattr", "__setattr__", "hasattr"):
            assert isinstance(node, ast.Call)
            name = node.args[1] if len(node.args) > 1 else None
            if isinstance(name, ast.Constant) and isinstance(name.value, str):
                found.add(name.value)
            elif called != "hasattr":
                return None
    return frozenset(found)


def _defined(object_map: str) -> set[str] | None:
    """The names the object map has; None when it is no Python, or makes some in a way that only running it tells."""
    tree = _tree(object_map)
    if tree is None:
        return None
    found: set[str] = set()
    for node in ast.walk(tree):
        if _called(node) in ("exec", "globals", "locals", "setattr", "vars"):
            return None
        found.update(_bindings(node))
    return None if found & {"*", "__getattr__"} else found


def _tries(node: ast.Try | ast.TryStar) -> bool:
    """Whether it is there to see what goes wrong, such as with an older Specter."""
    caught = (name for handler in node.handlers if handler.type is not None for name in ast.walk(handler.type))
    return any(isinstance(name, ast.Name) and name.id in _TRIED for name in caught)


def _walk(nodes: Iterable[ast.AST], without: str = "") -> Iterator[ast.AST]:
    """These nodes and all below them, except what a `try` tries out, and functions with a parameter `without`."""
    waiting = list(nodes)
    while waiting:
        node = waiting.pop()
        if isinstance(node, _FUNCTIONS) and any(a.arg == without for a in _parameters(node)):
            continue
        yield node
        if isinstance(node, (ast.Try, ast.TryStar)) and _tries(node):
            waiting += [*node.handlers, *node.orelse, *node.finalbody]
        else:
            waiting += ast.iter_child_nodes(node)


def _parameters(function: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) -> list[ast.arg]:
    a = function.args
    return [*a.posonlyargs, *a.args, *a.kwonlyargs, *(extra for extra in (a.vararg, a.kwarg) if extra is not None)]


# ---- what `m` can do -------------------------------------------------------------------------------------------------


@cache
def _script_module() -> tuple[frozenset[str], dict[str, inspect.Signature]]:
    """Every attribute of `m`, and how its methods are called."""
    from specter.scripts import ScriptModule  # it needs the suite for its pictures

    names = {name for cls in ScriptModule.__mro__ for name in inspect.get_annotations(cls)} | set(dir(ScriptModule))
    calls = {}
    for name, method in inspect.getmembers(ScriptModule, inspect.isfunction):
        whole = inspect.signature(method)
        calls[name] = whole.replace(parameters=[p.replace(annotation=p.empty) for p in whole.parameters.values()][1:],
                                    return_annotation=whole.empty)
    return frozenset(names), calls


def _closest(name: str, known: Collection[str]) -> str:
    """The name that was probably meant, or ""."""
    public = [other for other in known if not other.startswith("_")]
    same = [other for other in public if other.lower() == name.lower()]
    return next(iter(same or difflib.get_close_matches(name, public, 1, 0.75)), "")


def _meant(proposal: str) -> str:
    return f" Did you mean {proposal}?" if proposal else ""


def _is_class(annotation: ast.expr | None, names: Collection[str]) -> bool:
    """Whether a parameter is said to be one of these, also in quotes."""
    if isinstance(annotation, ast.Constant):
        return annotation.value in names
    return annotation is not None and ast.unparse(annotation) in names


class _Checker:
    def __init__(self, lines: list[str], tree: ast.Module, given: set[str] | None):
        self._lines, self._tree = lines, tree
        self._given = given  # attributes the suite sets; None: it can be any
        self.found: list[Finding] = []

    def _column(self, line: int, column: int) -> int:
        """Python counts in UTF-8 bytes."""
        return len(self._lines[line - 1].encode()[:column].decode(errors="ignore"))

    def _mark(self, node: ast.expr | ast.keyword, message: str, proposal: str = "") -> None:
        assert node.end_lineno is not None and node.end_col_offset is not None
        self.found.append(Finding(node.lineno, self._column(node.lineno, node.col_offset), node.end_lineno,
                                  self._column(node.end_lineno, node.end_col_offset), message, proposal))

    def _mark_name(self, line: int, start: int, name: str, message: str, proposal: str = "") -> None:
        column = self._column(line, start)
        self.found.append(Finding(line, column, line, column + len(name), message, proposal))

    def _mark_attribute(self, node: ast.Attribute, message: str, proposal: str = "") -> None:
        assert node.end_lineno is not None and node.end_col_offset is not None
        self._mark_name(node.end_lineno, node.end_col_offset - len(node.attr.encode()), node.attr, message, proposal)

    # ---- tags ------------------------------------------------------------------------

    def tags(self) -> None:
        """`TAGS` and `SKIP` are read without running the file, so they have to be plain."""
        for statement in self._tree.body:
            targets = statement.targets if isinstance(statement, ast.Assign) else \
                [statement.target] if isinstance(statement, ast.AnnAssign) else []
            value = statement.value if isinstance(statement, (ast.Assign, ast.AnnAssign)) else None
            for target in targets:
                if value is None or not isinstance(target, ast.Name) or target.id not in ("TAGS", "SKIP"):
                    continue
                info = TestInfo()
                (read_tags if target.id == "TAGS" else read_skip)(info, value)
                for problem in info.problems:
                    self._mark(value, problem)
        for statement, problem in set_while_running(self._tree):
            assert isinstance(statement, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and statement.value is not None
            self._mark(statement.value, problem)

    # ---- m -------------------------------------------------------------------------------

    def script_module(self, functions: Collection[str]) -> None:
        """`functions` at the top of the file are called with `m`; others say that they take one."""
        for statement in self._tree.body:
            if isinstance(statement, ast.AsyncFunctionDef) and statement.name in functions:
                name = statement.name
                self._mark_name(statement.lineno, statement.col_offset, "async", f"{name} is async, and nothing of it would run. "
                                f"Write it without: def {name}(m)")
        known = self._names_of_the_class()
        for function in ast.walk(self._tree):
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            positional = [*function.args.posonlyargs, *function.args.args]
            for parameter in _parameters(function):
                called_with_it = function.name in functions and function in self._tree.body and positional[:1] == [parameter]
                if _is_class(parameter.annotation, known) or called_with_it and parameter.annotation is None:
                    self._uses(function, parameter.arg)

    def _names_of_the_class(self) -> set[str]:
        """What the file calls `ScriptModule`, with dots: "ScriptModule", "specter.ScriptModule"."""
        found: set[str] = set()
        others: set[str] = set()
        for node in ast.walk(self._tree):
            if isinstance(node, ast.ImportFrom) and not node.level and (node.module or "").split(".")[0] == "specter":
                found |= {alias.asname or alias.name for alias in node.names if alias.name == "ScriptModule"}
            elif isinstance(node, ast.Import):
                found |= {f"{alias.asname or alias.name}.ScriptModule" for alias in node.names if alias.name == "specter"}
            else:
                others.update(_bindings(node))
        return {name for name in found if name.split(".")[0] not in others}

    def _uses(self, function: ast.FunctionDef | ast.AsyncFunctionDef, m: str) -> None:
        bound = (name for statement in function.body for node in ast.walk(statement) if not isinstance(node, ast.arg)
                 for name in _bindings(node))
        if self._given is None or m in bound:  # it is something else in places
            return
        names, calls = _script_module()
        nodes = list(_walk(function.body, without=m))
        called = {id(node.func): node for node in nodes if isinstance(node, ast.Call)}
        for node in nodes:
            if not (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == m):
                continue
            name = node.attr
            if name.startswith("_") or name in self._given:
                continue
            if name not in names:
                proposal = _closest(name, names)
                self._mark_attribute(node, f"{m} has no {name}.{_meant(proposal)}", proposal)
            elif name in calls and id(node) in called:
                self._arguments(called[id(node)], node, calls[name])

    def _arguments(self, call: ast.Call, method: ast.Attribute, signature: inspect.Signature) -> None:
        if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
            return
        name, parameters = method.attr, signature.parameters
        kinds = {p.kind for p in parameters.values()}
        positional = [p.name for p in parameters.values() if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        how = f"{name}{signature}"
        given = set(positional[:len(call.args)])
        if len(call.args) > len(positional) and inspect.Parameter.VAR_POSITIONAL not in kinds:
            count = f"{len(positional)} argument{'' if len(positional) == 1 else 's'}"
            unnamed = " without a name" if inspect.Parameter.KEYWORD_ONLY in kinds else ""
            self._mark(call.args[len(positional)], f"{name} takes {count}{unnamed}, and this is one more: {how}")
        complete = True
        for keyword in call.keywords:
            assert keyword.arg is not None
            if keyword.arg in given:
                self._mark_name(keyword.lineno, keyword.col_offset, keyword.arg, f"{keyword.arg} is given twice: {how}")
            elif keyword.arg not in parameters and inspect.Parameter.VAR_KEYWORD not in kinds:
                complete = False  # it may be the one that is missing
                free = [p for p in parameters if p not in given and all(p != k.arg for k in call.keywords)]
                proposal = _closest(keyword.arg, free)
                self._mark_name(keyword.lineno, keyword.col_offset, keyword.arg,
                                f"{name} has no argument {keyword.arg}.{_meant(proposal)}", proposal)
            given.add(keyword.arg)
        missing = [p.name for p in parameters.values() if p.default is p.empty and p.name not in given
                   and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]
        if missing and complete:
            wanted = " and ".join(filter(None, (", ".join(missing[:-1]), missing[-1])))
            self._mark_attribute(method, f"{name} also needs {wanted}: {how}")

    # ---- the object map --------------------------------------------------------------------

    def names(self, defined: set[str] | None) -> None:
        """`defined`: what is in the object map."""
        if defined is None or self._given is None:
            return
        there = defined | self._given
        modules: set[str] = set()
        others: set[str] = set()
        for node in ast.walk(self._tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = (alias.asname or alias.name).split(".")[0]
                    (modules if alias.name == _MAP else others).add(name)
            else:
                others.update(_bindings(node))
        modules -= others
        for node in _walk([self._tree]):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in modules:
                if isinstance(node.ctx, ast.Load) and node.attr not in there and not node.attr.startswith("__"):
                    proposal = _closest(node.attr, defined)
                    self._mark_attribute(node, f"{node.attr} is not in the object map.{_meant(proposal)}", proposal)
            elif isinstance(node, ast.ImportFrom) and node.module == _MAP and not node.level:
                for alias in node.names:
                    if alias.name == "*" or alias.name in there or alias.name.startswith("__"):
                        continue
                    proposal = _closest(alias.name, defined)
                    # Without an `as`, the rest of the file uses the wrong name too.
                    self._mark_name(alias.lineno, alias.col_offset, alias.name,
                                    f"{alias.name} is not in the object map.{_meant(proposal)}",
                                    proposal if alias.asname else "")
