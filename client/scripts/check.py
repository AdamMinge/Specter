"""Every check of the client in one command: `uv run python scripts/check.py` (with `--e2e` also the browser tests).

Every step is run even when another one failed, so one run shows everything that is wrong; the exit code is 1 when any
step failed. The steps that only read the code run side by side. The tests come after them, alone: they wait for
processes and streams, and a busy computer would make them fail for no reason. What the page's checks need is installed
first when it is not there, so this is also the first command in a fresh copy of the repository.
"""
import argparse
import io
import os
import subprocess
import sys
from pathlib import Path

import build_web
from build_web import ui
from devtools.read import Page, Pytest, Reader

ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable

Step = tuple[str, list[str]]
READING: list[Step] = [
    ("Lint", [PYTHON, "-m", "ruff", "check", "packages", "scripts", "../dev.py", "../tools", "../tests"]),
    # mypy reads the code as one system at a time. Both are checked everywhere, so a call that only exists on one of
    # them (os.startfile, os.killpg) is seen before somebody starts Specter on the other.
    ("Python types, as on Linux",
     [PYTHON, "-m", "mypy", "--platform", "linux", "--cache-dir", ".mypy_cache/linux"]),
    ("Python types, as on Windows",
     [PYTHON, "-m", "mypy", "--platform", "win32", "--cache-dir", ".mypy_cache/win32"]),
    *((f"Types of ./dev, as on {name}", [PYTHON, "-m", "mypy", "--platform", system, "--config-file", "../tools/mypy.ini",
                                         "--cache-dir", f".mypy_cache/tools-{system}", "../tools/devtools"])
      for name, system in (("Linux", "linux"), ("Windows", "win32"))),
    ("Protocol code fits specter.proto", [PYTHON, "scripts/gen_proto.py", "--check"]),
    ("Page types", ["npm", "--prefix", "web", "run", "check"]),
]
TESTS: list[Step] = [
    ("Python tests", [PYTHON, "-m", "pytest", "-q"]),
    ("Tests of ./dev", [PYTHON, "-m", "pytest", "-q", "-n", "0", "../tools/tests"]),
    ("Page tests", ["npm", "--prefix", "web", "test"]),
]
E2E: list[Step] = [
    ("Page build", [PYTHON, "scripts/build_web.py"]),
    ("Browser", ["npm", "--prefix", "web", "exec", "--", "playwright", "install", "chromium"]),  # nothing when it is there
    ("Tests in the browser", ["npm", "--prefix", "web", "run", "e2e"]),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run every check of the client.")
    parser.add_argument("--e2e", action="store_true", help="also build the page and run the tests in a browser")
    args = parser.parse_args()
    if isinstance(sys.stdout, io.TextIOWrapper):  # in a file or a pipe on Windows it has no ✓, and would end here
        sys.stdout.reconfigure(errors="replace")
    try:
        build_web.install()
    except subprocess.CalledProcessError as e:
        return int(e.returncode)
    environment = {**os.environ, "SPECTER_E2E_PYTHON": PYTHON}
    results = ui.together([(name, command, ROOT, environment) for name, command in READING])
    for name, command in TESTS + (E2E if args.e2e else []):
        reader = Pytest() if "pytest" in command else Page() if command[-1] in ("test", "e2e") else Reader()
        results.append((name, ui.run(name, command, reader, ROOT, environment)))
    if os.environ.get(ui.NESTED):  # ./dev says how all of it ended
        return 1 if any(code for _, code in results) else 0
    ui.say()
    if failed := [name for name, code in results if code]:
        ui.line(False, f"failed: {', '.join(failed)}")
    else:
        ui.line(True, "all checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
