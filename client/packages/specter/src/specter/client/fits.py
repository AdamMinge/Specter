"""Whether a server library can work in an application. Both have to use the same Qt, and on Windows the same kind of build.

A library that does not fit says nothing itself: Windows loads a second Qt for it, in which there is no application, and Linux
refuses to load it with a message about symbols. So both files are looked at before.
"""
from __future__ import annotations

import mmap
import os
import re
from dataclasses import dataclass

import psutil

# server/modules/src/specter/build.cpp
_LIBRARY = re.compile(rb"specter-build: version=\S+ qt=(\d+)\.(\d+)\.(\d+) kind=(debug|release) compiler=([^\0]+)\0")
# What QLibraryInfo::build() answers: "Qt 6.8.2 (x86_64-little_endian-lp64 shared (dynamic) release build; by GCC 14.2.0)".
_QT = re.compile(rb"Qt (\d+)\.(\d+)\.(\d+) \([^\0]{5,120}? (debug|release) build")
_QT_CORE = re.compile(r"^(?:lib)?Qt\d+Cored?(?:\.dll|\.so[\d.]*)$", re.IGNORECASE)


@dataclass(frozen=True)
class Build:
    qt: tuple[int, int, int]
    debug: bool
    compiler: str = ""

    @property
    def version(self) -> str:
        return ".".join(map(str, self.qt))

    @property
    def kind(self) -> str:
        return "Debug" if self.debug else "Release"


def _search(pattern: re.Pattern[bytes], path: str) -> list[str] | None:
    """What the groups of the pattern matched in the file."""
    try:
        with open(path, "rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as content:
            found = pattern.search(content)
            return [group.decode(errors="replace") for group in found.groups()] if found else None
    except (OSError, ValueError):  # it cannot be read, or is empty
        return None


def library_build(path: str) -> Build | None:
    """What the server library was built with; None for one from before it was written into it."""
    found = _search(_LIBRARY, path)
    if found is None:
        return None
    major, minor, patch, kind, compiler = found
    return Build((int(major), int(minor), int(patch)), kind == "debug", compiler)


def application_build(pid: int) -> Build | None:
    """The Qt that the process has loaded; None when nobody can tell, as with a Qt that is linked into the program."""
    try:
        paths = {m.path for m in psutil.Process(pid).memory_maps()}
    except (psutil.Error, OSError, NotImplementedError, AttributeError):
        return None
    for path in sorted(paths):
        if _QT_CORE.match(os.path.basename(path)) and (found := _search(_QT, path)):
            major, minor, patch, kind = found
            return Build((int(major), int(minor), int(patch)), kind == "debug")
    return None


def why_not(library: Build | None, application: Build | None, windows: bool = os.name == "nt") -> str:
    """What does not fit, in words for the user; "" when it fits, or when nobody can tell."""
    if library is None or application is None:
        return ""
    if library.qt[0] != application.qt[0]:
        return (f"The application uses Qt {application.version}, and this Specter server library is for Qt {library.qt[0]}. "
                + ("Specter needs an application with Qt 6." if application.qt[0] < 6 else "Build the library with the application's Qt."))
    if library.qt[1] > application.qt[1]:
        return (f"The Specter server library was built with Qt {library.version}, and the application has the older Qt "
                f"{application.version}. Build the library with the Qt of the application.")
    if windows and library.debug != application.debug:
        right = "specter-d.dll" if application.debug else "specter.dll"
        return (f"The application is a {application.kind} build, and this Specter server library is a {library.kind} build. On Windows "
                f"both have to be the same: use {right}, which `./dev build --{application.kind.lower()}` makes.")
    return ""
