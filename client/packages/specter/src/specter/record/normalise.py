from __future__ import annotations

from dataclasses import replace
from typing import Any

from specter.record.model import Event
from specter.record.smallest import same_object

MODIFIER_KEYS = set(range(0x01000020, 0x01000027))
MERGEABLE = {"setValue", "setText", "setDateTime"}
PLAIN_MODS = {"", "shift"}
CLICK_SLOP = 3
KEY_ACTIONS = ("keyPress", "keyRelease")


def normalise(events: list[Event]) -> list[Event]:
    """Collapse raw input events into semantic ones. Pure: input events are never mutated
    and the output never shares ``args`` dicts with the input."""
    copied = [replace(e, args=dict(e.args)) for e in events]
    out = _pointer(copied)
    out = _keys(out)
    out = _wheel(out)
    return _value_runs(out)


def _same(a: Event, b: Event) -> bool:
    return same_object(a.object.query, b.object.query)


def _is_raw(e: Event, action: str) -> bool:
    return e.raw and e.action == action


def _has(e: Event, *names: str) -> bool:
    """Whether the event says this. One that does not is kept as it came: it must not end the whole recording."""
    return all(isinstance(e.args.get(name), (int, float)) for name in names)


def _far(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return abs(b["x"] - a["x"]) > CLICK_SLOP or abs(b["y"] - a["y"]) > CLICK_SLOP


def _pointer(events: list[Event]) -> list[Event]:
    out: list[Event] = []
    i = 0
    n = len(events)
    while i < n:
        e = events[i]
        if not _is_raw(e, "mousePress") or not _has(e, "x", "y"):
            out.append(e)
            i += 1
            continue
        button = e.args.get("button")
        j = i + 1
        moved = False  # True when the path left the click slop area
        while j < n and _is_raw(events[j], "mouseMove") and _same(e, events[j]) and _has(events[j], "x", "y"):
            if _far(e.args, events[j].args):
                moved = True
            j += 1
        rel = events[j] if j < n else None
        if rel is None or not _is_raw(rel, "mouseRelease") or not _same(e, rel) \
                or rel.args.get("button") != button or not _has(rel, "x", "y"):
            out.append(e)  # press without a matching release: keep raw
            i += 1
            continue
        a, b = e.args, rel.args
        far = _far(a, b)
        if moved or far:
            args = {"x1": a["x"], "y1": a["y"], "x2": b["x"], "y2": b["y"],
                    "button": button, "modifiers": a.get("modifiers", "")}
            out.append(replace(e, action="drag", args=args))
            i = j + 1
            continue
        args = {"x": a["x"], "y": a["y"], "button": button, "modifiers": a.get("modifiers", "")}
        # Qt delivers press, release, doubleClick, release for a double click.
        dc = events[j + 1] if j + 1 < n else None
        rel2 = events[j + 2] if j + 2 < n else None
        is_dbl = (
            dc is not None and rel2 is not None
            and _is_raw(dc, "mouseDoubleClick") and _same(e, dc) and dc.args.get("button") == button
            and _is_raw(rel2, "mouseRelease") and _same(e, rel2) and rel2.args.get("button") == button
        )
        if is_dbl:
            out.append(replace(e, action="mouseDoubleClick", args=args))
            i = j + 3
        else:
            out.append(replace(e, action="mouseClick", args=args))
            i = j + 1
    return out


def _pair_key_run(run: list[Event]) -> list[Event]:
    """Pair presses with releases inside a run of consecutive raw key events."""
    consumed: set[int] = set()
    out: list[Event] = []
    for idx, e in enumerate(run):
        if idx in consumed:
            continue
        if e.action == "keyRelease":
            continue  # orphan release
        match = next(
            (k for k in range(idx + 1, len(run))
             if k not in consumed and run[k].action == "keyRelease"
             and run[k].args.get("key") == e.args.get("key") and _same(e, run[k])),
            None,
        )
        if match is None:
            out.append(replace(e, args={k: v for k, v in e.args.items() if k != "times"}))  # it is pressed once and stays down
        else:
            consumed.add(match)
            out.append(replace(e, action="keyClick"))
    return out


def _keys(events: list[Event]) -> list[Event]:
    paired: list[Event] = []
    run: list[Event] = []
    for e in events:
        if e.raw and e.action in KEY_ACTIONS:
            if e.args.get("key") not in MODIFIER_KEYS:
                run.append(e)
            continue
        # any other event (semantic, meta, pointer, ...) ends the run: no pairing across it
        paired.extend(_pair_key_run(run))
        run = []
        paired.append(e)
    paired.extend(_pair_key_run(run))

    out: list[Event] = []
    for e in paired:
        text = e.args.get("text")
        # control characters (Return \r, Tab, Backspace, ...) must stay keyClicks
        text_key = bool(e.raw and e.action == "keyClick" and text and text.isprintable()
                        and e.args.get("modifiers") in PLAIN_MODS)
        prev = out[-1] if out else None
        # What an input method writes (Chinese, accents) comes as a text already.
        if not text_key and not (e.raw and e.action == "typeText" and isinstance(text, str)):
            out.append(e)
            continue
        written = str(text) * (int(e.args["times"]) if _has(e, "times") else 1)  # a key that is held down writes on
        if prev is not None and prev.raw and prev.action == "typeText" and _same(prev, e):
            out[-1] = replace(prev, args={"text": prev.args["text"] + written})
        else:
            out.append(replace(e, action="typeText", args={"text": written}))
    return out


def _goes_on(wheel: dict[str, Any], event: dict[str, Any]) -> bool:
    """Whether the wheel turns the same way. Back again is a step of its own: a map has zoomed in and out then."""
    return wheel["dx"] * event["dx"] >= 0 and wheel["dy"] * event["dy"] >= 0


def _wheel(events: list[Event]) -> list[Event]:
    out: list[Event] = []
    for e in events:
        prev = out[-1] if out else None
        if (e.raw and e.action == "wheel" and prev is not None and prev.raw
                and prev.action == "wheel" and _same(prev, e) and _has(prev, "dx", "dy") and _has(e, "dx", "dy")
                and prev.args.get("modifiers") == e.args.get("modifiers") and _goes_on(prev.args, e.args)):
            args = dict(prev.args, dx=prev.args["dx"] + e.args["dx"], dy=prev.args["dy"] + e.args["dy"])
            out[-1] = replace(prev, args=args)
        else:
            out.append(e)
    return out


def _value_runs(events: list[Event]) -> list[Event]:
    out: list[Event] = []
    for e in events:
        if out and e.action in MERGEABLE and out[-1].action == e.action and _same(out[-1], e):
            out[-1] = e  # keep the last event of the run (its seq too)
        else:
            out.append(e)
    return out
