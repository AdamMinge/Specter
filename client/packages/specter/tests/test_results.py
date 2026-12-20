"""How tests are described, and what is kept of a run: files, history, reports."""
import json
import os
import xml.etree.ElementTree as ET
from datetime import datetime

import pytest

from specter.scripts import pictures
from specter.suite import (
    AppConfig,
    FileMissing,
    Results,
    RunSettings,
    Suite,
    SuiteError,
    TestInfo,
    TestResult,
    make_entry,
    to_html,
    to_junit,
)

PNG = b"\x89PNG picture"


@pytest.fixture
def suite(tmp_path):
    return Suite.create(tmp_path / "shop")


def add(suite, name, text):
    suite.add_test(name, text + "\n\ndef main(m):\n    raise ValueError('it was run')\n")


# ---- what a test says about itself ---------------------------------------------------


@pytest.mark.parametrize(("text", "info"), [
    ("", TestInfo()),
    ("TAGS = ['smoke', 'slow']\nSKIP = 'needs a printer'", TestInfo(["smoke", "slow"], "needs a printer")),
    ("TAGS: list[str] = ('smoke',)\nSKIP = ''", TestInfo(["smoke"])),
    ("TAGS = 'smoke'\nSKIP = True", TestInfo(["smoke"], "")),
    ("SKIP = False\ndef f():\n    TAGS = ['not this']", TestInfo()),
    ("SKIP = None\nTAGS = []", TestInfo()),
])
def test_tags_and_skip_are_read_without_running(suite, text, info):
    add(suite, "a", text)
    assert suite.info("test_a") == info


def test_what_cannot_be_read_without_running_is_told(suite):
    add(suite, "a", "import sys\nSKIP = sys.platform == 'win32'\nTAGS = [1]")
    info = suite.info("a")
    assert info.skip is None and info.tags == [] and len(info.problems) == 2
    assert "SKIP" in info.problems[0] and "TAGS" in info.problems[1]
    suite.add_test("b", "def main(:\n")
    assert suite.info("test_b") == TestInfo(readable=False)  # running it tells what is wrong


def test_tests_by_their_tags(suite):
    add(suite, "a", "TAGS = ['smoke']")
    add(suite, "b", "TAGS = ['smoke', 'slow']")
    add(suite, "c", "TAGS = ['login']")
    add(suite, "d", "")
    assert suite.select(["smoke"]) == ["test_a", "test_b"]
    broken = suite.path / "test_z.py"
    for content in (b"TAGS = ['smoke']\ndef main(m:\n", "TAGS = ['smoke']  # ü".encode("latin-1")):
        broken.write_bytes(content)
        assert suite.select(["smoke"]) == ["test_a", "test_b", "test_z"], "it fails, instead of missing without a word"
    broken.unlink()
    assert suite.select(["smoke", "~slow"]) == ["test_a"]
    assert suite.select(["smoke", "login"]) == ["test_a", "test_b", "test_c"]
    assert suite.select(["~slow"]) == ["test_a", "test_c", "test_d"]
    assert suite.select(["login"], ["test_a", "test_c"]) == ["test_c"]
    assert suite.select([]) == ["test_a", "test_b", "test_c", "test_d"]
    with pytest.raises(SuiteError, match="No test has the tag nothing"):
        suite.select(["nothing"])


def test_settings_of_a_run(suite):
    assert suite.settings() == RunSettings(timeout=600, retries=0, keep_runs=50)
    suite.set_app(AppConfig("app"))
    suite.set_settings(RunSettings(timeout=2.5, retries=1, keep_runs=7))
    data = json.loads((suite.path / "suite.json").read_text())
    assert (data["timeout"], data["retries"], data["keep_runs"], data["app"]["path"]) == (2.5, 1, 7, "app")
    assert suite.settings() == RunSettings(2.5, 1, 7) and suite.config_problem() == ""
    (suite.path / "suite.json").write_text('{"timeout": "long", "retries": -1, "keep_runs": 3}')
    assert suite.settings() == RunSettings(keep_runs=3)
    assert "timeout" in suite.config_problem() and "retries" in suite.config_problem()


