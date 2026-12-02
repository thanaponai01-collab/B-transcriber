"""Client for the CutDeck Bridge Control Surface plugin (tools/native-cutdeck/README.md).

One call opens the pipe, writes one JSON line, reads one JSON line and closes. The plugin runs the
verb on Premiere's next host tick and answers `timeout` itself when no tick comes, so the client
sets no read deadline of its own. No command in cutdeck/driver_commands.py uses this route until
it is proven live (CLAUDE.md rule 2).
"""
from __future__ import annotations

import ctypes
import itertools
import json
import os

DEFAULT_PIPE = "CutDeckNative"
ERROR_FILE_NOT_FOUND = 2
_ids = itertools.count(1)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None


class NativeBridgeError(Exception):
    """The bridge refused a request (`code`), with the host's SPErr in `sdk` when the host refused."""

    def __init__(self, code: str, sdk: int | None, message: str):
        super().__init__(f"{code}: {message}" + (f" (SPErr {sdk})" if sdk is not None else ""))
        self.code, self.sdk, self.message = code, sdk, message


def pipe_path() -> str:
    return "\\\\.\\pipe\\" + os.environ.get("CUTDECK_NATIVE_PIPE", DEFAULT_PIPE)


def _open(path: str, timeout_ms: int):
    # The plugin serves one client at a time and re-listens after each one, so wait for the pipe
    # first. Python's open() would report a busy pipe only as EINVAL.
    if not _kernel32.WaitNamedPipeW(path, timeout_ms):
        error = ctypes.get_last_error()
        if error == ERROR_FILE_NOT_FOUND:
            raise NativeBridgeError("unavailable", None, f"{path} is absent: is CutDeck Bridge installed and connected?")
        raise NativeBridgeError("busy", None, f"{path} did not accept a client within {timeout_ms} ms (Windows error {error})")
    return open(path, "r+b", buffering=0)


def call(verb: str, timeout: float = 2.0, **args) -> dict:
    """Run `verb` with flat `args` (str, int, float or bool) and return its result object."""
    request_id = str(next(_ids))
    timeout_ms = max(1, round(timeout * 1000))
    line = json.dumps({"id": request_id, "verb": verb, "args": args, "timeout_ms": timeout_ms}, ensure_ascii=False)
    with _open(pipe_path(), timeout_ms) as pipe:
        pipe.write(line.encode("utf-8") + b"\n")
        data = b""
        while b"\n" not in data:
            chunk = pipe.read(65536)
            if not chunk:
                raise NativeBridgeError("unavailable", None, "the bridge closed the pipe before it replied")
            data += chunk
    reply = json.loads(data.split(b"\n", 1)[0])
    if reply.get("id") not in (request_id, None):
        raise NativeBridgeError("bad_reply", None, f"reply id {reply.get('id')!r} does not match {request_id!r}")
    if not reply["ok"]:
        error = reply["error"]
        raise NativeBridgeError(error["code"], error["sdk"], error["message"])
    return reply["result"]
