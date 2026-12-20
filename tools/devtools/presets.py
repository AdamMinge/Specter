"""CMakePresets.json of the project and CMakeUserPresets.json of this computer: read as CMake does, and written."""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
WINDOWS = os.name == "nt"
SHARED, OF_USER = "CMakePresets.json", "CMakeUserPresets.json"
SET_ME = "SET ME"
PREFIX, OF_CONTAINER = "SPECTER_BUILD_PREFIX", "container-"  # what the folders in build/ begin with; in the environment, for CMakePresets.json


class Problem(SystemExit):
    """What went wrong, in words for whoever called dev.py; and what helps: `setup --renew` is `./dev setup --renew`."""

    def __init__(self, text: str, *steps: str):
        super().__init__(text)
        self.steps = steps


@dataclass(frozen=True)
class Preset:
    """One configure preset, with everything it inherits."""
    name: str
    folder: Path  # where it builds
    variables: dict[str, str]
    toolset: str  # of Visual C++, such as 14.50.35717; "" for the newest

    @property
    def deps(self) -> str:
        """The folder with Protobuf and gRPC, and with Qt when `qt` does not name another one."""
        return self.value("DEPS_DIR")

    @property
    def qt(self) -> str:
        return self.value("Qt6_ROOT")

    def value(self, variable: str) -> str:
        value = self.variables.get(variable, "")
        return "" if value == SET_ME else value


