import json
import os
import threading
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

import pytest

from specter.suite import (
    AppConfig,
    FileChanged,
    FileMissing,
    Results,
    RunSettings,
    Suite,
    SuiteError,
    TestResult,
    as_test_name,
    to_junit,
)


@pytest.fixture
def suite(tmp_path):
    return Suite.create(tmp_path / "shop")


def test_a_new_suite_and_its_tests(suite):
    assert suite.name == "shop" and suite.tests() == []
    assert suite.add_test("login") == "test_login"
    (suite.path / "helpers.py").write_text("")
    (suite.path / "notes.txt").write_text("")
    assert suite.files() == ["names.py", "test_login.py", "helpers.py"]
    with pytest.raises(FileExistsError):
        suite.add_test("test_login.py")
    suite.save_recording("login", "{}")
    suite.delete_test("login")
    assert sorted(p.name for p in suite.path.iterdir()) == ["helpers.py", "names.py", "notes.txt", "suite.json"]
    with pytest.raises(FileMissing):
        suite.delete_test("login")


@pytest.mark.parametrize("name", ["../x.py", "/etc/passwd", "..\\x.py", "C:\\x.py", "a/b.py", ".py", "suite.json", "x.py\n", "", "."])
def test_only_plain_names_of_the_folder(suite, name):
    with pytest.raises(SuiteError):
        suite.read(name)
    with pytest.raises(SuiteError):
        suite.write(name, "x")


def test_a_link_out_of_the_suite_is_refused(suite, tmp_path):
    (tmp_path / "secret.py").write_text("x")
    (suite.path / "link.py").symlink_to(tmp_path / "secret.py")
    with pytest.raises(SuiteError, match="outside"):
        suite.read("link.py")


def test_a_file_changed_elsewhere_is_not_overwritten(suite):
    suite.add_test("a")
    text, etag = suite.read("test_a.py")
    newer = suite.write("test_a.py", text + "# mine\n", etag)
    with pytest.raises(FileChanged, match="changed outside"):
        suite.write("test_a.py", "stale", etag)
    assert suite.write("test_a.py", "fresh\n", newer) and suite.read("test_a.py")[0] == "fresh\n"
    suite.delete_test("a")
    with pytest.raises(FileChanged, match="deleted"):
        suite.write("test_a.py", "x", newer)


