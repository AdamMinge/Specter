# Working on Specter

## Set up

Everything goes through one command in the folder of the repository, the same on Linux and on Windows: `./dev`. (In the old command
prompt of Windows leave out `./`.) It needs [uv](https://docs.astral.sh/uv/) or Python 3.10, and nothing has to be set up before: what it
cannot know, the first build asks.

| `./dev …` | |
|---|---|
| `run` | starts Specter, with `--fake` without a Qt application |
| `build` | builds the library as Release, with `--debug` as Debug |
| `test` | builds as Debug (as Release where the Qt is a Release build only) and runs all tests; `test server`, `test client` and `test app` run a part, `--browser` adds the client's tests in a browser |
| `package` | puts the packaged Specter and the library into `dist/Specter` |
| `setup` | says where the libraries and the compiler are, and writes `.vscode/` |
| `doctor` | shows what is there, what is missing, and what to do about it |
| `shell` | a terminal in which the compiler works |
| `clean` | deletes `build/` and `dist/`, with `--container` also the container's image and volume |

Every step is one line. A step that fails shows what the compiler or the test said; all of its output is in `build/logs/`. `--verbose`
shows everything as it comes, and so it is when the output goes into a file or a pipe. `NO_COLOR=1` switches colors off.

VS Code has the same as tasks, after `./dev setup`. Run it again after changing a template in `tools/vscode_templates/`. Where you have
changed a file in `.vscode/` yourself, it keeps yours beside the new one, with `.old` at the end. Your own environment variables belong
into `.vscode/env/specter.local.env`, which it never overwrites.

### The settings of your computer

There is one file for them, `CMakeUserPresets.json`, which is ignored by git. CMake, VS Code, Visual Studio and CLion read it as well. On
Linux with Docker it is not needed. This is all of it:

```json
{
  "version": 6,
  "configurePresets": [
    {
      "name": "local",
      "hidden": true,
      "toolset": { "value": "host=x64,version=14.50.35717", "strategy": "external" },
      "cacheVariables": {
        "DEPS_DIR": "C:/deps/win64",
        "VISUAL_STUDIO_DIR": "C:/Program Files/Microsoft Visual Studio/18/Professional",
        "WINDOWS_SDK_VERSION": "10.0.26100.0",
        "CMAKE_CXX_COMPILER": "cl"
      }
    },
    { "name": "local-debug", "displayName": "Debug (local)", "inherits": ["local", "debug"] },
    { "name": "local-release", "displayName": "Release (local)", "inherits": ["local", "release"] }
  ]
}
```

| | Which | `./dev setup …` |
|---|---|---|
| `DEPS_DIR` | the folder with Protobuf, gRPC and Qt 6 | `--deps <folder>` |
| `Qt6_ROOT` | the folder of Qt 6, when it is not in `DEPS_DIR` | `--qt <folder>` |
| `VISUAL_STUDIO_DIR` | the Visual Studio; without it the newest | `--visual-studio <folder>` |
| `WINDOWS_SDK_VERSION`, `toolset` | the Windows SDK and the version of Visual C++; without them the newest | |

- **The first build on Windows** writes it. It offers the folders with libraries that it finds beside the project or above it (named
  `deps…` or `dependencies…`), and looks into the one you choose before it goes on.
- **`./dev setup --deps <folder>`** changes this one value and leaves everything else in the file as you wrote it.
- **`./dev setup --renew`** writes the file anew, short and with the same values, and keeps the old one beside it.
- The values are remembered in `~/.specter/build.json`, so another copy of the repository on this computer asks nothing.
- **Without the file**, as on a build machine, `SPECTER_DEPS_DIR` and `SPECTER_QT_DIR` in the environment say the same. Nothing is asked there.

### What you need

- **For the client**: uv, which also brings the right Python, and Node.js 22.12 or newer.
- **For the server on Windows**: Visual Studio with C++ (the Build Tools are enough), and Qt 6, Protobuf and gRPC prebuilt in
  one folder. CMake 3.26 and Ninja come with Visual Studio.
- **For the server on Linux**: Docker. Or CMake 3.26, Ninja, a C++20 compiler, Qt 6, Protobuf and gRPC, from your
  distribution or prebuilt in one folder.

### Which library fits which application

The library becomes a part of the application, so it has to be built like the application:

| | Windows | Linux |
|---|---|---|
| Qt | the same major version, and not newer than the application's | the same |
| Debug or Release | the same: a Debug application takes `specter-d.dll`, with a Debug Qt | does not matter |
| Compiler | the same Visual C++ generation and runtime | GCC or Clang; the application's C++ library must not be older |

That is what `DEPS_DIR` and `VISUAL_STUDIO_DIR` are for: name those your applications are built with. The client looks into
both files before it puts one into the other, and says what does not fit.

### `DEPS_DIR`

One folder with `include/`, `lib/` and `bin/` (with `protoc` and `grpc_cpp_plugin`). Qt is in it, or in a folder in it, such as
`Qt_common/` or `6.8.2/msvc2022_64/`; or `Qt6_ROOT` names it. On Linux Qt may also come from the system. No CMake packages are needed for
Protobuf and gRPC.

Presets with the folders of a Windows computer do not count on Linux, so both systems can share one folder of the project.

### The container

`.devcontainer/Dockerfile` has Debian with Qt 6.8, gRPC as static libraries, CMake, Node.js, uv and a screen without a
monitor. `./dev` uses it on Linux when Qt and gRPC are not on the computer, and everywhere with `--container`. The folder of
the repository is the only one it gets. What was compiled or downloaded once stays in the volume `specter-dev-cache`.

- On Windows `./dev test --container` tests the server on Linux as well. A library for Windows cannot come from there.
- The library in `build/container-release` also works outside, on a system like Ubuntu 24.04, Debian 13 or newer (glibc 2.38) and
  with applications that have Qt 6.8 or newer. gRPC is in it.
- VS Code opens the project in it with "Reopen in Container". That writes `.vscode/` for the container; run `setup` on your
  computer when you work outside of it again.

## The client, day by day

`./dev run` and `./dev test client --browser` are all that is needed. Single steps run in `client/`:

| | |
|---|---|
| `uv run python scripts/build_web.py` | build the page; needed once, and after changes in `web/` |
| `uv run specter` | start Specter |
| `SPECTER_FAKE=1 uv run specter` | start it with the fake application, a suite for it, and a settings folder that is thrown away |
| `uv run python scripts/check.py` | all checks; `--e2e` also runs the tests in a browser |
| `uv run python scripts/gen_proto.py` | after a change of `server/proto/specter/specter.proto` |
| `uv run --group exe python scripts/build_exe.py` | package it, into `client/dist/Specter` |

To work on the page with live reload, start `uv run specter --serve-only`. It prints an address with a token. Then start
`npm run dev` in `client/web` with `SPECTER_DEV_API=http://127.0.0.1:<port>` and `SPECTER_DEV_TOKEN=<token>`.

## How it fits together

```
 Specter (one process)                                        the application under test
 ┌────────────────────────────────────────────┐               ┌──────────────────────────┐
 │ window (pywebview) ── HTTP + WebSocket ──►  │               │ your Qt application      │
 │   page: Svelte         local server: FastAPI │ ─── gRPC ───► │  + specter.dll / .so     │
 └───────────────────────────────┬────────────┘               └──────────────────────────┘
                                 │ JSON lines                              ▲
                     ┌───────────▼────────────┐                            │
                     │ one process per script │ ────────── gRPC ───────────┘
                     └────────────────────────┘
```

| Package in `client/packages/` | |
|---|---|
| `specter` | the library: start or attach, the protocol, recordings and the scripts made from them, the script API, suites and results |
| `specter-debugger` | runs a script in a process of its own, with breakpoints and stepping; runs a suite test by test |
| `specter-app` | the local server, the window, and the `specter` command |
| `specter-fake` | an application without Qt that speaks the server's protocol, for tests and for trying things out |

`client/web/` is the page. Its build goes into `specter-app`, which serves it.

**A script never runs inside Specter.** It can hang, crash or call `sys.exit`; only its own process ends. Stopping it asks
first and ends the process after a moment.

**The server owns the state, the page shows it.** Services in `specter_app/services/` hold what is true and publish changes
through the `EventHub`. When a page connects it gets `settings`, then the snapshot of every service, then `ready`; after
that only changes. A page that was too slow gets `resync` and connects again. So a reload, or a second browser, always shows
the same. Requests that change something answer with an error or with nothing; the change arrives as a message. An error has
a `code` when the page can act on it: `exists`, `changed`, `not_now`, or `cancelled`, which the user did and needs no message.

**One thing at a time.** Recording, running a script and running tests exclude each other (`services/activity.py`). While a
script or tests run, no other suite can be opened, no test deleted or renamed, and the application they work with cannot be
left for another one. Files can be saved meanwhile: each test reads its own file, `names.py` and its modules when it begins.

**Text that is not saved.** The page tells which files it has unsaved text of (`POST /api/ui/unsaved`). Opening another suite
or closing this one is refused then, unless the request says `anyway`, which the page does after it has asked the user.

**Who may talk to the local server.** It listens on 127.0.0.1 only and can run scripts, so every request needs the token of
this start, and the right `Host` and `Origin` (`SecurityMiddleware` in `specter_app/server.py`). The token is never logged.

**AI assistants.** `specter_app/mcp/` has the tools of `specter mcp`, in groups; a method marked with `@tool` is one, and its
docstring is what the assistant reads. They use the same services as the routes. An action goes through `m` of the script
library with the query a test would have, so a step that was kept works in a test as well. In an open window that lets
assistants in, `specter mcp` does every call there (`mcp/bridge.py`, `services/assistant.py`): it finds the window through
`~/.specter/assistant-<process>.json`, one for every window, whose token opens nothing but `/api/assistant/call`, `/cancel` and
`/leave`. Every assistant has a `Session` of its own (steps, refs, files it has read); only one at a time acts. A tool that waits
does it with `mcp/waiting.py`, so that it ends when the assistant gives up. `@tool` also says whether a tool only `reads` and
whether it `destroys` something.

**Requests that wait for the application** say `ASKS_THE_APPLICATION` (`routes/common.py`). They get a part of the threads, so that
an application that hangs does not keep the rest of Specter waiting.

**What the application under test gets.** The user's environment, without what Specter changed for its own window
(`specter/client/programs.py`). Start programs only with `programs.start`.

## Tests

| `./dev test …` | |
|---|---|
| `client` | types, lint, the Python tests, the tests of the page and of `./dev`; with `--browser` the page in a browser |
| `server` | the library's unit tests, in C++ |
| `app` | the client with a small Qt application and the library in it: `tests/application/` |

`--only <pattern>` runs some of them, and `--sanitize address,undefined` builds the server with sanitizers (not on Windows).
Leaks are not looked for then: Qt and the libraries of the system keep some things until the end.

The client's tests run against `specter-fake`, over real gRPC. No Qt is needed. What they cannot show is how the C++ server
behaves: `test app` does that. The two have to say the same: `tests/application/test_fake.py` asks both the same questions and
compares the answers. After a change of the protocol, or of what the server answers, change the fake too and add a question there.

`npm run screens` in `client/web` takes a picture of every panel in both themes (into `$SPECTER_SCREENS`, with a window
of `$SPECTER_SCREENS_WIDTH` pixels). The pictures in `docs/screenshots/` come from there: `2-recorder-dark`, `3-debugger-dark`
and `4-results-dark`.

## The server

`./dev` calls CMake, and so can you: in `./dev shell`, or in VS Code, which reads the same presets. At the end of configuring CMake says
which compiler, Qt and gRPC it has found, and which applications the library will fit.

| Presets | For |
|---|---|
| `debug`, `release` in `CMakePresets.json` | every system: the libraries of the system, or those that the environment names |
| `local-debug`, `local-release` in `CMakeUserPresets.json` | the same with the settings of your computer; `./dev` takes them when they are there. Presets that you have written yourself may also be called `Debug` and `Release` |

They build into `build/<preset>/`, and in the container into `build/container-<preset>/`.

| Option | |
|---|---|
| `SPECTER_BUILD_TESTS` | build the tests and the application for them; on in the debug presets |
| `SPECTER_WARNINGS_AS_ERRORS` | stop at a warning |
| `SPECTER_SANITIZE` | sanitizers, such as `address,undefined` |
| `SPECTER_ENABLE_CLANG_TIDY`, `SPECTER_ENABLE_CPPCHECK` | analyse the library's own sources while compiling them |
| `SPECTER_BUILD_DOCUMENTATION` | the target `specter_docs`, with Doxygen |

The library is in `build/<preset>/output/<config>/bin` (Linux: `lib`). Specter finds the newest one there by itself.

How the server works inside: [server/README.md](../server/README.md).

### `./dev` itself

`dev` and `dev.cmd` find a Python and start `dev.py`; `tools/devtools/` has the rest. It uses nothing but Python's own library, so that a
fresh copy works without downloading anything first. `ui.py` shows the steps (the scripts in `client/scripts/` use it, too), `read.py` gets
the progress and the errors out of what CMake, Ninja and the tests say, `setting.py` knows the settings. `tools/tests/` runs all of it also
as on the other system.

## Packaging

`build_exe.py` makes one folder with two programs: `Specter`, the window, and `specter-cli`, the same with a console. Every
test script also runs inside `specter-cli`, so the whole Python standard library is in it, but no other packages: tests
that need one run with `uv run specter`. The script tries out what it has built before it says that it is done.

- Build on the system it is for. On Windows the window uses the WebView2 that comes with Windows. On Linux Qt's browser
  engine is packed in, which makes the folder about 650 MB.
- On Linux with X11 (not Wayland) the computer needs the package `libxcb-cursor0`.
