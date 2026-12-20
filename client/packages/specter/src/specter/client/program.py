"""How an application is started: what a suite, the settings and the dialogs say about it."""
from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any, TypeVar

_VARIABLE = re.compile(r"\$\{(\w+)\}")


@dataclass
class Program:
    path: str = ""  # relative to the suite's folder, or absolute
    args: str = ""  # as on a command line
    subprocess: str = ""  # attach to this child of it, for an application that a launcher starts
    folder: str = ""  # where it runs; "": the folder it is in
    # Variables it gets beside the user's own. `${NAME}` in a value is one of those: "C:/Qt/bin;${PATH}".
    environment: dict[str, str] = field(default_factory=dict)
    start_timeout: float = 30  # seconds until it can be tested: a slow computer needs more than a fast one
    close_timeout: float = 5  # seconds it has to quit when it is asked to; then it is ended


SomeProgram = TypeVar("SomeProgram", bound=Program)


def read_program(kind: type[SomeProgram], data: object) -> tuple[SomeProgram, list[str]]:
    """A `kind` from JSON that a person may have written, and the names of what is wrong there and has its default."""
    if not isinstance(data, Mapping):
        return kind(), []
    usual, found, wrong = kind(), {}, []
    for name in (f.name for f in fields(kind) if f.name in data):
        if _is_like(data[name], getattr(usual, name)):
            found[name] = data[name]
        else:
            wrong.append(name)
    return kind(**found), wrong


def _is_like(value: Any, usual: Any) -> bool:
    if isinstance(usual, (int, float)) and not isinstance(usual, bool):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < float("inf")
    return type(value) is type(usual) and (not isinstance(value, dict) or all(isinstance(v, str) for v in value.values()))


def beside(program: SomeProgram, folder: Path) -> SomeProgram:
    """The same with whole paths: those that are not absolute start at `folder`."""
    def whole(path: str) -> str:
        # Links are not followed: a program may go by the name it is started with.
        return os.path.normpath(folder / os.path.expanduser(path.strip())) if path.strip() else ""

    return replace(program, path=whole(program.path), folder=whole(program.folder))


def expanded(environment: Mapping[str, str], user: Mapping[str, str]) -> dict[str, str]:
    """`environment` with the user's variables in the place of `${NAME}`; raises ValueError for a name that cannot be one."""
    known = {name.upper(): value for name, value in user.items()} if os.name == "nt" else user
    found = {}
    for name, value in environment.items():
        if not name or "=" in name or "\0" in name + value:
            raise ValueError(f"'{name}' cannot be the name of an environment variable.")
        # Windows does not tell Path from PATH, and a program that got both would see either.
        found[name.upper() if os.name == "nt" else name] = _VARIABLE.sub(
            lambda match: known.get(match[1].upper() if os.name == "nt" else match[1], ""), value)
    return found
