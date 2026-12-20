"""Suites of tests, as folders, and their results."""
from specter.suite.check import Finding, check_file
from specter.suite.html_report import to_html
from specter.suite.results import Entry, Results, RunResult, TestResult, make_entry, to_junit
from specter.suite.suite import (
    AppConfig,
    FileChanged,
    FileMissing,
    RunSettings,
    Suite,
    SuiteError,
    TestInfo,
    as_test_name,
)

__all__ = ["AppConfig", "Entry", "FileChanged", "FileMissing", "Finding", "Results", "RunResult", "RunSettings", "Suite",
           "SuiteError", "TestInfo", "TestResult", "as_test_name", "check_file", "make_entry", "to_html", "to_junit"]
