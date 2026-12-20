"""Tools for scripts: running a few lines, and what a script can do."""
from __future__ import annotations

from mcp.server.mcpserver.utilities.types import Image

from specter_app.errors import Missing
from specter_app.mcp.session import PATIENCE_S, Group, tool
from specter_app.mcp.waiting import GivenUp, until
from specter_app.services.scripts import PYTHON_FILE, script_api

MAX_OUTPUT = 20_000
MAX_PICTURES = 3

GUIDE = '''A test is a file test_<name>.py of a suite:

from specter import ScriptModule
import names


def main(m: ScriptModule):
    m.setText(names.nameEdit, "Alice")
    m.click(names.addButton)
    m.checkProperty(names.statusLabel, "text", "Added Alice")


if __name__ == "__main__":
    from specter import run

    run(main)

`names.py` is the suite's object map: names for queries. Every method that takes a query waits for its object. A check that
fails is reported and the test goes on; it has failed when it ends. m.waitForObject(query) gives an object whose properties
and methods are attributes: m.waitForObject(names.ageSpin).value.

What `m` can do (scripting_help with a name tells more):
'''


class PythonTools(Group):
    @tool("Run Python", destroys=True, anything=True)
    def run_python(self, code: str) -> list[str | Image]:
        """Run lines of Python with `m`, the way test scripts use the application, and `names`, the open suite's object map.
        What they print, the value of the last line, and their checks are the answer. For loops, calculations, and
        everything the other tools do not have. Nothing is kept between calls, and nothing becomes a step.

        Example:
            edit = m.waitForObject(names.nameEdit)
            for name in ["Alice", "Bob"]:
                m.setText(names.nameEdit, name)
                m.click(names.addButton)
            m.waitForObject(names.peopleTable).rowCount
        """
        scripts, console = self.ctx.scripts, self.ctx.console
        begin = console.last()
        scripts.run_python(code, "Python of the assistant")
        try:
            in_time = until(scripts.wait, PATIENCE_S)
        except GivenUp:
            scripts.control("stop")
            raise
        if not in_time:
            scripts.control("stop")
            scripts.wait(5)
            return [f"It was stopped: it took longer than {PATIENCE_S:g} seconds.\n{self._output(begin)[0]}".rstrip()]
        state = scripts.state()
        text, pictures = self._output(begin)
        place = f" at line {state['line']}" if state["line"] else ""
        ended = {"passed": "", "failed": "Some checks failed.", "stopped": "It was stopped.", "skipped": ""}.get(
            state["outcome"], f"It failed{place}: {state['message'].removeprefix('lines failed: ')}")
        answer = "\n".join(filter(None, [text, ended])) or "Done. It printed nothing."
        return [answer, *(Image(data=console.picture(p), format="png") for p in pictures[-MAX_PICTURES:])]

    def _output(self, begin: int) -> tuple[str, list[int]]:
        lines: list[str] = []
        pictures: list[int] = []
        for entry in self.ctx.console.since(begin):
            if entry["stream"] in ("stdout", "stderr"):
                lines.append(entry["text"])
            elif entry["stream"] in ("pass", "fail", "log", "section"):
                lines.append(f"{entry['stream'].upper()}: {entry['text']}")
                if entry["detail"]:
                    lines += [f"    {line}" for line in entry["detail"].splitlines()]
            elif entry["stream"] == "error":
                lines.append(_own_part(entry["detail"]) or entry["text"])
            if entry["image"]:
                pictures.append(entry["image"])
        text = "\n".join(lines)
        if len(text) > MAX_OUTPUT:
            text = f"{text[:MAX_OUTPUT // 2]}\n… {len(text) - MAX_OUTPUT} characters are left out …\n{text[-MAX_OUTPUT // 2:]}"
        return text, pictures

    @tool("How to write scripts", reads=True)
    def scripting_help(self, name: str = "") -> str:
        """Tell how a test script looks and what it can do with the application. name: everything about one method."""
        api = script_api()
        if name:
            wanted = name.removeprefix("m.").split("(")[0]
            for method in api:
                if method["name"] == wanted:
                    return f"m.{method['name']}{method['signature']}\n\n{method['doc']}".rstrip()
            raise Missing(f"m has no {wanted}. scripting_help without a name lists everything.")
        return GUIDE + "\n".join(f"  m.{m['name']}{m['signature']}" + (f"  - {m['doc'].splitlines()[0]}" if m["doc"] else "")
                                 for m in api)


def _own_part(traceback: str) -> str:
    """A traceback without how Specter called the lines."""
    head, found, rest = traceback.partition(f'  File "{PYTHON_FILE}"')
    return f"{head.splitlines()[0]}\n{found}{rest}".rstrip() if found else traceback.rstrip()
