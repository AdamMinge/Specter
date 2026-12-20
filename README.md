# Specter

Specter tests desktop applications made with Qt through their own objects, not through pixels. It puts a small server into a
running Qt 6 application, shows every widget with its properties and methods, records what you do as a readable Python script,
and replays it with checks: one test while you write it, or a whole suite on a build server.

![Specter with a recording: the object tree, the picture of the application, the properties of the selected object, the recorded steps and the script made from them](docs/screenshots/recorder.png)

- **Inspect.** The object tree, a live picture of the application, and the properties and methods of the selected object.
  Pick an object in the picture, or by pointing at it in the application.
- **Record.** Every step appears while you work: `m.setText(names.nameEdit, 'Alice')`. Add checks, comments and pictures,
  change steps, replay them, and save it all as a test.
- **Write and debug.** An editor that knows the script's calls and marks mistakes while you type, with breakpoints, stepping and
  the values of variables.
- **Run.** A fresh application for every test, several tests at a time, and results that begin with what went wrong: expected,
  actual, the line, and a picture of the application at that moment.
- **Keep it working.** All tests name their objects in one object map. When a widget has changed, point at the new one once, and
  every test finds it again.
- **Work with an AI assistant.** Claude Code and others get the same tools: they use your application, check it and write tests.

## Try it

You need [uv](https://docs.astral.sh/uv/) and Node.js 22.12 or newer. Then, in the folder of the repository, on Linux and in PowerShell
alike:

```
./dev run --fake
```

This starts Specter with an application that only pretends to be one, so you need neither Qt nor anything compiled. Press
**Connect…** and **Start**, then **Record**: the steps of a pretended user appear.

## Test your own application

1. **Build the library** that goes into your application. On Linux Docker is all it needs; on Windows it asks once where your Qt
   is. It has to fit the application, see [below](#build-the-library).

   ```
   ./dev build
   ```

   For an application built as Debug on Windows, add `--debug`.
2. **Start Specter**. It finds the newest library that was built here; another one can be chosen in its settings.

   ```
   ./dev run
   ```

3. Press **Connect…**, choose your application and start it, or attach to one that is running.
4. Press **Record**, use your application, and press **Stop**. For a check, select an object and press the check mark beside
   one of its properties.
5. **Save as test…** puts it into a suite, a folder that you can keep under version control. **Run tests** runs the suite.

## What a test looks like

```python
from specter import ScriptModule
import names


def main(m: ScriptModule):
    m.setText(names.nameEdit, "Alice")
    m.setValue(names.ageSpin, 42)
    m.selectItem(names.roleCombo, "Designer")
    m.click(names.addButton)
    m.checkProperty(names.statusLabel, "text", "Added Alice")
    m.compare(m.cell(names.peopleTable, "Alice", "Role"), "Designer")
```

`names.py` is the object map: what stands behind `names.addButton` is written there once. Every action waits until its object is
there and can be used, and every check until it comes true, so a test needs no pauses.
[All calls](client/README.md#write-tests)

<table>
<tr><th width="50%">Stopped at a breakpoint</th><th width="50%">A failed check</th></tr>
<tr>
<td><a href="docs/screenshots/debugger.png"><img src="docs/screenshots/debugger.png" alt="The editor with a test that is paused at a breakpoint, beside it the variables, the call stack and the breakpoints"></a></td>
<td><a href="docs/screenshots/results.png"><img src="docs/screenshots/results.png" alt="The results of a run: the failed check with the expected and the actual text, and a picture of the application at that moment"></a></td>
</tr>
</table>

## Without a window

```
uv run --project client specter check path/to/suite
uv run --project client specter run path/to/suite --junit results.xml --html report.html
```

`check` finds mistakes in the files without running them. `run` runs the tests and ends with 0 when all of them passed, with 1
when some did not, and with 2 when they could not be run. `--tag`, `--jobs`, `--retry` and more:
[Run tests without a window](client/README.md#run-tests-without-a-window).

For an AI assistant, `specter mcp` is a server for the Model Context Protocol. In Claude Code, add it once:

```
claude mcp add specter -- /path/to/Specter/client/.venv/bin/specter mcp
```

On Windows the program is `client\.venv\Scripts\specter.exe`. What an assistant can do, and what you let in with it:
[Work with an AI assistant](client/README.md#work-with-an-ai-assistant).

## What it works with

- **Applications:** Qt 6 with widgets (`QWidget`), on Windows and Linux. Not Qt 5, Qt Quick (QML) or web pages.
- **The library:** `specter.dll`, on Linux `libspecter.so`. It becomes a part of the application, so it has to be built like it.
- **Where the application runs:** on your computer, or [by its address](client/README.md#connect) on another one, on a device or
  in a container.

Whoever reaches the server in an application can use that application. It listens on your own computer only, unless you say
otherwise, and [can ask for a token](client/README.md#connect).

## Build the library

```
./dev build
./dev doctor
```

`build` is one command on both systems. `doctor` shows what your computer has for it, what it lacks, and what to do about it.

**On Windows** the library is built with the Qt and the Visual Studio of your application, and as Debug (`--debug`) or Release like
it. The first build asks for the folder with your prebuilt Qt 6, Protobuf and gRPC, and finds Visual Studio by itself. Your answers are
kept as `DEPS_DIR` and `VISUAL_STUDIO_DIR` in `CMakeUserPresets.json`; a file that you have already is used as it is. To change one:

```
./dev setup --deps C:/deps/win64
./dev setup --visual-studio "C:/Program Files/Microsoft Visual Studio/18/Professional"
```

No special terminal is needed, and in the old command prompt it is `dev build`, without `./`.

**On Linux** Docker is enough. Where Qt and gRPC are not installed, the library is built in a container that has everything; the first
time that container is made, which takes a while because gRPC is compiled for it. That library fits applications with
Qt 6.8 or newer, on a system like Ubuntu 24.04, Debian 13 or newer. For others, build with your own Qt and gRPC: name their folder
with `./dev setup --deps <folder>`, or install them from your distribution.

[Which library fits which application](docs/development.md#which-library-fits-which-application)

## Work on Specter

| Command | What it does |
|---|---|
| `./dev test` | runs all tests: the server, the client, and both together with a real Qt application |
| `./dev package` | puts Specter and the library into `dist/Specter`, a folder that runs without Python |

| Folder | What is in it |
|---|---|
| [client/](client/) | Specter itself: the window, the `specter` command and the Python library for scripts |
| [server/](server/) | the C++/Qt library that goes into the application under test |
| [tests/application/](tests/application/) | the tests of both together |
| [dev](dev), [dev.cmd](dev.cmd), [tools/](tools/) | `./dev`, the one command to build, test, start and package all of it |
| [CMakePresets.json](CMakePresets.json), [cmake/](cmake/) | the build of the server |
| [.devcontainer/](.devcontainer/) | Qt, gRPC and all tools in a container, also for VS Code |

## Read on

| Document | What it tells |
|---|---|
| [client/README.md](client/README.md) | the manual: recording, suites, everything a script can do, settings |
| [docs/development.md](docs/development.md) | setting up, how it fits together, tests, packaging |
| [server/README.md](server/README.md) | how the library works inside, its variables, all recorded actions, known limitations |
