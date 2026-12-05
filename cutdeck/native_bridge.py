"""Client for the CutDeck Bridge Control Surface plugin (tools/native-cutdeck/README.md).

One call opens the pipe, writes one JSON line, reads one JSON line and closes. The plugin runs the
verb on Premiere's next host tick and answers `timeout` itself when no tick comes. Once the request
is written the client never reports `unavailable`, because the Bridge may have run it: a pipe that
closes, no reply by the deadline (timeout plus 1 s), or the plugin's `still_running` (its verb was
still inside the host) is `lost`. The plugin's `busy` (another verb was inside the host) and
`timeout` say the request did not run and are raised as they are, like the client's own `busy`. The
native_* commands (cutdeck/commands/native.py) call it.

Every `cmd.run` passes one gate here, so no caller reaches the pipe around it (issue 324 B2): an id in
a cutdeck/deny.json class for the native route is `denied` with that class, and an id with no Route
in cutdeck/native_registry.py is `denied` with class `unregistered`. Two ways pass the gate, each
with its own leave: `undo(receipt)` runs Undo once for the change its receipt records, and
`run_unregistered(session, ...)` runs a probe-allowed id for a proof run (B3).
"""
from __future__ import annotations

import contextlib
import contextvars
import ctypes
import itertools
import json
import math
import os
import secrets
import time
from ctypes import wintypes
from dataclasses import dataclass

from cutdeck import deny, native_registry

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
READS = (
    "host.info", "cmd.list",
    "mixer.list", "mixer.get", "mixer.meters", "mixer.components", "mixer.component_get",
    "lumetri.list", "lumetri.get",
    "colorgrade.info", "colorgrade.list", "colorgrade.get",
    "transport.get", "marker.list",
)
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
        self.deny_class: str | None = None


def denied(deny_class: str, message: str) -> NativeBridgeError:
    error = NativeBridgeError("denied", None, f"{deny_class}: {message}; nothing was sent")
    error.deny_class = deny_class
    return error


@dataclass(frozen=True)
class UndoReceipt:
    """A native write whose read-back showed a change: the one change native Undo may revert. `id`
    is all an agent holds."""
    id: str
    command: str
    project: str | None
    sequence: str
    before: dict
    after: dict


class ReceiptLedger:
    """The newest UndoReceipt, in memory. A write command (`note_write`) or a Bridge write (`void`)
    voids it, `redeem` takes it once, and `spend` lets native Undo run for what was redeemed."""
    _undoing = contextvars.ContextVar("native_undo", default=False)

    def __init__(self):
        self._live: UndoReceipt | None = None
        self._redeemed: UndoReceipt | None = None
        self._writes = 0

    @property
    def writes(self) -> int:
        return self._writes

    def void(self) -> None:
        self._live = self._redeemed = None

    def note_write(self) -> None:
        if not self._undoing.get():
            self._writes += 1
            self.void()

    @contextlib.contextmanager
    def undoing(self):
        token = self._undoing.set(True)
        try:
            yield
        finally:
            self._undoing.reset(token)

    def mint(self, writes_seen: int, command: str, project: str | None, sequence: str, before: dict, after: dict) -> str | None:
        if self._writes != writes_seen:
            return None
        self._live = UndoReceipt(f"undo-{secrets.token_hex(6)}", command, project, sequence, before, after)
        return self._live.id

    def redeem(self, receipt_id) -> UndoReceipt:
        if self._live is None or receipt_id != self._live.id:
            raise denied("history", f"no live undo receipt {receipt_id!r}: a receipt comes from a native write that read back a "
                                    "change (add_video_track, delete_empty_tracks), is used once, and any later write command voids it. "
                                    'Undo otherwise with premiere_menu_command "Edit > Undo"')
        self._redeemed, self._live = self._live, None
        return self._redeemed

    def spend(self, receipt: UndoReceipt) -> None:
        if receipt is None or receipt is not self._redeemed:
            raise denied("history", "native Undo runs only for the receipt just redeemed")
        self._redeemed = None


receipts = ReceiptLedger()


def undo(receipt: UndoReceipt, timeout: float = 2.0) -> dict:
    receipts.spend(receipt)
    return _write("cmd.run", timeout, {"context": "global", "command": "cmd.edit.undo"})


def admit(context: str, command: str) -> None:
    refused = deny.native(command)
    if refused is not None:
        raise denied(refused.name, f"{command} is never run through the Bridge: {refused.reason}")
    route = native_registry.get_routed().get(command) or next(
        (r for r in native_registry.get_focus_routed().values() if r.spec.id == command), None)
    if route is None or route.spec.context != context:
        raise denied("unregistered", f"{context} {command} has no Route in cutdeck/native_registry.py (a live proof that routes)")


def run_unregistered(session: native_registry.ProofSession, context: str, command: str, name: str, timeout: float = 2.0) -> dict:
    if not isinstance(session, native_registry.ProofSession):
        raise denied("unregistered", f"{command}: an id outside the registry runs only under a ProofSession (cdv.py prove-native)")
    refused = deny.native(command, name)
    if refused is not None:
        raise denied(refused.name, f"{command} is never run through the Bridge: {refused.reason}")
    return _write("cmd.run", timeout, {"context": context, "command": command})


def pipe_path() -> str:
    return "\\\\.\\pipe\\" + os.environ.get("CUTDECK_NATIVE_PIPE", DEFAULT_PIPE)


def event_pipe_path() -> str:
    ev = os.environ.get("CUTDECK_NATIVE_EVENTS_PIPE")
    if ev:
        return "\\\\.\\pipe\\" + ev
    return pipe_path() + "Events"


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
    """Run `verb` with flat `args` (str, int, float or bool) and return its result object. A
    `cmd.run` passes `admit` first."""
    if verb == "cmd.run":
        admit(args.get("context"), args.get("command"))
    return _write(verb, timeout, args)


def batch(ops: list[dict], timeout: float = 2.0) -> dict:
    """Run 1..64 ops sequentially inside one Bridge tick (B6)."""
    if not isinstance(ops, list) or not (1 <= len(ops) <= 64):
        raise NativeBridgeError("bad_request", None, "batch requires 1 to 64 ops")
    normalized: list[dict] = []
    any_write = False
    for idx, op in enumerate(ops):
        if not isinstance(op, dict) or not isinstance(op.get("verb"), str):
            raise NativeBridgeError("bad_request", None, f"batch op {idx} requires a string verb")
        v = op["verb"]
        op_args = op.get("args") or {}
        if not isinstance(op_args, dict):
            raise NativeBridgeError("bad_request", None, f"batch op {idx} args must be a dict")
        if v == "batch":
            raise NativeBridgeError("bad_request", None, "batch cannot be nested")
        if v == "cmd.run":
            admit(op_args.get("context"), op_args.get("command"))
        if v not in READS:
            any_write = True
        normalized.append({"verb": v, "args": op_args})
    if any_write:
        receipts.void()
    return _send_payload({"verb": "batch", "ops": normalized}, timeout)


def _write(verb: str, timeout: float, args: dict) -> dict:
    if verb not in READS:
        receipts.void()
    return _send(verb, timeout, args)


def _send(verb: str, timeout: float, args: dict) -> dict:
    return _send_payload({"verb": verb, "args": args}, timeout)


def _send_payload(body: dict, timeout: float) -> dict:
    request_id = str(next(_ids))
    timeout_ms = max(1, round(timeout * 1000))
    line = json.dumps({"id": request_id, **body, "timeout_ms": timeout_ms}, ensure_ascii=False)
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
