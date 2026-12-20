from __future__ import annotations

import os
import socket
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import psutil
import pytest
from app_helpers import NAMES, write_test

from specter.client import choose_port
from specter.suite import AppConfig, Suite
from specter_fake.testing import wait_for


def specter(*args: str, home: Path, fake: bool = True, timeout: float = 50) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "SPECTER_HOME": str(home), "SPECTER_FAKE": "1" if fake else ""}
    return subprocess.run([sys.executable, "-m", "specter_app", *args], env=env, capture_output=True, text=True, timeout=timeout)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    suite = Suite.create(tmp_path / "suite")
    suite.write("names.py", NAMES)
    suite.set_app(AppConfig(sys.executable, "-m specter_fake"))
    write_test(suite.path, "test_good", "m.setText(names.nameEdit, 'a')", "m.checkProperty(names.nameEdit, 'text', 'a')")
    write_test(suite.path, "test_wrong", "m.checkProperty(names.statusLabel, 'text', 'no', timeout=0.2)")
    return suite.path


def test_run_a_suite(folder: Path, tmp_path: Path) -> None:
    done = specter("run", str(folder), "--junit", str(tmp_path / "out.xml"), home=tmp_path)
    assert done.returncode == 1, done.stderr
    assert "PASSED   test_good" in done.stdout and "FAILED   test_wrong" in done.stdout and "(test_wrong.py:7)" in done.stdout
    suite = ET.parse(tmp_path / "out.xml").getroot()[0]
    assert suite.get("tests") == "2" and suite.get("failures") == "1"
    assert specter("run", str(folder), "--test", "good", home=tmp_path).returncode == 0


def test_run_against_an_application_that_runs_already(folder: Path, tmp_path: Path) -> None:
    port = choose_port("127.0.0.1", 0)
    app = subprocess.Popen([sys.executable, "-m", "specter_fake", "--port", str(port)])
    try:
        done = specter("run", str(folder), "--port", str(port), "--test", "test_good", home=tmp_path, fake=False)
        assert done.returncode == 0, done.stdout + done.stderr
    finally:
        app.kill()
        app.wait()


