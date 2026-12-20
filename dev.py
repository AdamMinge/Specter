#!/usr/bin/env python3
"""Everything one does with this repository, in one command. `./dev` starts it with whatever Python there is, on Linux and on Windows:

  ./dev build        (in the old command prompt of Windows: dev build)

It needs Python 3.10 or newer and nothing else. Without a command it lists all of them. See docs/development.md.
"""
import sys
from pathlib import Path

if sys.version_info < (3, 10):
    raise SystemExit("dev.py needs Python 3.10 or newer, and this is " + sys.version.split()[0])

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from devtools.command import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
