"""Reading what CMake, Ninja and the tests say: how far they are, and what matters of it afterwards."""
from __future__ import annotations

import re

_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
LAST = 40  # so many lines of a program that failed without saying where


class Reader:
    """For any program: its last line is how far it is, and its last lines are why it failed."""

    def __init__(self) -> None:
        self.done = self.total = 0
        self.now = ""
        self.lines: list[str] = []  # as they came, with colors

    def read(self, line: str) -> None:
        self.lines.append(line)
        text = _ESCAPE.sub("", line).strip()
        if text:
            self.see(text)

    def see(self, text: str) -> None:
        """A line without colors, while the program runs."""
        self.now = text

    def ended(self, code: int) -> None:
        pass

    def detail(self) -> str:
        """A few words behind the name of the step, when it has ended."""
        return ""

    def notes(self) -> list[str]:
        """What has to be seen although all went well."""
        return []

    def failure(self) -> list[str]:
        return _trimmed(self.lines)[-LAST:]

    def advice(self) -> str:
        """What helps, where that can be told."""
        said = _ESCAPE.sub("", "\n".join(self.lines))
        return next((words for pattern, words in ADVICE if re.search(pattern, said)), "")


# Where the message of the compiler or the linker does not say what to do.
ADVICE = (
    (r"LNK1168|LNK1104: [^\n]*specter(-d)?\.dll", "An application still has the library in it. Close that application, and build again."),
    (r"LNK2038: [^\n]*(RuntimeLibrary|_ITERATOR_DEBUG_LEVEL)",
     "DEPS_DIR has libraries of the other kind: those of a Release build need --release, those of a Debug build --debug."),
    (r"C1047|LNK2038: [^\n]*_MSC_VER",
     "The libraries in DEPS_DIR were made with another Visual C++. Take the one they were made with: setup --visual-studio <folder>."),
    (r"No space left on device|C1085|LNK1180", "The disk is full."),
)


def from_the_project(line: str) -> str:
    """Compilers are called in build/<preset>/ and name files from there. From the folder of the project a terminal can open them."""
    return re.sub(r"((?:^|[\s\[(:'\"]|\x1b\[[0-9;]*[A-Za-z]))(?:\.\.[/\\]){2}(?=\w)", r"\1", line)


class Cmake(Reader):
    """`cmake --preset …`"""

    def see(self, text: str) -> None:
        self.now = text.removeprefix("-- ")

    def _blocks(self, begin: str) -> list[str]:
        """The messages that begin so, each with its indented lines."""
        found: list[str] = []
        inside = False
        for line in self.lines:
            text = _ESCAPE.sub("", line).rstrip()
            if text.startswith(begin):
                inside = True
            elif inside and text and not text.startswith(" "):
                inside = False
            if inside and (text or (found and found[-1])):
                found.append(text)
        return _trimmed(found)

    def notes(self) -> list[str]:
        """The words of the warnings, each in one line."""
        lines = [line for line in self._blocks("CMake Warning") if not re.match(r"\s*Call Stack|\s+\S+:\d+ \(", line)]
        found: list[str] = []
        new = True
        for line in lines:
            if line.startswith("CMake Warning"):
                new = True
            elif line.strip() and not line.startswith("This warning is for"):
                found[-1:] = [line.strip()] if not found else [found[-1], line.strip()] if new else [f"{found[-1]} {line.strip()}"]
                new = False
        return found

    def failure(self) -> list[str]:
        return self._blocks("CMake Error") or super().failure()


class Ninja(Reader):
    """`cmake --build …`"""

    _STEP = re.compile(r"\[(\d+)/(\d+)\]\s*(.*)")

    def __init__(self) -> None:
        super().__init__()
        self.warnings: list[str] = []

    def see(self, text: str) -> None:
        if step := self._STEP.match(text):
            self.done, self.total = int(step[1]), int(step[2])
            self.now = self._short(step[3])
        elif re.search(r"\bwarning( [A-Z]+\d+)?\s?:", text) and (warning := from_the_project(text)) not in self.warnings:
            self.warnings.append(warning)

    @staticmethod
    def _short(what: str) -> str:
        if built := re.match(r"Building \w+ object .*?([^/\\]+)\.(?:o|obj)$", what):
            return built[1]
        if linked := re.match(r"Linking \w+ .*?([^/\\]+)$", what):
            return f"linking {linked[1]}"
        return what

    def detail(self) -> str:
        warnings = f"{len(self.warnings)} warning{'s' * (len(self.warnings) > 1)}" if self.warnings else ""
        steps = f"{self.total} steps" if self.total else "nothing to do"
        return ", ".join(part for part in (steps, warnings) if part)

    def notes(self) -> list[str]:
        return self.warnings

    def failure(self) -> list[str]:
        """What the compilers said about the files that failed, without their command lines."""
        found: list[str] = []
        failed = command = False
        for line in self.lines:
            text = _ESCAPE.sub("", line)
            if self._STEP.match(text) or text.startswith("ninja: "):
                failed = False
            elif text.startswith("FAILED: "):
                failed = command = True
                found.append("")
            elif command:
                command = False  # the line after it is the whole call of the compiler
            elif failed:
                found.append(from_the_project(line))
        return _trimmed(found)[:3 * LAST] or super().failure()


