import os
import signal
import sys
import threading
from typing import Any

import psutil

# Common Windows NTSTATUS crash / load failure codes
_WINDOWS_STATUS = {
    0xC0000005: "access violation",
    0xC000001D: "illegal instruction",
    0xC0000094: "integer division by zero",
    0xC00000FD: "stack overflow",
    0xC0000135: "a required DLL was not found",
    0xC0000142: "DLL initialization failed",
    0xC000007B: "invalid image format (32/64-bit mismatch)",
    0xC0000374: "heap corruption",
    0xC0000409: "stack buffer overrun / fast fail (abort)",
    0x40000015: "abort() called",
}


# The ends of a process that nobody asked for: not SIGTERM, SIGKILL and the like, which come from outside.
_CRASH_SIGNALS = ("SIGSEGV", "SIGABRT", "SIGBUS", "SIGFPE", "SIGILL", "SIGTRAP", "SIGSYS")


def is_crash(code: int | None) -> bool:
    """Whether a process with this exit code crashed, rather than ended by itself or was ended by somebody."""
    if code is None:
        return False
    if os.name == "nt":
        unsigned = code & 0xFFFFFFFF
        return unsigned >= 0x80000000 or unsigned in _WINDOWS_STATUS
    return code < 0 and -code in {getattr(signal, name) for name in _CRASH_SIGNALS if hasattr(signal, name)}


def describe_process(pid: int, name: str | None) -> str:
    return f"{name} (PID {pid})" if name else f"Process {pid}"


def describe_exit(pid: int, name: str | None, code: int | None) -> str:
    who = describe_process(pid, name)

    if code is None:
        return f"{who} is no longer running (exit code unknown)."

    if os.name == "nt":
        unsigned = code & 0xFFFFFFFF
        if unsigned >= 0x80000000 or unsigned in _WINDOWS_STATUS:
            reason = _WINDOWS_STATUS.get(unsigned)
            suffix = f" ({reason})" if reason else ""
            return f"{who} crashed with exit code 0x{unsigned:08X}{suffix}."
    elif code < 0:
        try:
            sig_name = signal.Signals(-code).name
        except ValueError:
            sig_name = f"signal {-code}"
        return f"{who} was terminated by {sig_name}."

    if code == 0:
        return f"{who} exited normally (exit code 0)."
    return f"{who} exited with exit code {code}."


def tells_crash(reason: str) -> bool:
    """Whether these words for the end of a process (`describe_exit`) tell of a crash."""
    return " crashed with " in reason or any(f" by {name}" in reason for name in _CRASH_SIGNALS)


def terminate_tree(pid: int) -> None:
    """End a process and everything it started, and wait until they are gone."""
    try:
        parent = psutil.Process(pid)
        processes = [*parent.children(recursive=True), parent]
    except psutil.Error:
        return
    for process in processes:
        try:
            process.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(processes, timeout=5)


def _is_zombie(process: psutil.Process) -> bool:
    try:
        return bool(process.status() == psutil.STATUS_ZOMBIE)
    except psutil.Error:
        return False


def _code_of_zombie(pid: int) -> int | None:
    """The exit code of a process that ended and is another one's child; None when the system does not tell (Linux does)."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as file:
            return os.waitstatus_to_exitcode(int(file.read().rsplit(")", 1)[1].split()[49]))
    except (OSError, ValueError, IndexError):
        return None


class ProcessMonitor:
    """Tracks whether a process is alive and keeps its exit code available.

    On Windows the exit code of a process is only retrievable while a handle to it
    is open, so the handle is opened up front (before injecting anything), which
    makes the exit code of a crashed process available afterwards.
    """

    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _SYNCHRONIZE = 0x00100000
    _WAIT_OBJECT_0 = 0

    def __init__(self, pid: int):
        self.pid = pid
        self.name: str | None = None
        self._process: psutil.Process | None = None
        self._lock = threading.Lock()
        self._ended: tuple[bool, int | None] | None = None
        self._handle: Any = None
        self._kernel32: Any = None

        try:
            self._process = psutil.Process(pid)
            self.name = self._process.name()
        except psutil.Error:
            pass

        if os.name == "nt":
            self._open_handle()

    def _open_handle(self) -> None:
        if sys.platform != "win32":
            return
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.GetExitCodeProcess.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        self._kernel32 = kernel32
        self._handle = kernel32.OpenProcess(
            self._PROCESS_QUERY_LIMITED_INFORMATION | self._SYNCHRONIZE,
            False,
            self.pid,
        )

    def is_valid(self) -> bool:
        return self._handle is not None or self._process is not None

    def poll(self) -> tuple[bool, int | None]:
        """Return (exited, exit_code). exit_code is None when it is unknown.

        The system tells an exit code only once, to whoever asks first: several threads may ask here, also after `close`.
        """
        with self._lock:
            if self._ended is None:
                exited, code = self._poll()
                if not exited:
                    return (False, None)
                self._ended = (True, code)
            return self._ended

    def _poll(self) -> tuple[bool, int | None]:
        if self._handle:
            import ctypes
            from ctypes import wintypes

            if self._kernel32.WaitForSingleObject(self._handle, 0) != self._WAIT_OBJECT_0:
                return (False, None)
            code = wintypes.DWORD()
            if self._kernel32.GetExitCodeProcess(self._handle, ctypes.byref(code)):
                return (True, code.value)
            return (True, None)

        if self._process is None:
            return (True, None)

        try:
            return (True, self._process.wait(0))
        except psutil.TimeoutExpired:
            # It has ended, but the launcher that started it has not asked how: it keeps its number until then.
            return (True, _code_of_zombie(self.pid)) if _is_zombie(self._process) else (False, None)
        except psutil.NoSuchProcess:
            return (True, None)

    def describe_exit(self, code: int | None) -> str:
        return describe_exit(self.pid, self.name, code)

    def describe(self) -> str:
        return describe_process(self.pid, self.name)

    def close(self) -> None:
        if self._handle:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None