def test_of_two_who_write_at_the_same_moment_one_is_told(suite):
    for _ in range(30):
        etag = suite.write("test_a.py", "x = 0\n")
        both, saved = threading.Barrier(2), []

        def write(text, etag=etag, both=both, saved=saved):
            both.wait()
            try:
                saved.append(suite.write("test_a.py", text, etag))
            except FileChanged:
                pass

        threads = [threading.Thread(target=write, args=(f"x = {n}\n",)) for n in (1, 2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(saved) == 1


def test_windows_line_ends_are_kept(suite):
    (suite.path / "names.py").write_bytes("\ufeffa = 'é'\r\n".encode())
    text, etag = suite.read("names.py")
    assert text == "a = 'é'\n"
    suite.write("names.py", text + "b = 1\n", etag)
    assert (suite.path / "names.py").read_bytes() == "a = 'é'\r\nb = 1\r\n".encode()


def test_names_of_tests():
    assert as_test_name("login") == as_test_name("test_login") == as_test_name("test_login.py") == "test_login"
    for bad in ("", "a b", "../x", "é", "test_"):
        with pytest.raises(SuiteError):
            as_test_name(bad)


def test_the_application_of_a_suite(suite):
    assert suite.app() == AppConfig() and suite.app_path() == ""
    (suite.path / "suite.json").write_text('{"mine": 1, "app": {"path": "../bin/app", "restart": "yes", "new": 2}}')
    assert suite.app() == AppConfig(path="../bin/app")  # what is not understood is its default
    assert suite.app_path() == str(suite.path.parent / "bin" / "app")
    assert suite.config_problem() == "restart of app in suite.json has to be true or false."
    (suite.path / "suite.json").write_text('{"mine": 1, "app": {"path": "a", "folder": "data", "environment": {"A": 1}}}')
    assert suite.app() == AppConfig("a", folder="data") and suite.program().folder == str(suite.path / "data")
    assert suite.config_problem() == "environment of app in suite.json has to be names with their values as texts."
    suite.set_app(AppConfig(path="/x", restart=False))
    assert suite.app().restart is False and '"mine": 1' in (suite.path / "suite.json").read_text()
    (suite.path / "suite.json").write_text("[broken")
    assert suite.app() == AppConfig()


def test_results_are_kept_and_found_again(suite):
    results = Results(suite)
    now = datetime(2026, 12, 19, 10, 0, 0)
    run = results.new_run(now, "app")
    second = results.new_run(now)
    assert (run.id, second.id) == ("2026-12-19T10-00-00", "2026-12-19T10-00-00-2")
    run.tests = [TestResult("test_a", "passed"), TestResult("test_b", "failed")]
    image = results.save_image(run, "test_b", b"png")
    results.save(run)
    assert results.load(run.id) == run and results.image(run.id, image).read_bytes() == b"png"
    assert results.summaries()[0]["outcome"] == "failed" and results.summaries()[0]["counts"]["passed"] == 1
    for bad in ("..", "../shop", "2026-12-19T10-00-00/../x"):
        with pytest.raises(FileMissing):
            results.load(bad)
    with pytest.raises(FileMissing):
        results.image(run.id, "../../names.py")


def test_only_the_newest_runs_are_kept(suite):
    suite.set_settings(RunSettings(keep_runs=3))
    results = Results(suite)
    for second in range(5):
        run = results.new_run(datetime(2026, 1, 1, 0, 0, second))
        run.state = "finished"
        results.save(run)
    assert results.ids() == ["2026-01-01T00-00-04", "2026-01-01T00-00-03", "2026-01-01T00-00-02"]
    suite.set_settings(RunSettings(keep_runs=0))  # all of them
    results.new_run(datetime(2026, 1, 1, 0, 0, 9))
    assert len(results.ids()) == 4


def test_a_run_is_not_deleted_while_it_may_still_go_on(suite):
    import json
    import platform
    suite.set_settings(RunSettings(keep_runs=1))
    results = Results(suite)
    elsewhere = results.new_run(datetime.now() - timedelta(minutes=5))
    results.save(elsewhere)
    file = results.folder / elsewhere.id / "summary.json"
    data = json.loads(file.read_text())
    assert data["process"]["computer"] == platform.node()
    file.write_text(json.dumps({**data, "process": {"computer": "another", "pid": 1, "created": 5}}))
    begun = results.new_run(datetime.now() - timedelta(minutes=4))  # its first file is not there yet
    old = results.new_run(datetime(2025, 1, 1))  # the clock was put back
    assert set(results.ids()) == {elsewhere.id, begun.id, old.id} and results.load(elsewhere.id).state == "running"
    file.write_text(json.dumps({**data, "started": 5, "process": {"computer": "another", "pid": 1, "created": 5}}))
    assert results.load(elsewhere.id).state == "interrupted"


def test_the_tenth_run_of_a_second_is_the_newest(suite):
    results = Results(suite)
    runs = [results.new_run(datetime(2026, 1, 1)).id for _ in range(11)]
    assert results.ids() == runs[::-1] and runs[-1].endswith("-11")


def test_junit_is_well_formed_whatever_the_messages_say(suite):
    run = Results(suite).new_run(datetime(2026, 1, 1))
    entry = {"kind": "fail", "text": "a \x00 < b", "detail": "\x1b[31m&", "file": "/x/test_b.py", "line": 3}
    run.tests = [TestResult("test_a", "passed", entries=[{"kind": "output", "text": "\x07hi", "detail": "stdout"}]),
                 TestResult("test_b", "failed", "1 check \x01failed", entries=[entry]),
                 TestResult("test_c", "error", "boom"), TestResult("test_d", "stopped")]
    root = ET.fromstring(to_junit(run))
    found = root.find("testsuite")
    assert [found.get(k) for k in ("tests", "failures", "errors", "skipped")] == ["4", "1", "1", "1"]
    assert "(test_b.py:3)" in found.findall("testcase")[1].find("failure").text
    assert run.outcome == "error"


def test_settings_with_a_byte_order_mark_are_read_and_broken_ones_kept(suite):
    file = suite.path / "suite.json"
    file.write_text('{"app": {"path": "a/b"}, "mine": 1}', encoding="utf-8-sig")
    assert suite.app().path == "a/b" and suite.config_problem() == ""
    suite.set_app(AppConfig("c"))
    assert json.loads(file.read_text())["mine"] == 1
    file.write_text('{"app": {"path": "a/b"},}')
    assert suite.app() == AppConfig() and "not valid JSON" in suite.config_problem()
    with pytest.raises(SuiteError, match="suite.json is not valid JSON"):
        suite.set_app(AppConfig("c"))
    assert file.read_text() == '{"app": {"path": "a/b"},}'


def test_a_file_that_only_looks_like_a_test_is_told(suite):
    suite.add_test("login")
    assert suite.config_problem() == ""
    (suite.path / "test_my-login.py").write_text("")
    assert suite.tests() == ["test_login"] and suite.config_problem().startswith("test_my-login.py is not run: ")


def test_a_file_that_is_open_elsewhere_is_replaced_a_little_later(suite, monkeypatch):
    real, tries = os.replace, []

    def busy(source, target):
        tries.append(1)
        if len(tries) < 4:
            raise PermissionError(13, "in use")
        real(source, target)

    monkeypatch.setattr(os, "replace", busy)
    suite.write("helper.py", "x = 1\n")
    assert suite.read("helper.py")[0] == "x = 1\n" and len(tries) == 4
    monkeypatch.setattr("specter.suite.suite._REPLACE_WAIT_S", 0)
    monkeypatch.setattr(os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError(13, "in use")))
    with pytest.raises(SuiteError, match="cannot be written"):
        suite.write("helper.py", "x = 2\n")
    assert [p.name for p in suite.path.iterdir() if p.suffix == ".tmp"] == []


def test_a_test_is_copied_and_renamed_with_its_recording(suite):
    suite.add_test("login", "x = 1\n")
    suite.save_recording("login", "{}")
    assert suite.copy_test("login", "again") == "test_again" and suite.recording_file("again").read_text() == "{}"
    assert suite.rename_test("again", "test_other") == "test_other"
    assert suite.tests() == ["test_login", "test_other"]
    assert suite.recording_file("other").is_file() and not suite.recording_file("again").exists()
    for change in (suite.copy_test, suite.rename_test):
        with pytest.raises(FileExistsError):
            change("login", "other")
        with pytest.raises(SuiteError):
            change("gone", "new")
        with pytest.raises(SuiteError):
            change("login", "../x")
    assert suite.read("test_other.py")[0] == "x = 1\n"


def test_what_is_not_run_is_told(suite):
    (suite.path / "sub").mkdir()
    for name in ("sub/test_a.py", "sub/test_b.py", "login_test.py"):
        (suite.path / name).write_text("")
    (suite.path / "results" / "x").mkdir(parents=True)
    (suite.path / "suite.json").write_text('{"retry": 2, "note": "mine", "app": {"path": "x", "args": ["--demo"], "restart": "false"}}')
    said = suite.config_problem()
    for part in ("sub/test_a.py and 1 more: tests in a folder", "login_test.py is not run: the file name of a test begins with test_",
                 "retry in suite.json means nothing. Is retries meant?", "args of app", "restart of app"):
        assert part in said
    assert "note" not in said


def test_tags_and_skips_that_only_running_tells(suite):
    suite.write("test_a.py", "import sys\nTAGS = ['a', 'a', 'b']\nTAGS += ['slow']\nif sys.platform != 'win32':\n    SKIP = 'only there'\n"
                             "def main(m):\n    SKIP = 'mine'\n")
    info = suite.info("test_a")
    assert info.tags == ["a", "b"] and info.skip is None and len(info.problems) == 2
    assert "TAGS does not count here" in info.problems[0] and 'm.skip("why")' in info.problems[1]
