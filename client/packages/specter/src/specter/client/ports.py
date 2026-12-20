"""Ports: which is free, and who listens on one. Two applications with the Specter server in them must not be mixed up."""
from __future__ import annotations

import os
import socket
from dataclasses import dataclass

import psutil

DEFAULT_PORT = 5010
HOST_ENV = "SPECTER_SERVER_HOST"
PORT_ENV = "SPECTER_SERVER_PORT"
# Set for an application, its server only answers those who send the same token.
TOKEN_ENV = "SPECTER_SERVER_TOKEN"
TOKEN_KEY = "specter-token"  # where a call has it


@dataclass(frozen=True)
class Listener:
    pid: int | None  # None: a process of another user, which the system does not name

    def describe(self) -> str:
        if self.pid is None:
            return "another program"
        try:
            return f"{psutil.Process(self.pid).name()} (PID {self.pid})"
        except psutil.Error:
            return f"process {self.pid}"


def listener_of(port: int) -> Listener | None:
    """Who listens on this TCP port of this computer, or None when nobody does (or the system does not tell)."""
    found = _listener_of(port)
    # The owner of a socket that was made while the system was asked is missing from the answer: ask once more.
    return _listener_of(port) if found is not None and found.pid is None else found


def _listener_of(port: int) -> Listener | None:
    try:
        connections = psutil.net_connections(kind="tcp")
    except (psutil.Error, OSError, RuntimeError):  # the last is what psutil raises where Windows refuses its table
        return None
    found = [c for c in connections if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == port]
    if not found:
        return None
    return Listener(next((c.pid for c in found if c.pid), None))


def is_free(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        if os.name == "posix":  # a port still in TIME_WAIT can be listened on; on Windows this would share a used one
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return False
        return True


class PortClaim:
    """A free port that no other Specter takes until this is closed: an application needs seconds until it listens on it.

    The claim is a UDP socket with the same number. The TCP port stays free for the application, and the claim ends with
    this process, however that ends.
    """

    def __init__(self, port: int, claim: socket.socket):
        self.port, self._claim = port, claim

    def close(self) -> None:
        self._claim.close()

    def __enter__(self) -> PortClaim:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _any_port(host: str) -> int:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def claim_port(host: str, preferred: int = DEFAULT_PORT) -> PortClaim:
    """Claim `preferred` when it is free, else (and for 0) a free port the system picks.

    Raises OSError when `host` is not an address of this computer.
    """
    for wanted in (preferred, *[0] * 20):
        port = wanted or _any_port(host)
        claim = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            claim.bind(("127.0.0.1", port))  # whatever `host` is, so that all of them see it
        except OSError:
            claim.close()
            continue
        if is_free(host, port):  # asked after claiming: whoever had it before may listen by now
            return PortClaim(port, claim)
        claim.close()
    raise OSError(f"no free port was found on {host}")


def choose_port(host: str, preferred: int = DEFAULT_PORT) -> int:
    """The port `claim_port` finds, for someone who does not need it to stay free."""
    with claim_port(host, preferred) as claim:
        return claim.port


def port_of_process(pid: int, default: int = DEFAULT_PORT) -> int:
    """The port the server of a running application will use: its own SPECTER_SERVER_PORT, else `default`."""
    try:
        port = int(psutil.Process(pid).environ().get(PORT_ENV, ""))
    except (psutil.Error, OSError, ValueError):
        return default
    return port if 0 < port <= 65535 else default
