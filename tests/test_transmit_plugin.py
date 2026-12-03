"""The real plugin code (tools/native-transmit/CutDeckTransmit.cpp) against the Python reader, run
outside Premiere by tools/native-transmit/harness.cpp with fake SDK suites. Build it first with
tools/native-transmit/build.bat; the test skips when the harness isn't built."""

import subprocess
from pathlib import Path

import pytest

from cutdeck.transmit_reader import TransmitReader
from tests.fakes.transmit_writer import unique_name

HARNESS = Path(__file__).resolve().parents[1] / "tools" / "native-transmit" / "build" / "harness.exe"


def _expected(width: int, height: int, seed: int) -> bytes:
    return bytes(
        (x * 7 + y * 13 + c * 31 + seed) & 255 for y in range(height) for x in range(width) for c in range(4)
    )


@pytest.mark.skipif(not HARNESS.exists(), reason="build tools/native-transmit first")
def test_plugin_publishes_premiere_bottom_up_frames_top_down():
    name = unique_name()
    harness = subprocess.Popen([str(HARNESS), name], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        counts = dict(part.split("=") for part in harness.stdout.readline().split())
        reader = TransmitReader.open(name)
        frame = reader.latest()
        header = reader._header
        assert counts["disposed"] == "2"
        assert (header.published, header.dropped, reader.active) == (1, 1, True)
        width, height = int(counts["width"]), int(counts["height"])
        assert (frame.ticks, frame.width, frame.height, frame.timeline_id) == (254016000000, width, height, 42)
        assert frame.full_frame_still
        assert frame.bgra == _expected(width, height, seed=5)
        harness.stdin.close()
        assert harness.wait(10) == 0
        assert not reader.active
        reader.close()
    finally:
        if harness.poll() is None:
            harness.kill()
