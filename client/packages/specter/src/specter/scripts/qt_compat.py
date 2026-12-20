"""Stand-ins for the few PySide6 names that test scripts use.

Scripts made by the old viewer import PySide6 (`QHostAddress` to connect, `QPoint` and `Qt` for mouse and keys), which
Specter no longer brings along. `install()` makes those imports work when PySide6 is not there; with it, nothing is done.
"""
from __future__ import annotations

import enum
import importlib.util
import sys
import types
from typing import Any


class _Pair:
    def __init__(self, first: float = 0, second: float = 0):
        self._first, self._second = first, second

    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and vars(other) == vars(self)

    def __hash__(self) -> int:
        return hash((self._first, self._second))

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._first}, {self._second})"


class QPoint(_Pair):
    def x(self) -> float:
        return self._first

    def y(self) -> float:
        return self._second


class QSize(_Pair):
    def width(self) -> float:
        return self._first

    def height(self) -> float:
        return self._second


class QHostAddress:
    def __init__(self, address: str = ""):
        self._address = address

    def toString(self) -> str:
        return self._address


class MouseButton(enum.IntFlag):
    NoButton = 0
    LeftButton = 1
    RightButton = 2
    MiddleButton = 4


class KeyboardModifier(enum.IntFlag):
    NoModifier = 0
    ShiftModifier = 0x02000000
    ControlModifier = 0x04000000
    AltModifier = 0x08000000
    MetaModifier = 0x10000000
    KeypadModifier = 0x20000000


_SPECIAL_KEYS = ("Escape Tab Backtab Backspace Return Enter Insert Delete Pause Print SysReq Clear").split()
_MOVING_KEYS = "Home End Left Up Right Down PageUp PageDown".split()
_MODIFIER_KEYS = "Shift Control Meta Alt CapsLock NumLock ScrollLock".split()

Key = enum.IntEnum("Key", {  # type: ignore[misc]
    **{f"Key_{name}": 0x01000000 + i for i, name in enumerate(_SPECIAL_KEYS)},
    **{f"Key_{name}": 0x01000010 + i for i, name in enumerate(_MOVING_KEYS)},
    **{f"Key_{name}": 0x01000020 + i for i, name in enumerate(_MODIFIER_KEYS)},
    **{f"Key_F{i}": 0x0100002F + i for i in range(1, 36)},
    "Key_Menu": 0x01000055,
    "Key_Space": 0x20, "Key_Plus": 0x2B, "Key_Comma": 0x2C, "Key_Minus": 0x2D, "Key_Period": 0x2E, "Key_Slash": 0x2F,
    **{f"Key_{c}": ord(c) for c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"},
})


class _Qt:
    """`Qt` with its enums, whose members are also found directly on it (`Qt.LeftButton`), as in PySide6."""

    MouseButton = MouseButton
    KeyboardModifier = KeyboardModifier
    Key = Key

    def __getattr__(self, name: str) -> Any:
        for enumeration in (MouseButton, KeyboardModifier, Key):
            if name in enumeration.__members__:
                return enumeration[name]
        raise AttributeError(f"Qt.{name} is not one of the names Specter provides without PySide6")


Qt = _Qt()


def install() -> bool:
    """Make `import PySide6` work in this process; False when the real one is there."""
    if "PySide6" in sys.modules or importlib.util.find_spec("PySide6") is not None:
        return False
    core = types.ModuleType("PySide6.QtCore")
    vars(core).update(QPoint=QPoint, QPointF=QPoint, QSize=QSize, Qt=Qt)
    network = types.ModuleType("PySide6.QtNetwork")
    vars(network).update(QHostAddress=QHostAddress)
    package = types.ModuleType("PySide6", __doc__)
    vars(package).update(__path__=[], QtCore=core, QtNetwork=network)
    sys.modules.update({"PySide6": package, "PySide6.QtCore": core, "PySide6.QtNetwork": network})
    return True
