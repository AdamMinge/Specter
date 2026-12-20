"""The container of `.devcontainer/`: Qt, gRPC and all tools. Its image is built when it is needed for the first time."""
from __future__ import annotations

import csv
import hashlib
import io
import os
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath

from devtools import read, ui
from devtools.presets import OF_CONTAINER, PREFIX, ROOT, WINDOWS, Problem

NAME = "specter-dev"
CACHE = "specter-dev-cache"  # a volume: what was compiled or downloaded once
ANSWER_S = 30


def problem() -> str:
    """Why containers cannot be used, or nothing when they can."""
    if shutil.which("docker") is None:
        return "Docker is not installed (https://docs.docker.com/get-started/get-docker/)"
    try:
        done = subprocess.run(["docker", "version", "--format", "{{.Server.Os}}"], capture_output=True, encoding="utf-8",
                              errors="replace", check=False, timeout=ANSWER_S)
    except subprocess.TimeoutExpired:
        return f"Docker did not answer within {ANSWER_S} seconds"
    if done.returncode:
        said = (done.stderr.strip().splitlines() or ["is it running?"])[-1]
        if "permission denied" in said.lower():
            return "Docker does not let you in: add yourself to its group (sudo usermod -aG docker $USER), and log in again"
        return f"Docker does not answer: {said}"
    return "" if done.stdout.strip() == "linux" else "Docker is set to Windows containers; it has to be set to Linux containers"


def image_name(root: Path = ROOT) -> str:
    """It changes with the Dockerfile, so an old image is never used for a new one."""
    content = (root / ".devcontainer" / "Dockerfile").read_bytes().replace(b"\r\n", b"\n")
    return f"{NAME}:{hashlib.sha256(content).hexdigest()[:12]}"


def has_image() -> bool:
    return subprocess.run(["docker", "image", "inspect", image_name()], capture_output=True, check=False).returncode == 0


def image() -> str:
    name = image_name()
    if not has_image():
        ui.say("  The container is made once on this computer. That takes a while, because gRPC is compiled for it.")
        if ui.run("Make the container", ["docker", "build", "-t", name, str(ROOT / ".devcontainer")], read.Docker()):
            raise Problem("The container could not be made.")
    return name


def _mount(**values: object) -> list[str]:
    """Docker reads the value as a line of CSV: a folder with a comma in its name has to be in quotes."""
    line = io.StringIO()
    csv.writer(line, lineterminator="").writerow([f"{key}={value}" for key, value in values.items()])
    return ["--mount", line.getvalue()]


def command(image: str, arguments: list[str], terminal: bool, interactive: bool, environment: dict[str, str] | None = None) -> list[str]:
    """`docker run …` for a command in the project's folder."""
    inside = PurePosixPath("/specter") if WINDOWS else PurePosixPath(ROOT)  # the same paths, where the system has such paths
    run = ["docker", "run", "--rm", "--init", *_mount(type="bind", source=ROOT, target=inside), "--workdir", str(inside),
           *_mount(type="volume", source=CACHE, target="/cache"),
           # What npm and uv install is for one system: it must not get into the folders of the computer around.
           "--tmpfs", f"{inside}/client/web/node_modules:exec,mode=1777",  # with --mount nothing in it could be executed
           "--env", f"UV_PROJECT_ENVIRONMENT={inside}/build/container-python", "--env", f"CCACHE_BASEDIR={inside}", "--env", "HOME=/tmp",
           "--env", f"{PREFIX}={OF_CONTAINER}",
           "--cap-add", "SYS_PTRACE", "--security-opt", "seccomp=unconfined",  # to put the library into a running process
           "--security-opt", "label=disable", "--shm-size", "1g"]
    for name, value in (environment or {}).items():
        run += ["--env", f"{name}={value}"]
    if not WINDOWS and sys.platform != "win32":  # the same twice: the second one is for mypy
        run += ["--user", f"{os.getuid()}:{os.getgid()}"]
    if terminal:
        run += ["--tty"]
    if interactive:
        run += ["--interactive"]
    return [*run, image, *arguments]


def run(arguments: list[str], interactive: bool = False) -> int:
    (ROOT / "client" / "web" / "node_modules").mkdir(exist_ok=True)  # else Docker makes it, and it belongs to root
    terminal = interactive or sys.stdout.isatty()
    return subprocess.run(command(image(), arguments, terminal, interactive, ui.environment()), check=False).returncode


def clean() -> None:
    names = subprocess.run(["docker", "image", "ls", NAME, "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True,
                           check=False).stdout.split()
    for command in ([["docker", "image", "rm", *names]] if names else []) + [["docker", "volume", "rm", "--force", CACHE]]:
        done = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", check=False)
        if done.returncode:
            raise Problem(f"The container cannot be deleted: {done.stderr.strip()}")
