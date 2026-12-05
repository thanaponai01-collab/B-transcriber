"""cutdeck/native_bridge.py against the real CutDeck Bridge DLL in its synthetic host, over a real pipe.

The host is CutDeckBridgeHarness.exe in serve mode, which ticks every 10 ms. Build it with
tools/native-cutdeck/verify.ps1; without it these tests skip. Run:
python -m pytest tests/test_native_bridge.py -v
The error cases need a server that misbehaves on purpose, so they run against a fake pipe server.
"""
import ctypes
import os
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

import pytest

from cutdeck import native_bridge, native_registry, native_routes
from cutdeck.native_bridge import NativeBridgeError

OUTPUT = Path(__file__).resolve().parents[1] / "output" / "native-cutdeck"
HARNESS = OUTPUT / "CutDeckBridgeHarness.exe"
PLUGIN = OUTPUT / "CutDeckBridge.acsrf"


def _test_pipe(monkeypatch):
    monkeypatch.setenv("CUTDECK_NATIVE_PIPE", f"CutDeckNativeTest-{os.getpid()}-{uuid.uuid4().hex}")


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    if not (HARNESS.exists() and PLUGIN.exists()):
        pytest.skip(f"{HARNESS.name} is not built: run powershell -File tools/native-cutdeck/verify.ps1 -SdkRoot <Premiere C++ SDK>")
    with pytest.MonkeyPatch.context() as monkeypatch:
        _test_pipe(monkeypatch)
        pipe = os.environ["CUTDECK_NATIVE_PIPE"]
        scratch = tmp_path_factory.mktemp("native-bridge")
        host = subprocess.Popen([str(HARNESS), "serve", str(PLUGIN), str(scratch), "120"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            assert host.stdout.readline().strip() == "READY"
            yield pipe
        finally:
            host.stdin.close()
            output = host.stdout.read()
            assert host.wait(timeout=10) == 0, output
        assert "CLEAN" in output, output


@pytest.fixture
def bridge(harness, monkeypatch):
    monkeypatch.setenv("CUTDECK_NATIVE_PIPE", harness)


def test_absent_pipe_is_unavailable(monkeypatch):
    _test_pipe(monkeypatch)
    with pytest.raises(NativeBridgeError) as raised:
        native_bridge.call("host.info")
    assert raised.value.code == "unavailable"


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateNamedPipeW.restype = wintypes.HANDLE
kernel32.CreateNamedPipeW.argtypes = (wintypes.LPCWSTR,) + (wintypes.DWORD,) * 6 + (wintypes.LPVOID,)
kernel32.ConnectNamedPipe.argtypes = (wintypes.HANDLE, wintypes.LPVOID)
kernel32.ReadFile.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD, wintypes.LPVOID)
kernel32.WriteFile.argtypes = (wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD, wintypes.LPDWORD, wintypes.LPVOID)
kernel32.DisconnectNamedPipe.argtypes = (wintypes.HANDLE,)
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


@contextmanager
def fake_bridge(monkeypatch, then):
    _test_pipe(monkeypatch)
    pipe = kernel32.CreateNamedPipeW(native_bridge.pipe_path(), 3, 0, 1, 65536, 65536, 0, None)
    assert pipe != wintypes.HANDLE(-1).value, ctypes.get_last_error()

    def serve():
        kernel32.ConnectNamedPipe(pipe, None)
        data, chunk, read = b"", ctypes.create_string_buffer(4096), wintypes.DWORD()
        while b"\n" not in data and kernel32.ReadFile(pipe, chunk, 4096, ctypes.byref(read), None):
            data += chunk.raw[:read.value]
        if isinstance(then, float):
            time.sleep(then)
        if isinstance(then, bytes):
            kernel32.WriteFile(pipe, then, len(then), ctypes.byref(read), None)
        if then != "close" and not isinstance(then, bytes):
            kernel32.DisconnectNamedPipe(pipe)
        kernel32.CloseHandle(pipe)

    server = threading.Thread(target=serve, daemon=True)
    server.start()
    try:
        yield
    finally:
        server.join(10)


def run_or_menu(menu_calls):
    native_routes.run_or(next(iter(native_registry.ROUTED.values())), lambda: menu_calls.append("menu") or {})


@pytest.mark.parametrize("then", ["disconnect", "close"])
def test_a_close_after_the_request_is_lost_and_never_reaches_the_menu(monkeypatch, then):
    menu_calls = []
    with fake_bridge(monkeypatch, then):
        with pytest.raises(NativeBridgeError) as raised:
            run_or_menu(menu_calls)
    assert raised.value.code == "lost" and menu_calls == []


def test_a_reply_then_close_is_still_read(monkeypatch):
    with fake_bridge(monkeypatch, b'{"id":null,"ok":false,"error":{"code":"shutting_down","sdk":null,"message":"stop"}}\n'):
        with pytest.raises(NativeBridgeError) as raised:
            native_bridge.call("host.info")
    assert raised.value.code == "shutting_down"


def test_still_running_is_lost_and_never_reaches_the_menu(monkeypatch):
    menu_calls = []
    still = b'{"id":null,"ok":false,"error":{"code":"still_running","sdk":null,"message":"the request passed its timeout"}}\n'
    with fake_bridge(monkeypatch, still):
        with pytest.raises(NativeBridgeError) as raised:
            run_or_menu(menu_calls)
    assert raised.value.code == "lost" and "may have run" in raised.value.message and menu_calls == []


@pytest.mark.parametrize("code", ["busy", "timeout"])
def test_a_request_that_did_not_run_keeps_its_code_and_never_reaches_the_menu(monkeypatch, code):
    menu_calls = []
    reply = b'{"id":null,"ok":false,"error":{"code":"%s","sdk":null,"message":"this request did not run"}}\n' % code.encode()
    with fake_bridge(monkeypatch, reply):
        with pytest.raises(NativeBridgeError) as raised:
            run_or_menu(menu_calls)
    assert raised.value.code == code and "may have run" not in str(raised.value) and menu_calls == []


def test_a_bridge_that_never_replies_is_lost_by_the_deadline(monkeypatch):
    with fake_bridge(monkeypatch, 0.2 + 1 + 2.0):
        start = time.monotonic()
        with pytest.raises(NativeBridgeError) as raised:
            native_bridge.call("host.info", timeout=0.2)
        elapsed = time.monotonic() - start
    assert raised.value.code == "lost" and 1.2 <= elapsed < 1.7


def test_a_held_pipe_is_busy_and_never_reaches_the_menu(monkeypatch):
    menu_calls = []
    with fake_bridge(monkeypatch, "disconnect"):
        with open(native_bridge.pipe_path(), "r+b", buffering=0) as first:
            start = time.monotonic()
            with pytest.raises(NativeBridgeError) as raised:
                run_or_menu(menu_calls)
            elapsed = time.monotonic() - start
            first.write(b"\n")
    assert raised.value.code == "busy" and 1.9 <= elapsed < 2.5 and menu_calls == []


def test_host_info(bridge):
    info = native_bridge.call("host.info")
    assert info["plugin"] == "CutDeck Bridge"
    assert info["version"] == "0.2.0"
    assert info["pipe"] == native_bridge.pipe_path()
    assert info["eventPipe"] == native_bridge.event_pipe_path()
    assert isinstance(info["tableHash"], str) and len(info["tableHash"]) == 16
    assert isinstance(info["denyHash"], str) and len(info["denyHash"]) == 16
    assert info["suites"] == {"command": True, "mixer": True, "lumetri": True, "transport": True, "marker": True, "colorgrade": True}
    assert info["maxConcurrentTicks"] == 1


def test_command_list_pages(bridge):
    page = native_bridge.call("cmd.list", offset=2, limit=3)
    assert page["total"] == 130
    assert [row["index"] for row in page["commands"]] == [2, 3, 4]
    assert page["commands"][1]["commandID"] == "cmd.sequence.razorateditline.all"


def test_mixer_mute_reads_back(bridge):
    assert native_bridge.call("mixer.set", channel=12, mute=True) == {"status": "dispatched", "id": 12, "mute": True}
    assert native_bridge.call("mixer.get", channel=12)["mute"] is True


def test_transport_and_markers(bridge):
    assert native_bridge.call("transport.get")["time"] == "00:00:04:00"
    assert [m["name"] for m in native_bridge.call("marker.list")["markers"]] == ["Intro", "ก marker"]


@pytest.mark.parametrize("verb, args, code", [
    ("cmd.run", {"context": "global", "command": "cmd.file.exportmedia"}, "denied"),
    ("nope.nope", {}, "unknown_verb"),
    ("mixer.get", {}, "bad_request"),
])
def test_refusals_raise_typed_errors(bridge, verb, args, code):
    with pytest.raises(NativeBridgeError) as raised:
        native_bridge.call(verb, **args)
    assert (raised.value.code, raised.value.sdk) == (code, None)


def test_v02_batch_and_to_setters(bridge):
    res = native_bridge.batch([
        {"verb": "lumetri.set", "args": {"parameter": "basic.exposure", "to": 1.25}},
        {"verb": "mixer.set", "args": {"channel": 11, "to": -2.5}},
        {"verb": "mixer.set", "args": {"channel": 11, "delta": 0.5}},
        {"verb": "mixer.set", "args": {"select_next": True}},
    ])
    assert res["completed"] == 4 and res["total"] == 4 and res["error"] is None
    assert res["results"][0]["value"] == pytest.approx(1.25)
    assert res["results"][2]["fader"] == pytest.approx(-2.0)

    # Partial non-atomic failure stops on denied op and refuses client-side cmd.run.
    with pytest.raises(NativeBridgeError) as denied_err:
        native_bridge.batch([
            {"verb": "transport.do", "args": {"action": "stop"}},
            {"verb": "cmd.run", "args": {"context": "global", "command": "cmd.file.exportmedia"}},
        ])
    assert denied_err.value.code == "denied"


def test_v02_colorgrade_and_mixer_extensions(bridge):
    cg_info = native_bridge.call("colorgrade.info")
    assert cg_info["operation"] == 1
    assert native_bridge.call("colorgrade.list", operation=1, module=0)["parameters"][0]["id"] == "cg.exposure"
    assert native_bridge.call("colorgrade.set", parameter="cg.exposure", zone=1, to=1.5)["value"] == pytest.approx(1.5)
    assert native_bridge.call("colorgrade.get", parameter="cg.exposure", zone=1)["value"] == pytest.approx(1.5)
    assert native_bridge.call("colorgrade.reset", parameter="cg.exposure", zone=1)["value"] == pytest.approx(0.0)

    meters = native_bridge.call("mixer.meters", channel=11)
    assert meters["channels"] == 2 and len(meters["levels"]) == 2
    comps = native_bridge.call("mixer.components", channel=11)
    assert comps["components"][0]["name"] == "Parametric EQ"
    assert native_bridge.call("mixer.component_get", channel=11, component=101, param=0)["name"] == "Gain"
    assert native_bridge.call("mixer.component_set", channel=11, component=101, param=0, value=0.6)["value"] == pytest.approx(0.6)
    assert native_bridge.call("mixer.automation", channel=11, mode=3)["mode"] == 3
    assert native_bridge.call("mixer.automation", channel=11)["mode"] == 3
