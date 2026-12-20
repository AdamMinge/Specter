"""Tools that run one test line by line."""
from __future__ import annotations

from typing import Any

from specter_app.errors import AppError
from specter_app.mcp.session import PATIENCE_S, Group, Session, one_of, tool
from specter_app.mcp.waiting import until

STEPS = {"over": "next", "into": "step", "out": "finish", "resume": "resume"}
AROUND = 4  # lines shown before and after the one where the test stands


class Debugging(Group):
    def __init__(self, session: Session):
        super().__init__(session)
        self._told = 0  # the last line of the console an answer had
        self._runs_on = False  # the last answer was that it runs on: where it stands now is not told yet

    @tool("Debug a test")
    def debug_test(self, name: str, breakpoints: list[int | str] | None = None) -> str:
        """Run a test of the open suite in the connected application as it is now (or in the suite's, started for it), and
        pause it: at its first line, or at breakpoints. Then debug_step and debug_value go on.

        breakpoints: lines of the test, each also with a condition: [12, "15: i == 3"]. They are kept for the next run, and
        replace those the test had.
        """
        test = name.removesuffix(".py")
        test = test if test.startswith("test_") else f"test_{test}"
        if breakpoints is not None:
            self.ctx.scripts.set_breakpoints(f"{test}.py", [_breakpoint(b) for b in breakpoints])
        wrong = [b for b in self.ctx.scripts.breakpoints().get(f"{test}.py", []) if b["error"] or not b["at"]]
        if wrong:
            raise AppError(" ".join(f"Line {b['line']}: {b['error'] or 'there is no code at or after it.'}" for b in wrong))
        self._told = self.ctx.console.last()
        self.ctx.scripts.run_test(test, stop_on_entry=not self.ctx.scripts.breakpoints().get(f"{test}.py"))
        self.ctx.assistant.did(f"debugs {test}")
        return self._standing()

    @tool("Go on in the debugged test")
    def debug_step(self, how: str = "over") -> str:
        """Let the paused test go on: over (the next line), into (a function), out (of the function), resume (to the next
        breakpoint). The answer says where it stands then. `stop` ends it.

        After an answer that the test runs on, it only waits further and tells where the test stands."""
        command = STEPS[one_of(how, tuple(STEPS), "way to go on")]
        if not self._runs_on:
            self.ctx.scripts.control(command)
        return self._standing()

    @tool("Look at a value in the debugged test")
    def debug_value(self, expression: str, frame: int = 0) -> str:
        """Tell the value of a Python expression where the test is paused: a variable, m.exists(names.okButton),
        m.waitForObject(names.ageSpin).value. frame: 0 for the innermost function, 1 for what called it."""
        found = self.ctx.scripts.evaluate(expression, frame)
        return f"{found['text']}  ({found['type']})" if found["ok"] else f"It cannot be told: {found['text']}"

    def _standing(self) -> str:
        """Where the test is when it pauses or ends."""
        console, scripts = self.ctx.console, self.ctx.scripts
        begin = self._told
        self._runs_on = not until(lambda seconds: scripts.wait(seconds, ("idle", "paused")), PATIENCE_S)
        if self._runs_on:
            return "It runs on. debug_step tells where it stands once it pauses; `stop` ends it."
        state = scripts.state()
        self._told = console.last()
        said = [f"{line['stream']}: {line['text']}" for line in console.since(begin)
                if line["stream"] in ("pass", "fail", "error", "stdout", "stderr", "log", "app", "note")]
        if state["state"] == "idle":
            where = f" ({state['file']}:{state['line']})" if state["line"] and state["outcome"] != "passed" else ""
            end = f"The test has ended: {state['outcome']}" + (f": {state['message']}{where}" if state["message"] else "")
            return "\n".join([*said, end])
        top = state["stack"][0]
        lines = [*said, f"Paused at {top['file']}:{top['line']} in {top['function']} ({state['reason']})",
                 *([state["problem"]] if state["problem"] else []), *self._source(top["file"], top["line"])]
        lines += [f"  {v['name']} = {v['value']}  ({v['type']})" for v in top["variables"]]
        lines += [f"called from {f['file']}:{f['line']} in {f['function']}" for f in state["stack"][1:]]
        return "\n".join(lines)

    def _source(self, file: str, line: int) -> list[str]:
        if file not in self.ctx.suites.suite.files():
            return []
        text = self.ctx.suites.read(file)["text"].splitlines()
        first = max(1, line - AROUND)
        return [f"{'->' if n == line else '  '} {n:>4}  {code}" for n, code in enumerate(text[first - 1:line + AROUND], first)]


def _breakpoint(given: int | str) -> Any:
    line, _, condition = str(given).partition(":")
    if not line.strip().isdigit():
        raise AppError(f"{given!r} is no breakpoint. Give a line, or a line with a condition: \"15: i == 3\".")
    return {"line": int(line), "condition": condition.strip()}
