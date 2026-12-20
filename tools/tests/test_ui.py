"""What dev.py shows, and what it reads out of the output of CMake, Ninja and the tests."""
import io
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from devtools import read, ui  # noqa: E402


class Terminal(io.TextIOWrapper):
    def __init__(self, encoding="utf-8", tty=True):
        super().__init__(io.BytesIO(), encoding=encoding, write_through=True)
        self._tty = tty

    def isatty(self):
        return self._tty

    def said(self):
        return self.buffer.getvalue().decode(self.encoding)

    def standing(self):
        """The lines that are there in the end: "\\r" and the sign after it take away what stood in the line."""
        return [ui.plain(line.rsplit("\x1b[2K", 1)[-1]).rstrip() for line in self.said().split("\n")]


@pytest.fixture
def show(monkeypatch, tmp_path):
    """Shows on a terminal, or where else is asked for."""
    def on(stream=None, windows=False, **environment):
        stream = stream or Terminal()
        screen = ui.Screen(stream, {"TERM": "xterm", **environment}, windows)
        monkeypatch.setattr(ui, "screen", screen)
        monkeypatch.setattr(ui, "paint", screen.paint)
        return stream

    monkeypatch.setattr(ui, "LOGS", tmp_path / "logs")
    monkeypatch.setattr(ui, "ROOT", tmp_path)
    for name in (ui.NESTED, ui.CALLED, ui.VERBOSE, "CI"):
        monkeypatch.delenv(name, raising=False)
    return on


def python(code):
    return [sys.executable, "-c", code]


def test_signs_that_the_output_has(monkeypatch):
    monkeypatch.setattr(ui, "_escapes_on_windows", lambda: True)

    def look(stream, windows=False, **environment):
        return ui.Screen(stream, environment, windows).look_name

    assert look(Terminal()) == "modern" and look(Terminal(tty=False)) == "modern"
    assert look(Terminal("cp1252", tty=False), windows=True) == "ascii", "a pipe on Windows"
    assert look(Terminal(), windows=True) == "classic", "the old console: its fonts have few signs"
    assert look(Terminal(), windows=True, WT_SESSION="1") == "modern"
    assert look(Terminal("ascii"), SPECTER_DEV_LOOK="classic") == "classic", "as whoever started this process says"


def test_colors_only_where_they_are_seen(monkeypatch):
    def color(stream, **environment):
        return ui.Screen(stream, environment, windows=False).color

    assert color(Terminal()) and color(Terminal(tty=False), FORCE_COLOR="1")
    assert not color(Terminal(tty=False)) and not color(Terminal(), NO_COLOR="1") and not color(Terminal(), TERM="dumb")
    monkeypatch.setattr(ui, "_escapes_on_windows", lambda: False)
    old = ui.Screen(Terminal(), {}, windows=True)
    assert not old.color and not old.live, "a Windows that does not know them"


def test_a_step_is_one_line_in_a_terminal_and_all_of_it_is_in_the_log(show, tmp_path):
    screen = show()
    assert ui.run("Do it", python("print('one'); print('zwei ä')")) == 0
    assert len(lines := [line for line in screen.standing() if line]) == 1 and lines[0].startswith("  ✓ Do it")
    assert (tmp_path / "logs" / "do-it.log").read_text(encoding="utf-8") == "one\nzwei ä\n"


def test_a_step_that_fails_says_why(show):
    screen = show()
    assert ui.run("Do it", python("print('this is why'); raise SystemExit(3)")) == 3
    said = "\n".join(screen.standing())
    assert "✗ Do it" in said and "this is why" in said and os.path.join("logs", "do-it.log") in said


@pytest.mark.parametrize("stream, environment", [(Terminal(tty=False), {}), (Terminal(), {"SPECTER_DEV_VERBOSE": "1"})])
def test_everything_is_passed_on_in_a_pipe_and_when_asked_for(show, stream, environment):
    show(stream, **environment)
    ui.run("Do it", python("print('one'); print('two')"))
    lines = stream.standing()
    assert lines[:3] == ["==== Do it", "one", "two"] and lines[3].startswith("  ✓ Do it")


def test_a_program_that_is_not_there(show):
    screen = show()
    assert ui.run("Do it", ["no-such-program"]) == 127
    assert "no-such-program is not installed" in screen.said()


def test_several_at_a_time(show, tmp_path):
    screen = show()
    steps = [("good", python("print('quiet')"), tmp_path, None), ("bad", python("print('loud'); raise SystemExit(1)"), tmp_path, None)]
    assert sorted(ui.together(steps)) == [("bad", 1), ("good", 0)]
    said = "\n".join(screen.standing())
    assert "✓ good" in said and "✗ bad" in said and "loud" in said and "quiet" not in said


