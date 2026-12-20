"""The command line of dev.py."""
from __future__ import annotations

import argparse
import difflib
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

from devtools import container, doctor, msvc, presets, setting, ui, vscode
from devtools.presets import OF_USER, ROOT, WINDOWS, Problem, chosen, only_release
from devtools.server import Cmake, fits, newest_library, system_has_everything

CLIENT = ROOT / "client"
PARTS = ("server", "client", "app")
IN_CONTAINER = bool(os.environ.get("SPECTER_CONTAINER"))


# ----------------------------------------------------------------------------------------------------------- where it is done
def server_here(args: argparse.Namespace) -> bool:
    """Whether the server is built on this computer; else in the container."""
    if IN_CONTAINER or args.native:
        return True
    if args.container:
        return False
    preset = chosen(release=True)
    if preset.deps and not Path(preset.deps).is_dir():
        raise Problem(f"There is no folder {preset.deps}, which DEPS_DIR names in {OF_USER} or SPECTER_DEPS_DIR in the environment.",
                      "setup --deps <folder>", *([] if WINDOWS else ["build --container"]))
    if WINDOWS or preset.deps or system_has_everything(preset.qt):
        return True
    if why := container.problem():
        raise Problem("The server cannot be built yet. One of these is needed:\n"
                      f"- the container: {why};\n"
                      "- or the folder with the Qt 6, Protobuf and gRPC of your applications.", "setup --deps <folder>", "doctor")
    return False


def begin(what: str, args: argparse.Namespace, *facts: str) -> bool:
    """Says what is done and where, after what is needed for it was set up. Returns whether the server is built on this computer."""
    kind = "" if args.release is None else "Release" if args.release else "Debug"
    if not IN_CONTAINER and not args.container and not args.native:
        setting.ensure()
    here = server_here(args)
    ui.title(what, *facts, kind, "" if here else "in the container")
    return here


def client_here(args: argparse.Namespace) -> bool:
    if IN_CONTAINER or args.native:
        return True
    return not args.container and (all(ok is not False for ok, _, _ in doctor.client()) or bool(container.problem()))


def in_container(what: str, *arguments: str) -> int:
    return container.run(["python3", "dev.py", what, *arguments])


def uv(*arguments: str, **environment: str) -> int:
    if (program := shutil.which("uv")) is None:
        raise Problem("uv is not installed, and the client needs it: https://docs.astral.sh/uv/")
    # They show steps as dev.py does: client/scripts/ uses the same module.
    ours = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}  # one that is active here is for something else
    child = subprocess.Popen([program, *arguments], cwd=CLIENT, env={**ours, **ui.environment(), **environment})
    while True:
        try:
            return child.wait()
        except KeyboardInterrupt:  # Ctrl+C has reached it too: Specter ends the application it started, and then itself
            continue


# ------------------------------------------------------------------------------------------------------------------- commands
def setup(args: argparse.Namespace) -> int:
    ui.title("set up")
    if IN_CONTAINER:
        ui.line(None, OF_USER, "not needed: the container has presets of its own")
    else:
        setting.set_up(args.deps or "", args.qt or "", args.visual_studio or "", args.renew)
    written = vscode.write()
    for path, kept in written:
        if kept:
            ui.warn(f"{path.relative_to(ROOT).as_posix()} is new; what you had changed in it is in {kept.name}")
    ui.line(True, ".vscode/", "tasks, settings and debugging for VS Code")
    ui.say()
    return doctor.report()


def show_doctor(args: argparse.Namespace) -> int:
    ui.title("what this computer has", doctor.about_python(), str(ROOT))
    return doctor.report()


def in_steps(jobs: int) -> list[str]:
    return ["-j", str(jobs)] if jobs else []


def build(args: argparse.Namespace) -> int:
    if not begin("build the library", args):
        return in_container("build", "--release" if args.release else "--debug", *in_steps(args.jobs))
    code, _ = build_here(args)
    return code


