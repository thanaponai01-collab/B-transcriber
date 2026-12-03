import multiprocessing
import os
import random
import threading
import time

import pytest

from cutdeck import transmit_layout as layout
from cutdeck.transmit_reader import TransmitReader
from tests.fakes.transmit_writer import MASK, FakeWriter, hammer, unique_name


@pytest.fixture
def pair():
    name = unique_name()
    writer = FakeWriter(name)
    reader = TransmitReader.open(name)
    yield writer, reader
    reader.close()
    writer.close()


def test_no_mapping_means_no_reader():
    assert TransmitReader.open(unique_name()) is None


def test_another_layout_version_is_refused():
    name = unique_name()
    writer = FakeWriter(name, version=layout.VERSION + 1)
    assert TransmitReader.open(name) is None
    writer.close()


def test_no_frame_before_the_first_push(pair):
    _, reader = pair
    assert reader.latest() is None


def test_pixels_come_back_byte_for_byte(pair):
    writer, reader = pair
    width, height = 1080, 1920
    bgra = random.Random(308).randbytes(width * height * 4)
    frame_no = writer.publish(508032000000, width, height, bgra, timeline_id=-5)
    frame = reader.latest()
    assert frame.bgra == bgra
    assert (frame.frame_no, frame.ticks, frame.width, frame.height, frame.timeline_id) == (frame_no, 508032000000, width, height, -5)
    assert frame.full_frame_still


def test_playback_and_empty_frames_are_not_stills(pair):
    writer, reader = pair
    writer.publish(1, 540, 960, bytes(540 * 960 * 4), play_mode=1, size=(1080, 1920))
    assert not reader.latest().full_frame_still
    writer.publish(2, 1, 1, bytes(4), size=(1080, 1920))
    assert not reader.latest().full_frame_still


def test_a_frame_mid_write_is_never_returned(pair):
    writer, reader = pair
    writer.publish(1, 2, 2, bytes([1]) * 16)
    index = writer.begin()
    writer.fill(index, 2, 2, 2, bytes([2]) * 16)
    assert reader.latest().ticks == 1
    writer.end(index)
    assert reader.latest().ticks == 2


def test_stale_frame_times_out_and_a_new_one_is_seen(pair):
    writer, reader = pair
    writer.publish(100, 2, 2, bytes(16))
    before = reader.published
    assert reader.wait_for_new_frame(before, timeout_s=0.05) is None
    writer.publish(100, 2, 2, bytes(16))
    assert reader.wait_for_new_frame(before, timeout_s=0.05, ticks=200) is None
    timer = threading.Timer(0.02, writer.publish, (200, 2, 2, bytes(16)))
    timer.start()
    frame = reader.wait_for_new_frame(before, timeout_s=1.0, ticks=200)
    timer.join()
    assert frame.ticks == 200


def test_counters_wrap_past_two_to_the_64():
    name = unique_name()
    writer = FakeWriter(name, seq=MASK - 1, frame_no=MASK - 1)
    reader = TransmitReader.open(name)
    seen = []
    for ticks in range(1, 6):
        before = reader.published
        writer.publish(ticks, 2, 2, bytes([ticks]) * 16)
        frame = reader.wait_for_new_frame(before, timeout_s=0.05)
        seen.append((frame.frame_no, frame.ticks, frame.bgra[0]))
    assert seen == [(MASK, 1, 1), (0, 2, 2), (1, 3, 3), (2, 4, 4), (3, 5, 5)]
    reader.close()
    writer.close()


def test_inactive_or_dead_writer_is_not_active(pair):
    writer, reader = pair
    assert reader.active
    writer.set_active(False)
    assert not reader.active
    writer.set_active(True, pid=_dead_pid())
    assert not reader.active


def _dead_pid() -> int:
    child = multiprocessing.get_context("spawn").Process(target=os.getpid)
    child.start()
    child.join()
    return child.pid


def test_reads_under_a_racing_writer_are_never_torn():
    ctx = multiprocessing.get_context("spawn")
    name, ready, stop = unique_name(), ctx.Event(), ctx.Event()
    width, height = 256, 256
    child = ctx.Process(target=hammer, args=(name, ready, stop, width, height))
    child.start()
    try:
        assert ready.wait(30)
        reader = TransmitReader.open(name)
        frames, end = 0, time.perf_counter() + 2.0
        while time.perf_counter() < end:
            frame = reader.latest()
            if frame is None:
                continue
            assert frame.bgra == bytes([frame.ticks % 251]) * (width * height * 4)
            frames += 1
        reader.close()
    finally:
        stop.set()
        child.join(10)
    assert frames > 100
