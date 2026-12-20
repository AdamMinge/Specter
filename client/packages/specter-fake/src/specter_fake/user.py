"""Someone who uses the fake application: while Specter records, they fill in the form; while it picks, they point."""
from __future__ import annotations

import threading
import time
from typing import Any

from specter_fake.server import FakeServer

# What they do during a recording: (widget, action, arguments).
STEPS: list[tuple[str, str, dict[str, Any]]] = [
    ("nameEdit", "setText", {"text": "Alice"}),
    ("ageSpin", "setValue", {"value": 42}),
    ("roleCombo", "selectItem", {"item": "Designer"}),
    ("newsletterCheck", "setChecked", {"checked": True}),
    ("addButton", "click", {}),
]
POINTED_AT = ("centralwidget", "addButton")  # the pointer passes over the form on its way to the button


class FakeUser:
    def __init__(self, server: FakeServer, pace_s: float = 0.4):
        self.server = server
        self.pace_s = pace_s
        server.services.on_recording = lambda: self._later(self._fill_in)
        server.services.on_marking = lambda: self._later(self._point)

    @staticmethod
    def _later(work: Any) -> None:
        threading.Thread(target=work, name="fake-user", daemon=True).start()

    def _fill_in(self) -> None:
        for name, action, args in STEPS:
            time.sleep(self.pace_s)
            if not self.server.recorder.recording:
                return
            self.do(name, action, **args)

    def _point(self) -> None:
        for name in POINTED_AT:
            time.sleep(self.pace_s / 2)
            self.server.pick(name)

    def do(self, name: str, action: str, **args: Any) -> None:
        """One thing done by hand: recorded, then carried out. The `target` of a `dragDrop` is the name of an object."""
        app, recorder = self.server.app, self.server.recorder
        obj = app.named(name)
        target = app.named(args["target"]) if "target" in args else None
        recorder.record(obj, action, args if target is None else {**args, "target": app.recorded(target)})
        app.perform(obj, action, args if target is None else {**args, "target": target.id})
        app.performed.pop()  # not a replay