def build_here(args: argparse.Namespace) -> tuple[int, Path | None]:
    cmake = Cmake(chosen(args.release))
    if code := cmake.configure(tests=False) or cmake.build("specter", args.jobs):
        return code, None
    library = cmake.library()
    ui.say()
    ui.line(True, ui.shown(library))
    if words := fits(cmake.folder):
        ui.say(ui.paint(f"    for {words}", "dim"))
    ui.todo((ui.called("run"), "starts Specter, which finds this library by itself"))
    ui.say()
    return 0, library


def test(args: argparse.Namespace) -> int:
    parts = [p for p in PARTS if p in (args.parts or PARTS)]
    if not IN_CONTAINER and not args.container and not args.native and parts != ["client"]:
        setting.ensure()
    ui.title("test", ", ".join(parts))
    if args.release is None:
        args.release = WINDOWS and only_release(chosen(release=False))
        if args.release:
            ui.warn("This Qt is a Release build only, so the library is tested as Release.")
    results: list[tuple[str, int]] = []
    began = time.monotonic()

    def part(name: str, more: str, do: Callable[[], int]) -> int:
        ui.section(name, more)
        code = do()
        results.append((name, code))
        ui.say()
        return code

    with_cmake = [p for p in parts if p != "client"]
    inside = [p for p in parts if not (client_here(args) if p == "client" else server_here(args))]
    if "client" in parts and "client" not in inside:
        part("Client", "", lambda: uv("run", "python", "scripts/check.py", *(["--e2e"] if args.browser else [])))
    if with_cmake and with_cmake[0] not in inside:
        cmake = Cmake(chosen(args.release), args.sanitize)

        def server() -> int:
            if code := cmake.configure(tests=True) or cmake.build(jobs=args.jobs):
                return code
            return max([cmake.test("application" if one == "app" else one, args.only, args.jobs) for one in with_cmake])

        part("Server" if "app" not in with_cmake else "Server and application" if "server" in with_cmake else "Application",
             cmake.folder.name, server)
    if inside:
        options = ["--release" if args.release else "--debug", *(["--browser"] if args.browser else []),
                   *(["--only", args.only] if args.only else []), *(["--sanitize", args.sanitize] if args.sanitize else []),
                   *in_steps(args.jobs)]
        container.image()
        if code := in_container("test", *inside, *options):
            results.append((" and ".join(inside).capitalize() + " in the container", code))
    if os.environ.get(ui.NESTED):  # whoever has called this says how it ended
        return 1 if any(code for _, code in results) else 0
    if failed := [name for name, code in results if code]:
        ui.line(False, f"failed: {', '.join(failed)}", took=time.monotonic() - began)
    else:
        ui.line(True, "all tests passed", took=time.monotonic() - began)
    ui.say()
    return 1 if failed else 0


def page_is_old() -> bool:
    built = CLIENT / "packages" / "specter-app" / "src" / "specter_app" / "web_dist" / "index.html"
    if not built.is_file():
        return True
    web = CLIENT / "web"
    sources = [*(web / "src").rglob("*"), *(web / "public").rglob("*"), *web.glob("*.json"), *web.glob("*.ts"), web / "index.html"]
    return any(f.is_file() and f.stat().st_mtime > built.stat().st_mtime for f in sources)


def run(args: argparse.Namespace) -> int:
    ui.title("run", "with an application that only pretends to be one" if args.fake else "")
    if page_is_old() and (code := uv("run", "python", "scripts/build_web.py")):
        return code
    # uv splits the value at spaces, and a backslash escapes what follows: so no path of this computer, only the way from client/
    names = [name for name in ("specter.env", "specter.local.env") if (ROOT / ".vscode" / "env" / name).is_file()]
    options = [option for name in names for option in ("--env-file", f"../.vscode/env/{name}")]
    if not args.fake and newest_library() is None and "SPECTER_VIEWER_SERVER_DLL" not in os.environ:
        ui.warn("No library was built here yet. Specter needs one for your applications, unless its settings name another.")
        ui.todo((ui.called("build"), "builds it"), (ui.called("run --fake"), "tries Specter out without it"))
        ui.say()
    return uv("run", *options, "specter", *args.arguments, **({"SPECTER_FAKE": "1"} if args.fake else {}))


