"""A run as one HTML file with its pictures in it: to send to somebody who has no Specter."""
from __future__ import annotations

import base64
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any

from specter.suite.results import INTERRUPTED, Results, RunResult, TestResult, _xml
from specter.suite.suite import FileMissing

_MAX_OUTPUT = 200_000  # characters of the application's output; the end of it
_ORDER = ("error", "failed", "stopped", "", "passed", "skipped")
_WORDS = {"passed": "Passed", "failed": "Failed", "error": "Error", "stopped": "Stopped", "skipped": "Skipped", "": "Not run"}
_KINDS = {"pass": "Passed", "fail": "Failed", "error": "Error", "step": "Step", "log": "Log", "screenshot": "Picture",
          "output": "Printed", "app": "Application"}

_STYLE = """
:root { color-scheme: light dark; --text: #1c2430; --dim: #5b6675; --back: #f5f6f8; --card: #fff; --line: #d9dee5;
  --passed: #1a7f37; --failed: #c0262d; --error: #a3420a; --stopped: #5b6675; --skipped: #5b6675; }
@media (prefers-color-scheme: dark) { :root { --text: #e4e8ee; --dim: #9aa5b4; --back: #14181e; --card: #1c222a;
  --line: #323b47; --passed: #57c775; --failed: #ff8a8a; --error: #ffab70; --stopped: #9aa5b4; --skipped: #9aa5b4; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--back); color: var(--text); font: 15px/1.5 system-ui, "Segoe UI", sans-serif; }
main { max-width: 1080px; margin: 0 auto; padding: 32px 20px 64px; }
h1 { margin: 0; font-size: 24px; } h1 span { font-weight: 400; }
.facts { margin: 4px 0 20px; color: var(--dim); }
.counts { margin: 0 0 20px; font-weight: 600; }
.counts { display: flex; flex-wrap: wrap; gap: 4px 18px; }
details.test, .beside { background: var(--card); border: 1px solid var(--line); border-radius: 8px; margin: 0 0 10px; }
details.test > summary { display: flex; gap: 12px; align-items: baseline; padding: 10px 14px; cursor: pointer; }
.name { font-weight: 600; } .time { margin-left: auto; color: var(--dim); white-space: nowrap; }
.message, .note { color: var(--dim); overflow-wrap: anywhere; } .body, .beside { padding: 4px 14px 14px; }
.tag { border: 1px solid var(--line); border-radius: 9px; padding: 0 7px; font-size: 12px; color: var(--dim); }
.passed, .pass > .said { color: var(--passed); } .failed, .fail > .said { color: var(--failed); }
.error:not(.entry), .entry.error > .said { color: var(--error); }
.stopped { color: var(--stopped); } .skipped { color: var(--skipped); }
.badge { font-weight: 600; min-width: 62px; }
.entry { display: grid; grid-template-columns: 62px 84px minmax(0, 1fr); gap: 0 10px; padding: 3px 0; }
.entry > .t { color: var(--dim); font-variant-numeric: tabular-nums; } .entry.step { color: var(--dim); }
.entry .text { overflow-wrap: anywhere; } .arguments { font: 13px ui-monospace, Consolas, monospace; }
details.earlier > summary { cursor: pointer; color: var(--dim); padding: 4px 0; }
 .where { color: var(--dim); white-space: nowrap; }
h3 { margin: 16px 0 4px; font-size: 15px; }
pre { margin: 4px 0; padding: 8px 10px; background: var(--back); border-radius: 6px; overflow-x: auto; white-space: pre-wrap;
  overflow-wrap: anywhere; font: 13px/1.45 ui-monospace, Consolas, monospace; }
.pictures { display: flex; flex-wrap: wrap; gap: 12px; margin: 6px 0; }
figure { margin: 0; } figcaption { color: var(--dim); font-size: 12px; }
.pictures label { display: block; cursor: zoom-in; } .pictures input { position: absolute; opacity: 0; }
.pictures img { display: block; max-width: 300px; max-height: 220px; border: 1px solid var(--line); border-radius: 4px; }
.pictures input:focus-visible + img { outline: 2px solid currentColor; }
.pictures input:checked + img { max-width: 100%; max-height: none; cursor: zoom-out; }
""".strip()


def to_html(run: RunResult, results: Results) -> str:
    """The run as one page that needs nothing else: failures first and open, what passed closed."""
    tests = sorted(run.tests, key=lambda t: _ORDER.index(t.outcome) if t.outcome in _ORDER else 0)
    counts = " ".join(f'<span class="{o}">{n} {o}</span>' for o, n in run.counts().items() if n)
    facts = [f"{run.app}" if run.app else "", datetime.fromtimestamp(run.started).strftime("%Y-%m-%d %H:%M:%S"),
             _duration(run.finished - run.started) if run.finished else ""]
    beside = run.message or (INTERRUPTED if run.state == "interrupted" else "")
    outside = ""
    if beside or run.entries:
        outside = (f'<section class="beside"><h3{" class=error" if beside else ""}>{_text(beside or "Before and after the tests")}'
                   f"</h3>{_entries(run, run.entries, run.started, results)}</section>")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_text(run.suite)}: {_WORDS[run.outcome].lower()}</title>