def test_pictures_of_a_suite(suite):
    assert suite.save_picture("login form", PNG).read_bytes() == PNG
    assert suite.picture_file("login form") == suite.path / "pictures" / "login form.png"
    for bad in ("../x", "a/b", "", ".", "a\\b", "x\n"):
        with pytest.raises(SuiteError):
            suite.picture_file(bad)


@pytest.mark.parametrize("name", ["login form", "form (empty), 2.5", "form.png", "Größe", ".hidden", "a/b", " a", "a ", "a.", ""])
def test_a_picture_is_kept_where_check_picture_looks_for_it(tmp_path, name):
    suite = Suite.create(tmp_path / "s")
    try:
        looked_for = pictures.path_of(name, str(suite.path))
    except ValueError:
        with pytest.raises(SuiteError, match="cannot be the name of a picture"):
            suite.picture_file(name)
    else:
        assert suite.picture_file(name) == looked_for


# ---- files ---------------------------------------------------------------------------------


def a_run(suite, second=0, **outcomes):
    results = Results(suite)
    run = results.new_run(datetime(2026, 12, 19, 10, 0, second), "form")
    run.tests = [TestResult(name, outcome, started=1.0, duration=0.5, attempts=1) for name, outcome in outcomes.items()]
    run.state, run.finished = "finished", run.started + 3
    return results, run


def test_the_files_of_a_run(suite):
    results, run = a_run(suite, test_a="passed", test_b="failed")
    run.trace = True
    run.tests[1].entries = [make_entry("fail", "a is not b", image=results.save_image(run, "test_b", PNG))]
    run.tests[1].tags, run.tests[1].notes = ["smoke"], ["Nothing was checked"]
    results.save(run)
    folder = results.folder / run.id
    assert sorted(p.name for p in folder.iterdir()) == ["summary.json", "test_a.json", "test_b-1.png", "test_b.json"]
    assert "a is not b" not in (folder / "summary.json").read_text()
    assert results.load(run.id) == run
    (folder / "test_b.json").unlink()
    assert results.load(run.id).tests[1].outcome == "failed" and results.load(run.id).tests[1].entries == []
    assert results.summaries()[0] == {
        "id": run.id, "started": run.started, "finished": run.finished, "state": "finished", "outcome": "failed", "app": "form",
        "trace": True, "message": "", "tests": ["test_a", "test_b"],
        "counts": {"passed": 1, "failed": 1, "error": 0, "stopped": 0, "skipped": 0}}


def test_one_test_is_written_alone(suite, monkeypatch):
    results, run = a_run(suite, test_a="passed", test_b="")
    written = []
    real = __import__("specter.suite.results", fromlist=["x"]).write_atomic
    monkeypatch.setattr("specter.suite.results.write_atomic", lambda path, data: (written.append(path.name), real(path, data)))
    results.save_test(run, run.tests[0])
    results.save_summary(run)
    assert written == ["test_a.json", "summary.json"]


OLD = {"id": "2026-12-01T10-00-00", "suite": "shop", "started": 5.0, "state": "finished", "finished": 9.0, "app": "form", "tests": [
    {"name": "test_a", "outcome": "failed", "message": "1 check failed", "file": "", "line": 0, "started": 5.0, "duration": 1.0,
     "entries": [{"kind": "fail", "text": "no", "detail": "", "file": "/x/test_a.py", "line": 3, "t": 5.0, "image": None}]}]}


def write_old(suite, **changes):
    folder = suite.path / "results" / OLD["id"]
    folder.mkdir(parents=True)
    (folder / "result.json").write_text(json.dumps({**OLD, **changes}))


