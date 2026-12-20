"""Programs that Specter starts get the user's environment, not what Specter changed in it for itself."""
import json
import os
import sys

import pytest

from specter.client import programs

SHOW = "import json, os; print(json.dumps(dict(os.environ)))"


@pytest.fixture(autouse=True)
def forget():
    yield
    programs.forget_environment()


def seen_by_a_program(**extra: str) -> dict[str, str]:
    process = programs.start([sys.executable, "-c", SHOW], extra, stdout=-1)
    output, _ = process.communicate(timeout=20)
    return json.loads(output)


def test_a_script_changes_the_environment_of_what_it_starts(monkeypatch):
    monkeypatch.setenv("MY_SETTING", "from the script")
    assert seen_by_a_program()["MY_SETTING"] == "from the script"


def test_what_the_window_changed_for_itself_is_not_passed_on(monkeypatch):
    monkeypatch.setenv("QT_STYLE_OVERRIDE", "fusion")
    monkeypatch.delenv("QT_QPA_PLATFORMTHEME", raising=False)
    programs.remember_environment()
    monkeypatch.setenv("QT_STYLE_OVERRIDE", "")
    monkeypatch.setenv("QT_QPA_PLATFORMTHEME", "generic")

    seen = seen_by_a_program(SPECTER_SERVER_PORT="5011")

    assert seen["QT_STYLE_OVERRIDE"] == "fusion"
    assert "QT_QPA_PLATFORMTHEME" not in seen
    assert seen["SPECTER_SERVER_PORT"] == "5011"


@pytest.fixture
def packaged(monkeypatch):
    """As in a packaged Specter on Linux: its start program and PyInstaller's hooks have put their own paths in."""
    started_with = {"HOME": "/home/me", "_PYI_ARCHIVE_FILE": "/opt/Specter/Specter", "LD_LIBRARY_PATH": "/opt/Specter/_internal"}
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, programs.STARTED_WITH, started_with, raising=False)
    monkeypatch.setattr(os, "environ", {**started_with, "QT_PLUGIN_PATH": "/opt/Specter/_internal/PyQt6/Qt6/plugins"})
    return started_with


@pytest.mark.skipif(os.name == "nt", reason="LD_LIBRARY_PATH is not used on Windows")
def test_a_packaged_specter_keeps_its_libraries_to_itself(packaged):
    programs.remember_environment()
    assert programs.user_environment() == {"HOME": "/home/me"}


@pytest.mark.skipif(os.name == "nt", reason="LD_LIBRARY_PATH is not used on Windows")
def test_the_users_own_library_path_comes_back(packaged):
    packaged["LD_LIBRARY_PATH_ORIG"] = "/home/me/lib"
    programs.remember_environment()
    assert programs.user_environment() == {"HOME": "/home/me", "LD_LIBRARY_PATH": "/home/me/lib"}


@pytest.mark.skipif(os.name == "nt", reason="LD_LIBRARY_PATH is not used on Windows")
def test_a_packaged_script_runs_in_the_users_environment_and_can_change_it(packaged):
    programs.restore_environment()
    assert os.environ == {"HOME": "/home/me"}
    os.environ["MY_SETTING"] = "1"
    assert programs.user_environment() == {"HOME": "/home/me", "MY_SETTING": "1"}