<style>
{_STYLE}
</style>
</head>
<body>
<main>
<h1>{_text(run.suite)} <span class="{run.outcome or 'stopped'}">{_WORDS[run.outcome].lower()}</span></h1>
<p class="facts">{" &middot; ".join(_text(fact) for fact in facts if fact)}</p>
<p class="counts">{counts}</p>
{outside}
{"".join(_test(run, test, results) for test in tests)}
</main>
</body>
</html>
"""


def _test(run: RunResult, test: TestResult, results: Results) -> str:
    tags = "".join(f'<span class="tag">{_text(tag)}</span>' for tag in test.tags)
    attempts = f"attempt {test.attempts}, " if test.attempts > 1 else ""
    notes = "".join(f'<p class="note">{_text(note)}</p>' for note in test.notes)
    return f"""<details class="test"{' open' if test.outcome in ('failed', 'error') else ''}>
<summary><span class="badge {test.outcome or 'stopped'}">{_WORDS.get(test.outcome, _text(test.outcome))}</span>
<span class="name">{_text(test.name)}</span>{tags}<span class="message">{_text(test.message)}</span>
<span class="time">{attempts}{_duration(test.duration)}</span></summary>
<div class="body">{notes}{_attempts(run, test, results)}{_output(run, test, results)}</div>
</details>
"""


def _attempts(run: RunResult, test: TestResult, results: Results) -> str:
    """The last attempt, which counts, and those before it closed."""
    last = test.last_entries()
    earlier = test.entries[:len(test.entries) - len(last)]
    if earlier:
        before = (f'<details class="earlier"><summary>{"Attempt 1" if test.attempts == 2 else "The attempts before"}</summary>'
                  f"{_entries(run, earlier, test.started, results)}</details>")
    return (before if earlier else "") + _entries(run, last, test.started, results)


def _entries(run: RunResult, entries: list[dict[str, Any]], started: float, results: Results) -> str:
    html = []
    for entry in entries:
        kind = entry["kind"]
        if kind == "section":
            html.append(f"<h3>{_text(entry['text'])}</h3>")
            continue
        case = f'<span class="tag">{_text(entry["case"])}</span> ' if entry.get("case") else ""
        where = f' <span class="where">{_text(Path(entry["file"]).name)}:{entry["line"]}</span>' if entry["file"] else ""
        detail = "" if kind == "output" or not entry["detail"] else f"<pre>{_text(entry['detail'].rstrip())}</pre>"
        if kind in ("step", "app") and entry["detail"]:
            where, detail = f' <span class="arguments">{_text(entry["detail"])}</span>{where}', ""
        pictures = "".join(_picture(run, entry.get(key), caption, results) for key, caption in (
            ("expected", "Expected"), ("image", "Actual" if entry.get("expected") else ""), ("difference", "Difference")))
        html.append(f'<div class="entry {_text(kind)}"><span class="t">{max(0.0, entry["t"] - started):.1f} s</span>'
                    f'<span class="said">{_KINDS.get(kind, _text(kind))}</span>'
                    f'<div class="text">{case}{_text(entry["text"].rstrip())}{where}{detail}'
                    f"{f'<div class=pictures>{pictures}</div>' if pictures else ''}</div></div>\n")
    return "".join(html)


def _picture(run: RunResult, name: str | None, caption: str, results: Results) -> str:
    if not name:
        return ""
    try:
        data = base64.b64encode(results.image(run.id, name).read_bytes()).decode()
    except (FileMissing, OSError):
        return f"<figure><figcaption>{caption} The picture {_text(name)} is missing.</figcaption></figure>"
    shown = f"<figcaption>{caption}</figcaption>" if caption else ""
    return (f'<figure>{shown}<label><input type="checkbox" aria-label="Show the picture large">'
            f'<img alt="{caption or "The application"}" src="data:image/png;base64,{data}"></label></figure>')


def _output(run: RunResult, test: TestResult, results: Results) -> str:
    if not test.output:
        return ""
    try:
        text = results.output(run.id, test.name)
    except FileMissing:
        return ""
    left_out = "… (the beginning is left out)\n" if len(text) > _MAX_OUTPUT else ""
    return (f"<details><summary>What the application printed</summary><pre>{left_out}{_text(text[-_MAX_OUTPUT:])}</pre>"
            "</details>")


def _duration(seconds: float) -> str:
    minutes, rest = divmod(max(0.0, seconds), 60)
    return f"{int(minutes)} min {rest:.0f} s" if minutes else f"{rest:.1f} s"


def _text(text: str) -> str:
    return escape(_xml(text))
