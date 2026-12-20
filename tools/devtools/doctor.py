"""What this computer has for working on Specter, and what it lacks."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys

from devtools import container, libraries, msvc, presets, server, ui
from devtools.libraries import Line
from devtools.presets import OF_USER, ROOT, WINDOWS, Problem, chosen

NODE, CMAKE = (22, 12), (3, 26)


def _version(program: str, name: str, wanted: tuple[int, int] | None = None, why: str = "") -> Line:
    if (path := shutil.which(program)) is None:
        return False, name, f"not installed{why}"
    said = subprocess.run([path, "--version"], capture_output=True, text=True, check=False).stdout
    found = re.search(r"(\d+)\.(\d+)(\.\d+)?", said)
    if found and wanted and (int(found[1]), int(found[2])) < wanted:
        return False, name, f"{found[0]} is too old, {wanted[0]}.{wanted[1]} or newer is needed{why}"
    return True, name, f"{found[0] if found else '?'}  ({path})"


def client() -> list[Line]:
    return [_version("uv", "uv", why=": https://docs.astral.sh/uv/"), _version("node", "Node.js", NODE, ": https://nodejs.org")]


def visual_studio() -> list[Line]:
    preset = chosen(release=True)
    try:
        folder = msvc.folder_of(preset)
    except Problem as e:
        return [(False, "Visual Studio", str(e))]
    lines: list[Line] = [(True, "Visual Studio", str(folder))]
    for what, wanted, there in (("Visual C++", preset.toolset, msvc.toolsets(folder)),
                                ("Windows SDK", preset.value("WINDOWS_SDK_VERSION"), msvc.sdks())):
        ok = any(v.startswith(wanted) for v in there)
        lines.append((ok, what, (wanted or f"{there[-1]}, the newest") if ok else
                      f"{wanted or 'none'} is not installed; there is {', '.join(there) or 'none'}"))
    return lines


def programs_of_visual_studio() -> list[Line]:
    try:
        environment = msvc.environment(chosen(release=True))
    except Problem as e:
        return [(False, "compiler", str(e))]
    path = next((v for k, v in environment.items() if k.upper() == "PATH"), "")
    return [(shutil.which(p, path=path) is not None, name, shutil.which(p, path=path) or "not installed, also not in Visual Studio "
             "(its component 'C++ CMake tools for Windows')") for p, name in (("cmake", "CMake"), ("ninja", "Ninja"))]


def native() -> list[Line]:
    """What building the server on this computer needs."""
    lines: list[Line] = [] if WINDOWS else [_version("cmake", "CMake", CMAKE), _version("ninja", "Ninja"), _version("c++", "C++ compiler")]
    try:
        preset = chosen(release=True)
    except Problem as e:
        return [*lines, (False, "CMake presets", str(e))]
    if WINDOWS:
        lines = visual_studio()
        if all(ok for ok, _, _ in lines):  # else it cannot be set up, and the lines say why
            lines += programs_of_visual_studio()
    if not preset.deps:
        if server.system_has_everything(preset.qt):
            return [*lines, *(libraries.lines("", preset.qt) if preset.qt else [(True, "Qt 6", "of the system")]), (True, "gRPC", "of the system")]
        if not WINDOWS and (own := presets.own(release=True, root=ROOT)) and presets.is_for_windows(own):
            return [*lines, (False, "DEPS_DIR", f"not set: {OF_USER} is for Windows, and not used here")]
        return [*lines, (False, "DEPS_DIR", "not set: the folder with the Qt 6, Protobuf and gRPC of your applications")]
    return [*lines, *libraries.lines(preset.deps, preset.qt, server.system_has("Qt6Widgets"))]


def report() -> int:
    """0 when every part can be built and tested here."""
    def show(title: str, lines: list[Line], needed: bool = True) -> None:
        """What is not needed is no failure."""
        ui.section(title)
        for ok, what, more in lines:
            ui.line(ok if ok or needed else None, what, more)
        ui.say()

    of_client, here, why = client(), native(), container.problem()
    with_client = all(ok is not False for ok, _, _ in of_client)
    natively = all(ok is not False for ok, _, _ in here)
    of_container: list[Line] = [(not why, "Docker", why or "running")]
    if not why:
        there = container.has_image()
        of_container.append((True if there else None, "container", container.image_name() if there else "is made by the first build that needs it"))
    show("Client", of_client, needed=bool(why))
    # Where the container does it, and nobody has begun to set up the other way, nothing is missing.
    show("Server, on this computer", here, needed=bool(why) or WINDOWS)
    show("Server, in the container" + (" (for Linux)" if WINDOWS else ""), of_container, needed=not natively or not with_client)

    ui.section("So you can")
    client_works, server_works = with_client or not why, natively or (not why and not WINDOWS)
    ui.line(client_works, "run and package Specter" if with_client else "test the client", "" if with_client or why else "in the container")
    ui.line(server_works, "build and test the library", "" if natively else "in the container; it fits applications with Qt 6.8 or newer" if server_works else "")
    ui.say()
    steps = [("setup --renew", f"writes {OF_USER} anew, and keeps the old one")] if any(what == "CMake presets" for _, what, _ in here) else []
    if not server_works and not steps and any(ok is False and what in ("DEPS_DIR", "Qt 6", "Protobuf", "gRPC", "protoc", "grpc_cpp_plugin")
                                              for ok, what, _ in here):
        steps.append(("setup" if WINDOWS else "setup --deps <folder>", "tells the build where your libraries are"))
    if client_works and server_works:
        steps = [("run", "starts Specter; with --fake without a Qt application"), ("build", "builds the library for your applications"),
                 ("test", "runs all tests")]
    if steps:
        ui.todo(*((ui.called(step), what) for step, what in steps))
        ui.say()
    return 0 if client_works and server_works else 1


def about_python() -> str:
    return f"Python {sys.version.split()[0]}"