def package(args: argparse.Namespace) -> int:
    here = begin("package", args)
    ui.section("Library")
    if here:
        code, library = build_here(args)
    else:
        code = in_container("build", "--release" if args.release else "--debug", *in_steps(args.jobs))
        library = None if code else Cmake(presets.of_the_container(args.release)).library()
    if code or library is None:
        return code
    out = ROOT / "dist"
    ui.section("Specter")
    if code := uv("run", "--group", "exe", "python", "scripts/build_exe.py", "--out", str(out)):
        return code
    shutil.copy2(library, out / "Specter" / library.name)
    ui.say()
    ui.line(True, f"{ui.shown(out / 'Specter')}{os.sep}", f"Specter with {library.name}; the folder runs without Python")
    ui.say()
    return 0


def shell(args: argparse.Namespace) -> int:
    if not begin("terminal", args):
        return container.run(["bash"], interactive=True)
    preset = chosen(args.release)
    ui.todo((f"cmake --preset {preset.name}", "configures"), (f"cmake --build {ui.shown(preset.folder)}", "compiles"),
            ("exit", "leaves this terminal"))
    ui.say()
    if not WINDOWS:
        return subprocess.run([os.environ.get("SHELL", "/bin/sh")], cwd=ROOT, check=False).returncode
    environment = {**msvc.environment(preset), "PROMPT": "(Specter) $P$G"}
    return subprocess.run([os.environ.get("COMSPEC", "cmd.exe")], cwd=ROOT, env=environment, check=False).returncode


def clean(args: argparse.Namespace) -> int:
    """What dev.py has made here, and no more."""
    ui.title("clean")
    for folder in (ROOT / "build", ROOT / "dist"):
        if folder.is_dir():
            try:
                shutil.rmtree(folder)
            except PermissionError as e:
                raise Problem(f"{e.filename} cannot be deleted. Is an application running that has the library in it, or Specter itself?") from e
            ui.line(True, f"{folder.name}{os.sep}", "deleted")
        else:
            ui.line(None, f"{folder.name}{os.sep}", "was not there")
    if args.container:
        container.clean()
        ui.line(True, "container", "deleted, with what it kept")
    ui.say()
    return 0


# --------------------------------------------------------------------------------------------------------------- the arguments
COMMANDS = (
    ("run", "start Specter; --fake does it without a Qt application"),
    ("build", "build the library that goes into your applications; --debug for those built as Debug"),
    ("test", "run the tests, or one part of them: server, client, app"),
    ("package", "put Specter and the library into one folder that runs without Python"),
    ("setup", "say where Qt, gRPC and the compiler are; the first build asks by itself"),
    ("doctor", "show what this computer has, what is missing, and what to do about it"),
    ("shell", "open a terminal in which the compiler works"),
    ("clean", "delete what was built"),
)


def overview() -> int:
    ui.title("tests Qt applications through their own objects")
    width = max(len(ui.called(name)) for name, _ in COMMANDS) + 3
    for name, what in COMMANDS:
        ui.say(f"  {ui.paint(ui.called(name).ljust(width), 'cyan')}{what}")
    ui.say()
    ui.say(ui.paint(f"  {ui.called('<command> --help')} has the options of a command. With --verbose the output of all programs is shown.", "dim"))
    ui.say()
    return 0


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        ui.problem(message[0].upper() + message[1:], [f"{self.prog} --help"])
        raise SystemExit(2)


