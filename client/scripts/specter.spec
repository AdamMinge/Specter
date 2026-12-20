# PyInstaller builds one folder with two programs out of this (run it through build_exe.py):
#   Specter       the window, without a console
#   specter-cli   the same program with a console: `specter-cli run SUITE`, and the process every test script runs in
import importlib.util
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

CLIENT = Path(SPECPATH).parent
APP = CLIENT / "packages" / "specter-app" / "src" / "specter_app"
ICON = CLIENT.parent / "images" / "logo.ico"
NOT_FOR_SCRIPTS = {"antigravity", "ensurepip", "idlelib", "lib2to3", "test", "this", "tkinter", "turtle", "turtledemo"}


def standard_library():
    """All of it: test scripts run inside this program and may import any module, not only what Specter itself uses."""
    names = []
    for name in sorted(sys.stdlib_module_names - NOT_FOR_SCRIPTS):
        if name.startswith("_") or (found := importlib.util.find_spec(name)) is None:  # None: of another system
            continue
        names += collect_submodules(name) if found.submodule_search_locations else [name]
    return [name for name in names if ".test" not in name]


analysis = Analysis(
    [str(CLIENT / "scripts" / "exe_entry.py")],
    datas=[(str(APP / "web_dist"), "specter_app/web_dist")],
    hiddenimports=[
        *standard_library(),
        *(name for package in ("specter", "specter_debugger", "specter_app") for name in collect_submodules(package)),
        "webview",  # imported by its name, only when a window is opened
    ],
    runtime_hooks=[str(CLIENT / "scripts" / "exe_environment.py")],
    excludes=sorted(NOT_FOR_SCRIPTS - {"this", "antigravity"}) + ["specter_fake", "grpc_tools", "pytest", "mypy"],
)
archive = PYZ(analysis.pure)


def program(name, console):
    # UTF-8 as the encoding of files, as in the Python that runs the scripts when Specter is not packaged.
    return EXE(archive, analysis.scripts, [("X utf8", None, "OPTION")], exclude_binaries=True, name=name, console=console,
               icon=str(ICON) if os.name == "nt" else None, upx=False)


COLLECT(program("Specter", False), program("specter-cli", True), analysis.binaries, analysis.datas,
        name="Specter", upx=False)
