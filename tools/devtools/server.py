"""The C++ side: configured, built and tested with CMake, on this computer or in the container."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from devtools import msvc, read, ui
from devtools.presets import OF_USER, ROOT, SHARED, WINDOWS, Preset, Problem

STAMP = "dev.py.json"  # in the build folder: what it was configured with
ABOUT = "specter-build.json"  # there, too, from CMake: what was found, and which applications the library fits


class Cmake:
    def __init__(self, preset: Preset, sanitize: str = ""):
        self.preset = preset
        self._sanitize = sanitize
        self.folder = preset.folder.with_name(preset.folder.name + "-sanitize") if sanitize else preset.folder
        self._environment = msvc.environment(preset) if WINDOWS else dict(os.environ)

    def program(self, name: str) -> str:
        path = next((v for k, v in self._environment.items() if k.upper() == "PATH"), "")
        if (found := shutil.which(name, path=path)) is None:
            raise Problem(f"{name} is not installed.", "doctor")
        return found

    def _run(self, name: str, reader: read.Reader, *command: str, **more: str) -> int:
        return ui.run(name, [self.program(command[0]), *command[1:]], reader, env={**self._environment, **more})

    def configure(self, tests: bool) -> int:
        """Not when nothing has changed since the last time: Ninja itself sees to changes in CMake's files."""
        stamp = self.folder / STAMP
        options = [f"-DSPECTER_SANITIZE={self._sanitize}"] if self._sanitize else []
        if tests:
            options.append("-DSPECTER_BUILD_TESTS=ON")
        if os.environ.get("SPECTER_CONTAINER"):  # where the compiler is known, so a new warning is one of our code
            options.append("-DSPECTER_WARNINGS_AS_ERRORS=ON")
        files = {name: (ROOT / name).read_text(encoding="utf-8") for name in (SHARED, OF_USER) if (ROOT / name).is_file()}
        wanted = {"preset": self.preset.name, "options": options, "files": files, "deps": self.preset.deps}
        if (self.folder / "build.ninja").is_file() and _read(stamp) == wanted:
            return 0
        stamp.unlink(missing_ok=True)
        code = self._run("Configure", read.Cmake(), "cmake", "--preset", self.preset.name, "-B", str(self.folder), *options)
        if code == 0:
            stamp.write_text(json.dumps(wanted), encoding="utf-8")
        return code

    def build(self, target: str = "", jobs: int = 0) -> int:
        return self._run("Compile", read.Ninja(), "cmake", "--build", str(self.folder), *(["--target", target] if target else []),
                         *(["--parallel", str(jobs)] if jobs else []))

    def test(self, label: str, only: str = "", jobs: int = 0) -> int:
        """`only`: of the server the names of the programs, of the application the names of the cases; a regular expression."""
        choice = ["--tests-regex", only] if only and label == "server" else []
        more = {"PYTEST_ADDOPTS": f"{os.environ.get('PYTEST_ADDOPTS', '')} -k '{only}'"} if only and label == "application" else {}
        application = label == "application"  # one test for ctest, which runs pytest
        return self._run("Tests with a real application" if application else "Tests of the server", read.Pytest() if application else read.Ctest(),
                         "ctest", "--test-dir", str(self.folder), "--verbose" if application else "--output-on-failure", "--no-tests=error",
                         "--label-regex", f"^{label}$", "--parallel", str(jobs or min(os.cpu_count() or 1, 6)), *choice, **more)

    def library(self) -> Path:
        names = ("specter.dll", "specter-d.dll") if WINDOWS else ("libspecter.so", "libspecter-d.so")
        for place in ("bin", "lib"):
            for found in (file for name in names for file in self.folder.glob(f"output/*/{place}/{name}")):
                return found
        raise Problem(f"There is no library in {self.folder}.")


def fits(folder: Path) -> str:
    """Which applications the library in this build folder fits."""
    about = _read(folder / ABOUT)
    return str(about.get("fits", "")) if isinstance(about, dict) else ""


def newest_library() -> Path | None:
    """The one that Specter takes by itself."""
    names = ("specter.dll", "specter-d.dll") if WINDOWS else ("libspecter.so", "libspecter-d.so")
    there = [file for name in names for file in (ROOT / "build").glob(f"*/output/*/*/{name}")]
    return max(there, key=lambda file: file.stat().st_mtime, default=None)


def _read(stamp: Path) -> object:
    try:
        return json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def system_has(package: str) -> bool:
    """Whether CMake finds this package without being told where it is."""
    places = [Path(p) for p in (*os.environ.get("CMAKE_PREFIX_PATH", "").split(os.pathsep), *(() if WINDOWS else ("/usr", "/usr/local"))) if p]
    return any(any(place.glob(f"{lib}/cmake/{package}")) for place in places for lib in ("lib", "lib64", "lib/*"))


def system_has_everything(qt: str = "") -> bool:
    """`qt`: the folder of a Qt that is not the system's."""
    return system_has("grpc") and (bool(qt) or system_has("Qt6Widgets"))