def test_runs_of_an_older_specter_can_be_read(suite):
    write_old(suite)
    run = Results(suite).load(OLD["id"])
    assert run.state == "finished" and run.tests[0].entries[0]["text"] == "no" and run.tests[0].entries[0]["case"] == ""
    assert Results(suite).summaries()[0]["counts"]["failed"] == 1
    assert Results(suite).history()["test_a"][0]["outcome"] == "failed"
    assert "no (test_a.py:3)" in to_junit(run) and "no" in to_html(run, Results(suite))


def test_what_a_newer_specter_wrote_is_read_as_far_as_it_is_known(suite):
    results, run = a_run(suite, test_a="passed")
    results.save(run)
    file = results.folder / run.id / "summary.json"
    data = json.loads(file.read_text())
    data["new"] = data["tests"][0]["newer"] = 1
    file.write_text(json.dumps(data))
    assert results.load(run.id) == run


def test_a_run_that_was_cut_off(suite, monkeypatch):
    results, run = a_run(suite, test_a="passed", test_b="", test_c="")
    run.state, run.finished, run.tests[2].started = "running", 0, 0
    results.save(run)
    assert results.load(run.id).state == "running"  # this process is the one that runs it
    file = results.folder / run.id / "summary.json"
    data = json.loads(file.read_text())
    data["process"]["pid"] = 2 ** 22 + 1  # nobody's
    file.write_text(json.dumps(data))
    found = results.load(run.id)
    assert found.state == "interrupted" and [t.outcome for t in found.tests] == ["passed", "stopped", "stopped"]
    assert "cut off" in found.tests[1].message and "turn" in found.tests[2].message and found.outcome == "stopped"
    assert results.summaries()[0]["state"] == "interrupted"
    tests = ET.fromstring(to_junit(found))[0]
    assert tests.get("skipped") == "2" and tests.get("errors") == "1" and "interrupted" in to_junit(found)
    assert [len(case) for case in tests][:3] == [0, 1, 1]


def test_a_cut_off_run_of_an_older_specter(suite):
    write_old(suite, state="running", tests=[{**OLD["tests"][0]}, {"name": "test_b"}])
    run = Results(suite).load(OLD["id"])
    assert run.state == "interrupted" and run.tests[1].outcome == "stopped"


def test_a_test_without_its_turn_is_never_green_in_junit(suite):
    _, run = a_run(suite, test_a="passed", test_b="")
    case = ET.fromstring(to_junit(run))[0][1]
    assert case[0].tag == "skipped" and "turn" in case[0].get("message")


def test_the_history_of_every_test(suite):
    for second, (a, b) in enumerate([("passed", "failed"), ("failed", "skipped"), ("passed", "")]):
        results, run = a_run(suite, second, test_a=a, test_b=b)
        if not b:
            run.tests[1].started = 0
        run.tests[0].attempts = second + 1
        results.save(run)
    history = Results(suite).history()
    assert [h["outcome"] for h in history["test_a"]] == ["passed", "failed", "passed"]
    assert [h["outcome"] for h in history["test_b"]] == ["skipped", "failed"]  # it had no turn in the newest
    assert history["test_a"][0] == {"run": "2026-12-19T10-00-02", "started": 1.0, "outcome": "passed", "duration": 0.5,
                                    "attempts": 3, "message": run.tests[0].message}


def test_one_test_of_a_run_is_read_alone(suite):
    results, run = a_run(suite, test_a="failed", test_b="passed")
    run.tests[0].entries = [make_entry("fail", "No")]
    results.save(run)
    test = Results(suite).test(run.id, "test_a")
    assert test.outcome == "failed" and [e["text"] for e in test.entries] == ["No"]
    for where in [(run.id, "test_c"), (run.id, "../x"), ("2026-01-01T00-00-00", "test_a")]:
        with pytest.raises(FileMissing):
            Results(suite).test(*where)


