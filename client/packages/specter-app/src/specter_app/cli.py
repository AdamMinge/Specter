"""The `specter` command: the app, and `specter run` for tests without a window (CI)."""
from __future__ import annotations

import argparse
import io
import os
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from specter_app import __version__

if TYPE_CHECKING:  # what a command needs is loaded when it runs: `--help` is there at once
    from specter.suite import Suite

PASSED, FAILED, NOT_RUN = 0, 1, 2
COMMANDS = ("run", "check", "mcp")


def parser() -> argparse.ArgumentParser:
    main_parser = argparse.ArgumentParser(
        prog="specter", description="Record, write and run tests of Qt applications.", usage=(
            "specter [options] [FOLDER]     open Specter's window, with the suite in FOLDER (default: the one used last)\n"
            "       specter run FOLDER [options]   run the tests of a suite without a window\n"
            "       specter check FOLDER           look for mistakes in the files of a suite, without running them\n"
            "       specter mcp [options]          let an AI assistant work with applications"))
    main_parser.add_argument("--version", action="version", version=f"Specter {__version__}")
    main_parser.add_argument("--debug", action="store_true", help="write debug records to the log in ~/.specter")
    main_parser.add_argument("--serve-only", action="store_true",
                             help="no window: print the address (with the launch token) and serve until Ctrl+C")
    main_parser.add_argument("--port", type=_port, default=0, help="with --serve-only: the port (default: a free one)")
    commands = main_parser.add_subparsers(dest="command", metavar="", prog="specter")
    _add_run(commands)
    _add_check(commands)
    _add_mcp(commands)
    return main_parser


def _add_check(commands: Any) -> None:
    check = commands.add_parser(
        "check", help="look for mistakes in the files of a suite, without running them",
        formatter_class=argparse.RawDescriptionHelpFormatter, description=(
            "Tell what cannot work in the files of a suite: text that is not Python, calls that m does not have, names that are not\n"
            "in the object map, settings that are not understood. Nothing is run, and no application is needed."), epilog="""
exit code:
  0  nothing was found
  1  something was
  2  there is no such suite
""")
    check.add_argument("suite", help="the suite's folder")


def _add_mcp(commands: Any) -> None:
    mcp = commands.add_parser("mcp", help="let an AI assistant work with applications (an MCP server)", description=(
        "Serve Specter's tools to an AI assistant over stdin and stdout (Model Context Protocol). The assistant starts this "
        "itself; for Claude Code: claude mcp add specter -- specter mcp. If Specter's window is open and lets assistants in, "
        "they work there."))
    mcp.add_argument("--suite", metavar="FOLDER", default="", help="open this suite (default: the one used last)")
    mcp.add_argument("--library", default="", help="the Specter server library (default: from the settings or the environment)")
    mcp.add_argument("--alone", action="store_true", help="never work in Specter's window")