def test_letters_the_output_does_not_have(show):
    stream = show(Terminal("cp1252", tty=False))
    ui.say("C:/Łódź")
    assert stream.said() == "C:/?ód?\n"


def test_a_line_is_cut_where_the_terminal_ends(show):
    show()
    assert ui.cut("\x1b[36mabc\x1b[0mdef", 6) == "\x1b[36mabc\x1b[0mdef"
    assert ui.plain(ui.cut("\x1b[36mabc\x1b[0mdefg", 6)) == "abcde…"


def test_what_a_program_writes_is_read(show):
    assert ui.decoded("für\r\n".encode()) == "für" and ui.decoded(b"10%\r20%\r30%\n") == "30%"
    assert ui.decoded(b"f\xfcr\n").startswith("f"), "not UTF-8"


def test_choosing(show, monkeypatch):
    screen = show()

    def choose(*typed, **more):
        waiting = list(typed)
        monkeypatch.setattr("builtins.input", lambda prompt="": waiting.pop(0))
        chosen = ui.choose("Which?", [("a", "the first"), ("b", "")], **more)
        assert not waiting
        return chosen

    assert choose("") == "a" and choose("2") == "b" and choose("3", "x", "1") == "a"
    assert choose('"c:/with space"', other="or a folder") == "c:/with space", "as it is copied from the Explorer"
    assert choose("no", "yes", other="or a folder", check=lambda given: "" if given == "yes" else "That is wrong.") == "yes"
    assert "That is wrong." in screen.said()


def test_the_command_as_it_was_called(monkeypatch):
    monkeypatch.setenv(ui.CALLED, "./dev")
    assert ui.called("build") == "./dev build"
    monkeypatch.delenv(ui.CALLED)
    assert re.fullmatch(r"python3? dev\.py build", ui.called("build"))


# -------------------------------------------------------------------------------------------------------------------- reading
def after(reader, text, code=0):
    for line in text.strip("\n").splitlines():
        reader.read(line)
    reader.ended(code)
    return reader


def test_reading_cmake():
    cmake = after(read.Cmake(), """
-- The CXX compiler identification is MSVC 19.50.35717.0
CMake Warning at cmake/SpecterDependencies.cmake:180 (message):
  This Qt has no Debug build, so the applications built with it are
  Release ones.

  Build with the preset for Release.
Call Stack (most recent call first):
  CMakeLists.txt:49 (include)


-- Configuring done
CMake Warning:
  Manually-specified variables were not used by the project:

    SOMETHING
""")
    assert cmake.notes() == ["This Qt has no Debug build, so the applications built with it are Release ones. Build with the preset for Release.",
                             "Manually-specified variables were not used by the project: SOMETHING"]
    cmake = after(read.Cmake(), """
-- Looking
CMake Error at CMakeLists.txt:5 (message):
  DEPS_DIR is 'C:/x', and there is no such folder.

-- Configuring incomplete, errors occurred!
""", 1)
    assert cmake.failure() == ["CMake Error at CMakeLists.txt:5 (message):", "  DEPS_DIR is 'C:/x', and there is no such folder."]


NINJA = """
[1/4] Generating the C++ code of specter.proto
[2/4] Building CXX object server/CMakeFiles/specter.dir/input/mouse.cpp.o
\x1b[01m\x1b[K../../server/input/mouse.cpp:7:5:\x1b[m\x1b[K \x1b[35mwarning: \x1b[0munused variable 'x' [-Wunused-variable]
[3/4] Building CXX object server/CMakeFiles/specter.dir/input/keys.cpp.o
FAILED: [code=1] server/CMakeFiles/specter.dir/input/keys.cpp.o
/usr/bin/c++ -I/very -I/long -c keys.cpp
../../server/input/keys.cpp:3:1: error: 'foo' was not declared in this scope
    3 | foo();
      | ^~~
[4/4] Building CXX object server/CMakeFiles/specter.dir/gui.cpp.o
ninja: build stopped: subcommand failed.
"""


def test_reading_ninja():
    ninja = read.Ninja()
    for line in NINJA.strip("\n").splitlines()[:2]:
        ninja.read(line)
    assert (ninja.done, ninja.total, ninja.now) == (2, 4, "mouse.cpp")
    ninja = after(read.Ninja(), NINJA, 1)
    assert ninja.detail() == "4 steps, 1 warning" and ninja.notes() == ["server/input/mouse.cpp:7:5: warning: unused variable 'x' [-Wunused-variable]"]
    assert ninja.failure() == ["server/input/keys.cpp:3:1: error: 'foo' was not declared in this scope", "    3 | foo();", "      | ^~~"]
    assert after(read.Ninja(), "ninja: no work to do.").detail() == "nothing to do"


