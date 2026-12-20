"""Where a breakpoint can be: on a line that has code, in the text that runs."""
from __future__ import annotations

import bisect
import difflib
from collections.abc import Iterator, Sequence
from types import CodeType

from specter_debugger.events import Breakpoint

CONDITION_FILE = "<condition>"


def compiled(condition: str) -> tuple[CodeType | None, str]:
    """A condition as code, or what is wrong with it. Specter and the process of the script say it in the same words."""
    if not condition:
        return None, ""
    try:
        return compile(condition, CONDITION_FILE, "eval", dont_inherit=True), ""
    except (SyntaxError, ValueError) as e:
        return None, f"The condition is not an expression: {getattr(e, 'msg', e)}."


def as_breakpoint(given: int | Breakpoint) -> tuple[int, str]:
    """(line, condition)"""
    return (given, "") if isinstance(given, int) else (int(given["line"]), (given.get("condition") or "").strip())


def lines_with_code(text: str, file: str) -> list[int]:
    """The lines Python stops at, in order; none when the text is not Python."""
    try:
        code = compile(text, file, "exec", dont_inherit=True)
    except (SyntaxError, ValueError, RecursionError):
        return []
    return sorted({line for part in _parts(code) for _, _, line in part.co_lines() if line})


def _parts(code: CodeType) -> Iterator[CodeType]:
    yield code
    for constant in code.co_consts:
        if isinstance(constant, CodeType):
            yield from _parts(constant)


def placed(line: int, lines: Sequence[int]) -> int:
    """The line itself when it has code, else the next one that has; 0 when there is none."""
    at = bisect.bisect_left(lines, line)
    return lines[at] if at < len(lines) else 0


def moved(line: int, before: Sequence[str], after: Sequence[str]) -> int:
    """The line of `after` that is this line of `before`, or that took its place (then it may be one past the end)."""
    if before == after:
        return line
    index = line - 1
    for _, start, end, new_start, new_end in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if start <= index < end:
            return min(new_start + index - start, new_end) + 1
    return len(after) + 1
