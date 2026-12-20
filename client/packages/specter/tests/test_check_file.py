"""What is told about a file of a suite before it runs. It must never be wrong, so most of this is what it leaves out."""
from __future__ import annotations

import pytest

from specter.suite import check_file
from specter.suite.suite import NEW_TEST

NAMES = "nameEdit = '{}'\naddButton = '{}'\n"


def check(text: str, file: str = "test_a.py", **others: str) -> list[tuple[str, str]]:
    """(what is marked, the message) of every finding; `others` are the other files of the suite."""
    files = {"names.py": NAMES, **{f"{name}.py": other for name, other in others.items()}}
    found = check_file(file, text, files)
    lines = text.split("\n")
    for f in found:
        assert f.line == f.end_line or f.message
    return [(lines[f.line - 1][f.column:f.end_column] if f.line == f.end_line else "", f.message) for f in found]


def main(*lines: str, head: str = "import names\n") -> str:
    return head + "def main(m):\n" + "".join(f"    {line}\n" for line in lines)


def test_a_new_test_has_nothing_to_warn_of() -> None:
    assert check(NEW_TEST) == []
    assert check("") == []


@pytest.mark.parametrize(("line", "marked", "message"), [
    ("m.waitForObjekt(names.nameEdit)", "waitForObjekt", "m has no waitForObjekt. Did you mean waitForObject?"),
    ("m.waitforobject(names.nameEdit)", "waitforobject", "m has no waitforobject. Did you mean waitForObject?"),
    ("x = m.zzz", "zzz", "m has no zzz."),
    ("m.setText(names.nameEdit)", "setText", "setText also needs text: setText(query, text, *, timeout=None)"),
    ("m.setText()", "setText", "setText also needs query and text: setText(query, text, *, timeout=None)"),
    ("m.setText(names.nameEdit, txet='x')", "txet", "setText has no argument txet. Did you mean text?"),
    ("m.setText(", "(", "This is not Python: '(' was never closed."),
    ("m.click(names.addButton, 3)", "3", "click takes 1 argument without a name, and this is one more: click(query, *, times=1, modifiers='', timeout=None)"),
    ("m.click(names.addButton, timeoot=3)", "timeoot", "click has no argument timeoot. Did you mean timeout?"),
    ("m.click(names.addButton, query='x')", "query", "query is given twice: click(query, *, times=1, modifiers='', timeout=None)"),
    ("m.log('ä€😀', m.clik)", "clik", "m has no clik. Did you mean click?"),
    ("m.click(names.adButton)", "adButton", "adButton is not in the object map. Did you mean addButton?"),
    ("m.click(names.somethingElse)", "somethingElse", "somethingElse is not in the object map."),
    ("f = lambda: m.clik(1)", "clik", "m has no clik. Did you mean click?"),
])
def test_what_cannot_work_is_marked(line: str, marked: str, message: str) -> None:
    assert check(main(line)) == [(marked, message)]


def test_every_form_of_import_of_the_object_map() -> None:
    wrong = "adButton is not in the object map. Did you mean addButton?"
    assert check("import names as n\nn.adButton\nn.addButton\n") == [("adButton", wrong)]
    assert check("from names import adButton, addButton as b\n") == [("adButton", wrong)]
    assert check("from names import (\n    addButton,\n    adButton as b,\n)\n") == [("adButton", wrong)]
    assert check("def f():\n    import names\n    return names.adButton\n") == [("adButton", wrong)]
    assert check("from names import *\nadButton\n") == []


def test_the_proposal_can_be_put_in_its_place() -> None:
    text = main("m.waitForObjekt(names.addButton)", "m.click(names.adButton, timeoot=1)")
    for finding in reversed(check_file("test_a.py", text, {"names.py": NAMES})):
        assert finding.proposal
        lines = text.split("\n")
        line = lines[finding.line - 1]
        lines[finding.line - 1] = line[:finding.column] + finding.proposal + line[finding.end_column:]
        text = "\n".join(lines)
    assert text == main("m.waitForObject(names.addButton)", "m.click(names.addButton, timeout=1)")
    # Without an `as`, one change is not enough: the file uses the wrong name further down.
    [finding] = check_file("test_a.py", "from names import adButton\n", {"names.py": NAMES})
    assert not finding.proposal
    [finding] = check_file("test_a.py", "from names import adButton as b\n", {"names.py": NAMES})
    assert finding.proposal == "addButton"


def test_a_file_that_is_no_python_says_where() -> None:
    text = main("m.log('ä', )", "m.click(names.addButton")
    [(marked, message)] = check(text)
    assert marked == "(" and message == "This is not Python: '(' was never closed."
    [finding] = check_file("test_a.py", "def main(m):\nm.log(1)\n", {})
    assert finding.line == 2 and "expected an indented block" in finding.message
    [finding] = check_file("test_a.py", "x = 1\n    y = 2", {})
    assert (finding.line, finding.message) == (2, "This is not Python: unexpected indent.")
    assert "outside function" in check("return 3\n")[0][1]
    assert len(check("x = 1\0")) == 1
    assert check("x = '\\d'\n") == []  # Python warns of it, and it works


def test_tags_that_cannot_be_read() -> None:
    assert check("TAGS = ['a', b]\n") == [("['a', b]", 'TAGS was not read: it has to be a list of plain texts, such as ["smoke"].')]
    assert check("import os\nSKIP = os.name\n")[0][0] == "os.name"
    assert check("TAGS = ['a']\nSKIP = 'why'\n") == []
    assert check("TAGS = b\n", "helpers.py") == []


