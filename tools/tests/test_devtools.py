"""dev.py, also as it works on the other system: nothing here calls a compiler, Docker or Visual Studio."""
import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from devtools import command, container, doctor, libraries, msvc, presets, server, setting, ui, vscode  # noqa: E402
from devtools.presets import ROOT, Problem  # noqa: E402

# A CMakeUserPresets.json as they were written by hand before there was dev.py. It has to go on working.
OLD = {
    "version": 3,
    "configurePresets": [
        {"name": "base", "hidden": True, "generator": "Ninja", "binaryDir": "${sourceDir}/build/${presetName}"},
        {"name": "base-win64", "hidden": True, "inherits": "base",
         "architecture": {"value": "x64", "strategy": "external"},
         "toolset": {"value": "host=x64,version=14.50.35717", "strategy": "external"},
         "cacheVariables": {"CMAKE_CXX_COMPILER": "cl", "WINDOWS_SDK_VERSION": "10.0.26100.0"}},
        {"name": "win64-local", "hidden": True, "inherits": "base-win64",
         "cacheVariables": {"DEPS_DIR": "C:/deps/win64", "VISUAL_STUDIO_DIR": "C:/Program Files/Microsoft Visual Studio/18/Professional"}},
        {"name": "Debug", "inherits": "win64-local", "cacheVariables": {"CMAKE_BUILD_TYPE": "Debug"}},
        {"name": "Release", "inherits": "win64-local", "cacheVariables": {"CMAKE_BUILD_TYPE": "Release"}},
    ],
}


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A copy of what dev.py reads, on a computer where nothing is set."""
    for name in ("SPECTER_DEPS_DIR", "SPECTER_QT_DIR", "SPECTER_CONTAINER", "UV_PROJECT_ENVIRONMENT", "VSCMD_ARG_TGT_ARCH", "VCToolsVersion",
                 "CMAKE_PREFIX_PATH", ui.CALLED, ui.NESTED, ui.VERBOSE, ui.LOOK):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SPECTER_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(command, "IN_CONTAINER", False)  # these tests are run there too
    monkeypatch.setattr(server, "system_has", lambda package: False)
    monkeypatch.setattr(libraries, "near", lambda: [])
    monkeypatch.setattr(ui, "can_ask", lambda: False)
    (tmp_path / "CMakePresets.json").write_text((ROOT / "CMakePresets.json").read_text())
    return tmp_path


@pytest.fixture
def windows(monkeypatch):
    for module in (presets, server, vscode, command, container, setting, libraries, doctor):
        monkeypatch.setattr(module, "WINDOWS", True)


@pytest.fixture
def linux(monkeypatch):
    for module in (presets, server, vscode, command, container, setting, libraries, doctor):
        monkeypatch.setattr(module, "WINDOWS", False)


def make_deps(folder: Path, qt: str = "6.8.2", exe: str = ".exe", inside: str = "Qt_common") -> Path:
    """Prebuilt libraries, as far as their files are looked at."""
    files = [f"bin/protoc{exe}", f"bin/grpc_cpp_plugin{exe}", "lib/libprotobuf.lib", "lib/grpc++.lib", "include/google/protobuf/empty.proto"]
    for name in files:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("")
    if qt:
        make_qt(folder / inside, qt)
    return folder


def make_qt(folder: Path, version: str) -> Path:
    config = folder / "lib" / "cmake" / "Qt6"
    config.mkdir(parents=True)
    (config / "Qt6Config.cmake").write_text("")
    (config / "Qt6ConfigVersion.cmake").write_text('include("${CMAKE_CURRENT_LIST_DIR}/Qt6ConfigVersionImpl.cmake")')
    (config / "Qt6ConfigVersionImpl.cmake").write_text(f'set(PACKAGE_VERSION "{version}")')
    return folder


def test_the_users_own_presets_come_first(project, windows):
    (project / "CMakeUserPresets.json").write_text(json.dumps(OLD))
    found = presets.chosen(release=False, root=project)
    assert (found.name, found.folder, found.toolset) == ("Debug", project / "build" / "Debug", "14.50.35717")
    assert found.deps == "C:/deps/win64" and found.value("CMAKE_BUILD_TYPE") == "Debug"


def test_no_preset_has_the_name_of_one_that_people_wrote_by_hand():
    """CMake refuses both files when the same name is in both of them."""
    ours = {one["name"] for one in json.loads((ROOT / "CMakePresets.json").read_text())["configurePresets"]}
    assert not ours & {one["name"] for one in OLD["configurePresets"]} and not ours & {"local", "local-debug", "local-release"}


def test_presets_for_windows_do_not_count_on_linux(project, monkeypatch):
    """The folder of the project may be one that both systems use, or have been copied with everything in it."""
    for module in (presets, doctor, command):
        monkeypatch.setattr(module, "WINDOWS", False)
        if module is not presets:
            monkeypatch.setattr(module, "chosen", lambda release: presets.chosen(release, project))
    monkeypatch.setattr(doctor, "ROOT", project)
    monkeypatch.setattr(container, "problem", lambda: "")
    file = project / "CMakeUserPresets.json"
    file.write_text(json.dumps(OLD))
    found = presets.chosen(release=True, root=project)
    assert (found.name, found.deps) == ("release", "")
    assert not command.server_here(command.parser().parse_args(["package"])), "it is built in the container"
    assert any("CMakeUserPresets.json is for Windows" in more for ok, what, more in doctor.native() if not ok)
    monkeypatch.setenv("SPECTER_DEPS_DIR", str(project))
    assert presets.chosen(release=True, root=project).deps == str(project)

    # One for Linux does.
    monkeypatch.delenv("SPECTER_DEPS_DIR")
    file.write_text(json.dumps(OLD).replace("C:/deps/win64", "/opt/deps").replace("C:/Program Files", "").replace('"cl"', '"clang++"'))
    assert presets.chosen(release=True, root=project).name == "Release"


@pytest.mark.parametrize("release, name", [(True, "release"), (False, "debug")])
def test_without_them_those_of_the_project(project, monkeypatch, release, name):
    """The same two on every system; only the folders in the container are others."""
    monkeypatch.setenv("SPECTER_DEPS_DIR", "/opt/deps")
    monkeypatch.setattr(presets, "WINDOWS", False)
    found = presets.chosen(release, project)
    assert (found.name, found.deps, found.folder) == (name, "/opt/deps", project / "build" / name)
    monkeypatch.setattr(presets, "WINDOWS", True)
    assert presets.chosen(release, project) == found

    (project / "CMakeUserPresets.json").write_text(json.dumps(OLD))
    monkeypatch.setenv("SPECTER_CONTAINER", "1")
    command_line = container.command("specter-dev:1", [], terminal=False, interactive=False)
    prefix = next(part for part in command_line if part.startswith(f"{presets.PREFIX}=")).split("=")[1]
    monkeypatch.setenv(presets.PREFIX, prefix)
    inside = presets.chosen(release, project)
    assert (inside.name, inside.folder) == (name, project / "build" / f"container-{name}"), "not the user's, which are for the computer around it"
    assert presets.of_the_container(release).folder == ROOT / "build" / f"container-{name}", "as it is seen from outside"


def test_presets_that_cannot_be_used(project):
    with pytest.raises(Problem, match="no CMake preset 'nothing'"):
        presets.preset("nothing", project)
    (project / "CMakeUserPresets.json").write_text('{"configurePresets": [{"name": "a", "inherits": "b"}, {"name": "b", "inherits": "a"}]}')
    with pytest.raises(Problem, match="'a', which 'b' inherits"):
        presets.preset("a", project)
    (project / "CMakeUserPresets.json").write_text("{")
    with pytest.raises(Problem, match="CMakeUserPresets.json cannot be read"):
        presets.preset("debug", project)


def test_the_presets_that_setup_writes(project, windows):
    values = {"DEPS_DIR": "D:/deps", "VISUAL_STUDIO_DIR": "C:/VS", "WINDOWS_SDK_VERSION": "10.0.26100.0"}
    presets.write_user_presets(values, "14.50.35717", project)
    found = presets.chosen(release=True, root=project)
    assert found.toolset == "14.50.35717" and {k: found.value(k) for k in values} == values
    assert found.value("CMAKE_CXX_COMPILER") == "cl" and found.value("CMAKE_BUILD_TYPE") == "Release"
    assert (found.name, found.folder) == ("local-release", project / "build" / "local-release"), "not `Release`: for Windows that is the folder of `release`"
    assert len((project / "CMakeUserPresets.json").read_text().splitlines()) < 20, "a person has to find the way around in it"
    assert presets.chosen(release=False, root=project).value("SPECTER_BUILD_TESTS") == "ON"


def visual_studio(folder: Path) -> Path:
    (folder / "VC" / "Auxiliary" / "Build").mkdir(parents=True)
    (folder / "VC" / "Auxiliary" / "Build" / "vcvarsall.bat").write_text("")
    (folder / "VC" / "Auxiliary" / "Build" / "Microsoft.VCToolsVersion.default.txt").write_text("14.50.35717\n")
    for version in ("14.9.1", "14.50.35717", "14.44.35207"):
        (folder / "VC" / "Tools" / "MSVC" / version).mkdir(parents=True)
    return folder


def test_the_environment_of_the_compiler(project, windows, monkeypatch):
    studio = visual_studio(project / "Visual Studio")
    presets.write_user_presets({"VISUAL_STUDIO_DIR": studio.as_posix(), "WINDOWS_SDK_VERSION": "10.0.26100.0"}, "14.50.35717", project)
    asked = []

    def run(command, **more):
        asked.append(command)
        said = "=C:=C:\\work\r\nPath=C:\\VS\\bin;C:\\Users\\Zoë\r\nINCLUDE=C:\\VS\\include\r\nEMPTY=\r\nA=b=c\r\n"
        return subprocess.CompletedProcess(command, 0, said.encode("utf-16-le"), b"")

    monkeypatch.setattr(msvc.subprocess, "run", run)
    found = msvc.environment(presets.chosen(release=True, root=project))
    assert found == {"Path": "C:\\VS\\bin;C:\\Users\\Zoë", "INCLUDE": "C:\\VS\\include", "EMPTY": "", "A": "b=c"}
    bat = str(studio / "VC" / "Auxiliary" / "Build" / "vcvarsall.bat").replace("/", "\\")
    assert asked == [f'cmd /d /u /s /c "call "{bat}" x64 10.0.26100.0 -vcvars_ver=14.50.35717 >nul 2>&1 && set"']


def test_a_terminal_that_has_the_compiler_is_taken_as_it_is(project, windows, monkeypatch):
    presets.write_user_presets({"VISUAL_STUDIO_DIR": "C:/nowhere"}, "14.50", project)
    preset = presets.chosen(release=True, root=project)
    monkeypatch.setenv("VSCMD_ARG_TGT_ARCH", "x64")
    monkeypatch.setenv("VCToolsVersion", "14.50.35717")
    assert msvc.environment(preset) == dict(os.environ)
    monkeypatch.setenv("VCToolsVersion", "14.44.35207")
    with pytest.raises(Problem, match=r"There is no Visual Studio with C\+\+ in 'C:[/\\]nowhere'"):
        msvc.environment(preset)


def test_a_compiler_that_is_not_installed_is_told(project, windows, monkeypatch):
    presets.write_user_presets({"VISUAL_STUDIO_DIR": visual_studio(project / "vs").as_posix()}, "14.99", project)
    monkeypatch.setattr(msvc.subprocess, "run", lambda command, **more: subprocess.CompletedProcess(command, 1, b"[ERROR] 14.99 not found", b""))
    with pytest.raises(Problem, match="14.99 not found") as e:
        msvc.environment(presets.chosen(release=True, root=project))
    assert e.value.steps == ("doctor",)


def test_versions_are_numbers(tmp_path):
    studio = visual_studio(tmp_path / "vs")
    assert msvc.toolsets(studio) == ["14.9.1", "14.44.35207", "14.50.35717"]
    assert msvc.default_toolset(studio) == "14.50.35717" and msvc.default_toolset(tmp_path) == ""


WRITE_FILES, NEAR = vscode.write, libraries.near


def here(monkeypatch, project):
    """dev.py works in this folder."""
    for module in (command, vscode, setting, doctor, ui):
        monkeypatch.setattr(module, "ROOT", project)
    for module in (command, setting, doctor):
        monkeypatch.setattr(module, "chosen", lambda release: presets.chosen(release, project))
    monkeypatch.setattr(command.vscode, "write", lambda: WRITE_FILES(project))
    monkeypatch.setattr(container, "problem", lambda: "Docker is not installed")


def setup(monkeypatch, project, *arguments):
    here(monkeypatch, project)
    monkeypatch.setattr(command.doctor, "report", lambda: 0)
    args = command.parser().parse_args(["setup", *arguments])
    return args.do(args)


@pytest.fixture
def studio(project, monkeypatch):
    found = visual_studio(project / "vs")
    monkeypatch.setattr(msvc, "installed", lambda: [(found, "Visual Studio Professional 2026")])
    monkeypatch.setattr(msvc, "sdks", lambda: ["10.0.22621.0", "10.0.26100.0"])
    return found


def test_setup_on_windows(project, windows, studio, monkeypatch):
    deps = make_deps(project / "deps")
    assert setup(monkeypatch, project, "--deps", str(deps)) == 0
    found = presets.chosen(release=True, root=project)
    assert found.deps == deps.as_posix() and found.value("VISUAL_STUDIO_DIR") == studio.as_posix()
    assert found.toolset == "14.50.35717" and found.value("WINDOWS_SDK_VERSION") == "10.0.26100.0"


@pytest.mark.parametrize("named", ["deps", "deps/lib", "."])
def test_the_folder_may_be_named_roughly(project, windows, studio, monkeypatch, named):
    make_deps(project / "deps")
    assert setup(monkeypatch, project, "--deps", str(project / named)) == 0
    assert presets.chosen(release=True, root=project).deps == (project / "deps").as_posix()


def test_a_folder_without_the_libraries_is_told_at_once(project, windows, studio, monkeypatch):
    with pytest.raises(Problem, match="There is no folder .*nowhere"):
        setup(monkeypatch, project, "--deps", str(project / "nowhere"))
    (make_deps(project / "deps") / "lib" / "grpc++.lib").unlink()
    with pytest.raises(Problem, match="there is no gRPC"):
        setup(monkeypatch, project, "--deps", str(project / "deps"))
    with pytest.raises(Problem, match="There is no Qt 6 in"):
        setup(monkeypatch, project, "--qt", str(project / "vs"))
    with pytest.raises(Problem, match="There is no Visual Studio"):
        setup(monkeypatch, project, "--visual-studio", str(project / "deps"))
    assert not (project / "CMakeUserPresets.json").exists()


def test_setup_changes_one_value_and_leaves_the_rest(project, windows, studio, monkeypatch, capsys):
    file = project / "CMakeUserPresets.json"
    written = json.dumps(OLD, indent=4).replace("\n", "\r\n")  # as an editor on Windows saves it
    file.write_bytes(written.encode())
    assert setup(monkeypatch, project) == 0
    assert file.read_bytes() == written.encode(), "it is the user's"
    deps = make_deps(project / "ä deps")
    assert setup(monkeypatch, project, "--deps", str(deps)) == 0
    assert file.read_bytes() == written.replace("C:/deps/win64", deps.as_posix()).encode()
    assert presets.chosen(release=True, root=project).toolset == "14.50.35717"

    # Another Visual Studio has another compiler.
    other = visual_studio(project / "other")
    (other / "VC/Auxiliary/Build/Microsoft.VCToolsVersion.default.txt").write_text("14.44.35207\n")
    assert setup(monkeypatch, project, "--visual-studio", str(other)) == 0
    found = presets.chosen(release=False, root=project)
    assert (found.deps, found.value("VISUAL_STUDIO_DIR"), found.toolset) == (deps.as_posix(), other.as_posix(), "14.44.35207")

    # A value that is not in the file has no place there.
    with pytest.raises(Problem, match="Qt6_ROOT does not stand in CMakeUserPresets.json") as e:
        setup(monkeypatch, project, "--qt", str(deps / "Qt_common"))
    assert e.value.steps == ("setup --renew",)


def test_setup_writes_the_file_anew_with_what_is_in_it(project, windows, studio, monkeypatch):
    file = project / "CMakeUserPresets.json"
    file.write_text(json.dumps(OLD))
    qt = make_qt(project / "Qt" / "6.8.2" / "msvc2022_64", "6.8.2")
    assert setup(monkeypatch, project, "--renew", "--qt", str(qt)) == 0
    found = presets.chosen(release=False, root=project)
    assert (found.deps, found.qt) == ("C:/deps/win64", qt.as_posix())
    assert (found.toolset, found.value("WINDOWS_SDK_VERSION")) == ("14.50.35717", "10.0.26100.0")
    assert found.value("SPECTER_BUILD_TESTS") == "ON", "which the old one did not have"
    assert setup(monkeypatch, project, "--renew") == 0
    assert json.loads((project / "CMakeUserPresets.json.old").read_text()) == OLD, "also after the second time"
    assert (project / "CMakeUserPresets.json.old.2").is_file()


def another_copy(project, name="copy"):
    folder = project / name
    folder.mkdir()
    (folder / "CMakePresets.json").write_text((ROOT / "CMakePresets.json").read_text())
    return folder


def test_the_next_copy_of_the_project_asks_nothing(project, windows, studio, monkeypatch):
    deps = make_deps(project / "deps")
    setup(monkeypatch, project, "--deps", str(deps))
    copy = another_copy(project)
    here(monkeypatch, copy)
    setting.ensure()
    found = presets.chosen(release=True, root=copy)
    assert (found.deps, found.value("VISUAL_STUDIO_DIR"), found.toolset) == (deps.as_posix(), studio.as_posix(), "14.50.35717")

    # What is gone is not taken, and nothing is written that could not be built with.
    deps.rename(project / "elsewhere")
    last = another_copy(project, "last")
    here(monkeypatch, last)
    with pytest.raises(Problem, match="It is not known where") as e:
        setting.ensure()
    assert e.value.steps == ("setup --deps <folder>",) and not (last / "CMakeUserPresets.json").exists()


def test_what_was_set_by_hand_is_remembered_as_well(project, windows, studio, monkeypatch):
    here(monkeypatch, project)
    deps = make_deps(project / "deps")
    presets.write_user_presets({"DEPS_DIR": deps.as_posix(), "VISUAL_STUDIO_DIR": studio.as_posix()}, "14.50.35717", project)
    setting.ensure()
    copy = another_copy(project)
    here(monkeypatch, copy)
    setting.ensure()
    assert presets.chosen(release=True, root=copy).deps == deps.as_posix()


@pytest.mark.parametrize("more", [[], ["--renew"]])
def test_other_libraries_bring_their_own_qt(project, windows, studio, monkeypatch, more):
    old, qt, new = make_deps(project / "old", qt=""), make_qt(project / "Qt" / "6.5.0" / "msvc2019_64", "6.5.0"), make_deps(project / "new")
    setup(monkeypatch, project, "--deps", str(old), "--qt", str(qt))
    assert presets.chosen(release=True, root=project).qt == qt.as_posix()
    setup(monkeypatch, project, "--deps", str(new), *more)
    found = presets.chosen(release=True, root=project)
    assert (found.deps, found.qt) == (new.as_posix(), "")


def answers(monkeypatch, *given):
    """Somebody sits at the terminal."""
    waiting = list(given)
    monkeypatch.setattr(ui, "can_ask", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": waiting.pop(0))
    return waiting


def test_the_first_build_asks_for_the_folder(project, windows, studio, monkeypatch, capsys):
    here(monkeypatch, project)
    deps = make_deps(project / "my deps", qt="")
    qt = make_qt(project / "Qt" / "6.8.2" / "msvc2022_64", "6.8.2")
    monkeypatch.setattr(libraries, "near", lambda: [deps])
    monkeypatch.setattr(libraries, "qt_of_the_installer", lambda: [])
    left = answers(monkeypatch, "7", "C:/nowhere", "1", "", str(qt))
    setting.ensure()
    found = presets.chosen(release=True, root=project)
    assert not left and (found.deps, found.qt) == (deps.as_posix(), qt.as_posix())
    said = capsys.readouterr().out
    assert "my deps   without Qt" in said and "There is no folder C:/nowhere" in said
    setting.ensure()  # now it is known


def test_a_build_fills_in_what_is_only_a_mark_in_the_file(project, windows, studio, monkeypatch):
    assert setup(monkeypatch, project) == 0  # nothing is known, and nobody to ask
    assert "SET ME" in (project / "CMakeUserPresets.json").read_text()
    with pytest.raises(Problem, match="DEPS_DIR is not set"):
        setting.ensure()
    answers(monkeypatch, str(make_deps(project / "deps")))
    setting.ensure()
    assert presets.chosen(release=True, root=project).deps == (project / "deps").as_posix()


def test_setup_on_linux_needs_nothing(project, linux, monkeypatch, capsys):
    assert setup(monkeypatch, project) == 0
    assert not (project / "CMakeUserPresets.json").exists() and "nothing to set" in capsys.readouterr().out
    deps = make_deps(project / "deps", exe="")
    assert setup(monkeypatch, project, "--deps", str(deps)) == 0
    found = presets.chosen(release=True, root=project)
    assert (found.name, found.deps, found.value("VISUAL_STUDIO_DIR")) == ("local-release", deps.as_posix(), "")

    # The file of a Windows computer is not filled with folders of this one.
    (project / "CMakeUserPresets.json").write_text(json.dumps(OLD))
    with pytest.raises(Problem, match="is for Windows"):
        setup(monkeypatch, project, "--deps", str(deps))
    assert json.loads((project / "CMakeUserPresets.json").read_text()) == OLD


def test_the_visual_studio_is_asked_for_when_there_are_several(project, windows, studio, monkeypatch):
    here(monkeypatch, project)
    second = visual_studio(project / "second")
    monkeypatch.setattr(msvc, "installed", lambda: [(studio, "Professional 2026"), (second, "Build Tools 2022")])
    answers(monkeypatch, str(make_deps(project / "deps")), "2")
    setting.ensure()
    assert presets.chosen(release=True, root=project).value("VISUAL_STUDIO_DIR") == second.as_posix()


def test_the_newest_visual_studio_comes_first(windows, monkeypatch):
    said = [{"installationPath": "C:/VS/17", "displayName": "17", "installationVersion": "17.9.2"},
            {"installationPath": "C:/VS/19", "displayName": "19 Preview", "installationVersion": "19.0.1", "isPrerelease": True},
            {"installationPath": "C:/VS/18", "displayName": "18", "installationVersion": "18.10.1"}]
    monkeypatch.setattr(msvc.subprocess, "run", lambda command, **more: subprocess.CompletedProcess(command, 0, json.dumps(said), ""))
    assert [name for _, name in msvc.installed()] == ["18", "17", "19 Preview"] and msvc.newest() == Path("C:/VS/18")
    monkeypatch.setattr(msvc.subprocess, "run", lambda command, **more: subprocess.CompletedProcess(command, 0, "", ""))
    assert msvc.newest() is None


def test_libraries_are_found_beside_the_project(tmp_path, windows):
    """As they lie on the computer this is for: work/deps/<number>/<name>/deps, and the project in work/repos/codes/specter."""
    make_deps(tmp_path / "work" / "deps" / "1234" / "win64_opt" / "deps")
    make_deps(tmp_path / "dependencies")
    root = tmp_path / "work" / "repos" / "codes" / "specter"
    root.mkdir(parents=True)
    assert NEAR(root)[:2] == [tmp_path / "work" / "deps" / "1234" / "win64_opt" / "deps", tmp_path / "dependencies"]


def test_what_is_in_a_folder_of_libraries(tmp_path, windows):
    deps = make_deps(tmp_path / "deps", inside="6.8.2/msvc2022_64")
    assert libraries.missing(str(deps)) == []
    assert any(what == "Qt 6" and more.startswith("6.8.2  (") for _, what, more in libraries.lines(str(deps)))
    (deps / "bin" / "protoc.exe").unlink()
    assert libraries.missing(str(deps)) == ["protoc"]


BROKEN = [
    "not json",
    "[]",
    json.dumps({"version": 3, "configurePresets": [{"name": "Release", "inherits": "gone"}]}),
]


@pytest.mark.parametrize("text", BROKEN)
def test_setup_repairs_a_file_that_cannot_be_used(project, windows, studio, monkeypatch, capsys, text):
    file = project / "CMakeUserPresets.json"
    file.write_text(text)
    assert setup(monkeypatch, project) == 0
    assert file.read_text() == text, "only --renew writes it anew"
    with pytest.raises(Problem) as e:
        presets.chosen(release=True, root=project)
    assert e.value.steps == ("setup --renew",)
    assert setup(monkeypatch, project, "--renew", "--deps", str(make_deps(project / "deps"))) == 0
    assert presets.chosen(release=True, root=project).deps == (project / "deps").as_posix()
    assert (project / "CMakeUserPresets.json.old").read_text() == text and "cannot be used" in capsys.readouterr().out


@pytest.mark.parametrize("on_windows", [True, False])
@pytest.mark.parametrize("text", BROKEN)
def test_doctor_goes_on_when_the_presets_cannot_be_used(project, monkeypatch, capsys, on_windows, text):
    (project / "CMakeUserPresets.json").write_text(text)
    for module in (presets, doctor):
        monkeypatch.setattr(module, "WINDOWS", on_windows)
    monkeypatch.setattr(doctor, "chosen", lambda release: presets.chosen(release, project))
    monkeypatch.setattr(doctor.container, "problem", lambda: "Docker is not installed")
    assert doctor.report() == 1
    said = capsys.readouterr().out
    assert "CMake presets" in said and "setup --renew" in said and "Docker is not installed" in said


@pytest.mark.parametrize("on_windows", [True, False])
def test_the_files_for_vs_code(project, monkeypatch, on_windows):
    monkeypatch.setattr(vscode, "WINDOWS", on_windows)
    own = project / ".vscode" / "env" / "specter.local.env"
    own.parent.mkdir(parents=True)
    own.write_text("MINE=1\n")
    written = {path.relative_to(project / ".vscode").as_posix(): path.read_text() for path, _ in vscode.write(project)}
    assert own.read_text() == "MINE=1\n" and {"settings.json", "launch.json", "tasks.json", "extensions.json"} <= set(written)
    for name, text in written.items():
        assert "@" not in text.replace("@builtin", ""), name
        if name.endswith(".json"):
            json.loads(text)
    attach = next(c for c in json.loads(written["launch.json"])["configurations"] if c["request"] == "attach")
    assert attach["type"] == ("cppvsdbg" if on_windows else "cppdbg") and ("program" in attach) != on_windows


def test_what_was_changed_in_vs_code_is_kept(project):
    folder = project / ".vscode"
    vscode.write(project)
    (folder / "settings.json").write_text('{"mine": 1}')
    assert [(path.name, kept.name) for path, kept in vscode.write(project) if kept] == [("settings.json", "settings.json.old")]
    assert (folder / "settings.json.old").read_text() == '{"mine": 1}' and "mine" not in (folder / "settings.json").read_text()
    assert not [kept for _, kept in vscode.write(project) if kept], "what was written here is no change"


def test_doctor_tells_what_is_missing_instead_of_stopping(project, windows, monkeypatch):
    for module in (msvc, server, doctor):
        monkeypatch.setattr(module, "WINDOWS", True, raising=False)
    monkeypatch.setattr(doctor, "chosen", lambda release: presets.chosen(release, project))
    monkeypatch.setattr(msvc, "sdks", lambda: ["10.0.26100.0"])
    values = {"VISUAL_STUDIO_DIR": visual_studio(project / "vs").as_posix(), "DEPS_DIR": str(project / "deps")}
    presets.write_user_presets(values, "14.99", project)
    assert (False, "Visual C++", "14.99 is not installed; there is 14.9.1, 14.44.35207, 14.50.35717") in doctor.native()
    presets.write_user_presets(values, "14.50.35717", project)
    monkeypatch.setattr(msvc.subprocess, "run", lambda command, **more: subprocess.CompletedProcess(command, 1, b"[ERROR] broken", b""))
    assert any(what == "compiler" and "[ERROR] broken" in more for ok, what, more in doctor.native() if not ok)


def test_specter_gets_its_environment_whatever_the_folder_is_called(tmp_path, project, monkeypatch):
    root = tmp_path / "with a space"
    (root / ".vscode" / "env").mkdir(parents=True)
    (root / ".vscode" / "env" / "specter.local.env").write_text("A=1\n")
    monkeypatch.setattr(command, "ROOT", root)
    monkeypatch.setattr(command, "page_is_old", lambda: False)
    asked = []
    monkeypatch.setattr(command, "uv", lambda *arguments, **environment: asked.append((arguments, environment)) or 0)
    args = command.parser().parse_args(["run", "--fake"])
    assert args.do(args) == 0
    assert asked == [(("run", "--env-file", "../.vscode/env/specter.local.env", "specter"), {"SPECTER_FAKE": "1"})]


def test_setup_in_the_container_leaves_the_presets_of_the_computer_alone(project, monkeypatch):
    monkeypatch.setattr(command, "IN_CONTAINER", True)
    monkeypatch.setenv("SPECTER_CONTAINER", "1")
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", "/specter/build/container-python")
    assert setup(monkeypatch, project) == 0
    assert not (project / "CMakeUserPresets.json").exists()
    assert json.loads((project / ".vscode" / "settings.json").read_text())["python.defaultInterpreterPath"] == "/specter/build/container-python/bin/python"


def test_vs_code_gets_the_same_in_the_container():
    text = (ROOT / ".devcontainer" / "devcontainer.json").read_text()
    inside = json.loads("\n".join(line for line in text.splitlines() if not line.strip().startswith("//")))
    assert inside["customizations"]["vscode"]["extensions"] == json.loads((vscode.TEMPLATES / "extensions.json").read_text())["recommendations"]
    assert f"type=volume,source={container.CACHE},target=/cache" in inside["mounts"]
    assert inside["containerEnv"][presets.PREFIX] == presets.OF_CONTAINER


@pytest.mark.parametrize("there, release", [(["Qt6Core.lib"], True), (["Qt6Core.lib", "Qt6Cored.lib"], False), ([], False)])
def test_where_qt_is_a_release_build_the_tests_are_too(project, windows, monkeypatch, there, release):
    folder = project / "deps" / "Qt_common" / "lib"
    folder.mkdir(parents=True)
    for name in there:
        (folder / name).write_text("")
    monkeypatch.setenv("SPECTER_DEPS_DIR", str(project / "deps"))
    here(monkeypatch, project)
    built = []

    class Cmake:
        def __init__(self, preset, sanitize):
            built.append(preset.name)
            self.folder = preset.folder

        def configure(self, tests):
            return 1

    monkeypatch.setattr(command, "Cmake", Cmake)
    for options in ([], ["--debug"]):
        args = command.parser().parse_args(["test", "server", *options])
        assert args.do(args) == 1
    assert built == ["release" if release else "debug", "debug"]


def test_a_command_that_there_is_not(monkeypatch, capsys):
    monkeypatch.setenv(ui.CALLED, "./dev")
    assert command.main(["tset"]) == 2
    said = capsys.readouterr().out
    assert "There is no command 'tset'." in said and "./dev test" in said
    assert command.main([]) == 0 and all(f"./dev {name}" in capsys.readouterr().out for name, _ in command.COMMANDS[:1])


def test_the_two_that_start_dev_py():
    """Each has the line ends that its system can read, and no sign that the old command prompt trips over."""
    on_linux, on_windows = (ROOT / "dev").read_bytes(), (ROOT / "dev.cmd").read_bytes()
    assert b"\r" not in on_linux and on_linux.startswith(b"#!/bin/sh\n")
    assert on_windows.count(b"\n") == on_windows.count(b"\r\n") > 10 and on_windows.isascii()
    attributes = [line.split() for line in (ROOT / ".gitattributes").read_text().splitlines()]
    assert ["*", "text=auto", "eol=lf"] in attributes and ["/dev.cmd", "text", "eol=crlf"] in attributes


@pytest.mark.skipif(os.name == "nt", reason="the one for Windows is dev.cmd")
def test_without_python_uv_brings_one(tmp_path):
    """`dev` takes what is there: not a Python that is too old, and uv when there is no other."""
    def start(**programs):
        folder = tmp_path / str(len(list(tmp_path.iterdir())))
        folder.mkdir()
        for name, text in programs.items():
            (folder / name).write_text(f"#!/bin/sh\n{text}\n")
            (folder / name).chmod(0o755)
        (folder / "dirname").symlink_to("/usr/bin/dirname")
        done = subprocess.run(["/bin/sh", ROOT / "dev", "build", "a b"], env={"PATH": str(folder)}, capture_output=True, text=True, check=False)
        return done.returncode, done.stdout + done.stderr

    tells = 'case "$*" in *hexversion*|*version_info*) exit {} ;; esac; echo "{}: $*"'
    dev = f"{ROOT}/dev.py build a b\n"
    assert start(python3=tells.format(0, "python3")) == (0, f"python3: {dev}")
    assert start(python3=tells.format(1, "old"), python=tells.format(0, "python")) == (0, f"python: {dev}")
    assert start(python3=tells.format(1, "old"), uv='echo "uv: $*"') == (0, f"uv: run --no-project --python 3.12 {dev}")
    code, said = start(python3=tells.format(1, "old"))
    assert code == 1 and "https://docs.astral.sh/uv/" in said


def test_every_task_is_a_command_of_dev_py():
    for task in json.loads((vscode.TEMPLATES / "tasks.json").read_text())["tasks"]:
        if task["args"][0] == "dev.py":
            command.parser().parse_args(task["args"][1:])


def test_the_container_gets_the_project_and_nothing_else(windows, monkeypatch):
    run = container.command("specter-dev:1", ["python3", "dev.py", "test"], terminal=False, interactive=False)
    mounts = [run[i + 1] for i, part in enumerate(run) if part == "--mount"]
    assert [m for m in mounts if "type=bind" in m] == [f"type=bind,source={ROOT},target=/specter"]
    assert run[-4:] == ["specter-dev:1", "python3", "dev.py", "test"] and "--user" not in run and "--tty" not in run


@pytest.mark.skipif(os.name == "nt", reason="the container gets the user's number, which Windows does not have")
def test_the_project_may_be_in_a_folder_with_a_comma(monkeypatch):
    monkeypatch.setattr(container, "ROOT", Path("/work/one, two"))
    monkeypatch.setattr(container, "WINDOWS", False)
    run = container.command("specter-dev:1", [], terminal=False, interactive=False)
    mounts = [next(csv.reader([run[i + 1]])) for i, part in enumerate(run) if part == "--mount"]  # as Docker reads them
    assert mounts[0] == ["type=bind", "source=/work/one, two", "target=/work/one, two"]


def test_where_the_server_is_built(monkeypatch):
    def where(*arguments, deps="", system=False, docker="", windows=False):
        monkeypatch.setattr(command, "IN_CONTAINER", False)
        monkeypatch.setattr(command, "WINDOWS", windows)
        monkeypatch.setattr(command, "chosen", lambda release: presets.Preset("x", Path(), {"DEPS_DIR": deps}, ""))
        monkeypatch.setattr(command, "system_has_everything", lambda qt="": system)
        monkeypatch.setattr(command.container, "problem", lambda: docker)
        return command.server_here(command.parser().parse_args(["build", *arguments]))

    assert where(deps=str(ROOT)) and where(system=True) and where(windows=True, docker="no Docker") and where("--native")
    assert not where() and not where("--container", deps=str(ROOT))
    for windows in (False, True):
        with pytest.raises(Problem, match="no folder /depz, which DEPS_DIR names"):
            where(deps="/depz", windows=windows)
    with pytest.raises(Problem, match="the container: Docker is not installed") as e:
        where(docker="Docker is not installed")
    assert "setup --deps <folder>" in e.value.steps