def test_reading_visual_cpp():
    """Its linker says what is wrong, and not what to do."""
    ninja = after(read.Ninja(), r"""
[7/9] Building CXX object server\CMakeFiles\specter.dir\input\mouse.cpp.obj
C:\specter\server\input\mouse.cpp(7): warning C4189: 'x': local variable is initialized but not referenced
[8/9] Linking CXX shared library output\Release\bin\specter.dll
FAILED: output/Release/bin/specter.dll output/Release/lib/specter.lib
cmd.exe /C "cd . && link.exe /nologo @CMakeFiles\specter.rsp"
LINK : fatal error LNK1104: cannot open file 'output\Release\bin\specter.dll'
ninja: build stopped: subcommand failed.
""", 1)
    assert ninja.now == "linking specter.dll" and len(ninja.warnings) == 1
    assert ninja.failure() == [r"LINK : fatal error LNK1104: cannot open file 'output\Release\bin\specter.dll'"]
    assert "Close that application" in ninja.advice()
    other = after(read.Ninja(), "grpc.lib(x.obj) : error LNK2038: mismatch detected for 'RuntimeLibrary': value 'MT_StaticRelease'", 1)
    assert "--release" in other.advice() and not after(read.Ninja(), NINJA, 1).advice()


CTEST = """
Test project /build
      Start  1: specter_log_tests
      Start  2: specter_input_tests
 1/3 Test  #1: specter_log_tests ................   Passed    0.05 sec
 2/3 Test  #2: specter_input_tests ..............***Failed    1.20 sec
********* Start testing of InputTests *********
Config: Using QtTest library 6.8.2
PASS   : InputTests::initTestCase()
FAIL!  : InputTests::click() Compared values are not the same
   Actual   (x): 1
   Expected (y): 2
   Loc: [../../server/tests/input/input_tests.cpp(12)]
 3/3 Test  #3: specter_record_drag_tests ........***Skipped   0.01 sec

67% tests passed, 1 tests failed out of 3
"""


def test_reading_ctest():
    ctest = after(read.Ctest(), CTEST, 8)
    assert ctest.detail() == "1 of 3 passed, 1 skipped" and ctest.failed == ["specter_input_tests"]
    assert ctest.failure()[0].startswith(" 2/3 Test  #2") and ctest.failure()[1].startswith("FAIL!  : InputTests::click()")
    assert ctest.failure()[-1] == "   Loc: [server/tests/input/input_tests.cpp(12)]" and len(ctest.failure()) == 5


def test_reading_pytest_also_through_ctest():
    text = """
1: ...........F                                    [ 50%]
1: ............                                    [100%]
1: =================================== FAILURES ===================================
1: ______ test_a ______
1: E       assert 1 == 2
1: =========================== short test summary info ============================
1: FAILED test_shop.py::test_a - assert 1 == 2
1: 1 failed, 23 passed in 12.31s
1/1 Test #21: specter_application_tests ........***Failed   13.10 sec
"""
    tests = after(read.Pytest(), text, 8)
    assert (tests.done, tests.total, tests.detail()) == (100, 100, "1 failed, 23 passed")
    assert tests.failure()[1:3] == ["______ test_a ______", "E       assert 1 == 2"] and tests.failure()[-1] == "1 failed, 23 passed in 12.31s"


def test_a_name_that_no_case_has():
    tests = after(read.Pytest(), """
Checking test dependency graph end
22: Test command: /usr/bin/uv
22: ============================= test session starts ==============================
22: collecting ... collected 153 items / 153 deselected / 0 selected
22: ============================ 153 deselected in 0.44s ============================
1/1 Test #22: specter_application_tests ........***Failed    0.90 sec
""", 8)
    assert tests.advice() == "No case has such a name." and tests.failure()[0].startswith("collecting ...") and len(tests.failure()) == 2


def test_reading_docker():
    docker = after(read.Docker(), "#9 [deps 5/5] RUN cmake --build /build\n#9 12.3 [123/2100] Building CXX object third_party/absl/a.cc.o")
    assert (docker.done, docker.total, docker.now) == (123, 2100, "a.cc")


def test_reading_the_tests_of_the_page():
    vitest = after(read.Page(), " RUN  v5.1.2 /web\n\n Test Files  1 failed | 45 passed (46)\n      Tests  2 failed | 449 passed (451)\n   Duration  9.1s")
    assert vitest.detail() == "2 failed, 449 passed"
    playwright = after(read.Page(), "Running 53 tests using 1 worker\n\n  ✓   1 e2e/window.spec.ts:279:1 › the object map (944ms)\n"
                       "  ✓   2 e2e/window.spec.ts:303:1 › without a mouse (3.2s)\n\n  53 passed (2.6m)")
    assert (playwright.done, playwright.total, playwright.detail()) == (2, 53, "53 passed")
