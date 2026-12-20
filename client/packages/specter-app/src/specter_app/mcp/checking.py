"""Tools that check the application, and those for the steps that were done."""
from __future__ import annotations

from typing import Any

from mcp.server.mcpserver.utilities.types import Image

from specter.scripts.checks import COMPARISONS
from specter_app.errors import AppError, Missing
from specter_app.mcp.lookup import Target
from specter_app.mcp.session import Group, one_of, tool
from specter_app.mcp.values import SECRETS, as_text, inside, is_secret, like


class Checking(Group):
    @tool("Check a property")
    def check_property(self, object: str, name: str, expected: Any, how: str = "equals", timeout: float = 5,
                       keep: bool | None = None) -> str:
        """Check that a property of an object has a value, waiting until it has: the text of a label, whether a button is
        enabled. This is also the way to wait for something to happen.

        name: the property; it may go into a value: geometry.width.
        how: equals, differs, contains (a part of a text) or matches (a regular expression).
        timeout: how many seconds it may take.
        keep: whether the check becomes a step, for save_steps_as_test. Without it: when it passed.
        """
        target = self.lookup.find(object, timeout)
        one_of(how, tuple(COMPARISONS), "way to compare")
        values = self.ctx.objects.values(target.id)
        if name in SECRETS and is_secret(values):
            return self._of_a_password(target, name, expected, how, timeout, keep)
        expected = like(expected, inside(values, name)) if how in ("equals", "differs") else as_text(expected)
        reference = self.session.reference(target, (name.split(".")[0],))
        with self.session.script() as (m, entries):
            ok = m.checkProperty(reference.query, name, expected, timeout=timeout, how=how)
        args = {"name": name, "expected": expected, **({} if how == "equals" else {"how": how})}
        return self._told(ok, entries, "checkProperty", reference, args, keep)

    def _of_a_password(self, target: Target, name: str, expected: Any, how: str, timeout: float, keep: bool | None) -> str:
        """Whether there is one, without a word of it."""
        if expected or how not in ("equals", "differs"):
            raise AppError("What is in a password field is not told, and not kept in a test. Check whether it is empty "
                           '(expected="") or not (expected="", how="differs").')
        reference = self.session.reference(target, (name,))
        with self.session.script() as (m, entries):
            ok = m.checkProperty(reference.query, name, "", timeout=timeout, how=how)
        for entry in entries:
            entry.detail = ""
        return self._told(ok, entries, "checkProperty", reference, {"name": name, "expected": "", **({} if how == "equals" else {"how": how})}, keep)

    @tool("Check that an object is there")
    def check_exists(self, object: str, exists: bool = True, timeout: float = 5, keep: bool | None = None) -> str:
        """Check that an object is there, or with exists=false that it is not (any more). It waits for that, so this is also
        the way to wait until a dialog has opened or closed.

        timeout, keep: as for check_property.
        """
        action = "checkExists" if exists else "checkMissing"
        try:
            reference = self.session.reference(self.lookup.find(object, timeout if exists else 0))
        except Missing:
            if exists:
                raise
            known = self.lookup.remembered(object)
            if known is None:
                return f"PASSED: there is no {object}. (It is not kept as a step: Specter has no query for what it never saw.)"
            reference = known
        with self.session.script() as (m, entries):
            ok = getattr(m, action)(reference.query, timeout=timeout)
        return self._told(ok, entries, action, reference, {}, keep)

    @tool("Check a table or list")
    def check_table(self, object: str, rows: list[list[str | int | float | bool | None]] | None = None,
                    columns: list[str | int] | None = None, timeout: float = 5, keep: bool | None = None) -> str:
        """Check the rows of a table, a list, or the top of a tree, waiting until they are so.

        rows: the values of every row: [["Alice", 42], ["Bob", 7]]. Without it, what it shows now is taken as right and
        becomes a step, so look at it first (read_items).
        columns: only these, by the header's texts or numbers from 0.
        timeout, keep: as for check_property.
        """
        target = self.lookup.find(object, timeout)
        expected = self.ctx.contents.rows(target.id, columns or ()) if rows is None else rows
        args = {"expected": expected, **({"columns": columns} if columns else {})}
        return self._checked(target, "checkTable", args, timeout, keep)

    @tool("Check a cell")
    def check_cell(self, object: str, row: int | str, column: int | str, expected: str | int | float | bool,
                   timeout: float = 5, keep: bool | None = None) -> str:
        """Check the text of one cell of a table, waiting until it is so. row: its number from 0, or the text in the row's
        first column. column: its number from 0, or the header's text. timeout, keep: as for check_property."""
        target = self.lookup.find(object, timeout)
        return self._checked(target, "checkCell", {"row": row, "column": column, "expected": expected}, timeout, keep)

    @tool("Check how an object looks")
    def check_picture(self, object: str, name: str, tolerance: float = 0, take_new: bool = False, timeout: float = 5,
                      keep: bool | None = None) -> list[str | Image]:
        """Compare how an object looks with a picture of the open suite (pictures/<name>.png). When the suite has none of
        this name, how it looks now is kept as the right one, so look at the answer.

        tolerance: the share of pixels that may differ, 0.01 for one in a hundred. take_new: replace the kept picture.
        """
        target = self.lookup.find(object, timeout)
        suite, pictures = self.ctx.suites.suite, list[str | Image]()
        if take_new or not suite.picture_file(name).is_file():
            self.ctx.recorder.keep_picture(target.id, name, overwrite=True)
            pictures = ["This is the right picture from now on:", Image(data=suite.picture_file(name).read_bytes(), format="png")]
        args = {"name": name, **({"tolerance": tolerance} if tolerance else {})}
        entries: list[Any] = []
        told = self._checked(target, "checkPicture", args, timeout, keep, entries)
        for entry in entries:
            for title, image in (("Now:", entry.image), ("What differs:", entry.difference)):
                if image and entry.kind == "fail":
                    pictures += [title, Image(data=image, format="png")]
        return [told, *pictures]

    def _checked(self, target: Target, action: str, args: dict[str, Any], timeout: float, keep: bool | None,
                 seen: list[Any] | None = None) -> str:
        reference = self.session.reference(target)
        with self.session.script() as (m, entries):
            ok = getattr(m, action)(reference.query, **args, timeout=timeout)
        if seen is not None:
            seen += entries
        return self._told(ok, entries, action, reference, args, keep)

    def _told(self, ok: bool, entries: list[Any], action: str, reference: Any, args: dict[str, Any], keep: bool | None) -> str:
        event = self.session.steps.event(action, reference, args)
        entry = next((e for e in reversed(entries) if e.kind in ("pass", "fail")), None)
        kept = ok if keep is None else keep
        number = self.session.steps.keep(event) if kept else 0
        line = self.session.steps.line(event)
        self.ctx.assistant.did(f"{line}{'' if ok else '  # failed'}")
        told = f"{'PASSED' if ok else 'FAILED'}: {entry.text if entry else line}"
        if entry and entry.detail:
            told += f"\n{entry.detail}"
        return f"{told}\n" + (f"(step {number})" if number else "(not kept as a step; keep=true keeps it, for a test that shows a bug)")

    # ---- the steps --------------------------------------------------------------------

    @tool("Show your steps", reads=True)
    def show_steps(self) -> str:
        """Show the actions and checks you have done that went well, with their numbers, as the lines of a test."""
        lines = self.session.steps.lines()
        earlier = len(self.session.steps) - len(lines)
        return "\n".join([*([f"({earlier} earlier steps are not shown)"] if earlier > 0 else []),
                          *(f"{number:>4}  {line}" for number, line in lines)]) or "There are no steps yet."

    @tool("Remove steps")
    def remove_steps(self, numbers: list[int] | None = None) -> str:
        """Forget steps that do not belong into a test, like trying things out. Without numbers: all of them. The application
        stays as it is."""
        if numbers is None:
            self.session.steps.clear()
        else:
            self.session.steps.remove(numbers)
        return f"{len(self.session.steps)} steps are left."

    @tool("Save your steps as a test", destroys=True)
    def save_steps_as_test(self, name: str, numbers: list[int] | None = None, overwrite: bool = False) -> str:
        """Write your steps (or those with these numbers) as a test of the open suite, and their objects into its object map.

        A test begins where its application begins: if you did something before that the test needs, include it. Run it
        afterwards with run_tests, to see that it passes on its own.
        """
        test = self.session.steps.save(name, numbers, overwrite)
        self.ctx.assistant.did(f"saved {test}")
        return f"Saved as {test}.py:\n\n{self.session.read_file(f'{test}.py')}"

