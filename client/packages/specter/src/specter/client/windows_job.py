"""Jobs of Windows: processes that are ended together."""
from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes
from typing import Any

log = logging.getLogger(__name__)

_EXTENDED_LIMITS = 9  # JobObjectExtendedLimitInformation
_KILL_ON_CLOSE = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
_FOR_A_JOB = 0x0101  # PROCESS_SET_QUOTA | PROCESS_TERMINATE


class _Limits(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION, with the parts that are not used as plain numbers."""

    _fields_ = [("times", ctypes.c_int64 * 2), ("flags", ctypes.c_uint32), ("sets", ctypes.c_size_t * 2),
                ("processes", ctypes.c_uint32), ("affinity", ctypes.c_size_t), ("classes", ctypes.c_uint32 * 2),
                ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]


class Job:
    """One job. It is closed with this object, or by the system when this process ends."""

    def __init__(self, kernel: Any, handle: int):
        self._kernel, self._handle = kernel, handle

    @classmethod
    def around(cls, pid: int) -> Job | None:
        """A job with this process; what it starts from now on is in it too. It ends when nobody has the job any more, however
        this process ends. None when the system refuses it."""
        if sys.platform != "win32":
            return None
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.CreateJobObjectW(None, None)
        if not handle:
            return None
        job = cls(kernel, handle)
        limits = _Limits(flags=_KILL_ON_CLOSE)
        if not kernel.SetInformationJobObject(handle, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)):
            log.warning("the application will not end with Specter: error %s", ctypes.get_last_error())
        process = kernel.OpenProcess(_FOR_A_JOB, False, pid)
        taken = bool(process) and kernel.AssignProcessToJobObject(handle, process)
        if not taken:
            log.warning("what the application starts is not kept together with it: error %s", ctypes.get_last_error())
        if process:
            kernel.CloseHandle(process)
        return job if taken else None

    def end(self) -> None:
        if self._handle:
            self._kernel.TerminateJobObject(self._handle, 1)

    def __del__(self) -> None:
        if self._handle:
            self._kernel.CloseHandle(self._handle)
            self._handle = 0
