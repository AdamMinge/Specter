"""Host names as gRPC wants them, from a string or from an object like QHostAddress (what old scripts pass)."""
from __future__ import annotations

import ipaddress
from typing import Protocol

import psutil


class HasToString(Protocol):
    def toString(self) -> str: ...


Host = str | HasToString


def host_text(host: Host) -> str:
    return host if isinstance(host, str) else host.toString()


def ip_address(text: str) -> str:
    """The address for the server in the application, which takes no names; raises ValueError for anything else."""
    text = text.strip().strip("[]")
    if text.lower() == "localhost":
        return "127.0.0.1"
    try:
        return str(ipaddress.ip_address(text))
    except ValueError:
        raise ValueError(f"{text} is not an IP address, like 127.0.0.1.") from None


def address(host: Host, port: int) -> str:
    """`host:port`, an IPv6 address in brackets."""
    text = host_text(host).strip("[]")
    return f"[{text}]:{port}" if ":" in text else f"{text}:{port}"


def is_this_computer(host: str) -> bool:
    """Whether a host in an address is the computer this runs on."""
    text = host.strip("[]")
    if text.lower() == "localhost":
        return True
    try:
        wanted = ipaddress.ip_address(text)
    except ValueError:
        return False
    return wanted.is_loopback or any(a.address.split("%")[0] == str(wanted)
                                     for found in psutil.net_if_addrs().values() for a in found)
