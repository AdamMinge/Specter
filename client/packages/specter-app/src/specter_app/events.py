"""Messages for the page: services publish from any thread, every open page (a WebSocket) gets them in order."""
from __future__ import annotations

import asyncio
import itertools
import logging
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any, Protocol

log = logging.getLogger(__name__)

Message = dict[str, Any]
Send = Callable[[Message], None]

_QUEUE_SIZE = 2000
# Told to a page that fell so far behind that messages were lost: it connects again and so gets everything anew.
RESYNC: Message = {"type": "resync"}


def numbers() -> Iterator[int]:
    """Numbers for the pictures the page asks for by address. They begin with the time: a browser keeps a picture for good,
    so after a restart no address may be one that was used before."""
    return itertools.count(time.time_ns() // 1000)  # whole numbers in JavaScript until the year 2255


class Listener(Protocol):
    """Gets every message, on the thread that publishes it."""

    def send(self, message: Message) -> None: ...


class Subscription:
    """The messages for one page. Lives on the event loop it was made on."""

    def __init__(self) -> None:
        self.queue: asyncio.Queue[Message] = asyncio.Queue(_QUEUE_SIZE)
        self._loop = asyncio.get_running_loop()

    def _put(self, message: Message) -> None:
        if self.queue.full():
            while not self.queue.empty():
                self.queue.get_nowait()
            message = RESYNC
        self.queue.put_nowait(message)

    def send(self, message: Message) -> None:
        try:
            self._loop.call_soon_threadsafe(self._put, message)
        except RuntimeError:  # the loop is closed: the app is shutting down
            pass


class EventHub:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._listeners: set[Listener] = set()

    def subscribe(self) -> Subscription:
        subscription = Subscription()
        self.add(subscription)
        return subscription

    def add(self, listener: Listener) -> None:
        with self._lock:
            self._listeners.add(listener)

    def discard(self, listener: Listener) -> None:
        with self._lock:
            self._listeners.discard(listener)

    def publish(self, message: Message) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            listener.send(message)


class Service:
    """A part of the app with a state the page shows.

    State is changed and published under `_lock`, and `snapshot` describes it under the same lock: so a page that
    connects gets the state and then exactly the changes after it. Nothing that can take long is done under the lock.
    """

    def __init__(self, hub: EventHub):
        self._hub = hub
        self._lock = threading.RLock()

    def snapshot(self, send: Send) -> None:
        """Send messages that describe the whole state; they have the form of the messages about changes."""
        raise NotImplementedError


class Batcher:
    """Collects what happens often and calls `flush` at most once per `interval`, on a thread of its own.

    A `flush` that fails is logged; the next `poke` calls it again.
    """

    def __init__(self, interval: float, flush: Callable[[], None], name: str):
        self._interval = interval
        self._flush = flush
        self._wanted = threading.Event()
        self._closed = False
        threading.Thread(target=self._run, name=name, daemon=True).start()

    def poke(self) -> None:
        self._wanted.set()

    def close(self) -> None:
        self._closed = True
        self._wanted.set()

    def _run(self) -> None:
        while True:
            self._wanted.wait()
            if self._closed:
                return
            self._wanted.clear()
            try:
                self._flush()
            except Exception:
                log.exception("%s failed", threading.current_thread().name)
            time.sleep(self._interval)
