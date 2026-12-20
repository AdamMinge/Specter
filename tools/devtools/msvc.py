"""Visual Studio: where it is, and the environment its compiler needs."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from devtools.presets import Preset, Problem


def _programs() -> Path:
    return Path(os.environ.get("ProgramFiles(x86)") or "C:/Program Files (x86)")


def installed() -> list[tuple[Path, str]]:
    """Every Visual Studio with C++, also the Build Tools alone, with its name; the newest first."""
    try:
        said = subprocess.run(
            [_programs() / "Microsoft Visual Studio" / "Installer" / "vswhere.exe", "-products", "*", "-prerelease", "-requires",
             "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-format", "json", "-utf8"],
            capture_output=True, encoding="utf-8", errors="replace", check=True).stdout
        found = json.loads(said)
    except (OSError, subprocess.CalledProcessError, ValueError):
        return []
    # Not a preview where there is a finished one.
    found.sort(key=lambda one: (not one.get("isPrerelease", False), _numbers(str(one.get("installationVersion", "")))), reverse=True)
    return [(Path(one["installationPath"]), str(one.get("displayName", ""))) for one in found if one.get("installationPath")]


def newest() -> Path | None:
    return next((folder for folder, _ in installed()), None)


def toolsets(visual_studio: Path) -> list[str]:
    """The versions of the compiler that are installed in it, the newest last."""
    folders = (visual_studio / "VC" / "Tools" / "MSVC").glob("14.*")
    return sorted((f.name for f in folders if f.is_dir()), key=_numbers)


def default_toolset(visual_studio: Path) -> str:
    """The one its own terminal uses."""
    try:
        return (visual_studio / "VC" / "Auxiliary" / "Build" / "Microsoft.VCToolsVersion.default.txt").read_text().strip()
    except OSError:
        return ""


def sdks() -> list[str]:
    """The installed Windows SDKs, the newest last."""
    found = (p.name for p in (_programs() / "Windows Kits" / "10" / "Include").glob("10.*") if (p / "um").is_dir())
    return sorted(found, key=_numbers)


def _numbers(version: str) -> list[int]:
    return [int(n) for n in version.split(".") if n.isdigit()]


def folder_of(preset: Preset) -> Path:
    """The Visual Studio to build with: the preset's, else the newest."""
    wanted = preset.value("VISUAL_STUDIO_DIR")
    folder = Path(wanted) if wanted else newest()
    if folder is None:
        raise Problem("No Visual Studio with C++ was found. Install it (the Build Tools are enough: "
                      "https://visualstudio.microsoft.com/downloads/), or name its folder.", "setup --visual-studio <folder>")
    if not _vcvarsall(folder).is_file():
        raise Problem(f"There is no Visual Studio with C++ in '{folder}' (VISUAL_STUDIO_DIR in CMakeUserPresets.json).",
                      "setup --visual-studio <folder>")
    return folder


def _vcvarsall(folder: Path) -> Path:
    return folder / "VC" / "Auxiliary" / "Build" / "vcvarsall.bat"


def command(preset: Preset, folder: Path) -> str:
    """What sets the environment, for cmd."""
    arguments = ["x64"]
    if sdk := preset.value("WINDOWS_SDK_VERSION"):
        arguments.append(sdk)
    if preset.toolset:
        arguments.append(f"-vcvars_ver={preset.toolset}")
    return f'call "{str(_vcvarsall(folder)).replace("/", chr(92))}" {" ".join(arguments)}'


def environment(preset: Preset) -> dict[str, str]:
    """This process's environment, and in it the compiler that the preset asks for."""
    has, wants = os.environ.get("VCToolsVersion", ""), preset.toolset
    if os.environ.get("VSCMD_ARG_TGT_ARCH") == "x64" and has and (not wants or has.startswith(wants)):
        return dict(os.environ)  # dev.py was called in a terminal of that compiler
    call = command(preset, folder_of(preset))
    # /u: `set` writes UTF-16, so names with any letters come through
    done = subprocess.run(f'cmd /d /u /s /c "{call} >nul 2>&1 && set"', capture_output=True)
    if done.returncode:
        said = subprocess.run(f'cmd /d /s /c "{call} 2>&1"', capture_output=True).stdout.decode(errors="replace").strip()
        raise Problem(f"The compiler's environment cannot be set:\n  {call}\n{said}\n"
                      "Are the toolset and the Windows SDK of CMakeUserPresets.json installed?", "doctor")
    return parse(done.stdout)


def parse(said: bytes) -> dict[str, str]:
    """The variables in what `set` writes. Those that begin with "=" are cmd's own: the folder of each drive."""
    lines = said.decode("utf-16-le", errors="replace").lstrip("\ufeff").split("\r\n")
    return dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("="))
