from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ObjectRef:
    query: str
    context: dict[str, str] = field(default_factory=dict)


@dataclass
class Event:
    seq: int
    t_ms: int
    action: str
    object: ObjectRef
    args: dict[str, Any] = field(default_factory=dict)
    raw: bool = False


@dataclass
class Recording:
    events: list[Event] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_json(cls, text: str) -> Recording:
        data = json.loads(text)
        events = [
            Event(
                seq=e["seq"],
                t_ms=e["t_ms"],
                action=e["action"],
                object=ObjectRef(**e["object"]),
                args=e["args"],
                raw=e["raw"],
            )
            for e in data["events"]
        ]
        return cls(events=events, meta=data.get("meta", {}))
