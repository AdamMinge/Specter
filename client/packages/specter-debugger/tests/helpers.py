"""What the tests of the debugger share."""
import textwrap
import time
from concurrent.futures import ThreadPoolExecutor

import grpc
from google.protobuf.empty_pb2 import Empty

from specter.client import reach
from specter.proto import specter_pb2 as pb
from specter.proto import specter_pb2_grpc as rpc
from specter_debugger import Job, ScriptProcess
from specter_debugger.targets import RunningApp
from specter_fake.testing import wait_for


def running(port):
    """An application that runs already."""
    return RunningApp("form", "127.0.0.1", port, reach("127.0.0.1", port))


class Run:
    """A script that runs, with everything it told."""

    def __init__(self, source, file="<test>", **options):
        self.events = []
        self.process = ScriptProcess(Job(file, textwrap.dedent(source), **options),
                                     lambda event, data: self.events.append((event, data)))

    def of(self, event):
        return [data for name, data in self.events if name == event]

    def output(self, stream="stdout"):
        return "".join(o["text"] for o in self.of("output") if o["stream"] == stream)

    def end(self, timeout=15):
        finished = self.process.wait(timeout)
        assert finished is not None, "it still runs"
        assert self.events[-1][0] == "finished"
        return finished

    def paused(self, count=1):
        wait_for(lambda: len(self.of("paused")) >= count or not self.process.running)
        assert len(self.of("paused")) == count, self.events
        stop = self.of("paused")[-1]
        return stop["reason"], stop["stack"][0]["file"], stop["stack"][0]["line"]

    def entries(self, *kinds):
        return [e["text"] for e in self.of("entry") if not kinds or e["kind"] in kinds]

    def evaluate(self, expression, frame=0):
        question = self.process.evaluate(expression, frame)
        wait_for(lambda: any(e["id"] == question for e in self.of("evaluated")))
        answer = next(e for e in self.of("evaluated") if e["id"] == question)
        return answer["ok"], answer["text"], answer["type"]


class TalkingServer(rpc.ApplicationServiceServicer):
    """A server that has nothing but the messages of its application."""

    def ListenMessages(self, request, context):
        yield pb.AppMessage(level=pb.AppMessage.WARNING, text="QObject::connect: no such signal", category="default")
        yield pb.AppMessage(level=pb.AppMessage.CRITICAL, text="no more memory", category="app.core")
        while context.is_active():
            time.sleep(0.02)

    def Quit(self, request, context):
        return Empty()

    def __enter__(self):
        self._server = grpc.server(ThreadPoolExecutor(max_workers=8))
        rpc.add_ApplicationServiceServicer_to_server(self, self._server)
        self.port = self._server.add_insecure_port("127.0.0.1:0")
        self._server.start()
        return self

    def __exit__(self, *_):
        self._server.stop(0).wait()
