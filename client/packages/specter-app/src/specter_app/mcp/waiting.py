"""Waiting for something, for as long as the assistant waits for the answer."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import anyio
import anyio.to_thread

# The longest `timeout` of a tool. Nobody can do anything else in the application meanwhile, and an assistant can ask again.
MAX_TIMEOUT_S = 120.0
STEP_S = 0.2

_given_up: ContextVar[threading.Event | None] = ContextVar("given_up", default=None)


class GivenUp(Exception):
    """Nobody waits for the answer any more."""


async def in_a_thread(work: Callable[[], Any], limiter: anyio.CapacityLimiter) -> Any:
    """The answer of `work`. When the one who asked gives up, this ends at once, and `work` at the next `go_on` in it."""
    given_up = threading.Event()
    before = _given_up.set(given_up)  # the thread gets it with the context
    try:
        return await anyio.to_thread.run_sync(work, abandon_on_cancel=True, limiter=limiter)
    except BaseException:
        given_up.set()
        raise
    finally:
        _given_up.reset(before)


def go_on() -> None:
    """For everything that waits or goes round in circles: raises `GivenUp` when it is for nothing."""
    if (given_up := _given_up.get()) is not None and given_up.is_set():
        raise GivenUp


def until(wait: Callable[[float], bool], seconds: float) -> bool:
    """`wait(seconds)`, such as that of an event, in steps."""
    deadline = time.monotonic() + seconds
    while not wait(max(0.0, min(STEP_S, deadline - time.monotonic()))):
        go_on()
        if time.monotonic() >= deadline:
            return False
    return True


@contextmanager
def holding(lock: Any) -> Iterator[None]:
    while not lock.acquire(timeout=STEP_S):
        go_on()
    try:
        yield
    finally:
        lock.release()
