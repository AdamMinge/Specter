"""`.vscode/`, from the templates in tools/vscode_templates/. It is for this computer alone, and ignored by git."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from devtools.presets import ROOT, WINDOWS, put_aside

TEMPLATES = ROOT / "tools" / "vscode_templates"
WRITTEN = ".written-by-dev.py.json"  # what each file was like when it was written here, to know whether it was changed since


def client_python(root: Path = ROOT) -> Path:
    if elsewhere := os.environ.get("UV_PROJECT_ENVIRONMENT"):  # so it is in the container
        return Path(elsewhere) / "bin" / "python"
    return root / "client" / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def write(root: Path = ROOT) -> list[tuple[Path, Path | None]]:
    """The files that were written, each with the copy of what the user had changed in it, if that is so.
    `env/specter.local.env` belongs to the user and is only made when it is not there."""
    values = {
        "@PYTHON@": Path(sys.executable).as_posix(),  # the one that works here, whatever it is called
        "@CLIENT_PYTHON@": client_python(root).as_posix(),
        "@CPP_DEBUGGER@": "cppvsdbg" if WINDOWS else "cppdbg",
        "@CPP_PROBLEMS@": "$msCompile" if WINDOWS else "$gcc",
    }
    record = root / ".vscode" / WRITTEN
    ours = _read(record)
    written: list[tuple[Path, Path | None]] = []
    for source in sorted(p for p in TEMPLATES.rglob("*") if p.is_file()):
        text = source.read_text(encoding="utf-8")
        for mark, value in values.items():
            text = text.replace(mark, value)
        target = root / ".vscode" / source.relative_to(TEMPLATES)
        if target.name == "launch.json":
            text = _launch(text)
        name = source.relative_to(TEMPLATES).as_posix()
        there = target.read_bytes() if target.is_file() else None
        kept = put_aside(target) if there not in (None, text.encode()) and _hash(there or b"") != ours.get(name) else None
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode())
        ours[name] = _hash(text.encode())
        written.append((target, kept))
    record.write_text(json.dumps(ours, indent=2) + "\n", encoding="utf-8")
    if not (own := root / ".vscode" / "env" / "specter.local.env").exists():
        own.write_text("# Your own values, see specter.env. This file is never overwritten.\n", encoding="utf-8")
        written.append((own, None))
    return written


def _hash(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _read(record: Path) -> dict[str, str]:
    try:
        return dict(json.loads(record.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return {}


def _launch(text: str) -> str:
    """Only gdb has to be told the program to attach to."""
    if not WINDOWS:
        return text
    data = json.loads(text)
    for configuration in data["configurations"]:
        if configuration["request"] == "attach":
            configuration.pop("program", None)
    data.pop("inputs", None)
    return json.dumps(data, indent=4) + "\n"
