"""Client for the CutDeck Bridge Control Surface plugin (tools/native-cutdeck/README.md).

One call opens the pipe, writes one JSON line, reads one JSON line and closes. The plugin runs the
verb on Premiere's next host tick and answers `timeout` itself when no tick comes. Once the request
is written the client never reports `unavailable`, because the Bridge may have run it: a pipe that
closes, no reply by the deadline (timeout plus 1 s), or the plugin's `still_running` (its verb was
still inside the host) is `lost`. The plugin's `busy` (another verb was inside the host) and
`timeout` say the request did not run and are raised as they are, like the client's own `busy`. The
native_* commands (cutdeck/commands/native.py) call it.
"""
from __future__ import annotations

import ctypes
import itertools
import json
import math
import os
import time
from ctypes import wintypes

DEFAULT_PIPE = "CutDeckNative"
ERROR_FILE_NOT_FOUND = 2
ERROR_PIPE_BUSY = 231
GENERIC_READ_WRITE = 0xC0000000
OPEN_EXISTING = 3
FILE_FLAG_OVERLAPPED = 0x40000000
ERROR_IO_PENDING = 997
WAIT_TIMEOUT = 0x102
WAIT_FAILED = 0xFFFFFFFF
_MAY_HAVE_RUN = ": the command may have run, read the result back before any retry"
_ids = itertools.count(1)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None


class _Overlapped(ctypes.Structure):
    _fields_ = (("internal", ctypes.c_size_t), ("internal_high", ctypes.c_size_t), ("offset", wintypes.DWORD),
                ("offset_high", wintypes.DWORD), ("event", wintypes.HANDLE))


if _kernel32:
    _kernel32.CreateFileW.restype = wintypes.HANDLE
    _kernel32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                      wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    _kernel32.CreateEventW.restype = wintypes.HANDLE
    _kernel32.CreateEventW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
    for _transfer in (_kernel32.ReadFile, _kernel32.WriteFile):
        _transfer.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD, ctypes.POINTER(_Overlapped))
    _kernel32.GetOverlappedResult.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Overlapped), wintypes.LPDWORD, wintypes.BOOL)
    _kernel32.CancelIoEx.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Overlapped))
    _kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


class NativeBridgeError(Exception):
    """The bridge refused a request (`code`), with the host's SPErr in `sdk` when the host refused."""

    def __init__(self, code: str, sdk: int | None, message: str):
        super().__init__(f"{code}: {message}" + (f" (SPErr {sdk})" if sdk is not None else ""))
        self.code, self.sdk, self.message = code, sdk, message


def pipe_path() -> str:
    return "\\\\.\\pipe\\" + os.environ.get("CUTDECK_NATIVE_PIPE", DEFAULT_PIPE)


def _open(path: str, deadline: float):
    while True:
        handle = _kernel32.CreateFileW(path, GENERIC_READ_WRITE, 0, None, OPEN_EXISTING, FILE_FLAG_OVERLAPPED, None)
        if handle != wintypes.HANDLE(-1).value:
            return handle
        error = ctypes.get_last_error()
        if error == ERROR_FILE_NOT_FOUND:
            raise NativeBridgeError("unavailable", None, f"{path} is absent: is CutDeck Bridge installed and connected?")
        if error != ERROR_PIPE_BUSY:
            raise ctypes.WinError(error)
        wait_ms = round((deadline - time.monotonic()) * 1000)
        if wait_ms < 1 or not _kernel32.WaitNamedPipeW(path, wait_ms) and ctypes.get_last_error() != ERROR_FILE_NOT_FOUND:
            raise NativeBridgeError("busy", None, f"{path} did not accept a client in time (Windows error {error})")


def _transfer_by(handle, overlapped: _Overlapped, transfer, buffer, size: int, deadline: float) -> int:
    if not transfer(handle, buffer, size, None, overlapped) and (error := ctypes.get_last_error()) != ERROR_IO_PENDING:
        raise NativeBridgeError("lost", None, f"the pipe failed once the request began (Windows error {error}){_MAY_HAVE_RUN}")
    done = wintypes.DWORD()
    # A wait can end up to a timer tick early, so wait again until the deadline has really passed.
    while True:
        waited = _kernel32.WaitForSingleObject(overlapped.event, max(0, math.ceil((deadline - time.monotonic()) * 1000)))
        if waited != WAIT_TIMEOUT or time.monotonic() >= deadline:
            break
    if waited in (WAIT_TIMEOUT, WAIT_FAILED):
        _kernel32.CancelIoEx(handle, overlapped)
        _kernel32.GetOverlappedResult(handle, overlapped, ctypes.byref(done), True)
        raise NativeBridgeError("lost", None, f"the bridge did not reply by the deadline{_MAY_HAVE_RUN}")
    if not _kernel32.GetOverlappedResult(handle, overlapped, ctypes.byref(done), False):
        raise NativeBridgeError("lost", None, f"the bridge closed the pipe before it replied (Windows error {ctypes.get_last_error()}){_MAY_HAVE_RUN}")
    return done.value


def call(verb: str, timeout: float = 2.0, **args) -> dict:
    """Run `verb` with flat `args` (str, int, float or bool) and return its result object."""
    request_id = str(next(_ids))
    timeout_ms = max(1, round(timeout * 1000))
    line = json.dumps({"id": request_id, "verb": verb, "args": args, "timeout_ms": timeout_ms}, ensure_ascii=False)
    handle = _open(pipe_path(), time.monotonic() + timeout)
    overlapped = _Overlapped(event=_kernel32.CreateEventW(None, True, False, None))
    try:
        deadline, payload = time.monotonic() + timeout + 1, line.encode("utf-8") + b"\n"
        _transfer_by(handle, overlapped, _kernel32.WriteFile, payload, len(payload), deadline)
        data, chunk = b"", ctypes.create_string_buffer(65536)
        while b"\n" not in data:
            data += chunk[:_transfer_by(handle, overlapped, _kernel32.ReadFile, chunk, len(chunk), deadline)]
    finally:
        _kernel32.CloseHandle(overlapped.event)
        _kernel32.CloseHandle(handle)
    reply = json.loads(data.split(b"\n", 1)[0])
    if reply.get("id") not in (request_id, None):
        raise NativeBridgeError("bad_reply", None, f"reply id {reply.get('id')!r} does not match {request_id!r}")
    if not reply["ok"]:
        error = reply["error"]
        if error["code"] == "still_running":
            raise NativeBridgeError("lost", error["sdk"], error["message"] + _MAY_HAVE_RUN)
        raise NativeBridgeError(error["code"], error["sdk"], error["message"])
    return reply["result"]
