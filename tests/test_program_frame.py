"""export_frame's fast path (cutdeck/program_frame.py) against a fake plugin and a fake panel whose
set_playhead pushes a frame the way Premiere does (docs/PREMIERE_FACTS.md, "Transmit plugin")."""

import asyncio
import random

import numpy as np
import pytest
from PIL import Image

from cutdeck import program_frame
from tests.fakes.transmit_writer import FakeWriter, unique_name

W, H = 64, 36
SEQ = "Scratch"


@pytest.fixture
def world(monkeypatch, tmp_path):
    name = unique_name()
    monkeypatch.setattr(program_frame, "MAPPING", name)
    monkeypatch.setattr(program_frame, "frames_dir", lambda: tmp_path)
    monkeypatch.setattr(program_frame, "WAIT_S", 0.05)
    writer = FakeWriter(name)
    yield Premiere(writer), writer, program_frame.ProgramFrame()
    writer.close()


class Premiere:
    """A panel whose playhead pushes a frame when it moves, and not when it stays."""

    def __init__(self, writer):
        self.writer, self.playhead, self.calls, self.timeline_id = writer, None, [], 7

    def push(self, ticks, seed=0):
        pixels = random.Random(f"{ticks}/{seed}").randbytes(W * H * 4)
        self.writer.publish(ticks, W, H, pixels, timeline_id=self.timeline_id)
        return pixels

    async def __call__(self, command, args):
        self.calls.append(command)
        assert command == "set_playhead"
        ticks = args["ticks"]
        if ticks != self.playhead:
            self.playhead = ticks
            self.push(int(ticks))
        return {"name": args["sequence"], "set": True, "playhead_ticks": ticks}


def export(fast, premiere, ticks="100", **extra):
    args = {"sequence": SEQ, "ticks": ticks, "format": "png", **extra}
    return asyncio.run(fast.export(args, premiere))


def rgba_of(bgra: bytes) -> np.ndarray:
    return np.frombuffer(bgra, np.uint8).reshape(H, W, 4)[:, :, [2, 1, 0, 3]]


def test_a_moved_playhead_serves_the_pushed_frame_as_rgba_png(world):
    premiere, writer, fast = world
    result = export(fast, premiere)
    expected = random.Random("100/0").randbytes(W * H * 4)
    assert result["via"] == "transmit" and (result["width"], result["height"]) == (W, H)
    assert np.array_equal(np.asarray(Image.open(result["path"])), rgba_of(expected))


def test_jpg_scaled_or_unaddressed_requests_go_to_the_panel(world):
    premiere, _, fast = world
    assert asyncio.run(fast.export({"sequence": SEQ, "ticks": "100", "format": "jpg"}, premiere)) is None
    assert export(fast, premiere, scale=0.5) is None
    assert asyncio.run(fast.export({"ticks": "100", "format": "png"}, premiere)) is None
    assert asyncio.run(fast.export({"sequence": SEQ, "format": "png"}, premiere)) is None
    assert premiere.calls == []


def test_no_plugin_or_plugin_switched_off_goes_to_the_panel(world, monkeypatch):
    premiere, writer, fast = world
    writer.set_active(False)
    assert export(fast, premiere) is None
    monkeypatch.setattr(program_frame, "MAPPING", unique_name())
    writer.set_active(True)
    assert asyncio.run(program_frame.ProgramFrame().export(
        {"sequence": SEQ, "ticks": "100", "format": "png"}, premiere)) is None


def test_a_frame_older_than_the_last_write_is_never_served(world):
    premiere, writer, fast = world
    assert export(fast, premiere) is not None
    fast.wrote()  # e.g. a clip disabled; Premiere has not pushed its new picture yet
    assert export(fast, premiere) is None
    new_pixels = premiere.push(100, seed=1)  # the push the edit gives
    result = export(fast, premiere)
    assert np.array_equal(np.asarray(Image.open(result["path"])), rgba_of(new_pixels))


def test_staying_on_the_tick_serves_the_frame_only_from_a_known_sequence(world):
    premiere, writer, fast = world
    premiere.playhead = "100"
    premiere.push(100)  # on screen already, but this ProgramFrame never saw this sequence push
    assert export(fast, premiere) is None
    assert export(fast, premiere, ticks="200") is not None  # learns the sequence's timeline id
    assert export(fast, premiere, ticks="200") is not None  # stays: same frame, same timeline
    premiere.timeline_id = 8  # another sequence's frame at the same tick
    premiere.push(200, seed=2)
    assert export(fast, premiere, ticks="200") is None


def test_a_playback_frame_is_not_served(world):
    premiere, writer, fast = world
    assert export(fast, premiere, ticks="200") is not None  # the sequence is known
    writer.publish(100, W // 2, H // 2, bytes(W * H), play_mode=1, size=(W, H), timeline_id=7)
    premiere.playhead = "100"
    assert export(fast, premiere) is None


def test_a_playhead_that_landed_elsewhere_is_not_served(world):
    premiere, writer, fast = world
    assert export(fast, premiere) is not None  # known sequence, a still at 100 on screen

    async def lands_elsewhere(command, args):
        return {"name": SEQ, "set": True, "playhead_ticks": "99"}
    assert export(fast, lands_elsewhere) is None


def test_the_project_is_read_from_both_window_title_forms():
    project = program_frame.project_of
    assert project(r"Adobe Premiere - E:\p\copy-1") == program_frame.Path(r"E:\p\copy-1.prproj")
    assert project(r"Adobe Premiere - E:\p\copy-1.prproj *") == program_frame.Path(r"E:\p\copy-1.prproj")
    assert project("Preferences") is None