def test_what_cannot_be_run(folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    missing = specter("run", str(tmp_path / "nothing"), home=tmp_path)
    assert missing.returncode == 2 and "There is no folder" in missing.stderr
    unknown = specter("run", str(folder), "--test", "nobody", home=tmp_path)
    assert unknown.returncode == 2 and "test_nobody is not in the suite" in unknown.stderr
    monkeypatch.setenv("SPECTER_VIEWER_SERVER_DLL", str(tmp_path / "none.so"))  # or the one that was built here is taken
    no_library = specter("run", str(folder), home=tmp_path, fake=False)
    assert no_library.returncode == 2 and "library was not found" in no_library.stderr


def test_a_suite_is_checked_without_running_it(folder: Path, tmp_path: Path) -> None:
    clean = specter("check", str(folder), home=tmp_path)
    assert clean.returncode == 0 and clean.stdout == "3 files, no problems\n", clean.stdout + clean.stderr
    (folder / "test_bad.py").write_text("import names\n\ndef main(m):\n    m.clik(names.nameEdit)\n    m.click(names.nobody)\n")
    (folder / "test_none.py").write_text("def main(m:\n")
    (folder / "suite.json").write_text('{"timeuot": 5}')
    found = specter("check", str(folder), home=tmp_path)
    assert found.returncode == 1 and f"{folder / 'test_bad.py'}:4:7: " in found.stdout and "clik" in found.stdout
    assert "test_bad.py:5:" in found.stdout and "test_none.py:1:" in found.stdout and "timeuot" in found.stdout
    assert found.stdout.endswith("5 files, 4 problems\n")
    assert specter("check", str(tmp_path / "nothing"), home=tmp_path).returncode == 2


def test_the_tests_are_listed(folder: Path, tmp_path: Path) -> None:
    (folder / "test_fast.py").write_text("TAGS = ['smoke']\ndef main(m):\n    m.verify(True)\n")
    assert specter("run", str(folder), "--list", home=tmp_path).stdout.split() == ["test_fast", "test_good", "test_wrong"]
    assert specter("run", str(folder), "--list", "--tag", "~smoke", home=tmp_path).stdout.split() == ["test_good", "test_wrong"]
    assert specter("run", str(folder), "--list", "--test", "nobody", home=tmp_path).returncode == 2
    assert not (folder / "results").exists()


def test_version(tmp_path: Path) -> None:
    assert specter("--version", home=tmp_path).stdout.startswith("Specter ")


def test_a_console_without_every_character_and_a_test_that_exits(folder: Path, tmp_path: Path) -> None:
    write_test(folder, "test_sign", "m.checkProperty(names.statusLabel, 'text', '\u2713 \U0001f600', timeout=0)")
    write_test(folder, "test_leaves", "import os; os._exit(3)")
    env = {**os.environ, "SPECTER_HOME": str(tmp_path), "SPECTER_FAKE": "1", "PYTHONIOENCODING": "cp1252"}
    done = subprocess.run([sys.executable, "-m", "specter_app", "run", str(folder), "--test", "sign", "--test", "leaves"],
                          env=env, capture_output=True, timeout=50)
    said = done.stdout.decode("cp1252")
    assert done.returncode == 1 and b"Traceback" not in done.stderr, done.stderr
    assert "is not '? ?'" in said and "ended unexpectedly (exit code 3)" in said


def test_tags_skipped_tests_notes_and_reports(folder: Path, tmp_path: Path) -> None:
    write = {"test_fast": "TAGS = ['smoke']\ndef main(m):\n    m.log('x')\n",
             "test_slow": "TAGS = ['smoke', 'slow']\ndef main(m):\n    m.verify(False)\n",
             "test_later": "TAGS = ['smoke']\nSKIP = 'needs a printer'\ndef main(m):\n    m.verify(False)\n"}
    for name, text in write.items():
        (folder / f"{name}.py").write_text(text)
    html, xml = tmp_path / "out.html", tmp_path / "out.xml"
    done = specter("run", str(folder), "--tag", "smoke", "--tag", "~slow", "--html", str(html), "--junit", str(xml), home=tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "2 tests with" in done.stdout and "SKIPPED  test_later  (needs a printer)" in done.stdout
    assert "note: Nothing was checked" in done.stdout and "1 passed, 1 skipped." in done.stdout
    assert "test_fast" in html.read_text(encoding="utf-8") and ET.parse(xml).getroot()[0].get("skipped") == "1"
    strict = specter("run", str(folder), "--test", "fast", "--strict", home=tmp_path)
    assert strict.returncode == 1 and "Nothing was checked." in strict.stdout
    nothing = specter("run", str(folder), "--tag", "nobody", home=tmp_path)
    assert nothing.returncode == 2 and "No test has the tag nobody" in nothing.stderr


def test_a_time_limit_another_attempt_and_a_trace(folder: Path, tmp_path: Path) -> None:
    write_test(folder, "test_hangs", "m.setText(names.nameEdit, 'a')", "m.wait(60)")
    done = specter("run", str(folder), "--test", "hangs", "--timeout", "1", "--retry", "1", "--trace", home=tmp_path)
    assert done.returncode == 1 and "Attempt 2 of 2" in done.stdout
    assert done.stdout.count("ERROR: The test took longer than 1 second, its time limit.") == 2
    run = next((folder / "results").iterdir())
    assert len(list(run.glob("test_hangs-*.png"))) == 4  # for each attempt the step and the error


@pytest.mark.parametrize(("option", "value", "said"), [
    ("--timeout", "-1", "-1 is not a number of seconds"), ("--timeout", "soon", "soon is not"), ("--retry", "x", "x is not a whole number"),
    ("--port", "0", "0 is not a port"), ("--port", "70000", "70000 is not a port"), ("--start-timeout", "x", "x is not a number of seconds")])
def test_options_that_make_no_sense(folder: Path, tmp_path: Path, option: str, value: str, said: str) -> None:
    done = specter("run", str(folder), f"{option}={value}", home=tmp_path)
    assert done.returncode == 2 and said in done.stderr


def test_reports_are_tried_before_the_tests_run(folder: Path, tmp_path: Path) -> None:
    (tmp_path / "x.html").mkdir()
    done = specter("run", str(folder), "--test", "good", "--html", str(tmp_path / "x.html"), home=tmp_path)
    assert done.returncode == 2 and "x.html cannot be written" in done.stderr and not (folder / "results").exists()
    done = specter("run", str(folder), "--test", "good", "--test", "test_good", "--junit", str(tmp_path / "new" / "x.xml"), home=tmp_path)
    assert done.returncode == 0 and ": 1 test with" in done.stdout and (tmp_path / "new" / "x.xml").is_file()


def test_whoever_reads_the_output_may_go(folder: Path, tmp_path: Path) -> None:
    env = {**os.environ, "SPECTER_HOME": str(tmp_path), "SPECTER_FAKE": "1"}
    process = subprocess.Popen([sys.executable, "-m", "specter_app", "run", str(folder), "--test", "good", "--junit", str(tmp_path / "x.xml")],
                               env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert process.stdout is not None and process.stderr is not None
    assert "1 test with" in process.stdout.readline()
    process.stdout.close()
    said = process.stderr.read()
    process.stderr.close()
    assert process.wait(30) == 0 and said == "" and (tmp_path / "x.xml").is_file()


@pytest.mark.skipif(os.name == "nt", reason="a killed process takes them with it there")
def test_nothing_is_left_when_specter_is_killed(folder: Path, tmp_path: Path) -> None:
    write_test(folder, "test_waits", "import os", "from pathlib import Path", "other = m.startApplication()",
               f"Path({str(tmp_path / 'pids')!r}).write_text(f'{{m._client.info().pid}} {{other._client.info().pid}} {{os.getpid()}}')",
               "m.wait(60)")
    env = {**os.environ, "SPECTER_HOME": str(tmp_path), "SPECTER_FAKE": "1"}
    process = subprocess.Popen([sys.executable, "-m", "specter_app", "run", str(folder), "--test", "waits"], env=env,
                               stdout=subprocess.DEVNULL)
    try:
        wait_for(lambda: (tmp_path / "pids").exists() and len((tmp_path / "pids").read_text().split()) == 3)
    finally:
        process.kill()
        process.wait()
    for pid in map(int, (tmp_path / "pids").read_text().split()):
        wait_for(lambda pid=pid: not psutil.pid_exists(pid))  # type: ignore[misc]


def test_the_token_of_a_server_reaches_the_scripts(folder: Path, tmp_path: Path) -> None:
    port = choose_port("127.0.0.1", 0)
    app = subprocess.Popen([sys.executable, "-m", "specter_fake", "--port", str(port)], env={**os.environ, "SPECTER_SERVER_TOKEN": "secret"})
    try:
        done = specter("run", str(folder), "--port", str(port), "--test", "good", home=tmp_path, fake=False)
        assert done.returncode == 0, done.stdout + done.stderr
    finally:
        app.kill()
        app.wait()


def test_nobody_is_there(folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import functools

    import specter.client
    from specter_app import cli

    monkeypatch.setattr(specter.client, "reach", functools.partial(specter.client.reach, timeout=0.3))
    with pytest.raises(SystemExit) as end:
        cli.main(["run", str(folder), "--port", str(choose_port("127.0.0.1", 0))])
    assert end.value.code == 2 and "No Specter server answered at 127.0.0.1" in capsys.readouterr().err
    assert not (folder / "results").exists()


def test_the_help_says_what_the_exit_codes_mean(tmp_path: Path) -> None:
    said = specter("run", "--help", home=tmp_path).stdout
    assert "exit code:" in said and "--update-pictures" in said and "examples:" in said


def address(app: subprocess.Popen[str]) -> str:
    assert app.stdout is not None
    return app.stdout.readline().strip()


@contextmanager
def serving(*args: str, home: Path) -> Iterator[subprocess.Popen[str]]:
    env = {**os.environ, "SPECTER_HOME": str(home), "SPECTER_FAKE": ""}
    app = subprocess.Popen([sys.executable, "-m", "specter_app", "--serve-only", *args], env=env, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        yield app
    finally:
        app.terminate()
        app.communicate(timeout=20)


def test_the_folder_of_a_suite_opens_it(folder: Path, tmp_path: Path) -> None:
    home = tmp_path / "home"
    with serving(str(folder), home=home) as app:
        with httpx.Client() as browser:
            assert browser.get(url := address(app)).status_code == 200
            assert "nameEdit" in browser.get(f"{url.partition('/?')[0]}/api/suite/files/test_good.py").json()["text"]


@pytest.mark.parametrize("arguments, message", [
    (["FOLDER", "FOLDER"], "one folder can be opened"),
    (["FOLDER/nothing"], "there is no folder and no command"),
    (["rnu", "FOLDER"], "there is no folder and no command rnu"),
    (["--serve-only", "--port", "99999"], "99999 is not a port"),
    (["--serve-only", "--port", "USED"], "cannot be used"),
    (["--port", "5000", "FOLDER"], "--port only works with --serve-only"),
    ([], "no screen to show the window on"),
])
def test_what_cannot_be_opened_is_told(folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                       arguments: list[str], message: str) -> None:
    if not arguments and not sys.platform.startswith("linux"):
        pytest.skip("only Linux can be without a screen")
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    with socket.socket() as used:
        used.bind(("127.0.0.1", 0))
        used.listen()
        for word, value in (("FOLDER", str(folder)), ("USED", str(used.getsockname()[1]))):
            arguments = [a.replace(word, value) for a in arguments]
        done = specter(*arguments, home=tmp_path / "home", fake=False)
    assert done.returncode == 2 and message in done.stderr and "Traceback" not in done.stderr, done.stderr


def test_every_specter_has_a_log_of_its_own(tmp_path: Path) -> None:
    home = tmp_path / "home"
    with serving(home=home) as one, serving(home=home) as two:
        assert address(one) and address(two)
        for name in ("app.log", "app-2.log"):
            assert (home / name).read_text(encoding="utf-8").count("started") == 1
    with serving(home=home) as three:
        assert address(three)
    assert (home / "app.log").read_text(encoding="utf-8").count("started") == 2 and not (home / "app-3.log").exists()
