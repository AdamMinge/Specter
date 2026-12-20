"""A program with nothing but the `ApplicationService`, for tests of how Specter ends an application.

`python quitting_app.py BEHAVIOUR [--say TEXT]`: what it does when it is asked to quit.
"""
import os
import signal
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import grpc
from google.protobuf.empty_pb2 import Empty

from specter.proto import specter_pb2 as pb
from specter.proto import specter_pb2_grpc as rpc


def soon(action):
    timer = threading.Timer(0.05, action)
    timer.daemon = True
    timer.start()


class Application(rpc.ApplicationServiceServicer):
    def __init__(self, behaviour):
        self.behaviour = behaviour

    def Quit(self, request, context):
        if self.behaviour == "hangs":
            time.sleep(60)
        print("asked to quit", flush=True)
        if self.behaviour == "ends":
            soon(lambda: os._exit(0))
        elif self.behaviour == "fails":
            soon(lambda: os._exit(3))
        elif self.behaviour == "crashes":
            soon(lambda: os.kill(os.getpid(), signal.SIGSEGV))
        elif self.behaviour == "dies before it answers":
            os._exit(0)
        return Empty()

    def ListenMessages(self, request, context):
        yield pb.AppMessage(level=pb.AppMessage.WARNING, text="QObject::connect: no such signal", category="default")
        yield pb.AppMessage(level=pb.AppMessage.CRITICAL, text="no more memory", category="app.core")
        while context.is_active():
            time.sleep(0.05)


def main():
    server = grpc.server(ThreadPoolExecutor(max_workers=8), options=[("grpc.so_reuseport", 0)])
    if sys.argv[1] != "old":
        rpc.add_ApplicationServiceServicer_to_server(Application(sys.argv[1]), server)
    if not server.add_insecure_port(f"127.0.0.1:{os.environ['SPECTER_SERVER_PORT']}"):
        raise SystemExit("the port is in use")
    server.start()
    print("ready", *sys.argv[2:], flush=True)
    print("to stderr", file=sys.stderr, flush=True)
    threading.Event().wait()


if __name__ == "__main__":
    main()
