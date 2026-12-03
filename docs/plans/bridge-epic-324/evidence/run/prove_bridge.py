"""Blast-radius proof for fix/native-bridge-lost.

Fact: once any request byte can have reached the Bridge, native_bridge.call never raises a code in
native_routes.FALLBACK (so run_or never posts the menu), and every call returns by its deadline
(busy wait <= timeout, then write + read <= timeout + 1 s), with the cancelled read finished before
the handle closes (a stress loop of the cancel path must not crash or corrupt).
Run: python prove_bridge.py <worktree>
"""
import ctypes
import os
import sys
import threading
import time
import uuid
from ctypes import wintypes

sys.path.insert(0, sys.argv[1])
from cutdeck import native_bridge, native_routes  # noqa: E402
from cutdeck.native_bridge import NativeBridgeError  # noqa: E402

print("native_bridge from", native_bridge.__file__)
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.CreateNamedPipeW.restype = wintypes.HANDLE
k.CreateNamedPipeW.argtypes = (wintypes.LPCWSTR,) + (wintypes.DWORD,) * 6 + (wintypes.LPVOID,)
k.ConnectNamedPipe.argtypes = (wintypes.HANDLE, wintypes.LPVOID)
k.ReadFile.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD, wintypes.LPVOID)
k.WriteFile.argtypes = (wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD, wintypes.LPDWORD, wintypes.LPVOID)
k.PeekNamedPipe.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD, wintypes.LPDWORD, wintypes.LPDWORD)
k.DisconnectNamedPipe.argtypes = (wintypes.HANDLE,)
k.CloseHandle.argtypes = (wintypes.HANDLE,)
INVALID = wintypes.HANDLE(-1).value


def read_line(pipe, state):
    data, chunk, n = b"", ctypes.create_string_buffer(65536), wintypes.DWORD()
    while b"\n" not in data and k.ReadFile(pipe, chunk, 65536, ctypes.byref(n), None):
        data += chunk.raw[:n.value]
        state["got"] = len(data)
    return data


def write(pipe, b):
    n = wintypes.DWORD()
    k.WriteFile(pipe, b, len(b), ctypes.byref(n), None)


def peek(pipe, state):
    avail = wintypes.DWORD()
    k.PeekNamedPipe(pipe, None, 0, None, ctypes.byref(avail), None)
    state["got"] = state.get("got", 0) + avail.value


def reply_for(data, body=b'"ok":true,"result":{"status":"dispatched"}'):
    import json
    rid = json.loads(data.split(b"\n")[0])["id"]
    return b'{"id":"' + rid.encode() + b'",' + body + b"}\n"


# Each behaviour gets the connected server handle and a state dict; returns "disconnect" or "close".
BEHAVIOURS = {
    "stall_after_read": lambda p, s: (read_line(p, s), time.sleep(s["t"] + 1.6), "disconnect")[-1],
    "reply_then_close": lambda p, s: (write(p, reply_for(read_line(p, s))), "close")[-1],
    "reply_then_disconnect_after_client": lambda p, s: (write(p, reply_for(read_line(p, s))), read_line(p, {}), "disconnect")[-1],
    "partial_then_stall": lambda p, s: (read_line(p, s), write(p, b'{"id":'), time.sleep(s["t"] + 1.6), "disconnect")[-1],
    "partial_then_close": lambda p, s: (read_line(p, s), write(p, b'{"id":'), "close")[-1],
    "chunked_reply": lambda p, s: (lambda r: (write(p, r[:10]), time.sleep(0.3), write(p, r[10:]), read_line(p, {}), "disconnect")[-1])(reply_for(read_line(p, s))),
    "big_reply_200k": lambda p, s: (write(p, reply_for(read_line(p, s), b'"ok":true,"result":{"pad":"' + b"x" * 200000 + b'"}')), read_line(p, {}), "disconnect")[-1],
    "no_read_then_close": lambda p, s: (time.sleep(0.2), peek(p, s), "close")[-1],
    "no_read_then_disconnect": lambda p, s: (time.sleep(0.2), peek(p, s), "disconnect")[-1],
    "close_at_connect": lambda p, s: "close",
    "never_reads_big_request": lambda p, s: (time.sleep(0.5), peek(p, s), time.sleep(s["t"] + 1.1), "disconnect")[-1],
}


