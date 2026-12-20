# Using Specter

How to start Specter: [README](../README.md). How to work on it: [docs/development.md](../docs/development.md).

`specter path/to/suite` opens the window with that suite, `specter` with the one you used last. Where there is no screen,
`specter --serve-only` prints an address for a browser on the same computer instead.

## Connect

**Connect…** starts an application with its arguments, or attaches to one that is running. In the list of those, the ones
that use Qt come first. **Cancel** ends a start that takes too long, and closes what was started for it.

- When a launcher starts the real application, write the name of that process into **Child process**, under **Folder, variables,
  launcher, times**.
- The server listens on port 5010, or on another free port when that one is in use. Host and port are in the settings; the
  host is an IP address such as `127.0.0.1`.
- **By its address** connects to an application that has the server in it already, where Specter cannot put it in: on
  another computer, on a device or in a container. Start it there with the library loaded (`LD_PRELOAD` on Linux) and
  with `SPECTER_SERVER_HOST=0.0.0.0`, as the server listens on its own computer only otherwise. Whoever reaches the port can
  then use the application, so give it a **token** too: with `SPECTER_SERVER_TOKEN` in its environment, the server answers only
  those who send the same text. It is not encrypted on its way; between computers you do not trust, go through an SSH tunnel.
- **Disconnect** leaves the application running, also when you quit Specter later. **Close the application** ends it. One
  that Specter attached to is asked to quit, and stays when it asks you something first, such as whether to save.
- When you quit Specter, it closes the applications it started. One that it attached to runs on.
- The application gets your environment, as if you had started it yourself, and runs in the folder it is in. **Folder, variables,
  launcher, times** changes both: `PATH=C:\Qt\bin;${PATH}` puts a folder in front of your own `PATH`.

Only Qt 6 applications with widgets (`QWidget`) are supported. The server starts only in an application that has
created its `QApplication`.

## Record

1. Press **Record** and use the application.
2. While you record or afterwards, select an object and press the check mark beside a property: the recording then
   checks that the property has this value. The arrow beside it lets you choose: equals, differs, contains or matches a
   pattern, with another value, or several properties at once. **Check exists** checks the object itself; the arrow beside
   that has the checks that it does not exist and that it looks as it does now. Checks, comments and screenshots go after
   the selected step.
3. Press **Stop**, and put right what is not as you want it. Enter or a double click changes a step: its text, number or
   key, and its object. Ctrl and Shift choose several steps, which you drag, move with Alt+Up and Alt+Down, or remove
   together. F2 gives an object another name: all steps with that object follow. A right click shows all of this.
   **Undo** (Ctrl+Z) takes back one change after the other, until the next recording begins.
4. **Replay** tries it out, and says at which steps it failed, with what was expected and what was there. When an object was
   not found, **Fix this object…** stands beside the step. **Save as test…** puts it into the suite; without one, Specter
   asks for the folder first.
   **Insert into …** adds the steps to the test that is open in the editor: at the cursor, or at the end of `main` when you
   have only opened the test.

**Entries.** For tables, lists, trees, combo boxes and tab bars, the tab beside the methods shows what is in them. **Follow**
reads them again every second. Choose a cell and press **Check cell** (F7), or check all rows at once. A click on the names
of columns limits that to these columns. In a tree, **Check top rows** looks at the rows at the top only. A row is named by its
text when no other one is called the same, else by its number.

The recorder writes down what was done, not how: `setValue(names.ageSpin, 42)`, however you changed the box. In widgets it
does not know, such as a canvas of your own, it records the mouse and the keyboard.

## Suites

A suite is a folder that you can put under version control:

