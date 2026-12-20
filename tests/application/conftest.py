"""The shop is started for every case, with the library in it, as Specter starts an application."""
import os
from collections.abc import Iterator

import pytest

from specter import ScriptModule
from specter.client import StartedApplication
from specter.scripts import report

APP, LIBRARY = os.environ.get("SPECTER_TEST_APP", ""), os.environ.get("SPECTER_TEST_LIBRARY", "")


def pytest_configure(config: pytest.Config) -> None:
    if not APP or not LIBRARY:
        raise pytest.UsageError("these tests need the shop and the library: run them with `./dev test app`")


@pytest.fixture
def entries() -> Iterator[list[report.Entry]]:
    """What the script reports: checks, messages, pictures."""
    found: list[report.Entry] = []
    report.install(report.Reporter(found.append))
    yield found


@pytest.fixture
def app(entries: list[report.Entry]) -> Iterator[StartedApplication]:
    started = StartedApplication.start(APP, [], library=LIBRARY)
    try:
        yield started
    finally:
        started.close()


@pytest.fixture
def m(app: StartedApplication, entries: list[report.Entry]) -> Iterator[ScriptModule]:
    yield ScriptModule(app.client)
    assert [e.text for e in entries if e.kind in ("fail", "error")] == []
    assert app.close() == "", "the application did not end as it should"
