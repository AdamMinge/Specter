"""`python -m specter_fake`: the fake application as a program of its own, with a server on SPECTER_SERVER_PORT."""
from __future__ import annotations

import argparse
import os
import signal
import threading
import time
from collections.abc import Callable

from specter.client.ports import DEFAULT_PORT, HOST_ENV, PORT_ENV, TOKEN_ENV
from specter_fake.app import FakeApp, end_soon
from specter_fake.server import FakeServer
from specter_fake.user import FakeUser


def _later(seconds: float, what: Callable[[], object]) -> None:
    timer = threading.Timer(seconds, what)
    timer.daemon = True
    timer.start()


def _crash() -> None:
    os.kill(os.getpid(), getattr(signal, "SIGKILL", signal.SIGTERM))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="specter-fake", description=__doc__)
    parser.add_argument("--port", type=int, default=int(os.environ.get(PORT_ENV) or DEFAULT_PORT))
    parser.add_argument("--user", action="store_true", help="someone uses the application while Specter records or picks")
    parser.add_argument("--pace", type=float, default=0.4, help="seconds between the things that user does")
    parser.add_argument("--objects", type=int, default=0, help="this many more objects in the tree")
    parser.add_argument("--start-after", type=float, default=0, help="seconds until the server listens")
    parser.add_argument("--crash-after", type=float, default=0, help="end with a crash after this many seconds")
    parser.add_argument("--exit", type=int, default=None, help="do nothing but end with this exit code")
    parser.add_argument("--exit-after", type=float, default=0, help="with --exit: run for this many seconds before")
    parser.add_argument("--on-quit", choices=("end", "stay", "crash"), default="end", help="what it does when it is asked to end")
    parser.add_argument("--hang-after", type=float, default=0, help="answer nothing any more after this many seconds")
    parser.add_argument("--dialog-after", type=float, default=0, help="open a dialog nobody asked for after this many seconds")
    parser.add_argument("--say", default="", help="print this when it starts")
    parser.add_argument("--old", action="store_true", help="behave like a server without anything the protocol got later")
    parser.add_argument("--reuse-ids", action="store_true", help="give new objects the ids of removed ones")
    args = parser.parse_args(argv)
    if args.say:
        print(args.say, flush=True)
    if args.exit is not None and not args.exit_after:
        raise SystemExit(args.exit)
    if args.exit is not None:
        _later(args.exit_after, lambda: os._exit(args.exit))
    if args.crash_after:
        _later(args.crash_after, _crash)
    time.sleep(args.start_after)
    quit = {"end": end_soon, "stay": lambda code: None, "crash": lambda code: _later(0.05, _crash)}[args.on_quit]
    app = FakeApp(args.objects, quit, reuse_ids=args.reuse_ids)
    if args.hang_after:
        _later(args.hang_after, lambda: app.lock.acquire() and threading.Event().wait())
    if args.dialog_after:
        _later(args.dialog_after, app.offer_update)
    server = FakeServer(app, os.environ.get(HOST_ENV, "127.0.0.1"), args.port, old=args.old, token=os.environ.get(TOKEN_ENV, ""))
    server.start()
    if args.user:
        FakeUser(server, args.pace)
    threading.Event().wait()


if __name__ == "__main__":
    main()
