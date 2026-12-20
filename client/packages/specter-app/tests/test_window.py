"""The real window with its real page, on Qt's platform without a screen."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("only Linux shows the window with Qt", allow_module_level=True)
pytest.importorskip("PyQt6.QtWebEngineWidgets", reason="Qt cannot be loaded here", exc_type=ImportError)

# Closes the window as its button does, and tells what is left of the page when Qt hides the window: from then on OpenGL is gone.
CLOSE = """
import sys, threading, time
import webview
from PyQt6.QtCore import QMetaObject, Qt
from webview.platforms.qt import BrowserView

def hide(view):
    print("page:", view.webview.page().lifecycleState().name, flush=True)
    view.setVisible(False)

BrowserView.hide = hide

def close():
    while not webview.windows:
        time.sleep(0.01)
    window = webview.windows[0]
    getattr(window.events, sys.argv[1]).wait(60)
    QMetaObject.invokeMethod(window.native, "close", Qt.ConnectionType.QueuedConnection)

threading.Thread(target=close, daemon=True).start()
from specter_app.app import open_app
open_app()
print("ended")
"""


@pytest.mark.parametrize("moment", ["shown", "loaded"])
def test_the_page_is_released_before_its_window(tmp_path: Path, moment: str) -> None:
    env = {name: value for name, value in os.environ.items() if name not in ("DISPLAY", "WAYLAND_DISPLAY")}
    env |= {"QT_QPA_PLATFORM": "offscreen", "SPECTER_FAKE": "1", "SPECTER_HOME": str(tmp_path)}
    done = subprocess.run([sys.executable, "-c", CLOSE, moment], env=env, capture_output=True, text=True, timeout=120)
    assert (done.returncode, done.stdout.split("\n")[:2]) == (0, ["page: Discarded", "ended"]), done.stderr
    for complaint in ("OpenGL resources will not be destroyed", "Release of profile requested", "Traceback", "could not release"):
        assert complaint not in done.stderr
