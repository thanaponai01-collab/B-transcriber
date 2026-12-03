"""A Python stand-in for the CutDeck Transmit plugin: it writes `cutdeck.transmit_layout`'s
mapping by the same protocol, so the reader can be tested without Premiere."""

import ctypes
import mmap
import os
import sys
import time
import uuid

from cutdeck import transmit_layout as layout

MASK = (1 << 64) - 1
_SLOT = ctypes.sizeof(layout.Slot)


def unique_name() -> str:
    return f"Local\\CutDeckTransmitTest-{uuid.uuid4().hex}"


class FakeWriter:
    def __init__(self, name: str, seq: int = 0, frame_no: int = 0, version: int = layout.VERSION):
        self.map = mmap.mmap(-1, layout.MAPPING_BYTES, tagname=name)
        self.frame_no = frame_no
        header = layout.Header(
            magic=layout.MAGIC, version=version, header_bytes=ctypes.sizeof(layout.Header),
            slot_count=layout.SLOT_COUNT, slot_bytes=layout.SLOT_BYTES, slots_offset=layout.SLOTS_OFFSET,
            max_pixels=layout.MAX_PIXELS, writer_pid=os.getpid(), video_active=1, latest_slot=0,
            published=frame_no,
        )
        self.map[: ctypes.sizeof(header)] = bytes(header)
        for index in range(layout.SLOT_COUNT):
            self._slot(index).seq = seq

    def _header(self) -> layout.Header:
        return layout.Header.from_buffer(self.map)

    def _offset(self, index: int) -> int:
        return layout.SLOTS_OFFSET + index * layout.SLOT_BYTES

    def _slot(self, index: int) -> layout.Slot:
        return layout.Slot.from_buffer(self.map, self._offset(index))

    def begin(self) -> int:
        """First half of a write: the free slot's seq goes odd. Returns the slot index."""
        index = 1 - self._header().latest_slot
        slot = self._slot(index)
        slot.seq = (slot.seq + 1) & MASK
        return index

    def fill(self, index: int, ticks: int, width: int, height: int, bgra: bytes,
             play_mode: int = 0, size: tuple[int, int] | None = None, timeline_id: int = 7) -> None:
        self.frame_no = (self.frame_no + 1) & MASK
        slot = self._slot(index)
        slot.frame_no, slot.ticks, slot.width, slot.height = self.frame_no, ticks, width, height
        slot.pixel_format, slot.play_mode, slot.quality = layout.PIXEL_FORMAT_BGRA8, play_mode, 3
        slot.timeline_width, slot.timeline_height = size or (width, height)
        slot.timeline_id = timeline_id
        slot.written_us = int(time.perf_counter() * 1e6)
        start = self._offset(index) + _SLOT
        self.map[start: start + len(bgra)] = bgra

    def end(self, index: int) -> None:
        slot = self._slot(index)
        slot.seq = (slot.seq + 1) & MASK
        header = self._header()
        header.latest_slot = index
        header.published = self.frame_no

    def publish(self, ticks: int, width: int, height: int, bgra: bytes, **kwargs) -> int:
        index = self.begin()
        self.fill(index, ticks, width, height, bgra, **kwargs)
        self.end(index)
        return self.frame_no

    def set_active(self, active: bool, pid: int | None = None) -> None:
        header = self._header()
        header.video_active = int(active)
        if pid is not None:
            header.writer_pid = pid

    def close(self) -> None:
        self.map.close()


def hammer(name: str, ready, stop, width: int, height: int) -> None:
    """Child process: publish frames as fast as possible, each one filled with a single byte that
    its ticks encode, until `stop` is set."""
    writer = FakeWriter(name)
    ready.set()
    ticks = 0
    while not stop.is_set():
        ticks += 1
        writer.publish(ticks, width, height, bytes([ticks % 251]) * (width * height * 4))
    writer.close()


if __name__ == "__main__":
    sys.exit("import this module from the tests")
