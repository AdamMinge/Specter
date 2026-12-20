"""Tools for the application: starting it, attaching to it, and what state everything is in."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from specter.client import Program
from specter.client.program import read_program
from specter_app.errors import AppError, Missing, NotNow
from specter_app.mcp.session import Group, tool
from specter_app.services.connection import processes

MAX_PROCESSES = 40


class Application(Group):
    @tool("What is going on", reads=True)
    def status(self) -> str:
        """Tell the state of everything: the connected application and its open windows, the open suite, a recording or
        test that runs, and the steps you have done so far. A good first call."""
        ctx = self.ctx
        lines = [self._connection()]
        if ctx.connection.state()["state"] == "connected":
            ctx.objects.settle(timeout=1)
            lines += [f"  open: {self.lookup.line(n)}" for n in self.lookup.windows()]
            info = ctx.connection.client.info()
            lines.append(f"  server {info.version or 'of an older Specter'}" + (f", Qt {info.qt_version}" if info.qt_version else ""))
        suite = ctx.suites.current
        if suite is None:
            recent = ctx.settings.value.recent_suites
            lines.append("Suite: none is open (open_suite)." + (f" Used before: {', '.join(recent[:3])}" if recent else ""))
        else:
            lines.append(f"Suite: {suite.path} with {len(suite.tests())} tests, for "
                         f"{suite.app_path() or 'no application of its own (set_suite_application)'}")
        if ctx.recorder.recording:
            lines.append("A recording is running (stop_recording).")
        elif count := ctx.recorder.unsaved:
            lines.append(f"A recording with {count} steps is not saved yet (stop_recording shows it, save_recording_as_test saves it).")
        script = ctx.scripts.state()
        if script["state"] != "idle":
            lines.append(f"{script['name']} is {script['state']} at {script['file']}:{script['line']}.")
        run = ctx.runs.state()
        if run is not None and run["state"] == "running":
            lines.append(f"Tests are running, now {run['current']} (test_results).")
        if count := len(self.session.steps):
            lines.append(f"Your steps: {count} (show_steps; save_steps_as_test makes a test of them).")
        lines.append("You share Specter's window with the user." if ctx.window is not None or ctx.assistant.token
                     else "You work without Specter's window.")
        settings = ctx.settings.describe()
        if not settings["library_exists"] and not ctx.fake:
            lines.append(f"The Specter server library {settings['library_used'] or ''} was not found, so no application can "
                         "be started or attached to. Ask the user to set it in Specter's settings, or to start "
                         "`specter mcp --library FILE`.".replace("  ", " "))
        return "\n".join(lines)

    def _connection(self) -> str:
        state = self.ctx.connection.state()
        app = state["app"]
        if state["state"] == "connected":
            how = "started by Specter" if app["launched"] else "attached to; it runs on when Specter leaves it"
            return f"Connected to {app['name']} ({_place(app)}), {how}."
        if state["state"] == "connecting":
            return str(state["message"])
        told = f" {state['message']}" if state["message"] else ""
        return f"Not connected to an application (start_application, or attach_to_application).{told}"

    @tool("List the running programs", reads=True)
    def list_processes(self, filter: str = "") -> str:
        """List running programs that Specter can attach to, the newest first. `filter`: a part of the name or path."""
        found = [p for p in processes() if filter.lower() in f"{p['name']} {p['path']}".lower()]
        lines = [f"{p['pid']}  {p['name']}  {p['path']}" for p in found[:MAX_PROCESSES]]
        if len(found) > MAX_PROCESSES:
            lines.append(f"… and {len(found) - MAX_PROCESSES} more; give a filter")
        return "\n".join(lines) or f"No running program has {filter!r} in its name or path."

    @tool("Start an application")
    def start_application(self, path: str = "", arguments: str = "", subprocess: str = "", folder: str = "",
                          environment: dict[str, str] | None = None, start_timeout: float | None = None) -> str:
        """Start a Qt application with Specter's server in it, and connect to it. The application Specter was connected to
        before is left, and ended if Specter had started it.

        path: the program. Without it the open suite's application is started, else the one that was started last.
        arguments: its command line arguments, as one text.
        subprocess: the name of the process to connect to, when the program only starts another one that has the windows.
        folder: where it runs; the folder it is in when you say nothing.
        environment: variables it gets beside the user's own, with ${NAME} for the value of one of those.
        start_timeout: how many seconds it may take until it can be tested; 30, or what the suite says, when you say nothing.
        """
        program = Program(path, arguments, subprocess, folder, environment or {})
        if not path:
            program = self._usual(program)
        if start_timeout is not None:
            program.start_timeout = start_timeout
        before = self.ctx.connection.state()
        self.ctx.connection.may_leave()
        if before["state"] == "connected" and before["app"]["launched"]:
            self.ctx.connection.disconnect(stop_app=True)
        self.ctx.connection.launch(program)
        return self._arrived()

    def _usual(self, asked: Program) -> Program:
        """The suite's application or the last one, with what was asked for instead of its own."""
        suite = self.ctx.suites.current
        usual = Program() if suite is None else suite.program()
        if not usual.path and (recent := self.ctx.settings.value.recent_apps):
            usual = read_program(Program, recent[0])[0]
        if not usual.path:
            raise AppError("Say which program to start: path.")
        return Program(usual.path, asked.args or usual.args, asked.subprocess or usual.subprocess, asked.folder or usual.folder,
                       {**usual.environment, **asked.environment}, usual.start_timeout, usual.close_timeout)

    @tool("Attach to a running application")
    def attach_to_application(self, process: str = "", address: str = "", token: str = "") -> str:
        """Connect to a Qt application that runs already. Say one of the two:

        process: its number (pid), or its name when only one program has it; list_processes tells both. Specter's server is
        put into it.
        address: host:port, for an application that has the server in it already, as on another computer or in a container.
        token: with an address, when the server there asks for one (SPECTER_SERVER_TOKEN in that application's environment).
        """
        if bool(process.strip()) == bool(address.strip()):
            raise AppError("Say either the process or the address of the application.")
        if address.strip():
            host, _, port = address.strip().rpartition(":")
            if not host or not port.isdecimal() or not 0 < int(port) <= 65535:
                raise AppError(f"{address} is no address, like 127.0.0.1:5010.")
            self.ctx.connection.reach(host, int(port), token)
            return self._arrived()
        given = process.strip()
        if given.isdigit():
            pid = int(given)
        else:
            names = (given.lower(), f"{given.lower()}.exe")
            found = [p for p in processes() if p["name"].lower() in names or os.path.basename(p["path"]).lower() in names]
            if not found:
                raise Missing(f"No program called {given} is running. list_processes tells which are.")
            if len(found) > 1:
                raise AppError(f"{len(found)} programs are called {given}. Say which by its number:\n"
                               + "\n".join(f"  {p['pid']}  {p['path']}" for p in found[:MAX_PROCESSES]))
            pid = found[0]["pid"]
        self.ctx.connection.attach(pid)
        return self._arrived()

    def _arrived(self) -> str:
        self.ctx.objects.settle(quiet=0.3, timeout=5)
        app = self.ctx.connection.state()["app"] or {}
        self.ctx.assistant.did(f"connected to {app.get('name', 'the application')}")
        windows = self.lookup.windows()
        lines = [self._connection(), *(f"  open: {self.lookup.line(n)}" for n in windows)]
        if not windows:
            lines.append("It shows no window yet. Call status again in a moment.")
        return "\n".join(lines)

    @tool("Leave or end the application", destroys=True)
    def leave_application(self, end: bool | None = None) -> str:
        """Disconnect from the application.

        end: whether it is ended too. Without it: an application that Specter started is ended, one that Specter attached
        to goes on running. One that Specter attached to is only asked to quit: it may ask the user whether to save.
        """
        state = self.ctx.connection.state()
        if state["state"] != "connected":
            raise NotNow("Specter is not connected to an application.")
        app: dict[str, Any] = state["app"]
        stop = app["launched"] if end is None else end
        left = self.ctx.connection.disconnect(stop_app=stop)
        name = Path(app["name"]).name
        self.ctx.assistant.did(f"left {name}")
        if left:
            return f"Disconnected. {left}"
        return f"{name} was ended." if stop else f"Disconnected. {name} goes on running ({_place(app)})."


def _place(app: dict[str, Any]) -> str:
    return f"at {app['host']}:{app['port']}" if app["elsewhere"] else f"process {app['pid']}"