def _read(root: Path, name: str, seen: set[Path]) -> dict[str, dict[str, Any]]:
    path = (root / name).resolve()
    if path in seen or not path.is_file():
        return {}
    seen.add(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise Problem(f"{path} cannot be read: {e}.", *_renew(root, name)) from e
    if not isinstance(data, dict):
        raise Problem(f"{path} has no CMake presets in it.", *_renew(root, name))
    found: dict[str, dict[str, Any]] = {}
    for other in data.get("include", []):
        found |= _read(path.parent, other, seen)
    return found | {preset["name"]: preset for preset in data.get("configurePresets", [])}


def _renew(root: Path, name: str = OF_USER) -> list[str]:
    """What helps when the user's own file is the one that cannot be used: a new one, with the old one kept beside it."""
    return ["setup --renew"] if name == OF_USER and (root / OF_USER).is_file() else []


def all_presets(root: Path = ROOT) -> dict[str, dict[str, Any]]:
    seen: set[Path] = set()
    return _read(root, SHARED, seen) | _read(root, OF_USER, seen)


def preset(name: str, root: Path = ROOT) -> Preset:
    presets = all_presets(root)

    def merged(name: str, below: tuple[str, ...] = ()) -> dict[str, Any]:
        """Its own values first, then those of the first parent, then of the next."""
        if name not in presets or name in below:
            raise Problem(f"There is no CMake preset '{name}'" + (f", which '{below[-1]}' inherits." if below else ".")
                          + f" See {SHARED} and {OF_USER}.", *_renew(root))
        own = presets[name]
        parents = own.get("inherits", [])
        result: dict[str, Any] = {}
        variables: dict[str, Any] = {}
        for layer in [*(merged(p, (*below, name)) for p in reversed([parents] if isinstance(parents, str) else parents)), own]:
            variables.update(layer.get("cacheVariables", {}))
            result.update(layer)
        return {**result, "cacheVariables": variables}

    def expanded(text: str) -> str:
        text = re.sub(r"\$p?env\{(\w+)\}", lambda m: os.environ.get(m[1], ""), text)
        return text.replace("${sourceDir}", root.as_posix()).replace("${presetName}", name)

    found = merged(name)
    toolset = found.get("toolset", "")
    version = re.search(r"version=([\w.]+)", toolset.get("value", "") if isinstance(toolset, dict) else toolset)
    variables = {key: value.get("value", "") if isinstance(value, dict) else value for key, value in found["cacheVariables"].items()}
    return Preset(name, Path(expanded(found.get("binaryDir", "${sourceDir}/build/${presetName}"))),
                  {key: expanded(str(value)) for key, value in variables.items()}, version[1] if version else "")


def is_for_windows(preset: Preset) -> bool:
    """Whether it names folders of a Windows computer. They mean nothing on another one that has the same file."""
    return any(re.match(r"[A-Za-z]:[/\\]", preset.value(name)) for name in ("DEPS_DIR", "Qt6_ROOT", "VISUAL_STUDIO_DIR"))


def own(release: bool, root: Path = ROOT) -> Preset | None:
    """The user's own preset: `local-release`, or `Release` in a file that was written by hand."""
    kind = "Release" if release else "Debug"
    there = _read(root, OF_USER, set())
    return next((preset(name, root) for name in (f"local-{kind.lower()}", kind) if name in there), None)


def chosen(release: bool, root: Path = ROOT) -> Preset:
    """The preset for a build on this computer: the user's own, else the one of the project."""
    if not os.environ.get("SPECTER_CONTAINER") and (found := own(release, root)) and (WINDOWS or not is_for_windows(found)):
        return found
    return preset("release" if release else "debug", root)


def of_the_container(release: bool) -> Preset:
    """The same as seen from outside: the container builds into folders of its own, because its compiler and Qt are."""
    found = preset("release" if release else "debug")
    return replace(found, folder=ROOT / "build" / f"{OF_CONTAINER}{found.name}")


def only_release(preset: Preset) -> bool:
    """Whether there is a Release Qt and no Debug one. With Visual C++ nothing can be built as Debug then."""
    def there(library: str) -> bool:
        return any(any(Path(place).glob(f"{folder}lib/{library}"))
                   for place in (preset.qt or preset.deps,) if place for folder in ("", "*/", "*/*/"))

    return there("Qt6Core.lib") and not there("Qt6Cored.lib")


def put_aside(file: Path) -> Path:
    """A copy beside the file, under a name that is free: what a person wrote is never lost."""
    names = (file.with_name(f"{file.name}.old{n}") for n in ("", *(f".{i}" for i in range(2, 1000))))
    copy = next(name for name in names if not name.exists())
    shutil.copyfile(file, copy)
    return copy


def change(values: dict[str, str], toolset: str = "", root: Path = ROOT) -> list[str]:
    """Other values in the user's file. Everything else in it stays as it was written. Returns those that were changed."""
    path = root / OF_USER
    text = path.read_bytes().decode("utf-8-sig")
    changed = []
    for variable, value in values.items():
        places = list(re.finditer(rf'("{variable}"\s*:\s*)"((?:[^"\\]|\\.)*)"', text))
        if len(places) != 1:
            there = f"stands {len(places)} times" if places else "does not stand"
            raise Problem(f"{variable} {there} in {OF_USER}, so it cannot be changed from here. Change it there, or have the file written "
                          "anew: that keeps the values in it, and the old file beside it.", "setup --renew")
        place = places[0]
        if json.loads(f'"{place[2]}"') != value:
            text = text[:place.start()] + place[1] + json.dumps(value, ensure_ascii=False) + text[place.end():]
            changed.append(variable)
    if toolset:
        text = re.sub(r"(\bversion=)[\d.]+", rf"\g<1>{toolset}", text)
    _replace(path, text)
    own(True, root)  # or it says why it cannot be read any more
    return changed


def _replace(path: Path, text: str) -> None:
    new = path.with_name(path.name + ".new")
    new.write_bytes(text.encode("utf-8"))
    os.replace(new, path)


def write_user_presets(values: dict[str, str], toolset: str, root: Path = ROOT) -> Path:
    """`values`: cache variables, such as DEPS_DIR. Short, because people change it by hand."""
    lines = ["{", '  "version": 6,', '  "configurePresets": [', "    {", '      "name": "local",', '      "hidden": true,']
    if WINDOWS:
        version = f"host=x64,version={toolset}" if toolset else "host=x64"
        lines.append(f'      "toolset": {{ "value": "{version}", "strategy": "external" }},')
        values = {**values, "CMAKE_CXX_COMPILER": "cl"}  # VS Code sets the compiler's environment only when it reads this
    lines += ['      "cacheVariables": {',
              ",\n".join(f"        {json.dumps(name)}: {json.dumps(value, ensure_ascii=False)}" for name, value in values.items()),
              "      }", "    },",
              '    { "name": "local-debug", "displayName": "Debug (local)", "inherits": ["local", "debug"] },',
              '    { "name": "local-release", "displayName": "Release (local)", "inherits": ["local", "release"] }', "  ]", "}"]
    path = root / OF_USER
    _replace(path, "\n".join(lines) + "\n")
    return path
