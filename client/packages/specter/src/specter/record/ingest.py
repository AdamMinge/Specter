from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import grpc
from google.protobuf import empty_pb2

from specter.client.client import Client, rpc_message
from specter.client.stream import StreamReader
from specter.client.utils import convert_from_value
from specter.proto.specter_pb2 import RecorderStartRequest
from specter.record.model import Event, ObjectRef, Recording

DRAIN_TIMEOUT_S = 5.0
LISTEN_TIMEOUT_S = 2.0
CALL_TIMEOUT_S = 10.0


class RecordingError(Exception):
    pass


class _Run:
    """State of one recording; bound to its reader so an old reader can never touch a new run."""

    def __init__(self) -> None:
        self.events: list[Event] = []
        self.errored = False


def event_from_proto(pb: Any) -> Event:
    return Event(
        seq=pb.seq,
        t_ms=pb.t_ms,
        action=pb.action,
        object=ObjectRef(pb.object.query, dict(pb.object.context)),
        args={k: convert_from_value(v) for k, v in pb.args.items()},
        raw=pb.raw,
    )


class RecordingSession:
    def __init__(
        self,
        client: Client,
        on_event: Callable[[Event], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        drain_timeout: float = DRAIN_TIMEOUT_S,
        on_end: Callable[[], None] | None = None,
    ):
        """`on_end` is called when the application ends the recording by itself; `stop` is still to be called then."""
        self._drain_timeout = drain_timeout
        self._run: _Run | None = None
        self._client = client
        self._on_event = on_event
        self._on_error = on_error
        self._on_end = on_end
        self._reader: StreamReader | None = None
        self._lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        return self._reader is not None

    def start(self, record_raw: bool = True, mouse_move_sample_ms: int = 30) -> None:
        if self._reader:
            raise RecordingError("recording already running")
        stub = self._client.recorder_stub
        try:
            ack = stub.Start(
                RecorderStartRequest(
                    record_raw=record_raw, mouse_move_sample_ms=mouse_move_sample_ms
                ),
                timeout=CALL_TIMEOUT_S,
            )
        except grpc.RpcError as e:
            raise RecordingError(f"The recording could not be started. {rpc_message(e)}") from e
        if not ack.ok:
            raise RecordingError(ack.error or "server refused to start recording")
        run = _Run()
        try:
            stream = stub.ListenEvents(empty_pb2.Empty())
            self._run = run
            self._reader = StreamReader(
                stream=stream,
                on_data=lambda pb: self._handle(run, pb),
                on_error=lambda e: self._handle_error(run, e),
                on_end=lambda: self._handle_end(run),
            )
        except Exception as e:
            self._best_effort_stop()
            raise RecordingError(f"failed to listen for events: {e}") from e
        # A `stop` that comes before the server knows who listens would lose what was recorded until then.
        self._reader.listened.wait(LISTEN_TIMEOUT_S)

    def _best_effort_stop(self) -> None:
        try:
            self._client.recorder_stub.Stop(empty_pb2.Empty(), timeout=CALL_TIMEOUT_S)
        except Exception:
            pass

    def _handle_error(self, run: _Run, error: Exception) -> None:
        run.errored = True
        if self._on_error:
            self._on_error(error)

    def _handle_end(self, run: _Run) -> None:
        if run is self._run and self._on_end:  # not asked for: `stop` lets go of the run first
            self._on_end()

    def _handle(self, run: _Run, pb: Any) -> None:
        event = event_from_proto(pb)
        with self._lock:
            run.events.append(event)
        if self._on_event:
            self._on_event(event)

    def stop(self) -> Recording:
        reader, self._reader = self._reader, None
        run, self._run = self._run, None
        if reader is None or run is None:
            raise RecordingError("recording is not running")
        try:
            ack = self._client.recorder_stub.Stop(empty_pb2.Empty(), timeout=CALL_TIMEOUT_S)
        except grpc.RpcError as e:
            reader.stop()
            raise RecordingError(f"The recording could not be stopped properly. {rpc_message(e)}") from e
        if not ack.ok:
            reader.stop()
            raise RecordingError(ack.error or "server refused to stop recording")
        truncated = False
        if not reader.wait(timeout=self._drain_timeout):  # server ends the stream once drained
            reader.stop()
            truncated = True
        with self._lock:
            meta = {"truncated": True} if truncated or run.errored else {}
            return Recording(events=list(run.events), meta=meta)
