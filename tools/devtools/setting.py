"""Setting this computer up: where the libraries and the compiler are.

It is written into CMakeUserPresets.json, which CMake and the editors read as well, and remembered for other copies of the
repository on this computer. So it is asked once.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from devtools import libraries, msvc, presets, server, ui
from devtools.presets import OF_USER, ROOT, SET_ME, WINDOWS, Preset, Problem, chosen

DEPS, QT, STUDIO, SDK, TOOLSET = "DEPS_DIR", "Qt6_ROOT", "VISUAL_STUDIO_DIR", "WINDOWS_SDK_VERSION", "toolset"


def set_up(deps: str = "", qt: str = "", studio: str = "", renew: bool = False) -> None:
    """With folders: those are used from now on. Without: what is not known is looked for, or asked."""
    file = ROOT / OF_USER
    given = _given(deps, qt, studio)
    if not file.is_file():
        _write(given, _remembered(), "as it was set up before on this computer")
    elif renew:
        known = _values(file)
        kept = presets.put_aside(file)
        _write(given, known, "written anew")
        ui.line(None, kept.name, "what the file was before")
    elif given:
        _change(given)
    elif WINDOWS and (found := _usable()) is not None and not found.deps and not server.system_has_everything():
        if answer := _ask_for_deps():
            _change(answer)
    else:
        ui.line(None, OF_USER, "is there, and stays as it is")


def ensure() -> None:
    """Before something is built: what is needed for it is set, if need be by asking. Nothing is done where all is known."""
    if (ROOT / OF_USER).is_file():
        found = chosen(release=True)
        if not WINDOWS or found.deps or server.system_has_everything():
            if _usable() and not _memory().is_file():  # set up by hand, or before there was anything to remember it
                _remember(_values(ROOT / OF_USER))
            return
        if not ui.can_ask():
            raise Problem(f"DEPS_DIR is not set in {OF_USER}: the folder with the Qt 6, Protobuf and gRPC that your applications are "
                          "built with.", "setup --deps <folder>")
        ui.title("set up", "once for this computer")
        set_up()
    elif not os.environ.get("SPECTER_DEPS_DIR") and (_remembered() or (WINDOWS and not server.system_has_everything())):
        ui.title("set up", "once for this computer")
        _write({}, _remembered(), "as it was set up before on this computer", complete=True)
    else:
        return
    ui.say()


def _given(deps: str, qt: str, studio: str) -> dict[str, str]:
    values = {}
    if deps:
        values[DEPS] = libraries.meant(deps).as_posix()
        if wrong := _wrong_deps(deps):
            raise Problem(wrong)
    if qt:
        folder = libraries.qt_in(Path(qt).expanduser().resolve())
        if folder is None:
            raise Problem(f"There is no Qt 6 in {qt}: no lib/cmake/Qt6 in it.")
        values[QT] = folder.as_posix()
    if studio:
        values[STUDIO] = Path(studio).resolve().as_posix()
        msvc.folder_of(Preset("", Path(), {STUDIO: values[STUDIO]}, ""))  # or it says what is wrong
    return values


def _wrong_deps(given: str) -> str:
    """Why this cannot be DEPS_DIR. That there is no Qt in it is no reason: Qt may be elsewhere."""
    folder = libraries.meant(given)
    if not folder.is_dir():
        return f"There is no folder {given}."
    missing = [what for what in libraries.missing(folder.as_posix()) if what != "Qt 6"]
    return f"In {folder} there is no {', no '.join(missing)}." if missing else ""


def _usable() -> Preset | None:
    """The user's presets, when they can be read and are for this system."""
    try:
        found = presets.own(release=True, root=ROOT)
    except Problem:
        return None
    return found if found and (WINDOWS or not presets.is_for_windows(found)) else None


def _values(file: Path) -> dict[str, str]:
    """What there is to take over from the user's file. Writing it anew also repairs one that cannot be read."""
    if (found := _usable()) is None:
        ui.warn(f"What is in {file.name} cannot be used here, so nothing is taken over from it.")
        return {}
    return {name: value for name in (DEPS, QT, STUDIO, SDK) if (value := found.value(name))} | ({TOOLSET: found.toolset} if found.toolset else {})


def _change(given: dict[str, str]) -> None:
    if not WINDOWS and (found := presets.own(release=True, root=ROOT)) and presets.is_for_windows(found):
        raise Problem(f"{OF_USER} is for Windows, and this is another system. Set SPECTER_DEPS_DIR in the environment to the folder, or have "
                      "the file written anew; the old one is kept beside it.", "setup --renew --deps <folder>")
    toolset = msvc.default_toolset(Path(given[STUDIO])) if STUDIO in given else ""
    if (found := _usable()) and found.qt and _has_qt_of_its_own(given):
        given = {**given, QT: ""}
    changed = presets.change(given, toolset, ROOT)
    for name, value in given.items():
        ui.line(True, name, (value or f"not needed any more: {DEPS} has a Qt") if name in changed else f"{value}, as before")
    if _usable():
        _remember(_values(ROOT / OF_USER))


