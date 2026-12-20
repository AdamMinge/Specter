"""Build the packaged Specter, a folder that runs without Python: `uv run --group exe python scripts/build_exe.py`.

It goes to `dist/Specter`, or with `--out` to that folder. `./dev package` puts the server library beside it.
The result is then tried out: it has to serve its page, to pass a test against the fake application, and to give an AI
assistant its tools.
"""
import argparse
import asyncio
import http.cookiejar
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import build_web
from build_web import ui
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters

from specter.suite import Suite

CLIENT = Path(__file__).resolve().parent.parent
SUFFIX = ".exe" if os.name == "nt" else ""

NAMES = r'''
nameEdit = '{"properties":{"objectName":"nameEdit"},"type":"^QLineEdit$"}'
addButton = '{"properties":{"objectName":"addButton"},"type":"^QPushButton$"}'
statusLabel = '{"properties":{"objectName":"statusLabel"},"type":"^QLabel$"}'
'''
TEST = '''
import csv, decimal, logging.handlers, os, sqlite3, sys, unittest.mock, xml.etree.ElementTree  # whatever a test may use

import names
import psutil
from specter import ScriptModule
from specter.client import listener_of


def main(m: ScriptModule):
    m.setText(names.nameEdit, "Zoë")
    m.click(names.addButton)
    m.checkProperty(names.statusLabel, "text", "Added Zoë")
    m.compare(sys.flags.utf8_mode, 1, "scripts read files as UTF-8")
    app = psutil.Process(listener_of(int(os.environ["SPECTER_SERVER_PORT"])).pid)
    inside = os.path.join(os.path.dirname(sys.executable), "_internal")
    for whose, environment in (("application", app.environ()), ("script", os.environ)):
        m.compare([name for name, value in environment.items() if inside in value], [], f"nothing of Specter in the {whose}")


if __name__ == "__main__":
    from specter import run

    run(main)
'''


SCRIPT = """print(m.waitForObject('{"properties":{"objectName":"statusLabel"}}').text)"""


def build(out: Path) -> Path:
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "--distpath", str(out),
               "--workpath", str(CLIENT / "build" / "pyinstaller"), str(CLIENT / "scripts" / "specter.spec")]
    if code := ui.run("Put Specter together", command, cwd=CLIENT):
        raise subprocess.CalledProcessError(code, command)
    return out / "Specter"


def try_page(cli: Path, environment: dict[str, str]) -> None:
    server = subprocess.Popen([cli, "--serve-only"], env=environment, stdout=subprocess.PIPE, text=True)
    try:
        assert server.stdout is not None
        url = server.stdout.readline().strip()
        if not url.startswith("http://127.0.0.1:"):
            raise SystemExit(f"{cli} does not serve: {url!r}")
        browser = urllib.request.build_opener(urllib.request.ProxyHandler({}),  # this computer, whatever proxy is set
                                              urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        with browser.open(url, timeout=20) as answer:
            page = answer.read().decode("utf-8")
        if "/assets/" not in page:
            raise SystemExit(f"{cli} was built without its page")
    finally:
        server.terminate()
        server.wait(20)


def try_test(cli: Path, environment: dict[str, str], folder: Path) -> None:
    suite = Suite.create(folder / "suite")
    suite.write("names.py", NAMES)
    suite.add_test("packaged", TEST)
    command = [str(cli), "run", str(suite.path), "--app", sys.executable, "--args=-m specter_fake"]
    if code := ui.run("Try it: a test", command, env=environment):
        raise subprocess.CalledProcessError(code, command)


async def try_assistant(cli: Path, environment: dict[str, str]) -> None:
    async with Client(StdioServerParameters(command=str(cli), args=["mcp", "--alone"], env=environment)) as assistant:
        async def call(tool: str, kind: str = "text", **arguments: object) -> str:
            answer = await assistant.call_tool(tool, arguments)
            if answer.is_error or not any(part.type == kind for part in answer.content):
                raise SystemExit(f"{cli} mcp: {tool} answers {answer.content}")
            return "".join(getattr(part, "text", "") for part in answer.content)

        await call("start_application", path=sys.executable, arguments="-m specter_fake")
        await call("set_value", object="nameEdit", value="Zoë")
        await call("click", object="addButton")
        await call("take_picture", "image")
        if "Added Zoë" not in (said := await call("run_python", code=SCRIPT)):
            raise SystemExit(f"{cli} mcp: the script says {said!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the packaged Specter.")
    parser.add_argument("--out", type=Path, default=CLIENT / "dist",
                        help="where the folder `Specter` goes (default: dist)")
    args = parser.parse_args()
    if code := build_web.main():
        return code
    try:
        folder = build(args.out.resolve())
        cli = folder / f"specter-cli{SUFFIX}"
        with tempfile.TemporaryDirectory(prefix="specter-exe-") as home:
            environment = {**os.environ, "SPECTER_FAKE": "1", "SPECTER_HOME": home}
            with ui.working("Try it: the window's page"):
                try_page(cli, environment)
            try_test(cli, environment, Path(home))
            with ui.working("Try it: an AI assistant"):
                asyncio.run(asyncio.wait_for(try_assistant(cli, environment), 120))
    except subprocess.CalledProcessError as e:
        print(f"failed: {' '.join(map(str, e.cmd))}", file=sys.stderr)
        return int(e.returncode)
    size = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file() and not f.is_symlink())
    if not os.environ.get(ui.NESTED):
        print(f"built and tried out: {folder} ({size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
