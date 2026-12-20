"""Build the page (web/) into the specter-app package: `uv run python scripts/build_web.py`."""
import shutil
import subprocess
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"
sys.path.insert(0, str(WEB.parents[1] / "tools"))

from devtools import ui  # noqa: E402  how ./dev shows steps


def npm(step: str, *args: str) -> None:
    if shutil.which("npm") is None:
        raise SystemExit("npm is not on PATH: the page needs Node.js 22.12 or newer (https://nodejs.org)")
    if code := ui.run(step, ["npm", *args], cwd=WEB):
        raise subprocess.CalledProcessError(code, ["npm", *args])


def install() -> None:
    """The packages of package-lock.json, when that file is newer than what is installed."""
    installed, wanted = WEB / "node_modules" / ".package-lock.json", WEB / "package-lock.json"
    if not installed.is_file() or installed.stat().st_mtime < wanted.stat().st_mtime:
        npm("Install the page's packages", "ci")


def main() -> int:
    try:
        install()
        npm("Build the page", "run", "build")
    except subprocess.CalledProcessError as e:
        return int(e.returncode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
