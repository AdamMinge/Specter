import time

import grpc
import pytest
from google.protobuf.struct_pb2 import ListValue, Struct, Value

from specter.proto.specter_pb2 import RecordedEvent
from specter.record.actions import KNOWN_ACTIONS, META_ACTIONS
from specter.record.ingest import RecordingError, RecordingSession, event_from_proto


def test_event_from_proto_converts_numbers_strings_bools():
    pb = RecordedEvent(seq=3, t_ms=77, action="setText", raw=False)
    pb.object.query = '{"type":"QLineEdit"}'
    pb.object.context["objectName"] = "name"
    pb.args["text"].CopyFrom(Value(string_value="Alice"))
    pb.args["row"].CopyFrom(Value(number_value=2.0))
    pb.args["extend"].CopyFrom(Value(bool_value=True))

    ev = event_from_proto(pb)

    assert (ev.seq, ev.t_ms, ev.action, ev.raw) == (3, 77, "setText", False)
    assert ev.object.query == '{"type":"QLineEdit"}'
    assert ev.object.context == {"objectName": "name"}
    assert ev.args == {"text": "Alice", "row": 2, "extend": True}
    assert isinstance(ev.args["row"], int)  # integral doubles become ints


def test_event_from_proto_null_list_struct_and_fraction():
    pb = RecordedEvent(seq=1, action="setValue")
    pb.args["nothing"].CopyFrom(Value(null_value=0))
    pb.args["frac"].CopyFrom(Value(number_value=1.5))
    pb.args["items"].CopyFrom(
        Value(list_value=ListValue(values=[Value(number_value=1.0), Value(string_value="a")]))
    )
    s = Struct()
    s.fields["k"].CopyFrom(Value(number_value=3.0))
    pb.args["st"].CopyFrom(Value(struct_value=s))

    ev = event_from_proto(pb)

    assert ev.args["nothing"] is None
    assert ev.args["frac"] == 1.5
    assert ev.args["items"] == [1.0, "a"]
    assert ev.args["st"] == {"k": 3.0}


def test_meta_actions_not_known():
    assert not set(META_ACTIONS) & set(KNOWN_ACTIONS)


class FakeRpcError(grpc.RpcError):
    pass


class Ack:
    def __init__(self, ok=True, error=""):
        self.ok, self.error = ok, error


class FakeStream:
    def __init__(self, events, error=None):
        self._events, self._error = events, error
        self.cancelled = False

    def __iter__(self):
        yield from self._events
        if self._error:
            raise self._error

    def cancel(self):
        self.cancelled = True


class FakeStub:
    def __init__(self, events=(), stream_error=None, start_ack=None, stop_ack=None, stop_raises=None):
        self.events, self.stream_error = list(events), stream_error
        self.start_ack, self.stop_ack = start_ack or Ack(), stop_ack or Ack()
        self.stop_raises = stop_raises
        self.start_requests = []
        self.stream = None

    def Start(self, request, timeout=None):
        self.start_requests.append(request)
        return self.start_ack

    def ListenEvents(self, _):
        self.stream = FakeStream(self.events, self.stream_error)
        return self.stream

    def Stop(self, _, timeout=None):
        if self.stop_raises:
            raise self.stop_raises
        return self.stop_ack


class FakeClient:
    def __init__(self, stub):
        self.recorder_stub = stub


def _pb(seq, action="click"):
    return RecordedEvent(seq=seq, t_ms=seq, action=action)


def test_session_start_stop_collects_events():
    stub = FakeStub(events=[_pb(1), _pb(2)])
    seen = []
    session = RecordingSession(FakeClient(stub), on_event=seen.append)
    assert not session.is_running
    session.start(record_raw=False, mouse_move_sample_ms=10)
    assert session.is_running
    assert stub.start_requests[0].record_raw is False
    assert stub.start_requests[0].mouse_move_sample_ms == 10

    rec = session.stop()

    assert not session.is_running
    assert [e.seq for e in rec.events] == [1, 2]
    assert [e.seq for e in seen] == [1, 2]


def test_it_records_only_when_the_server_knows_who_listens():
    """Else a stop right after the start would come first, and the server would refuse the stream with what was recorded."""
    stub, known = FakeStub(), []

    def listen(_):
        stub.stream = FakeStream([])
        stub.stream.initial_metadata = lambda: (time.sleep(0.1), known.append(True))
        return stub.stream

    stub.ListenEvents = listen
    session = RecordingSession(FakeClient(stub))
    session.start()
    assert known == [True]
    session.stop()


def test_session_start_twice_and_stop_without_start_raise():
    session = RecordingSession(FakeClient(FakeStub()))
    with pytest.raises(RecordingError):
        session.stop()
    session.start()
    with pytest.raises(RecordingError):
        session.start()
    session.stop()


def test_session_start_refused():
    stub = FakeStub(start_ack=Ack(False, "nope"))
    session = RecordingSession(FakeClient(stub))
    with pytest.raises(RecordingError, match="nope"):
        session.start()
    assert not session.is_running
    assert stub.stream is None


def test_session_start_grpc_error_becomes_recording_error():
    stub = FakeStub()

    def boom(_, timeout=None):
        raise FakeRpcError("down")

    stub.Start = boom
    session = RecordingSession(FakeClient(stub))
    with pytest.raises(RecordingError):
        session.start()
    assert not session.is_running


