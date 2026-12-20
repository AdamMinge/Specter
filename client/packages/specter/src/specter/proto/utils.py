"""Mouse buttons, keys and positions as the protocol has them.

Scripts pass Qt's enum values and points (PySide6's, or the stand-ins of `specter.scripts.qt_compat`), plain numbers and
names; only their values are looked at, so nothing here needs Qt.
"""
from __future__ import annotations

from typing import Any

from specter.proto.specter_pb2 import Anchor, KeyEvent, MouseButton, Offset

_BUTTONS = {1: MouseButton.LEFT, 2: MouseButton.RIGHT, 4: MouseButton.MIDDLE}  # by the value of Qt.MouseButton
_BUTTON_NAMES = {"left": 1, "right": 2, "middle": 4}
_SHIFT, _CTRL, _ALT, _META = 0x02000000, 0x04000000, 0x08000000, 0x10000000  # Qt.KeyboardModifier


def _number(value: Any) -> int:
    """The number of an int, or of an enum member of PySide6 (whose flags are not ints)."""
    return int(getattr(value, "value", value))


def create_mouse_button(button: Any) -> MouseButton:
    try:
        return _BUTTONS[_number(_BUTTON_NAMES.get(button, button) if isinstance(button, str) else button)]
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"Unsupported mouse button: {button}") from None


def create_key_event(key: Any, mods: Any = 0) -> KeyEvent:
    flags = _number(mods)
    return KeyEvent(key_code=_number(key), ctrl=bool(flags & _CTRL), alt=bool(flags & _ALT),
                    shift=bool(flags & _SHIFT), meta=bool(flags & _META))


def xy(point: Any) -> tuple[int, int]:
    """The coordinates of a QPoint or of a pair of numbers."""
    if callable(getattr(point, "x", None)):
        return int(point.x()), int(point.y())
    x, y = point
    return int(x), int(y)


def create_position(pos_or_anchor: Any) -> dict[str, Any]:
    """The `position` of a request: nothing, an `Anchor` or a point."""
    if pos_or_anchor is None:
        return {}
    if isinstance(pos_or_anchor, int):
        if pos_or_anchor in Anchor.values():
            return {"anchor": pos_or_anchor}
        raise ValueError(f"Invalid Anchor value: {pos_or_anchor}")
    x, y = xy(pos_or_anchor)
    return {"offset": Offset(x=x, y=y)}