| File | |
|---|---|
| `test_*.py` | the tests |
| `names.py` | the object map: the name of every object and the query that finds it |
| `hooks.py` | what is called before and after the tests; only when you need it, see [below](#before-and-after-a-test) |
| `suite.json` | the application to test and how the tests are run |
| `pictures/` | the pictures that `checkPicture` compares with |
| `results/` | one folder for every run; leave it out of version control |

`suite.json` says in `app` which application is tested, and beside that how the tests are run. All of it can be set in the window:
press the suite's name, then **Settings of the suite…**. Paths that are not absolute start at the suite's folder, so that the
suite works on every computer:

```json
{
  "app": {
    "path": "../build/bin/shop", "args": "--demo", "restart": true,
    "folder": "data", "environment": { "SHOP_LANGUAGE": "en", "PATH": "C:/Qt/bin;${PATH}" }
  },
  "timeout": 600
}
```

| | |
|---|---|
| `"restart": true` | a fresh application for every test; `false`: one for all of them |
| `"folder"` | where the application runs; without it, where it is |
| `"environment"` | variables it gets beside yours, with `${NAME}` for the value of one of yours |
| `"subprocess"` | the name of the process to attach to, when `path` is a launcher |
| `"start_timeout": 30` | seconds it may take until it can be tested; more for an application that loads for long |
| `"close_timeout": 5` | seconds it has to quit after a test, before Specter ends it; less for one that asks whether to save |

| | |
|---|---|
| `"timeout": 600` | seconds one test may take before it ends with an error; `0`: as long as it likes |
| `"retries": 0` | how often a test that did not pass is run again |
| `"keep_runs": 50` | how many runs stay in `results/`. **Older ones are deleted when a new run begins**; `0`: none are |

**Object map** lists the names with the object each one stands for, tells how many objects its query finds in the application now,
and renames an object in all tests at once. It looks when you open it and something has changed since the last time, tells how far
it is, and can be stopped; what is broken comes first. When a widget has changed, select it in the tree and press **Use the
selected object**: every test works again. Specter asks first when the new object is of another type. **Undo** (Ctrl+Z) takes back
one change of the object map after the other, also in the tests.

A click on a **query** shows what the object is known by: its type, name, text, path and more, each to be switched on and off.
Beside it you see what that finds now, marked in a picture of the window; when it finds nothing, which condition is to blame.
Point at another object in the application, or in the picture, and the query becomes the smallest one that finds only that.
A test that failed because its object was not found leads to the same place with **Fix this object…**.

**Run** (F5) runs the open test in the application as it is now; without one, Specter starts the suite's application. The
arrow beside it runs the test in a fresh application instead (Ctrl+F5), as **Run tests** does. When the test fails, its lines are
marked, with what was wrong under them. When that was an object that was not found, **Fix this object…** is there too.

**The list of tests** shows how every test ended the last time, whichever run that was; the mark is pale when the test was changed
since. Rest the pointer on a test to read when that was and what went wrong. The button at its end runs it in the open application,
and stops it while it runs. The list can be filtered by name, or by tag with `#smoke`. Tick several tests to run just these. The
menu of a test (the arrow beside that button, or a right click) runs it in a fresh application, shows its last result, renames,
duplicates and deletes it; what is not saved yet is kept. Ctrl+Shift+F finds a text in all files of the suite.

**A file that another program changes** is read again by itself. When you have typed into it, a bar above the text says so: see what
differs, take the one on the disk, or keep yours.

**Text that is not saved** stays in the window when another suite is opened, and is there again with its suite; the menu of the
suite leads back to it. An AI assistant cannot open another suite meanwhile. Closing Specter asks first. What cannot be saved
because the server does not answer is saved as soon as it does.

**Results** lists the runs; the number beside the word tells how many tests failed the last time they were run. A failed test
shows first what went wrong, each failure by itself: the message, the lines of your suite, the picture of the application, and
what helps. When an object was not found, that is **Fix this object…**, which mends its query and runs the test again. **Step by
step** leads to the steps before the failure, and **All it reported** has the rest. Beside every test are its last runs as marks,
the newest at the right: a click leads to that run. What they mean is said in words: newly failed, fixed, or unsteady, which
passes and fails without a pattern or only at a later attempt. A test that takes much longer or shorter than it usually does is
marked too. **Run failed again** runs only those, and **Report** makes a page to send to somebody, or JUnit XML for a CI server.

**Timeline**, the button with the film at a test, goes through its steps one by one, with a large picture of the application: ↑ and ↓
choose a step, ← and → show how it looked before and after it. Only a run with a picture for every step has all of them;
**Run it again with pictures** makes one.

**Pictures that differ.** A `checkPicture` that failed shows the expected picture, the one of now, and what differs. A click puts
them side by side, or one over the other with a line to move. **Take the new picture…** replaces the one in the suite; when there
is none yet, **Take this picture…** makes it the first.

**The arrow beside Run tests** runs the failed ones again, or those with a [tag](#tags-and-tests-to-leave-out). It also has how
tests are run from this window: with a picture for every step, how often a failed one is tried again, or renewing the pictures of
`checkPicture`. What is on shows as an icon in the button, and stays on; only the pictures are renewed once.

**Console** shows what scripts, the application and an assistant say. A text limits it to the lines that have it, and the list
beside that to what came while one test ran; **Copy** takes the lines that are shown. The newest lines stay in view until you go
up; **To the end** leads back. The last 5,000 lines are kept, and what one test printed is in its results.

**Keys.** `?` shows all of them. The ones for everyday: F8 records and stops, Shift+F8 replays, F6 picks an object, F7 puts a
check into the recording. Ctrl+1 to Ctrl+5 go to Recorder, Tests, Results, Object map and Console, and Ctrl+Shift+O to the field
that finds an object. In a list whose rows have buttons, ↑ and ↓ go from row to row, ← and → from button to button, and Tab leaves
the list. In a browser's tab Ctrl+1 may belong to the browser.

What a test can end with:

| | |
|---|---|
| passed | no check failed. "Nothing was checked" is noted beside it when there was none |
| failed | at least one check did not hold |
| error | it could not go on, took too long, did nothing at all, or the application crashed |
| skipped | its file says `SKIP`, or it called `m.skip("why")` |
| stopped | you stopped it, or it did not get its turn |

A run that was cut off, because the computer was switched off for example, is shown as interrupted.

## Write tests

```python
from specter import ScriptModule
import names


def main(m: ScriptModule):
    m.section("Add a person")
    m.setText(names.nameEdit, "Alice")
    m.setValue(names.ageSpin, 42)
    m.click(names.addButton)
    m.checkProperty(names.statusLabel, "text", "Added Alice")


if __name__ == "__main__":
    from specter import run

    run(main)
```

| | |
|---|---|
| Act | `click`, `setText`, `setValue`, `setChecked`, `setCurrentIndex`, `setDateTime`, `selectItem`, `editItem`, `setItemChecked`, `expandItem`, `dragDrop`, `trigger`, `pressReturn`, `closeTab`, `closeWindow`, … |
| Read | `items`, `table`, `cell`, `waitForObject(query).text`, `exists` |
| Check | `checkProperty`, `checkExists`, `checkMissing`, `checkTable`, `checkPicture`, `compare(actual, expected)`, `verify(condition)` |
| Wait | `waitForObject`, `waitForProperty`, `waitFor(condition)`, `wait(seconds)`, `whenAppears(query, handler)` |
| Report | `section`, `case`, `log`, `screenshot`, `passed`, `failed` |
| More | `dataset(file)`, `startApplication()`, `close()` |

The editor completes all of them and shows what they take.

- Every action waits up to 10 seconds for its object, until it is enabled, and until no dialog is in its way. Checks wait as
  long for what they expect.
  `m.timeout = 20` changes that for the test, and `timeout=20` for one call.
- A check that fails is reported and the test goes on. An action that fails ends the test, and so does `waitFor` when its
  condition does not come true in time (`required=False` makes it return `False` instead).
- `click` works on any object: it chooses the entry of a menu, and clicks in the middle of what is no button.
- A query has to match exactly one object. `type` and `path` in it are regular expressions, `properties` have to be equal,
  and `"occurrence": 2` takes the second of the objects that match the rest. A query that can never match, because a key is
  misspelled or a pattern is no regular expression, is an error that says so.
- `m.waitForObject(query)` returns the object: read and set its properties and call its methods as Python attributes.

**Entries** of lists, tables, trees, combo boxes, tab bars and menus are named by what they say, the days of a calendar by their
date. In a tree or a menu the way to them is written with slashes, and a slash inside a text as `\/`. A backslash is a letter like
any other; only right before a slash it is written twice: `C:\\/Users` is `Users` below `C:\`.

```python
m.selectItem(names.peopleTable, "Alice")
m.setItemChecked(names.teamTree, "Development/Ada")
m.selectItem(names.menubar, "File/About")
m.selectItem(names.birthdayCalendar, "2026-12-19")
m.openContextMenu(names.peopleTable, "Alice")
m.dragDrop(names.availableList, names.chosenList, item="Reports")
m.compare(m.cell(names.peopleTable, "Alice", "Age"), "42")
m.checkTable(names.peopleTable, [["Alice", 42], ["Bob", 7]], columns=["Name", "Age"])
```

**The same test with many values.** `people.csv` (or `.tsv`, `.json`) lies beside the test, and its first line has the names. What
fails in a case is reported for that case, and the test goes on with the next:

```python
for person in m.dataset("people.csv"):
    with m.case(person["name"]):
        m.setText(names.nameEdit, person["name"])
        m.click(names.addButton)
        m.checkProperty(names.statusLabel, "text", f"Added {person['name']}")
```

**Dialogs that come now and then.** The handler is called when the dialog is there while an action or a check waits:

```python
m.whenAppears(names.updateDialog, lambda m: m.click(names.laterButton))
```

**Pictures.** `m.checkPicture(names.personForm, "empty form", tolerance=0.01, ignore=[names.clockLabel])` compares with
`pictures/empty form.png` of the suite. `tolerance` is the share of pixels that may differ, and `colorTolerance=3`
forgives small differences of a colour, as between two computers. While there is no such picture the
check fails and shows the actual one. `SPECTER_UPDATE_PICTURES=1` writes the pictures instead of comparing them. They depend on
the screen's scale, the fonts and the style, so compare them on the computer they come from.

**A second application.** `other = m.startApplication()` starts the suite's application once more, or another one by its path, and
`other` can do all that `m` can. What a test started ends with it.

### Before and after a test

A test is run in this order. Only `main` has to be there:

| | |
|---|---|
| `before_test(m)` | in `hooks.py`, for every test |
| `setup(m)` | in the test's file |
| `main(m)` | the test |
| `teardown(m)` | in the test's file; called whatever happened before, also after an error |
| `after_test(m)` | in `hooks.py`; like `teardown` |

`hooks.py` may also have `before_suite()` and `after_suite()`, without `m`. They are called once for a run, in a process
of their own, before the application is started and after it has ended. When `before_suite` fails, no test is run. When you
stop a test, `teardown` and `after_test` are not called.

### Tags, and tests to leave out

```python
TAGS = ["smoke", "login"]
SKIP = "needs a printer"
```

Both stand at the top of a test's file. They are read without running it, so they have to be plain texts, and not inside an
`if`. A file that is not Python yet has no tags that could be read: it always runs along, so that its mistake is told.

What only shows while the test runs is for `m.skip("only on Windows")`: the test ends there, `teardown` is called, and it counts
as skipped. That is meant for `setup` and the first lines of `main`.

### Warnings

While you write, what cannot work is underlined: text that is not Python, a method `m` does not have, too many or too few
arguments, a name that is not in the object map. Rest the pointer on it to read why, or go from one to the next with F4;
Ctrl+. writes what was probably meant. The file is only read for this, never run, and what cannot be told for certain is not
marked. A test with warnings can be run all the same.

### Debugging

Click beside a line number, or press F9, and the test stops there. A breakpoint can have a condition, such as `i == 3`: right
click it, or press Shift+F9. One on a line without code moves to the next line that has some. **Step through** stops at the first
line of the test.

While the test is paused, rest the pointer on a name to see its value, or ask for the value of any expression in the debugger
at the right. What you ask is not part of the result, but it is run: `m.click(…)` does click. An expression you **watch** is
asked for again at every pause. The debugger also lists all breakpoints of the suite; the button with the bug opens it when
nothing runs. Threads that a test starts are not stopped by breakpoints.

A test can also be run as a program, `python test_login.py`, with `SPECTER_SERVER_PORT` set to the port of an application
that has the server in it. Attaching and everything else is available as a library: `from specter import
attach_to_new_process`.

## Run tests without a window

```
uv run specter run path/to/suite --junit results.xml
```

| | |
|---|---|
| `--test NAME` | only this test; can be given more than once |
| `--tag smoke`, `--tag '~slow'` | only tests with this tag, or without it |
| `--timeout N`, `--retry N` | other values than the suite's |
| `--jobs N` | N tests at the same time, each in an application of its own; see below |
| `--strict` | a test that checked nothing has failed |
| `--junit FILE`, `--html FILE` | the results as XML for a CI server, and as one page with all pictures in it |
| `--trace` | a picture of the application after every step |
| `--update-pictures` | `checkPicture` saves the pictures it compares with |
| `--app FILE`, `--args "…"` | another application than the suite's, other arguments |
| `--folder FOLDER`, `--env NAME=VALUE` | where it runs, and a variable it gets; `--env` can be given more than once |
| `--library FILE` | the server library |
| `--start-timeout N` | another time than the suite's for the application to start |
| `--port N`, `--host H` | an application that is running already and has the server in it, also on another computer |

`specter run … --list` only tells which tests would run. `specter check path/to/suite` looks for mistakes in all files without
running them, the ones that the editor underlines, and ends with 1 when it finds some.

The exit code is 0 when every test passed or was skipped, 1 when some did not pass, and 2 when they could not be run or a
report could not be written. In the packaged Specter the command is `specter-cli run …`.

The files for the reports are tried before the first test runs, and what an earlier run has left there is removed.

What the application prints during a test is in `results/<run>/<test>.output.txt`. After a test the application is asked to
quit; it is ended when it still runs after 5 seconds (`"close_timeout"`), and so is everything it has started. A crash while it
closes is noted at the test. With `"restart": false`, an application that does not answer any more after a test is replaced by a
new one for the next.

**Several tests at the same time.** `--jobs 4` makes a long run shorter. Windows on one screen take the keyboard and the focus
from each other, though, so let them be drawn in memory: `--jobs 4 --env QT_QPA_PLATFORM=offscreen`. On Windows, where that
platform has no fonts, use it only for tests that do not depend on the focus. `before_suite` and `after_suite` are called once.
Tests that share a file or an account must not run together.

## Work with an AI assistant

`specter mcp` gives an AI assistant the tools to work with your application the way you do in the window or in a script: start
it or attach to it, look at its objects, click and type, check, record, write tests and run them. It speaks the Model Context
Protocol over stdin and stdout, so it works with Claude Code, Claude Desktop, VS Code, Cursor and others. The assistant starts
it by itself. For Claude Code, once:

```
claude mcp add specter -- /path/to/Specter/client/.venv/bin/specter mcp
```

For other programs, put this into their list of MCP servers:

```json
{ "mcpServers": { "specter": { "command": "/path/to/Specter/client/.venv/bin/specter", "args": ["mcp"] } } }
```

On Windows the program is `client\.venv\Scripts\specter.exe`, in the packaged Specter `specter-cli`.

Then ask, for example: *"Start build/bin/app with Specter, add a customer, and make a test of it"*, *"Run the suite and find out
why test_login fails"*, or *"The object map has broken queries. Mend them."*

| | |
|---|---|
| `--suite FOLDER` | open this suite; without it the one you used last |
| `--library FILE` | the server library, when the settings do not say it |
| `--alone` | never work in Specter's window |

**Two ways to work.** Without a window, the assistant has a Specter of its own, and an application it started ends with it. To
watch, and to work together, allow assistants in Specter's window: then both of you have the same application, recording and
suite, and the console shows what the assistant does. It is off until you allow it. With several windows open, an assistant
goes into the one that let assistants in last, and stays there. It does not open another suite while you have text in the
editor that is not saved.

**Its steps become a test.** What the assistant did and checked is kept, like a recording, and for each assistant by itself.
`save_steps_as_test` writes it into the suite, with names in the object map.

**Looking for the cause.** An assistant can run a test line by line (`debug_test`, `debug_step`, `debug_value`), compare what an
object shows with a table or a picture, see which tests pass only now and then (`test_results` with `history`), and take a new
picture as the right one.

**What you let in.** An assistant with these tools can do with the application what you can, write files of the suite, and run
Python on your computer (`run_python`). Tools that only look are marked as such, and so are those that can lose something, such
as `delete_test` or `leave_application`: your assistant's program can ask you before it uses them.

**Passwords.** What is in a password field is in no answer, not in the console and not in a test: a step that fills one in becomes
the same line with a note as in a recording. The assistant still knows the password you gave it.

## Settings

Specter keeps its settings, how its window looks and its log in `~/.specter`. Several can run at the same time: each writes only
what was changed in it, and has a log of its own: `app.log`, `app-2.log` and so on for the windows, `assistant.log` for an
assistant without a window.

The window is light or dark as your system is. The last button at the top chooses one of them.

| Variable | |
|---|---|
| `SPECTER_VIEWER_SERVER_DLL` | the server library, when none is chosen in the settings |
| `SPECTER_VIEWER_SERVER_HOST`, `SPECTER_VIEWER_SERVER_PORT` | where the server listens, as long as the settings do not say it (`127.0.0.1`, `5010`) |
| `SPECTER_SERVER_TOKEN` | in an application's environment: its server asks for this token. Specter finds it by itself when the application runs on the same computer; for another one it is typed into the dialog, or read from this variable in Specter's own environment (`specter run --port`) |
| `SPECTER_HOME` | another folder than `~/.specter` |
| `SPECTER_LOG_LEVEL`, `SPECTER_LOG_DIR`, `SPECTER_LOG_FILE` | the log of the server in the application, see [server/README.md](../server/README.md#logging) |

## Good to know

- **Passwords** are never recorded, as long as the field hides what is typed. The script gets
  `m.setText(names.x, '')  # TODO: …` for you to fill in, for example from an environment variable. "Show password" does
  not change that for a field that was hidden before. Everything else you type is recorded as it is: do not record other
  secrets.
- **Changing texts.** The query of a button contains its text. When the text is a counter or is translated, take it out
  of the query in the object map.
- **Dialogs.** An action that opens a modal dialog counts as done when the dialog is open. If it fails after that, only
  the server's log tells.
- **Files, colours and fonts.** While Specter is in an application, its dialogs for these are the ones of Qt, which look
  different from those of your system but can be recorded and used. `SPECTER_NATIVE_DIALOGS=1` among the application's
  variables brings the system's back; a test cannot reach them.
- **Lines drawn by hand.** A drag is replayed as a straight line from where it began to where it ended. A signature becomes
  a stroke.
- **Keys.** Keys with an effect the recorder does not know, such as Delete or Ctrl+F, are recorded as `m.keyClick`, and
  letters as `m.typeText`. Ctrl or Shift alone are not recorded.
- **The cursor.** Where the cursor is, and what is selected, is recorded as `m.setSelection` when it was done with the
  keys and the next step may depend on it. Going on typing does not, as `m.setText` writes the whole text.
- **Rich text** in a `QTextEdit` is replayed as plain text.
- **One recorder.** An application can be recorded by one Specter at a time.
