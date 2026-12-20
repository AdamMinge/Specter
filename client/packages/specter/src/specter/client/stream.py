import logging
import threading
from collections.abc import Callable
from typing import Any

import grpc

logger = logging.getLogger(__name__)


class StreamReader:
    """Reads a stream on a thread of its own, until the stream ends or `stop` is called."""

    def __init__(self, stream: Any, on_data: Callable[[Any], object] | None = None,
                 on_error: Callable[[Exception], object] | None = None, on_end: Callable[[], object] | None = None):
        self._iter = iter(stream)
        self._stream = stream
        self._on_data = on_data
        self._on_error = on_error
        self._on_end = on_end  # the other side ended it, without an error
        self.listened = threading.Event()  # the other side knows of the stream (or it has failed already)
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            self._stream.initial_metadata()  # the server sends it at once
        except Exception:  # reading tells what is wrong
            pass
        self.listened.set()
        while not self._stop_event.is_set():
            try:
                response = next(self._iter)
            except StopIteration:
                if not self._stop_event.is_set():
                    self._report_end()
                break
            except grpc.RpcError as e:
                if not self._stop_event.is_set():
                    self._report_error(e)
                break
            except Exception as e:
                if not self._stop_event.is_set():
                    self._report_error(e)
                break

            if self._on_data is None:
                continue

            try:
                self._on_data(response)
            except Exception:
                # A faulty handler must not silently kill the stream.
                logger.exception("Unhandled exception in stream data handler")

    def _report_error(self, error: Exception) -> None:
        logger.debug("Stream terminated with error: %r", error)
        if self._on_error:
            try:
                self._on_error(error)
            except Exception:
                logger.exception("Unhandled exception in stream error handler")

    def _report_end(self) -> None:
        if self._on_end:
            try:
                self._on_end()
            except Exception:
                logger.exception("Unhandled exception in stream end handler")

    def stop(self) -> None:
        self._stop_event.set()
        try:
            self._stream.cancel()
        except Exception:
            pass

        if threading.current_thread() is not self._thread:
            self._thread.join(timeout=2)

    def wait(self, timeout: float | None = None) -> bool:
        """Wait for the stream to end by itself; True if it finished."""
        self._thread.join(timeout=timeout)
        return not self._thread.is_alive()
