"""What the page may ask of the desktop around it."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

from specter.client import programs


def open_folder(path: Path) -> None:
    """Show a folder in the system's file manager."""
    if sys.platform == "win32":
        import os

        os.startfile(str(path))
    else:
        programs.start(["open" if sys.platform == "darwin" else "xdg-open", str(path)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def choose(window: Any, kind: str, start: str = "") -> str | None:
    """Let the user choose a file ("app", "library") or a folder ("folder"); None when they cancel."""
    import webview

    windows = sys.platform == "win32"
    types = {"app": ("Programs (*.exe)", "All files (*.*)"), "library": ("Libraries (*.dll)", "All files (*.*)")}
    folder = kind == "folder"
    chosen = window.create_file_dialog(
        webview.FileDialog.FOLDER if folder else webview.FileDialog.OPEN, directory=_folder_of(start),
        file_types=types[kind] if windows and not folder else ())
    return str(chosen[0]) if chosen else None


def save_as(window: Any, name: str, start: str = "") -> str | None:
    """Let the user choose where to write a file; None when they cancel. The dialog asks before it replaces one."""
    import webview

    chosen = window.create_file_dialog(webview.FileDialog.SAVE, directory=_folder_of(start), save_filename=name)
    if not chosen:
        return None
    return str(chosen if isinstance(chosen, str) else chosen[0])  # it depends on the system


def _folder_of(path: str) -> str:
    """Where the dialog starts: the nearest folder of the path that is there."""
    if not path:
        return ""
    place = Path(path).expanduser()
    while not place.is_dir():
        if place.parent == place:
            return ""
        place = place.parent
    return str(place)