class Ctest(Reader):
    """`ctest --output-on-failure`: one test for each program."""

    _ENDED = re.compile(r"(\d+)/(\d+) Test\s+#\d+: (\S+) \.*\s*(\S+)")

    def __init__(self) -> None:
        super().__init__()
        self.failed: list[str] = []
        self.skipped = 0

    def see(self, text: str) -> None:
        if ended := self._ENDED.match(text):
            self.done, self.total, self.now = int(ended[1]), int(ended[2]), ended[3]
            if ended[4].startswith("***Skipped"):
                self.skipped += 1
            elif ended[4] != "Passed":
                self.failed.append(ended[3])

    def detail(self) -> str:
        good = self.done - len(self.failed) - self.skipped
        return f"{good} of {self.total} passed" + (f", {self.skipped} skipped" if self.skipped else "") if self.total else ""

    def failure(self) -> list[str]:
        """What the failed programs wrote: it stands behind the line that says that they failed."""
        found: list[str] = []
        inside = False
        for line in self.lines:
            text = _ESCAPE.sub("", line).strip()
            if ended := self._ENDED.match(text):
                inside = ended[3] in self.failed
            elif re.match(r"Start\s+\d+: |\d+% tests passed", text):
                inside = False
            # Qt Test says what passed as well.
            if inside and not re.match(r"PASS\s+:|QDEBUG\s*:|QINFO\s*:|Config: |Totals: |\*{9}", text):
                found.append(from_the_project(line))
        return _trimmed(found)[:3 * LAST] or super().failure()


class Pytest(Reader):
    """pytest, also as the one program that ctest runs (`ctest --verbose` puts a number before each line)."""

    def see(self, text: str) -> None:
        if part := re.search(r"\[\s*(\d+)%\]$", text):
            self.done, self.total = int(part[1]), 100
        self.now = ""

    def _said(self) -> list[str]:
        return [re.sub(r"^((?:\x1b\[[0-9;]*m)*)\d+: ?", r"\1", line) for line in self.lines]

    def detail(self) -> str:
        counts = r"\d+ (?:passed|failed|skipped|errors?|deselected|xfailed|xpassed|warnings?)"
        for line in reversed(self._said()):
            if found := re.search(rf"({counts}(?:, {counts})*) in [\d.]+", _ESCAPE.sub("", line)):
                return found[1]
        return ""

    def advice(self) -> str:
        return "No case has such a name." if re.fullmatch(r"\d+ deselected", self.detail()) else super().advice()

    def failure(self) -> list[str]:
        lines = self._said()
        plain = [_ESCAPE.sub("", line) for line in lines]
        begin = next((i for i, text in enumerate(plain) if re.match(r"=+ (FAILURES|ERRORS) =+", text)), None)
        if begin is None:  # it ended before the first test: what it said itself, without what ctest says around it
            begin = next((i for i, text in enumerate(plain) if "test session starts" in text), None)
            own = [line for i, line in enumerate(lines) if begin is not None and i > begin and self.lines[i] != line]
            return _trimmed(own)[-LAST:] or super().failure()
        end = next((i for i, text in enumerate(plain) if i > begin and re.match(r"=* ?.*\d+ (failed|error|passed).* in [\d.]+", text)), len(lines))
        return _trimmed(lines[begin:end + 1])[-4 * LAST:]


class Page(Reader):
    """The tests of the page: Vitest, and Playwright in a browser."""

    def see(self, text: str) -> None:
        self.now = text
        if begins := re.match(r"Running (\d+) tests? using", text):
            self.total = int(begins[1])
        elif self.total and re.match(r"\S+\s+\d+ .*›", text):
            self.done, self.now = min(self.done + 1, self.total), text.split("›", 1)[1].strip()

    def detail(self) -> str:
        said = _ESCAPE.sub("", "\n".join(self.lines))
        if vitest := re.search(r"^\s*Tests\s+(.*(?:passed|failed).*?)(?: \(\d+\))?$", said, re.MULTILINE):
            return vitest[1].replace(" |", ",")
        return ", ".join(re.findall(r"^\s+(\d+ (?:failed|flaky|skipped|did not run|passed))\b", said, re.MULTILINE))


class Docker(Reader):
    """`docker build --progress=plain`. The long part is gRPC, which Ninja compiles in there."""

    def see(self, text: str) -> None:
        if step := re.search(r"(?:^|\s)\[(\d+)/(\d+)\] (.*)", text):
            self.done, self.total, self.now = int(step[1]), int(step[2]), Ninja._short(step[3])
        elif stage := re.match(r"#\d+ (\[.*)", text):
            self.done, self.total, self.now = 0, 0, stage[1]


def _trimmed(lines: list[str]) -> list[str]:
    """Without the empty lines around it."""
    begin, end = 0, len(lines)
    while begin < end and not lines[begin].strip():
        begin += 1
    while end > begin and not lines[end - 1].strip():
        end -= 1
    return lines[begin:end]