def test_the_output_of_the_application(suite):
    results, run = a_run(suite, test_a="passed")
    results.save_output(run, run.tests[0], b"caf\xc3\xa9 \xff\n")
    assert run.tests[0].output == "test_a.output.txt" and results.output(run.id, "test_a") == "café \ufffd\n"
    results.save_output(run, run.tests[0], b"again\n")
    assert results.output(run.id, "test_a").endswith("again\n") and "café" in results.output(run.id, "test_a")
    for run_id, test in ((run.id, "test_b"), (run.id, "../x"), ("..", "test_a")):
        with pytest.raises(FileMissing):
            results.output(run_id, test)


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="permissions")
def test_results_can_go_elsewhere(suite, tmp_path):
    results = Results(suite, tmp_path / "elsewhere")
    run = results.new_run(datetime(2026, 1, 1))
    results.save(run)
    assert (tmp_path / "elsewhere" / run.id / "summary.json").is_file() and not (suite.path / "results").exists()


# ---- reports -------------------------------------------------------------------------------------


def reported(suite):
    results, run = a_run(suite, test_a="passed", test_b="failed", test_c="skipped", test_d="stopped")
    picture = results.save_image(run, "test_b", PNG)
    run.tests[0].notes, run.tests[0].attempts = ["Nothing was checked"], 2
    run.tests[1].message = "1 check <failed>"
    run.tests[1].entries = [
        make_entry("fail", "an older attempt", attempt=1),
        make_entry("section", "Attempt 2 of 2", attempt=2),
        make_entry("step", "click addButton", "x=1", image=picture, attempt=2),
        make_entry("fail", "<b>name</b> is not Bob", "expected: 'Bob'", file="/x/test_b.py", line=7, image=picture,
                   expected=picture, difference=picture, case="Alice", picture_name="form", attempt=2)]
    run.tests[1].attempts = 2
    run.tests[2].message = "needs a printer"
    results.save_output(run, run.tests[1], b"QObject: \x07 <oops>\n")
    return results, run


def test_junit_has_outcomes_notes_cases_and_output(suite):
    results, run = reported(suite)
    root = ET.fromstring(to_junit(run, results))[0]
    a, b, c, d = root
    assert [root.get(k) for k in ("tests", "failures", "errors", "skipped")] == ["4", "1", "0", "2"]
    assert "Nothing was checked" in a.find("system-out").text
    failure = b.find("failure")
    assert "Alice: <b>name</b> is not Bob (test_b.py:7)" in failure.text and "older attempt" not in failure.text
    assert "<oops>" in b.find("system-err").text
    assert c.find("skipped").get("message") == "needs a printer" and d.find("skipped") is not None


def test_html_is_one_file_with_its_pictures(suite):
    results, run = reported(suite)
    html = to_html(run, results)
    assert html.startswith("<!DOCTYPE html>") and html.count("data:image/png;base64,") == 4
    assert "<b>name</b>" not in html and "&lt;b&gt;name&lt;/b&gt; is not Bob" in html and "&lt;oops&gt;" in html
    assert "Alice" in html and "Nothing was checked" in html and "needs a printer" in html and "expected: &#x27;Bob&#x27;" in html
    assert "http://" not in html and "https://" not in html and "src=\"test_b" not in html
    assert html.index("test_b") < html.index("test_a")  # failures first
    assert "\x07" not in html


def test_html_of_a_run_with_missing_files(suite):
    results, run = reported(suite)
    for file in (results.folder / run.id).iterdir():
        file.unlink()
    assert "is not Bob" in to_html(run, results)


def test_a_run_whose_end_failed_is_not_green(suite):
    results, run = a_run(suite, test_a="passed")
    run.message, run.entries = "after_suite failed: ValueError: x", [make_entry("error", "ValueError: x", "Traceback …")]
    results.save(run)
    assert run.outcome == "error" and results.load(run.id) == run and results.summaries()[0]["outcome"] == "error"
    root = ET.fromstring(to_junit(run))[0]
    assert root.get("errors") == "1" and root.get("tests") == "2" and "after_suite failed" in to_html(run, results)
