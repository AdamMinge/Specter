"""What is shown: one line for each step, which moves while the step runs, and in full only what matters.

In a terminal the output of the programs (CMake, Ninja, ctest, npm) goes into build/logs/. A step that fails shows the part of it that
says why. In a pipe or a file, and with --verbose, everything is passed on as it comes. Python's own library is all this needs, so it
works in a fresh copy of the repository. The scripts in client/scripts/ use it, too.
"""
from __future__ import annotations

import codecs
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from devtools.read import Reader

ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "build" / "logs"
NAME, MORE = 34, 24  # the widths of the columns with the name of a step and with what is to say about it

# How a process tells the ones it starts what to look like: the container's dev.py, and the scripts of the client.
CALLED, LOOK, VERBOSE, NESTED = "SPECTER_DEV_CALLED", "SPECTER_DEV_LOOK", "SPECTER_DEV_VERBOSE", "SPECTER_DEV_NESTED"


@dataclass(frozen=True)
class Look:
    good: str
    bad: str
    warn: str
    none: str
    title: str
    arrow: str
    dot: str
    full: str
    empty: str
    spin: str


LOOKS = {
    "modern": Look("✓", "✗", "!", "·", "◆", "→", "·", "━", "─", "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"),
    "classic": Look("√", "×", "!", "·", "■", "→", "·", "█", "░", "|/-\\"),  # what the fonts of an old Windows console have
    "ascii": Look("ok    ", "FAILED", "!     ", "-     ", "Specter:", "->", "-", "#", ".", "|/-\\"),
}
STYLES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "cyan": "36"}


class Screen:
    """What standard output can do."""

    def __init__(self, stream: TextIO | None = None, environment: Mapping[str, str] = os.environ, windows: bool = os.name == "nt"):
        self._stream = stream
        tty = self.stream.isatty() and environment.get("TERM") != "dumb"
        if tty and windows:
            tty = _escapes_on_windows()
        self.verbose = bool(environment.get(VERBOSE))
        self.terminal = tty
        self.color = not environment.get("NO_COLOR") and (tty or bool(environment.get("FORCE_COLOR")))
        self.look_name = self._look(environment, windows and tty)
        self.look = LOOKS[self.look_name]
        self._lock = threading.RLock()
        self._status = ""

    def _look(self, environment: Mapping[str, str], old_console: bool) -> str:
        if (wanted := environment.get(LOOK, "")) in LOOKS:
            return wanted
        if old_console and not any(environment.get(name) for name in ("WT_SESSION", "TERM_PROGRAM", "ConEmuANSI", "TERM")):
            return "classic"
        try:
            "✓⠋━".encode(self.stream.encoding or "ascii")
        except (UnicodeEncodeError, LookupError):
            return "ascii"
        return "modern"

    @property
    def stream(self) -> TextIO:
        return self._stream or sys.stdout

    @property
    def live(self) -> bool:
        """Whether the lines move, and the output of the programs is kept back."""
        return self.terminal and not self.verbose

    def paint(self, text: str, *styles: str) -> str:
        return f"\x1b[{';'.join(STYLES[s] for s in styles)}m{text}\x1b[0m" if self.color and text else text

    def write(self, text: str = "") -> None:
        """A line that stays."""
        with self._lock:
            status, self._status = self._status, ""
            self._put(("\r\x1b[2K" if status else "") + text + "\n" + status)
            self._status = status

    def status(self, text: str) -> None:
        """The line that moves; "" takes it away."""
        if not self.live:
            return
        with self._lock:
            if text or self._status:
                self._put("\r\x1b[2K" + text)
            self._status = text

    def _put(self, text: str) -> None:
        try:
            self.stream.write(text)
        except UnicodeEncodeError:  # a program or a folder with letters that this output does not have
            encoding = self.stream.encoding or "ascii"
            self.stream.write(text.encode(encoding, "replace").decode(encoding))
        self.stream.flush()

    @property
    def width(self) -> int:
        return max(40, shutil.get_terminal_size((100, 24)).columns)


def _escapes_on_windows() -> bool:
    """Switches on that the console understands the signs that move and color. False where it cannot: before Windows 10."""
    if sys.platform != "win32":
        return True
    import ctypes

    kernel, mode = ctypes.windll.kernel32, ctypes.c_ulong()
    handle = kernel.GetStdHandle(-11)
    if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
        return True  # no console of Windows, but a terminal all the same
    return bool(kernel.SetConsoleMode(handle, mode.value | 4))


screen = Screen()
paint = screen.paint


def set_verbose() -> None:
    screen.verbose = True


def environment() -> dict[str, str]:
    """For a program that shows steps itself, in the same terminal."""
    more = {LOOK: screen.look_name, NESTED: "1"}
    return more | ({VERBOSE: "1"} if screen.verbose else {}) | {name: os.environ[name] for name in (CALLED, "NO_COLOR", "FORCE_COLOR") if os.environ.get(name)}


