"""cutdeck/native_bridge.py against the real CutDeck Bridge DLL in its synthetic host, over a real pipe.

The host is CutDeckBridgeHarness.exe in serve mode, which ticks every 10 ms. Build it with
tools/native-cutdeck/verify.ps1; without it these tests skip. Run:
python -m pytest tests/test_native_bridge.py -v
"""
import os
import subprocess
import uuid
from pathlib import Path

import pytest

from cutdeck import native_bridge
from cutdeck.native_bridge import NativeBridgeError

OUTPUT = Path(__file__).resolve().parents[1] / "output" / "native-cutdeck"
HARNESS = OUTPUT / "CutDeckBridgeHarness.exe"
PLUGIN = OUTPUT / "CutDeckBridge.acsrf"


def _test_pipe(monkeypatch):
    monkeypatch.setenv("CUTDECK_NATIVE_PIPE", f"CutDeckNativeTest-{os.getpid()}-{uuid.uuid4().hex}")


@pytest.fixture(scope="module")
def _harness(tmp_path_factory):
    if not (HARNESS.exists() and PLUGIN.exists()):
        pytest.skip(f"{HARNESS.name} is not built: run powershell -File tools/native-cutdeck/verify.ps1 -SdkRoot <Premiere C++ SDK>")
    with pytest.MonkeyPatch.context() as monkeypatch:
        _test_pipe(monkeypatch)
        scratch = tmp_path_factory.mktemp("native-bridge")
        host = subprocess.Popen([str(HARNESS), "serve", str(PLUGIN), str(scratch), "120"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            assert host.stdout.readline().strip() == "READY"
            yield os.environ["CUTDECK_NATIVE_PIPE"]
        finally:
            host.stdin.close()
            output = host.stdout.read()
            assert host.wait(timeout=10) == 0, output
        assert "CLEAN" in output, output


@pytest.fixture
def bridge(_harness, monkeypatch):
    """conftest's autouse _no_real_bridge points every test at an absent pipe; point back at the harness."""
    monkeypatch.setenv("CUTDECK_NATIVE_PIPE", _harness)


def test_absent_pipe_is_unavailable(monkeypatch):
    _test_pipe(monkeypatch)
    with pytest.raises(NativeBridgeError) as raised:
        native_bridge.call("host.info")
    assert raised.value.code == "unavailable"


def test_host_info(bridge):
    info = native_bridge.call("host.info")
    assert info["plugin"] == "CutDeck Bridge"
    assert info["pipe"] == native_bridge.pipe_path()
    assert info["suites"] == {"command": True, "mixer": True, "lumetri": True, "transport": True, "marker": True}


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
