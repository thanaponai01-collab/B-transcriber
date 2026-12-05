"""read_frame (cutdeck/program_frame.py) against a fake plugin and a fake Premiere whose
set_playhead pushes a frame when the playhead moves, as Premiere does
(docs/PREMIERE_FACTS.md, "Transmit plugin")."""

import random
from typing import NamedTuple

import numpy as np
import pytest
from PIL import Image

from cutdeck.program_frame import read_frame
from cutdeck.transmit_reader import TransmitReader
from tests.fakes.transmit_writer import FakeWriter, unique_name

W, H = 64, 36


class Push(NamedTuple):
    ticks: int
    width: int
    height: int
    play_mode: int


class Premiere:
    def __init__(self, writer, folder):
        self.writer, self.folder, self.playhead, self.calls = writer, folder, None, []
        self.pushes = True
        self.landing = None
        self.push_as = None

    def pixels(self, ticks: int) -> bytes:
        return random.Random(ticks).randbytes(W * H * 4)

    def __call__(self, command, args):
        self.calls.append(command)
        ticks = args["ticks"]
        if command == "set_playhead":
            moved, self.playhead = ticks != self.playhead, ticks
            if moved and self.pushes and self.push_as:
                at, w, h, mode = self.push_as
                self.writer.publish(at, w, h, bytes(w * h * 4), play_mode=mode, size=(W, H))
            elif moved and self.pushes:
                self.writer.publish(int(ticks), W, H, self.pixels(int(ticks)))
            return {"name": args["sequence"], "set": True, "playhead_ticks": self.landing or ticks}
        path = self.folder / f"{ticks}.png"
        Image.frombuffer("RGBA", (W, H), self.pixels(int(ticks)), "raw", "BGRA", 0, 1).save(path)
        return {"path": str(path)}


@pytest.fixture
def world(tmp_path):
    name = unique_name()
    writer = FakeWriter(name)
    reader = TransmitReader.open(name)
    yield Premiere(writer, tmp_path), writer, reader
    reader.close()
    writer.close()


def expected(premiere, ticks: int) -> np.ndarray:
    return np.frombuffer(premiere.pixels(ticks), np.uint8).reshape(H, W, 4)[:, :, [2, 1, 0, 3]]


def test_a_seek_reads_the_pushed_frame_from_memory(world):
    premiere, _, reader = world
    image, via = read_frame(premiere, "S", "100", reader)
    assert via == "transmit" and premiere.calls == ["set_playhead"]
    assert np.array_equal(np.asarray(image), expected(premiere, 100))


def test_no_push_falls_back_to_export_frame(world):
    premiere, writer, reader = world
    read_frame(premiere, "S", "100", reader)
    image, via = read_frame(premiere, "S", "100", reader)  # already there: Premiere pushes nothing
    assert via == "export_frame" and premiere.calls[-1] == "export_frame"
    assert np.array_equal(np.asarray(image), expected(premiere, 100))
    premiere.pushes = False
    assert read_frame(premiere, "S", "200", reader)[1] == "export_frame"


def test_plugin_off_or_missing_falls_back_without_seeking(world):
    premiere, writer, reader = world
    writer.set_active(False)
    assert read_frame(premiere, "S", "100", reader)[1] == "export_frame"
    assert premiere.calls == ["export_frame"]


def test_a_playback_frame_another_tick_or_a_playhead_that_landed_elsewhere_falls_back(world):
    premiere, writer, reader = world
    premiere.landing = "99"
    assert read_frame(premiere, "S", "100", reader)[1] == "export_frame"
    premiere.landing = None
    premiere.push_as = Push(300, W // 2, H // 2, play_mode=1)  # playing, at the monitor's playback size
    assert read_frame(premiere, "S", "300", reader)[1] == "export_frame"
    premiere.push_as = Push(999, W, H, play_mode=0)
    assert read_frame(premiere, "S", "400", reader)[1] == "export_frame"


def test_try_export_frame_via_transmit_fast_paths_and_fallbacks(world, tmp_path):
    import asyncio
    from pathlib import Path
    from cutdeck.program_frame import try_export_frame_via_transmit

    premiere, writer, reader = world
    frames_dir = tmp_path / "frames"

    async def call_driver(command, args):
        return premiere(command, args)

    # Full-res PNG skips Transmit to avoid helper PNG encode regression
    assert asyncio.run(try_export_frame_via_transmit(call_driver, {"ticks": "100", "format": "png"}, frames_dir, reader)) is None
    assert premiere.calls == []

    # JPEG fast path uses Transmit and writes a scaled/full JPEG
    res_jpg = asyncio.run(try_export_frame_via_transmit(call_driver, {"sequence": "S", "ticks": "100", "format": "jpg"}, frames_dir, reader))
    assert res_jpg is not None and res_jpg["route"] == "transmit"
    assert res_jpg["width"] == W and res_jpg["height"] == H
    assert Path(res_jpg["path"]).is_file() and premiere.calls == ["set_playhead"]

    # Scaled PNG fast path uses Transmit and resizes
    res_png = asyncio.run(try_export_frame_via_transmit(call_driver, {"sequence": "S", "ticks": "200", "format": "png", "scale": 0.5}, frames_dir, reader))
    assert res_png is not None and res_png["route"] == "transmit"
    assert res_png["width"] == W // 2 and res_png["height"] == H // 2
    assert Path(res_png["path"]).is_file()

    # Inactive writer falls back cleanly without seeking
    writer.set_active(False)
    calls_before = len(premiere.calls)
    assert asyncio.run(try_export_frame_via_transmit(call_driver, {"ticks": "300", "format": "jpg"}, frames_dir, reader)) is None
    assert len(premiere.calls) == calls_before