def called(what: str) -> str:
    """The command for this, as whoever called has to write it: `./dev build`, or `python dev.py build`."""
    return f"{os.environ.get(CALLED) or ('python' if os.name == 'nt' else 'python3') + ' dev.py'} {what}".strip()


# ---------------------------------------------------------------------------------------------------------------------- lines
def say(text: str = "") -> None:
    screen.write(text)


def title(what: str, *facts: str) -> None:
    """What is being done. Not again by a program that was started for a part of it."""
    if os.environ.get(NESTED):
        return
    look = screen.look
    say()
    name = look.title if look.title == "Specter:" else f"{paint(look.title, 'cyan')} {paint('Specter', 'bold')} {paint(look.dot, 'dim')}"
    say(f"{name} {what}" + "".join(paint(f" {look.dot} {fact}", "dim") for fact in facts if fact))
    say()


def section(name: str, more: str = "") -> None:
    say(f"  {paint(name, 'bold')}" + (paint(f"  {more}", "dim") if more else ""))


def line(good: bool | None, name: str, more: str = "", took: float | None = None) -> None:
    """One thing that is well, is not, or (None) does not matter."""
    look = screen.look
    mark = paint(look.none, "dim") if good is None else paint(look.good, "green") if good else paint(look.bad, "red")
    room = max(NAME, len(name) + 2)
    text = f"  {mark} {paint(name.ljust(room), 'dim') if good is None else name.ljust(room)}"
    say((text + paint(more if took is None else f"{more.ljust(MORE)}{duration(took)}", "dim")).rstrip())


def warn(text: str) -> None:
    say(f"  {paint(screen.look.warn, 'yellow')} {text}")


def todo(*steps: tuple[str, str]) -> None:
    """What to call next, and what it does."""
    width = max((len(command) for command, _ in steps), default=0)
    for command, why in steps:
        say(f"    {paint(screen.look.arrow, 'cyan')} {paint(command.ljust(width) if why else command, 'cyan')}" + (paint(f"   {why}", "dim") if why else ""))


def problem(text: str, steps: Sequence[str] = ()) -> None:
    first, *rest = text.splitlines() or [""]
    say()
    say(f"  {paint(screen.look.bad, 'red')} {paint(first, 'bold')}")
    for more in rest:
        say(f"    {more}")
    todo(*((step, "") for step in steps))
    say()


def duration(seconds: float) -> str:
    if seconds < 10:
        return f"{seconds:.1f} s"
    return f"{seconds:.0f} s" if seconds < 60 else f"{int(seconds) // 60} min {int(seconds) % 60:02} s"


# ------------------------------------------------------------------------------------------------------------------ questions
def can_ask() -> bool:
    return screen.terminal and sys.stdin is not None and sys.stdin.isatty() and not os.environ.get("CI")


def choose(question: str, options: Sequence[tuple[str, str]], other: str = "", check: Callable[[str], str] | None = None) -> str:
    """One of the options (value, what it is), by its number; with `other` also something typed. Enter takes the first one.
    `check` returns what is wrong with what was typed, or nothing."""
    say(f"  {paint('?', 'cyan', 'bold')} {paint(question, 'bold')}")
    for number, (value, what) in enumerate(options, 1):
        say(f"    {paint(str(number), 'cyan')}  {value}" + paint(f"   {what}" if what else "", "dim"))
    if other:
        say(paint(f"    {'or ' if options else ''}{other}", "dim"))
    while True:
        given = input(f"  {screen.look.arrow} ").strip().strip("\"'")
        if not given and options:
            return options[0][0]
        if given.isdigit() and 1 <= int(given) <= len(options):
            return options[int(given) - 1][0]
        wrong = (check(given) if check else "") if given and other else "One of the numbers, please." if options else "Nothing was typed."
        if not wrong:
            return given
        warn(wrong)


# ---------------------------------------------------------------------------------------------------------------------- steps
def run(name: str, command: Sequence[str | os.PathLike[str]], reader: Reader | None = None, cwd: Path = ROOT,
        env: Mapping[str, str] | None = None) -> int:
    """Runs a program as a step, and returns its exit code."""
    return _Step(name, command, reader or Reader(), cwd, env).run()


def together(steps: Sequence[tuple[str, Sequence[str], Path, Mapping[str, str] | None]]) -> list[tuple[str, int]]:
    """Several at the same time: (name, command, folder, environment). A line for each when it has ended."""
    waiting = [name for name, *_ in steps]
    with _ticking(lambda: f"{len(steps) - len(waiting)}/{len(steps)}  {', '.join(waiting)}"), ThreadPoolExecutor(len(steps) or 1) as pool:
        running = {pool.submit(_Step(name, command, Reader(), cwd, env).run, True): name for name, command, cwd, env in steps}
        results = []
        for done in as_completed(running):
            waiting.remove(running[done])
            results.append((running[done], done.result()))
    return results


@contextmanager
def working(name: str) -> Iterator[None]:
    """A step that is done in this process."""
    began = time.monotonic()
    if not screen.live:
        say(f"==== {name}")
    try:
        with _ticking(lambda: name):
            yield
    except BaseException as e:
        if not isinstance(e, KeyboardInterrupt):
            line(False, name, took=time.monotonic() - began)
        raise
    line(True, name, took=time.monotonic() - began)


