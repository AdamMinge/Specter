"""The libraries that the server is built with: Qt 6, Protobuf and gRPC. What is in a folder, and where such folders may be."""
from __future__ import annotations

import re
from pathlib import Path

from devtools.presets import ROOT, WINDOWS

Line = tuple["bool | None", str, str]  # whether it is well (None: it does not matter), what, and the version, the place or what to do

_DEPTHS = ("", "*/", "*/*/")  # Qt is in DEPS_DIR itself, in Qt_common/ in it, or in a folder like 6.8.2/msvc2022_64/


def _exe(name: str) -> str:
    return f"{name}.exe" if WINDOWS else name


def qt_in(folder: Path) -> Path | None:
    """The folder of the Qt 6 in there: the one with lib/cmake/Qt6."""
    found = (config for depth in _DEPTHS for config in sorted(folder.glob(f"{depth}lib*/cmake/Qt6/Qt6Config.cmake")))
    config = next(found, None)
    return config.parents[3] if config else None


def version_of_qt(folder: Path) -> str:
    for file in sorted(folder.glob("lib*/cmake/Qt6/Qt6ConfigVersion*.cmake")):
        if found := re.search(r'set\(PACKAGE_VERSION "?([\d.]+)', file.read_text(encoding="utf-8", errors="replace")):
            return found[1]
    return ""


def meant(given: str) -> Path:
    """DEPS_DIR, also when the folder above it was named, or one of those in it."""
    folder = Path(given).expanduser().resolve()
    if folder.name.lower() in ("bin", "lib", "include") and (folder.parent / "bin" / _exe("protoc")).is_file():
        return folder.parent
    found = (protoc.parents[1] for depth in _DEPTHS for protoc in sorted(folder.glob(f"{depth}bin/{_exe('protoc')}")))
    return next(found, folder)


def lines(deps: str, qt: str = "", qt_of_system: bool = False) -> list[Line]:
    """What there is of what the build needs."""
    found: list[Line] = []
    if deps:
        folder = Path(deps)
        if not folder.is_dir():
            return [(False, "DEPS_DIR", f"there is no folder {deps}")]
        found.append((True, "DEPS_DIR", deps))
    place = Path(qt) if qt else qt_in(Path(deps)) if deps else None
    if place and qt_in(place):
        found.append((True, "Qt 6", f"{version_of_qt(place)}  ({place})".strip()))
    elif qt_of_system and not qt:
        found.append((True, "Qt 6", "of the system"))
    else:
        found.append((False, "Qt 6", f"not in {qt or deps}: there is no lib/cmake/Qt6"))
    if deps:
        for what, pattern in (("Protobuf", "lib*/*protobuf.*"), ("gRPC", "lib*/*grpc++.*"), ("protoc", f"bin/{_exe('protoc')}"),
                              ("grpc_cpp_plugin", f"bin/{_exe('grpc_cpp_plugin')}")):
            there = next(Path(deps).glob(pattern), None)
            found.append((there is not None, what, str(there) if there else f"not in {deps}: there is no {pattern.replace('lib*', 'lib')}"))
    return found


def missing(deps: str, qt: str = "", qt_of_system: bool = False) -> list[str]:
    return [what for good, what, _ in lines(deps, qt, qt_of_system) if not good]


def near(root: Path = ROOT) -> list[Path]:
    """Folders with Protobuf and gRPC in them, where the project is: beside it or above it, in a folder deps… or dependencies…"""
    found: list[Path] = []
    for above in list(root.parents)[:6]:
        for folder in sorted({*above.glob("deps*"), *above.glob("dependencies*")}):
            for depth in (*_DEPTHS, "*/*/*/"):
                if there := [protoc.parents[1] for protoc in sorted(folder.glob(f"{depth}bin/{_exe('protoc')}"))]:
                    found += [one for one in there if one not in found]
                    break
    return found[:9]


def qt_of_the_installer() -> list[Path]:
    """What Qt's own installer has put on this computer, the newest first."""
    places = (Path("C:/Qt"), Path.home() / "Qt") if WINDOWS else (Path.home() / "Qt", Path("/opt/Qt"))
    found = [qt for place in places for qt in place.glob("6.*/*") if re.match(r"msvc\d+_64$" if WINDOWS else r"gcc_64$", qt.name) and qt_in(qt) == qt]
    return sorted(found, key=lambda qt: [int(n) for n in re.findall(r"\d+", qt.parent.name)], reverse=True)