def parser() -> Parser:
    top = Parser(prog=ui.called(""), add_help=False)
    commands = top.add_subparsers(dest="what", metavar="what")

    def command(name: str, do: Callable[[argparse.Namespace], int], where: bool = True, release: bool | None = True) -> argparse.ArgumentParser:
        what = dict(COMMANDS)[name]
        one = commands.add_parser(name, help=what, description=f"{what[0].upper()}{what[1:]}.")
        one.set_defaults(do=do, native=False, container=False, release=release)
        one.add_argument("-v", "--verbose", action="store_true", help="show all output of the programs, as it comes")
        if where:
            place = one.add_mutually_exclusive_group()
            place.add_argument("--native", action="store_true", help="on this computer, also when it looks as if something is missing")
            place.add_argument("--container", action="store_true", help="in the container, also when this computer has everything")
            kind = one.add_mutually_exclusive_group()
            kind.add_argument("--release", action="store_true", dest="release", help="for applications built as Release" + (" (default)" if release else ""))
            kind.add_argument("--debug", action="store_false", dest="release", help="for applications built as Debug" + ("" if release else " (default)"))
        return one

    one = command("setup", setup, where=False)
    one.add_argument("--deps", metavar="FOLDER", help="the prebuilt Qt 6, Protobuf and gRPC your applications are built with")
    one.add_argument("--qt", metavar="FOLDER", help="the Qt 6, when it is not in the same folder")
    one.add_argument("--visual-studio", metavar="FOLDER", help="the Visual Studio your applications are built with (default: the newest)")
    one.add_argument("--renew", action="store_true", help="write CMakeUserPresets.json anew with the values that are in it; the old file is kept beside it")
    command("doctor", show_doctor, where=False)
    one = command("build", build)
    one.add_argument("-j", "--jobs", type=int, default=0, help="how many compilers at a time")
    one = command("test", test, release=None)  # Debug, where that is possible
    one.add_argument("parts", nargs="*", metavar="part", help=f"{', '.join(PARTS)} (default: all)")
    one.add_argument("--browser", action="store_true", help="with the client also its tests in a browser")
    one.add_argument("--only", metavar="PATTERN", default="", help="of the server the test programs, of the app the cases with such a name")
    one.add_argument("--sanitize", metavar="WHICH", default="", help="build with sanitizers, such as address,undefined (not on Windows)")
    one.add_argument("-j", "--jobs", type=int, default=0, help="how many compilers and tests at a time")
    one = command("run", run, where=False)
    one.add_argument("--fake", action="store_true", help="with an application that only pretends to be one: no Qt is needed")
    one.add_argument("arguments", nargs="*", help="for Specter itself, after --")
    one = command("package", package)
    one.add_argument("-j", "--jobs", type=int, default=0, help="how many compilers at a time")
    command("shell", shell)
    one = command("clean", clean, where=False)
    one.add_argument("--container", action="store_true", help="also the container's image and what it keeps")
    return top


def main(arguments: list[str] | None = None) -> int:
    given = sys.argv[1:] if arguments is None else arguments
    if not given or given[0] in ("-h", "--help", "help"):
        return overview()
    top = parser()
    if given[0] not in (names := [name for name, _ in COMMANDS]):
        close = difflib.get_close_matches(given[0], names, 1)
        ui.problem(f"There is no command '{given[0]}'.", [ui.called(close[0]) if close else ui.called("")])
        return 2
    args = top.parse_args(given)
    if unknown := [p for p in getattr(args, "parts", []) if p not in PARTS]:
        top.error(f"there is no part {unknown[0]}: {', '.join(PARTS)}")
    if args.verbose:
        ui.set_verbose()
    try:
        return int(args.do(args))
    except (KeyboardInterrupt, EOFError):
        ui.screen.status("")
        ui.say()
        return 130
    except Problem as e:
        ui.problem(str(e), [ui.called(step) for step in e.steps])
        return 1