def _add_run(commands: Any) -> None:
    run = commands.add_parser(
        "run", help="run the tests of a suite", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Run the tests of a suite without a window, and keep the results in its folder.", epilog="""
exit code:
  0  every test passed or was skipped
  1  some did not pass
  2  they could not be run, or a report could not be written

examples:
  specter run tests/shop
  specter run tests/shop --tag smoke --tag '~slow' --retry 1 --junit results.xml
  specter run tests/shop --test login --trace --html login.html
  specter run tests/shop --jobs 4 --env QT_QPA_PLATFORM=offscreen

What is not given here comes from the suite's settings, suite.json: the application, "timeout", "retries".
""")
    run.add_argument("suite", help="the suite's folder")
    which = run.add_argument_group("which tests (all without these)")
    which.add_argument("--test", action="append", metavar="NAME", help="only this test; can be given more than once")
    which.add_argument("--tag", action="append", metavar="TAG", help=(
        "only tests with this tag (TAGS = [\"smoke\"] in their file); given more than once: with any of them. "
        "'~TAG' leaves out the tests that have it; the quotes keep the shell from changing it"))
    which.add_argument("--list", action="store_true", help="only tell which tests that are, one in each line, and run none")
    how = run.add_argument_group("how they run")
    how.add_argument("--timeout", type=_seconds, metavar="SECONDS",
                     help="how long one test may take before it ends with an error; 0: as long as it likes (default: the suite's, else 600)")
    how.add_argument("--retry", type=_count, metavar="N", help="run a test that did not pass up to N times more (default: the suite's, else 0)")
    how.add_argument("--jobs", type=_count, default=1, metavar="N", help=(
        "run N tests at the same time, each in an application of its own. Windows on one screen take the keyboard from each "
        "other: with Qt's offscreen platform (--env QT_QPA_PLATFORM=offscreen) they do not"))
    how.add_argument("--strict", action="store_true", help="a test that checked nothing has failed")
    how.add_argument("--update-pictures", action="store_true",
                     help="checkPicture saves the pictures it compares with instead of comparing")
    app = run.add_argument_group("the application")
    app.add_argument("--app", metavar="FILE", help="the application to start (default: the suite's)")
    app.add_argument("--args", default=None, metavar="TEXT", help="its arguments, as one text (default: the suite's)")
    app.add_argument("--folder", metavar="FOLDER", help="where it runs (default: the suite's, else the folder it is in)")
    app.add_argument("--env", action="append", default=[], type=_variable, metavar="NAME=VALUE",
                     help="an environment variable for it, beside yours and those of the suite; can be given more than once")
    app.add_argument("--library", metavar="FILE", help="the Specter server library (default: from the settings or the environment)")
    app.add_argument("--start-timeout", type=_seconds, metavar="SECONDS",
                     help="how long it may take until it can be tested (default: the suite's, else 30)")
    app.add_argument("--port", type=_port, dest="server_port", metavar="PORT",
                     help="test an application that runs already, with its server on this port")
    app.add_argument("--host", default="127.0.0.1", help=(
        "with --port: where the application runs. The token of its server, if it asks for one, is read from SPECTER_SERVER_TOKEN"))
    results = run.add_argument_group("results")
    results.add_argument("--junit", metavar="FILE", help="also write them as JUnit XML, for CI servers")
    results.add_argument("--html", metavar="FILE", help="also write them as one HTML file with all pictures in it")
    results.add_argument("--trace", action="store_true", help="keep a picture of the application after every step")


def _variable(text: str) -> tuple[str, str]:
    name, equals, value = text.partition("=")
    if not name or not equals:
        raise argparse.ArgumentTypeError(f"{text} is not NAME=VALUE")
    return name, value


def _seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = -1
    if not 0 <= value < float("inf"):
        raise argparse.ArgumentTypeError(f"{text} is not a number of seconds, 0 or more")
    return value


def _port(text: str) -> int:
    if not text.isdecimal() or not 0 < int(text) <= 65535:
        raise argparse.ArgumentTypeError(f"{text} is not a port, a number from 1 to 65535")
    return int(text)


def _count(text: str) -> int:
    if not text.isdecimal():
        raise argparse.ArgumentTypeError(f"{text} is not a whole number, 0 or more")
    return int(text)


def _print(line: str) -> None:
    """Whoever read this may have gone (`| head`): the run and its reports matter all the same."""
    try:
        print(line, flush=True)
    except OSError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def _writable(file: str) -> None:
    """Find out before the tests run, not after an hour. An older report must not be taken for one of this run."""
    from specter.suite import SuiteError

    path = Path(file)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("ab"):
            pass
        if path.is_file() and not path.is_symlink():
            path.unlink()
    except OSError as e:
        raise SuiteError(f"{file} cannot be written: {e.strerror}") from e


def _suite_in(folder: str) -> Suite:
    from specter.suite import Suite, SuiteError

    if not (path := Path(folder)).is_dir():
        raise SuiteError(f"There is no folder {folder}.")
    return Suite(path)


def _chosen(suite: Suite, args: argparse.Namespace) -> list[str]:
    """The tests that the arguments of `run` name, each of them once."""
    from specter.suite import SuiteError, as_test_name

    there = suite.tests()
    tests = list(dict.fromkeys(map(as_test_name, args.test))) if args.test else there
    if gone := [name for name in tests if name not in there]:
        raise SuiteError(f"{', '.join(gone)} {'is' if len(gone) == 1 else 'are'} not in the suite.")
    return suite.select(args.tag, tests) if args.tag else tests


def check_suite(folder: str) -> int:
    """What the editor of Specter's window underlines, for all files of a suite and in words that other editors can read."""
    from specter.suite import SuiteError, check_file

    try:
        suite = _suite_in(folder)
        files = [name for name in suite.files() if name.endswith(".py")]
        problem, texts, count = suite.config_problem(), {}, 0
        for name in files:
            try:
                texts[name] = suite.read(name)[0]
            except SuiteError as e:
                count += 1
                _print(f"{suite.path / name}: {e}")
    except (SuiteError, OSError) as e:
        print(f"specter: {e}", file=sys.stderr)
        return NOT_RUN
    if problem:
        count += 1
        _print(f"{suite.path / 'suite.json'}: {problem}")
    for name, text in texts.items():
        for found in check_file(name, text, texts):
            count += 1
            _print(f"{suite.path / name}:{found.line}:{found.column + 1}: {found.message}")
    checked = f"{len(files)} {'file' if len(files) == 1 else 'files'}"
    _print(f"{checked}, {count} {'problem' if count == 1 else 'problems'}" if count else f"{checked}, no problems")
    return FAILED if count else PASSED


def list_tests(args: argparse.Namespace) -> int:
    from specter.suite import SuiteError

    try:
        for name in _chosen(_suite_in(args.suite), args):
            _print(name)
    except (SuiteError, OSError) as e:
        print(f"specter: {e}", file=sys.stderr)
        return NOT_RUN
    return PASSED


def run_suite(args: argparse.Namespace) -> int:
    from specter.client import AttachException, Client, reach
    from specter.client.attach import validate_library
    from specter.suite import SuiteError, to_html, to_junit
    from specter_app.app import FAKE_ENV, stop_on_signals
    from specter_app.settings import SettingsStore, home_folder
    from specter_debugger.suite_run import SuiteRun
    from specter_debugger.targets import LaunchedApp, RunningApp, Target, describe_app

    said: dict[str, list[str]] = {}  # with several jobs: what there is to say of the tests that run

    def say(test: str, line: str, ended: bool = False) -> None:
        if args.jobs > 1 and test:  # what belongs to one test stands together
            lines = said.setdefault(test, [])
            lines.append(line)
            if not ended:
                return
            line = "\n".join(said.pop(test))
        _print(line)

    def tell(event: str, data: dict[str, Any]) -> None:
        if event == "entry":
            entry = data["entry"]
            if entry["kind"] in ("fail", "error"):
                where = f"  ({Path(entry['file']).name}:{entry['line']})" if entry["file"] else ""
                case = f"{entry['case']}: " if entry["case"] else ""
                say(data["test"], f"    {entry['kind'].upper()}: {case}{entry['text']}{where}")
                if entry["detail"]:
                    say(data["test"], "      " + entry["detail"].rstrip().replace("\n", "\n      "))
            return
        if event == "attempt":
            say(data["test"], f"    {data['test']} did not pass. Attempt {data['attempt']} of {data['attempts']}:")
            return
        if event != "test":
            return
        test = next(t for t in run.result.tests if t.name == data["test"])
        if test.outcome == "skipped":
            say(test.name, f"  SKIPPED  {test.name}{f'  ({test.message})' if test.message else ''}", ended=True)
        elif test.outcome:
            told = test.message in [entry["text"] for entry in test.problems()] or test.outcome == "failed" and test.problems()
            if test.message and not told:  # its process ended, or it said `exit(3)`
                say(test.name, f"    {test.message}")
            for note in test.notes:
                say(test.name, f"    note: {note}")
            say(test.name, f"  {test.outcome.upper():<8} {test.name}  ({test.duration:.1f} s)", ended=True)

    fake = os.environ.get(FAKE_ENV) == "1"
    client: Client | None = None
    try:
        suite = _suite_in(args.suite)
        tests = _chosen(suite, args)  # first: a wrong name must not start anything
        target: Target
        if args.server_port:
            client = reach(args.host, args.server_port)
            target = RunningApp(f"{args.host}:{args.server_port}", args.host, args.server_port, client,
                                describe_app(suite, args.library or SettingsStore(home_folder()).library()[0], fake=fake))
        else:
            program = suite.program()
            program.path = os.path.abspath(args.app) if args.app else program.path
            program.args = program.args if args.args is None else args.args
            program.folder = os.path.abspath(args.folder) if args.folder else program.folder
            program.environment |= dict(args.env)
            program.start_timeout = program.start_timeout if args.start_timeout is None else args.start_timeout
            if not program.path:
                raise SuiteError("The suite does not say which application it is for. Name one with --app.")
            library = args.library or SettingsStore(home_folder()).library()[0]
            if not fake:
                validate_library(library)
            target = LaunchedApp(program, library, restart=program.restart, inject=(lambda pid, lib: None) if fake else None)
        if problem := suite.config_problem():
            print(f"specter: {problem}", file=sys.stderr)
        for file in filter(None, (args.junit, args.html)):
            _writable(file)
        run = SuiteRun(suite, tests, target, tell, timeout=args.timeout,
                       retries=args.retry, trace=args.trace, strict=args.strict, update_pictures=args.update_pictures, jobs=args.jobs)
    except (SuiteError, AttachException, OSError) as e:
        print(f"specter: {e}", file=sys.stderr)
        if client is not None:
            client.close()
        return NOT_RUN

    count = len(run.result.tests)
    _print(f"{suite.name}: {count} {'test' if count == 1 else 'tests'} with {target.name}")
    with stop_on_signals() as stop:
        worker = threading.Thread(target=run.run, name="specter-tests")
        worker.start()
        stopping = False
        while worker.is_alive():  # not one long wait: on Windows Ctrl+C would not interrupt it
            worker.join(0.2)
            if stop.is_set() and not stopping:  # once: `after_suite` still has its turn
                stopping = True
                run.stop()
    if client is not None:
        client.close()
    result = run.result
    if result.message:
        _print(f"    {result.message}")
    if run.problem:
        print(f"specter: {run.problem}", file=sys.stderr)
    counts = ", ".join(f"{n} {name}" for name, n in result.counts().items() if n)
    _print(f"{counts}. Results: {run.folder}")
    reports = [(args.junit, lambda: to_junit(result, run.results)), (args.html, lambda: to_html(result, run.results))]
    written = True
    for file, make in reports:
        if file:
            try:
                Path(file).write_text(make(), encoding="utf-8")
            except OSError as e:
                print(f"specter: {file} cannot be written: {e.strerror}", file=sys.stderr)
                written = False
    if not written:
        return NOT_RUN
    return PASSED if result.outcome == "passed" else FAILED


def say_everything() -> None:
    """A console that has no sign for a character (on Windows many have not) gets a question mark, not a crash."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")


def _take_folder(argv: list[str], main_parser: argparse.ArgumentParser) -> str:
    """The folder in `specter <folder>`, which is taken out of the arguments. argparse would take it for a command that does not exist."""
    words = [at for at, word in enumerate(argv) if not word.startswith("-") and argv[at - 1:at] != ["--port"]]
    if not words or (word := argv[words[0]]) in COMMANDS:
        return ""
    if not Path(word).is_dir():
        main_parser.error(f"there is no folder and no command {word}")
    if len(words) > 1:
        main_parser.error(f"one folder can be opened, and there is also {argv[words[1]]}")
    del argv[words[0]]
    return str(Path(word).resolve())


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--script-child"]:  # a packaged Specter is also the Python its scripts run in
        from specter.client.programs import restore_environment
        from specter_debugger.child import main as child

        restore_environment()
        sys.argv[1:] = argv[1:]
        child()
        return
    main_parser = parser()
    suite = _take_folder(argv, main_parser)
    args = main_parser.parse_args(argv)
    if args.command == "run":
        from specter.client.programs import restore_environment

        restore_environment()
        say_everything()
        raise SystemExit(list_tests(args) if args.list else run_suite(args))
    if args.command == "check":
        say_everything()
        raise SystemExit(check_suite(args.suite))
    if args.command == "mcp":
        from specter_app.mcp.command import serve

        raise SystemExit(serve(args.suite, args.library, args.alone, args.debug))
    if args.port and not args.serve_only:
        main_parser.error("--port only works with --serve-only")
    from specter.suite import SuiteError
    from specter_app.app import open_app
    from specter_app.errors import AppError

    try:
        open_app(args.serve_only, args.port, args.debug, suite)
    except (AppError, SuiteError) as e:
        say_everything()
        print(f"specter: {e}", file=sys.stderr)
        raise SystemExit(NOT_RUN) from None


if __name__ == "__main__":
    main()