@pytest.mark.parametrize("text", [
    # Whether it is `m` at all.
    "def helper(m):\n    m.clik()\n",
    "def main(app):\n    m = app\n    m.clik()\n",
    "def main(m):\n    m = other(m)\n    m.clik()\n",
    "def main(m):\n    for m in many(): m.clik()\n",
    "def main(m):\n    with other() as m: m.clik()\n",
    "def main(m):\n    def inner():\n        nonlocal m\n        m = 1\n    m.clik()\n",
    "def main(m):\n    [m.clik() for m in many()]\n",
    "def main(m):\n    many(lambda m: m.clik())\n",
    "def main(m):\n    def inner(m): m.clik()\n",
    "def main(m):\n    (m := other()).x\n    m.clik()\n",
    "def main(m):\n    match other():\n        case m: m.clik()\n",
    "def main(m: Mine):\n    m.clik()\n",
    "class ScriptModule: pass\ndef main(m: ScriptModule):\n    m.clik()\n",
    "class Suite:\n    def main(m): m.clik()\n",
    # What `m` has been given.
    "def setup(m):\n    m.person = 1\ndef main(m):\n    m.person\n",
    "def main(m):\n    setattr(m, 'person', 1)\n    m.person\n",
    "def main(m):\n    setattr(m, name(), 1)\n    m.person\n",
    "def main(m):\n    m.__dict__.update(a=1)\n    m.person\n",
    "def main(m):\n    m.click = mine\n    m.click(1, 2, 3)\n",
    "def main(m):\n    if hasattr(m, 'newThing'):\n        m.newThing()\n",
    "def main(m):\n    try:\n        m.newThing()\n    except AttributeError:\n        pass\n",
    "def main(m):\n    m._client.x\n    m.timeout = 3\n    m.timeout\n    m.__class__\n",
    # How many arguments there are.
    "def main(m):\n    m.setText(*args)\n    m.setText(**more)\n    m.setText(1, *args, timeout=3)\n",
    "def main(m):\n    m.perform('q', 'click', anything=1)\n    f = m.click\n    f(1, 2, 3)\n",
    # Whether it is the object map.
    "names = other()\nnames.x\n",
    "import names\ndef f(names): return names.x\n",
    "import names\nnames = other()\nnames.x\n",
    "import names\nnames.made = '{}'\nnames.made\n",
    "import names\nnames.__file__\n",
    "import other as names\nnames.x\n",
    "from other import x\n",
    "from .names import x\n",
    "names.x\nmy.names.x\n",
    "import names.x\nnames.x\n",
    "try:\n    from names import other\nexcept ImportError:\n    other = ''\n",
])
def test_what_it_cannot_know_it_leaves_out(text: str) -> None:
    assert check(text) == []


def test_what_is_known_to_be_the_script_module() -> None:
    unknown = [("clik", "m has no clik. Did you mean click?")]
    for head in ("from specter import ScriptModule\n", "from specter.scripts import ScriptModule\n"):
        assert check(f"{head}def helper(x, m: ScriptModule): m.clik()\n", "helpers.py") == unknown
    assert check("import specter\ndef helper(m: specter.ScriptModule): m.clik()\n", "helpers.py") == unknown
    assert check("from specter import ScriptModule as S\ndef helper(m: 'S'): m.clik()\n", "helpers.py") == unknown
    assert check("def before_test(m): m.clik()\ndef main(m): m.clik()\n", "hooks.py") == unknown
    assert check("def teardown(app): app.clik()\n") == [("clik", "app has no clik. Did you mean click?")]
    assert check("from specter import ScriptModule\nasync def helper(m: ScriptModule): m.clik()\n") == unknown


def test_other_files_may_give_something_to_m_and_to_the_object_map() -> None:
    assert check("def main(m): m.person\n", hooks="def before_test(m):\n    m.person = 1\n") == []
    assert check("def main(m): m.person\n", hooks="def before_test(m):\n    m.person = (\n") == []  # it is being written
    assert check("def main(m): m.login()\n", helpers="ScriptModule.login = login\n") == []
    assert check("import names\nnames.late\n", helpers="import names\nnames.late = '{}'\n") == []


@pytest.mark.parametrize("names", [
    "from others import *\n", "def __getattr__(name): return name\n", "globals().update(x=1)\n", "x = (\n",
    "for name in many: exec(name)\n", "import sys\nsetattr(sys.modules[__name__], 'x', 1)\n", "x: str\n"
    "with a() as x: pass\n", "class x: pass\n", "import a as x\n", "def f():\n    global x\n    x = 1\n",
])
def test_an_object_map_that_is_more_than_a_list(names: str) -> None:
    assert check_file("test_a.py", "import names\nnames.x\n", {"names.py": names}) == []


def test_an_object_map_that_is_not_there() -> None:
    assert check_file("test_a.py", "import names\nnames.x\n", {}) == []  # it may be somewhere else
    assert check_file("names.py", "x = 'a'\nimport names\nnames.y\n", {"names.py": ""}) == []


def test_findings_come_in_the_order_of_the_file() -> None:
    text = main("m.clik(names.adButton)", "m.logg(1)")
    assert [marked for marked, _ in check(text)] == ["clik", "adButton", "logg"]


def test_what_would_never_run_is_marked():
    text = "SKIP = 'x'\nif 1:\n    SKIP = 'why'\nasync def main(m):\n    m.click('x')\n"
    found = check_file("test_a.py", text, {})
    assert [(f.line, f.column, f.message[:14]) for f in found] == [(3, 11, "SKIP does not "), (4, 0, "main is async,")]
    assert not check_file("helper.py", "async def main(m):\n    pass\n", {})
