import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from specter.client import Program
from specter_app import settings
from specter_app.settings import LIBRARY_ENV, LIBRARY_NAMES, SettingsStore, library_of_program, library_of_repository

RELEASE, DEBUG = LIBRARY_NAMES


def made(path: Path, age: float = 0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    os.utime(path, (1_000_000 - age, 1_000_000 - age))
    return path


def test_a_packaged_specter_finds_the_library_beside_itself(tmp_path: Path) -> None:
    program = made(tmp_path / "Specter" / "Specter")
    assert library_of_program(program) == ""
    library = made(tmp_path / "Specter" / RELEASE)
    assert library_of_program(program) == str(library)


@pytest.mark.parametrize("name", LIBRARY_NAMES)
def test_a_deployed_specter_finds_the_library_of_its_build(tmp_path: Path, name: str) -> None:
    output = tmp_path / "build" / "Release" / "output" / "Release"
    library = made(output / ("bin" if os.name == "nt" else "lib") / name)
    assert library_of_program(made(output / "client" / "Specter" / "Specter")) == str(library)


def test_in_the_repository_the_newest_build_is_used(tmp_path: Path) -> None:
    old = made(tmp_path / "build" / "Release" / "output" / "Release" / "bin" / RELEASE, age=100)
    new = made(tmp_path / "build" / "debug" / "output" / "Debug" / "lib" / DEBUG)
    assert library_of_repository(tmp_path) == ""  # some other folder that has a `build`
    (tmp_path / "CMakePresets.json").touch()
    assert library_of_repository(tmp_path) == str(new)
    os.utime(old)
    assert library_of_repository(tmp_path) == str(old)


def test_the_repository_is_the_one_this_specter_is_in() -> None:
    root = Path(settings.__file__).resolve().parents[5]
    assert (root / "CMakePresets.json").is_file() and (root / "server").is_dir()


def test_the_setting_comes_before_the_environment_and_that_before_what_is_found(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in LIBRARY_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(settings, "find_library", lambda: "/found/it")
    store = SettingsStore(tmp_path)
    assert store.library() == ("/found/it", "found")
    monkeypatch.setenv("SPECTER_VIEVER_SERVER_DLL", "/from/the old spelling")
    assert store.library() == ("/from/the old spelling", "environment")
    monkeypatch.setenv("SPECTER_VIEWER_SERVER_DLL", "/from/the environment")
    assert store.library() == ("/from/the environment", "environment")
    store.update(library="/chosen")
    assert store.library() == ("/chosen", "settings")


def test_the_host_is_an_address(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPECTER_VIEWER_SERVER_HOST", "localhost")
    assert SettingsStore(tmp_path).value.host == "127.0.0.1"
    (tmp_path / "settings.json").write_text('{"host": "localhost"}')
    assert SettingsStore(tmp_path).value.host == "127.0.0.1"


def test_the_environment_counts_until_the_user_saves_something_else(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HOST", "PORT"):
        monkeypatch.delenv(f"SPECTER_VIEWER_SERVER_{name}", raising=False)
    SettingsStore(tmp_path).keep({"theme": "light"})  # any start without the variables
    monkeypatch.setenv("SPECTER_VIEWER_SERVER_PORT", "6123")
    monkeypatch.setenv("SPECTER_VIEWER_SERVER_HOST", "127.0.0.9")
    store = SettingsStore(tmp_path)
    assert (store.value.host, store.value.port) == ("127.0.0.9", 6123)
    store.save(library="/some/library", host="127.0.0.9", port=6123)  # the dialog sends all three
    monkeypatch.setenv("SPECTER_VIEWER_SERVER_PORT", "6124")
    assert SettingsStore(tmp_path).value.port == 6124
    SettingsStore(tmp_path).save(library="", host="127.0.0.9", port=5010)
    assert SettingsStore(tmp_path).value.port == 5010


def test_what_an_older_specter_wrote_without_being_asked_does_not_hide_the_environment(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPECTER_VIEWER_SERVER_PORT", "6123")
    monkeypatch.delenv("SPECTER_VIEWER_SERVER_HOST", raising=False)
    (tmp_path / "settings.json").write_text('{"library": "", "host": "127.0.0.1", "port": 5010, "suite": "/s"}')
    store = SettingsStore(tmp_path)
    assert store.value.port == 6123 and store.value.suite == "/s"
    (tmp_path / "settings.json").write_text('{"host": "127.0.0.1", "port": 7000}')
    assert SettingsStore(tmp_path).value.port == 7000


def test_two_specters_keep_each_others_settings(tmp_path: Path) -> None:
    first, second = SettingsStore(tmp_path), SettingsStore(tmp_path)
    first.remember_suite("/suite/of/the/first")
    second.remember_app(Program("/app/of/the/second"))
    first.keep({"theme": "light"})
    second.keep({"tree.width": 300})
    second.save(library="/a/library", host=second.value.host, port=second.value.port)
    first.remember_app(Program("/app/of/the/first"))
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["recent_suites"] == ["/suite/of/the/first"] and saved["suite"] == "/suite/of/the/first"
    assert [app["path"] for app in saved["recent_apps"]] == ["/app/of/the/first", "/app/of/the/second"]
    assert saved["page"] == {"theme": "light", "tree.width": 300} and saved["library"] == "/a/library"


def test_the_settings_are_read_while_another_specter_replaces_them(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """On Windows the file cannot be opened at that moment. This Specter would do without the settings until it ends."""
    SettingsStore(tmp_path).update(port=5011)
    read, refused = Path.read_bytes, [PermissionError(), PermissionError()]

    def sometimes(path: Path) -> bytes:
        if refused:
            raise refused.pop()
        return read(path)

    monkeypatch.setattr("specter.suite.suite._REPLACE_WAIT_S", 0)
    monkeypatch.setattr(Path, "read_bytes", sometimes)
    assert SettingsStore(tmp_path).value.port == 5011 and not refused


def test_two_specters_that_write_at_the_same_moment(tmp_path: Path) -> None:
    stores = [SettingsStore(tmp_path) for _ in range(6)]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda n: stores[n % 6].keep({f"k{n}": n}), range(60)))
    assert json.loads((tmp_path / "settings.json").read_text())["page"] == {f"k{n}": n for n in range(60)}


@pytest.mark.skipif(os.name == "nt", reason="the user's folders are closed to others there")
def test_the_settings_are_for_the_user_alone(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "home")
    store.remember_app(Program("/app", "--password geheim"))
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600 and stat.S_IMODE(store.path.parent.stat().st_mode) == 0o700
    store.path.chmod(0o644)  # as an older Specter wrote it
    store.update(port=5011)
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600


def test_a_mark_of_an_editor_does_not_matter(tmp_path: Path) -> None:
    (tmp_path / "settings.json").write_text('{"library": "/mine", "format": 2}', encoding="utf-8-sig")
    store = SettingsStore(tmp_path)
    store.keep({"theme": "dark"})
    assert store.value.library == SettingsStore(tmp_path).value.library == "/mine"


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs a file that may not be read")
def test_settings_that_cannot_be_read_now_are_not_written(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text('{"library": "/mine"}')
    file.chmod(0)
    with pytest.raises(PermissionError):
        SettingsStore(tmp_path).keep({"theme": "dark"})
    file.chmod(0o600)
    assert file.read_text() == '{"library": "/mine"}'


def test_settings_that_are_none_are_put_aside(tmp_path: Path) -> None:
    for text in ("", "[]", "{", '{"recent_apps": 3}'):
        (tmp_path / "settings.json").write_text(text)
        store = SettingsStore(tmp_path)
        store.remember_app(Program("/app"))
        assert [app["path"] for app in SettingsStore(tmp_path).value.recent_apps] == ["/app"]
        if text in ("[]", "{"):
            assert (tmp_path / "settings.json.broken").read_text() == text


def test_applications_that_an_older_specter_remembered(tmp_path: Path) -> None:
    (tmp_path / "settings.json").write_text(json.dumps({"format": settings.FORMAT, "recent_apps": [
        {"path": "/a", "args": "-x", "subprocess": ""}, {"path": "/b", "args": "", "subprocess": ""}]}))
    store = SettingsStore(tmp_path)
    assert store.describe()["recent_apps"][0] == {"path": "/a", "args": "-x", "subprocess": "", "folder": "", "environment": {},
                                                 "start_timeout": 30, "close_timeout": 5}
    store.remember_app(Program("/a", "-x"))
    assert [app["path"] for app in store.describe()["recent_apps"]] == ["/a", "/b"], "it is not there twice"