def test_session_reader_error_surfaces_via_on_error():
    err = FakeRpcError("stream broke")
    errors = []
    session = RecordingSession(FakeClient(FakeStub(events=[_pb(1)], stream_error=err)), on_error=errors.append)
    session.start()
    session._reader.wait(timeout=2)
    assert errors == [err]
    assert len(session.stop().events) == 1


def test_session_stop_grpc_error_clears_state_and_cancels_stream():
    stub = FakeStub(stop_raises=FakeRpcError("down"))
    session = RecordingSession(FakeClient(stub))
    session.start()
    with pytest.raises(RecordingError):
        session.stop()
    assert not session.is_running
    assert stub.stream.cancelled


def test_session_stop_refused_clears_state():
    stub = FakeStub(stop_ack=Ack(False, "bad"))
    session = RecordingSession(FakeClient(stub))
    session.start()
    with pytest.raises(RecordingError, match="bad"):
        session.stop()
    assert not session.is_running


def test_session_restart_resets_events():
    stub = FakeStub(events=[_pb(1)])
    session = RecordingSession(FakeClient(stub))
    session.start()
    session.stop()
    session.start()
    assert len(session.stop().events) == 1


class BlockingStream:
    """Stream fed from a queue; ends only when the sentinel is pushed."""

    _END = object()

    def __init__(self):
        import queue

        self.q = queue.Queue()
        self.cancelled = False

    def push(self, pb):
        self.q.put(pb)

    def end(self):
        self.q.put(self._END)

    def __iter__(self):
        while True:
            item = self.q.get()
            if item is self._END:
                return
            yield item

    def cancel(self):
        self.cancelled = True
        self.end()


class BlockingStub(FakeStub):
    def __init__(self, end_on_stop=True, **kw):
        super().__init__(**kw)
        self.blocking = BlockingStream()
        self.end_on_stop = end_on_stop

    def ListenEvents(self, _):
        self.stream = self.blocking
        return self.blocking

    def Stop(self, request, timeout=None):
        ack = super().Stop(request)
        if self.end_on_stop:
            import threading

            threading.Timer(0.1, self.blocking.end).start()
        return ack


def test_stop_waits_for_drain_and_keeps_order():
    stub = BlockingStub()
    session = RecordingSession(FakeClient(stub))
    session.start()
    for i in range(1, 6):
        stub.blocking.push(_pb(i))
    rec = session.stop()
    assert [e.seq for e in rec.events] == [1, 2, 3, 4, 5]
    assert "truncated" not in rec.meta
    assert not stub.blocking.cancelled


def test_stop_timeout_marks_truncated_and_cancels():
    stub = BlockingStub(end_on_stop=False)
    session = RecordingSession(FakeClient(stub), drain_timeout=0.2)
    session.start()
    stub.blocking.push(_pb(1))
    rec = session.stop()
    assert stub.blocking.cancelled
    assert rec.meta["truncated"] is True
    assert [e.seq for e in rec.events] == [1]


def test_stream_error_marks_truncated():
    err = FakeRpcError("broke")
    session = RecordingSession(FakeClient(FakeStub(events=[_pb(1)], stream_error=err)))
    session.start()
    session._reader.wait(timeout=2)
    assert session.stop().meta["truncated"] is True


def test_listen_failure_triggers_best_effort_stop():
    stub = FakeStub()
    stops = []

    def listen(_):
        raise FakeRpcError("no stream")

    stub.ListenEvents = listen
    orig = stub.Stop
    stub.Stop = lambda r, timeout=None: (stops.append(1), orig(r))[1]
    session = RecordingSession(FakeClient(stub))
    with pytest.raises(RecordingError):
        session.start()
    assert stops == [1]
    assert not session.is_running


def test_dropped_marker_is_ordinary_event():
    stub = FakeStub(events=[_pb(1), _pb(2, "dropped"), _pb(3)])
    session = RecordingSession(FakeClient(stub))
    session.start()
    rec = session.stop()
    assert [e.action for e in rec.events] == ["click", "dropped", "click"]


def test_old_reader_cannot_touch_new_session():
    stub = BlockingStub(end_on_stop=False)
    session = RecordingSession(FakeClient(stub), drain_timeout=0.1)
    session.start()
    old_stream = stub.blocking
    rec1 = session.stop()
    assert rec1.meta["truncated"] is True
    stub.blocking = BlockingStream()
    session.start()
    old_stream.push(_pb(9))  # late event on the dead stream
    stub.blocking.push(_pb(1))
    stub.blocking.end()
    rec2 = session.stop()
    assert [e.seq for e in rec2.events] == [1]


def test_an_end_nobody_asked_for_is_told_and_the_usual_one_is_not():
    ends = []
    stub = BlockingStub()
    session = RecordingSession(FakeClient(stub), on_end=lambda: ends.append(1))
    session.start()
    session.stop()
    assert ends == []
    stub.blocking = BlockingStream()
    session.start()
    stub.blocking.push(_pb(1))
    stub.blocking.end()
    session._reader.wait(timeout=2)
    assert ends == [1]
    assert len(session.stop().events) == 1