def _has_qt_of_its_own(given: dict[str, str]) -> bool:
    """Whether other libraries were named, with their Qt: then the Qt that was named before does not belong to them."""
    return DEPS in given and QT not in given and libraries.qt_in(Path(given[DEPS])) is not None


# ----------------------------------------------------------------------------------------------------------------- a new file
def _write(given: dict[str, str], known: dict[str, str], words: str, complete: bool = False) -> None:
    """`known` is taken where nothing is given, and `words` say where it comes from. `complete`: rather nothing than a file in which
    something is missing."""
    values = {**known, **given}
    if _has_qt_of_its_own(given):
        values.pop(QT, None)
    if DEPS not in values and (found := os.environ.get("SPECTER_DEPS_DIR")):
        values[DEPS] = Path(found).as_posix()
    if WINDOWS:
        if DEPS not in values:
            values |= _ask_for_deps()
        if DEPS not in values and complete:
            raise Problem("It is not known where the Qt 6, Protobuf and gRPC are that your applications are built with.",
                          "setup --deps <folder>")
        if given.get(STUDIO) or STUDIO not in values:
            values[STUDIO] = given.get(STUDIO) or _ask_for_studio()
            values[TOOLSET] = msvc.default_toolset(Path(values[STUDIO]))
        values.setdefault(SDK, (msvc.sdks() or [""])[-1])
        values.setdefault(DEPS, SET_ME)
    elif not values:
        ui.line(None, OF_USER, "not needed: there is nothing to set")
        return
    toolset = values.pop(TOOLSET, "")
    presets.write_user_presets(values, toolset, ROOT)
    ui.line(True, OF_USER, words if known else "written")
    for name, value in values.items():
        ui.line(value not in ("", SET_ME), f"  {name}", value or "none was found")
    _remember({**values, TOOLSET: toolset})


def _ask_for_deps() -> dict[str, str]:
    found = [(folder.as_posix(), libraries.version_of_qt(qt)) for folder in libraries.near()
             if not _wrong_deps(str(folder)) for qt in [libraries.qt_in(folder) or Path()]]
    options = [(folder, f"with Qt {qt}" if qt else "without Qt") for folder, qt in found]
    if not ui.can_ask():
        if len(options) != 1:
            return {}
        answer = options[0][0]
    else:
        ui.say("  The library becomes a part of your applications, so it is built with their Qt and their compiler.")
        ui.say()
        answer = ui.choose("Which folder has the Qt 6, Protobuf and gRPC that they are built with?", options,
                           "a folder with bin, include and lib in it", _wrong_deps)
        answer = libraries.meant(answer).as_posix()
    values = {DEPS: answer}
    if libraries.qt_in(Path(answer)) is None and ui.can_ask():
        def wrong(given: str) -> str:
            return "" if libraries.qt_in(Path(given).expanduser()) else f"There is no Qt 6 in {given}: no lib/cmake/Qt6 in it."

        qt = ui.choose("There is no Qt in it. Where is the Qt 6 of your applications?",
                       [(qt.as_posix(), f"Qt {libraries.version_of_qt(qt)}") for qt in libraries.qt_of_the_installer()],
                       "a folder with lib/cmake/Qt6 in it", wrong)
        values[QT] = (libraries.qt_in(Path(qt).expanduser().resolve()) or Path(qt)).as_posix()
    return values


def _ask_for_studio() -> str:
    there = msvc.installed()
    if not there:
        return SET_ME
    if len(there) == 1 or not ui.can_ask():
        return there[0][0].as_posix()
    return ui.choose("Which Visual Studio are they built with?", [(folder.as_posix(), name) for folder, name in there])


# -------------------------------------------------------------------------------------------------------- for other copies of it
def _memory() -> Path:
    return Path(os.environ.get("SPECTER_HOME") or Path.home() / ".specter") / "build.json"


def _remember(values: dict[str, str]) -> None:
    file = _memory()
    values = {name: value for name, value in values.items() if value not in ("", SET_ME)}
    if DEPS not in values and QT not in values:
        return
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(values, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as e:
        ui.warn(f"This cannot be remembered for other copies of the project: {e}")


def _remembered() -> dict[str, str]:
    """Without what is not there any more."""
    try:
        found = json.loads(_memory().read_text(encoding="utf-8"))
        values = {str(name): str(value) for name, value in found.items() if value and name in (DEPS, QT, STUDIO, SDK, TOOLSET)}
    except (OSError, ValueError, AttributeError):
        return {}
    if any(name in values and not Path(values[name]).is_dir() for name in (DEPS, QT)):
        return {}
    if STUDIO in values and not Path(values[STUDIO]).is_dir():
        for name in (STUDIO, SDK, TOOLSET):
            values.pop(name, None)
    return values