def run(name, timeout=0.3, big=False, buf=65536):
    os.environ["CUTDECK_NATIVE_PIPE"] = "prove-" + uuid.uuid4().hex
    pipe = k.CreateNamedPipeW(native_bridge.pipe_path(), 3, 0, 1, buf, buf, 0, None)
    assert pipe != INVALID
    state = {"t": timeout if big else 2.0}

    def serve():
        k.ConnectNamedPipe(pipe, None)
        how = BEHAVIOURS[name](pipe, state)
        if how == "disconnect":
            k.DisconnectNamedPipe(pipe)
        k.CloseHandle(pipe)

    th = threading.Thread(target=serve, daemon=True)
    th.start()
    menu = []
    start = time.monotonic()
    code = "ok"
    try:
        native_routes.run_or(next(iter(native_routes.PROVEN)), lambda: menu.append(1) or {}) if not big else \
            native_bridge.call("host.info", timeout=timeout, pad="y" * 400000)
    except NativeBridgeError as e:
        code = e.code
    except OSError as e:
        code = f"OSError {e.winerror}"
    elapsed = time.monotonic() - start
    th.join(10)
    reached = state.get("got", 0) > 0
    bound = 2.0 + 1 + 0.4 if not big else timeout + 1 + 0.4  # run_or uses call's default timeout 2.0
    ok = (not reached or (code not in native_routes.FALLBACK and not menu)) and elapsed < bound
    print(f"{'PASS' if ok else 'FAIL'} {name:36s} code={code:12s} request_bytes_at_server={state.get('got', 0):7d} "
          f"menu_called={bool(menu)} elapsed={elapsed:.3f}s (bound {bound:.1f})")
    return ok


results = [run(n) for n in BEHAVIOURS if n != "never_reads_big_request"]
results.append(run("never_reads_big_request", timeout=0.3, big=True, buf=1024))

# Stress the cancel path: 150 deadline expiries in a row, each CancelIoEx + GetOverlappedResult(TRUE).
fails, t0 = 0, time.monotonic()
for i in range(150):
    os.environ["CUTDECK_NATIVE_PIPE"] = "stress-" + uuid.uuid4().hex
    pipe = k.CreateNamedPipeW(native_bridge.pipe_path(), 3, 0, 1, 65536, 65536, 0, None)
    ev = threading.Event()

    def serve(pipe=pipe, ev=ev):
        k.ConnectNamedPipe(pipe, None)
        read_line(pipe, {})
        ev.wait(5)
        k.DisconnectNamedPipe(pipe)
        k.CloseHandle(pipe)

    th = threading.Thread(target=serve, daemon=True)
    th.start()
    try:
        native_bridge.call("host.info", timeout=0.001)
        fails += 1
    except NativeBridgeError as e:
        fails += e.code != "lost"
    # Churn the heap where the freed OVERLAPPED/buffer lived; a late kernel write would corrupt these.
    junk = [ctypes.create_string_buffer(b"\xaa" * 65536) for _ in range(4)]
    time.sleep(0.01)  # give a late kernel completion time to land in freed memory
    assert all(j.raw == b"\xaa" * 65536 + b"\x00" for j in junk), "heap corrupted after a cancelled read"
    ev.set()
    th.join(5)
print(f"{'PASS' if not fails else 'FAIL'} cancel-path stress: 150 deadline expiries, {fails} not 'lost', "
      f"{time.monotonic() - t0:.1f}s total")
results.append(not fails)
print("ALL PASS" if all(results) else "SOME FAILED")