class _Step:
    def __init__(self, name: str, command: Sequence[str | os.PathLike[str]], reader: Reader, cwd: Path, env: Mapping[str, str] | None):
        self.name = name
        self.reader = reader
        self._command = [str(part) for part in command]
        self._cwd = cwd
        self._env = dict(os.environ if env is None else env)
        self._began = time.monotonic()
        self.log = LOGS / (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") + ".log")

    def run(self, quiet: bool = False) -> int:
        """`quiet`: beside others, so neither its output nor its progress is shown before it has ended."""
        if screen.live:  # else the programs see themselves that nobody looks at colors
            self._env.setdefault("CLICOLOR_FORCE", "1")
        if not quiet and not screen.live:
            say(f"==== {self.name}")
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self._began = time.monotonic()
        program = shutil.which(self._command[0], path=_path(self._env))  # npm is npm.cmd on Windows, which only a resolved path starts
        if program is None:
            line(False, self.name, f"{self._command[0]} is not installed")
            return 127
        if quiet or not screen.live:
            code = self._follow(program, show=not quiet)
        else:
            with _ticking(self._now):
                code = self._follow(program, show=False)
        took = time.monotonic() - self._began
        self.reader.ended(code)
        line(code == 0, self.name, self.reader.detail(), took)
        if screen.live or quiet:
            self._tell(code)
        if code and self.reader.advice():
            warn(self.reader.advice())
        return code

    def _follow(self, program: str, show: bool) -> int:
        with self.log.open("w", encoding="utf-8") as log:
            process = subprocess.Popen([program, *self._command[1:]], cwd=self._cwd, env=self._env, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            assert process.stdout is not None
            try:
                for raw in process.stdout:
                    text = decoded(raw)
                    log.write(plain(text) + "\n")
                    self.reader.read(text)
                    if show:
                        say(text)
                return process.wait()
            except KeyboardInterrupt:
                process.wait()  # Ctrl+C has reached it, too
                raise

    def _tell(self, code: int) -> None:
        """What has to be seen of the output that was kept back."""
        if code:
            for text in self.reader.failure():
                say(f"    {text}")
            say(paint(f"    all of it: {shown(self.log)}", "dim"))
        elif notes := self.reader.notes():
            for text in notes[:12]:
                say(f"    {paint(screen.look.warn, 'yellow')} {text}")
            if len(notes) > 12:
                say(paint(f"    and {len(notes) - 12} more, in {shown(self.log)}", "dim"))

    def _now(self) -> str:
        done, total = self.reader.done, self.reader.total
        bar = ""
        if total:
            size = 20
            full = min(size, size * done // total)
            bar = f"{paint(screen.look.full * full, 'cyan')}{paint(screen.look.empty * (size - full), 'dim')} {done}/{total}  "
        return f"{self.name}  {bar}{paint(self.reader.now, 'dim')}"


@contextmanager
def _ticking(text: Callable[[], str]) -> Iterator[None]:
    """Shows the text, with something that turns and the time, until the end of the block."""
    if not screen.live:
        yield
        return
    began, stop = time.monotonic(), threading.Event()

    def tick() -> None:
        turn = 0
        while True:
            spin = screen.look.spin[turn % len(screen.look.spin)]
            # The time first: what the program says is cut where the line ends, and must not move it.
            screen.status(cut(f"  {paint(spin, 'cyan')} {paint(f'{time.monotonic() - began:4.0f} s', 'dim')}  {text()}", screen.width - 1))
            turn += 1
            if stop.wait(0.1):
                return

    thread = threading.Thread(target=tick, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        screen.status("")


# ----------------------------------------------------------------------------------------------------------------------- text
_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


def plain(text: str) -> str:
    """Without colors."""
    return _ESCAPE.sub("", text)


def cut(text: str, width: int) -> str:
    """As much of it as fits, where colors take no room."""
    if len(plain(text)) <= width:
        return text
    out, room, at = [], width - 1, 0
    while at < len(text) and room > 0:
        if escape := _ESCAPE.match(text, at):
            out.append(escape[0])
            at = escape.end()
        else:
            out.append(text[at])
            at, room = at + 1, room - 1
    return "".join(out) + ("\x1b[0m" if "\x1b" in text else "") + ("…" if screen.look_name != "ascii" else "~")


def decoded(raw: bytes) -> str:
    """A line that a program has written. Visual C++ writes in the language and the letters of the console."""
    raw = raw.rstrip(b"\r\n")
    raw = raw.rsplit(b"\r", 1)[-1]  # what a program has written over itself
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return raw.decode(codecs.lookup("oem").name, "replace")
        except LookupError:  # only Windows has it
            return raw.decode("latin-1")


def shown(path: Path) -> str:
    """A path as short as it can be: from the folder of the project."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _path(environment: Mapping[str, str]) -> str:
    return next((value for name, value in environment.items() if name.upper() == "PATH"), "")
