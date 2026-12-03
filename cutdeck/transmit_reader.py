"""Read the Program Monitor frame that the CutDeck Transmit plugin publishes in shared memory.

No disk, no UXP call, no window capture: the plugin (tools/native-transmit) copies every frame
Premiere pushes to it into `Local\\CutDeckTransmitFrame`; this reads the newest one. The layout
and the seqlock protocol are in `cutdeck.transmit_layout`.

    with TransmitReader.open() as reader:       # None when the plugin isn't loaded
        before = reader.published
        ...set_playhead(ticks)...
        frame = reader.wait_for_new_frame(before, timeout_s=0.5, ticks=ticks)

Premiere pushes only while the plugin is ticked under Preferences > Playback > Transmit and
Premiere is in front, or "Disable video output when in the background" is off
(docs/PREMIERE_FACTS.md, "Transmit").
"""

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass

from cutdeck import transmit_layout as layout

PLAY_STOPPED = 0
FILE_MAP_READ = 0x0004
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259
TORN_RETRIES = 8

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenFileMappingW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
_k32.OpenFileMappingW.restype = wintypes.HANDLE
_k32.MapViewOfFile.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t)
_k32.MapViewOfFile.restype = ctypes.c_void_p
_k32.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
_k32.CloseHandle.argtypes = (wintypes.HANDLE,)
_k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))

_SLOT_SIZE = ctypes.sizeof(layout.Slot)


@dataclass(frozen=True)
class Frame:
    frame_no: int
    ticks: int
    width: int
    height: int
    play_mode: int
    quality: int
    timeline_width: int
    timeline_height: int
    timeline_id: int
    written_us: int
    bgra: bytes

    @property
    def full_frame_still(self) -> bool:
        """A paused frame at the sequence's own size: what export_frame renders. Playback frames
        come at the monitor's playback resolution, and an empty frame comes as 1x1."""
        return (
            self.play_mode == PLAY_STOPPED
            and (self.width, self.height) == (self.timeline_width, self.timeline_height)
        )


def _process_alive(pid: int) -> bool:
    handle = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    code = wintypes.DWORD()
    ok = _k32.GetExitCodeProcess(handle, ctypes.byref(code))
    _k32.CloseHandle(handle)
    return bool(ok) and code.value == STILL_ACTIVE


class TransmitReader:
    def __init__(self, handle: int, base: int):
        self._handle = handle
        self._base = base
        self._header = layout.Header.from_address(base)

    @classmethod
    def open(cls, name: str = layout.NAME) -> "TransmitReader | None":
        handle = _k32.OpenFileMappingW(FILE_MAP_READ, False, name)
        if not handle:
            return None
        base = _k32.MapViewOfFile(handle, FILE_MAP_READ, 0, 0, 0)
        if not base:
            _k32.CloseHandle(handle)
            return None
        reader = cls(handle, base)
        h = reader._header
        expected = (layout.MAGIC, layout.VERSION, layout.SLOT_COUNT, layout.SLOT_BYTES, layout.SLOTS_OFFSET, layout.MAX_PIXELS)
        if (h.magic, h.version, h.slot_count, h.slot_bytes, h.slots_offset, h.max_pixels) != expected:
            reader.close()
            return None
        return reader

    def close(self) -> None:
        if self._base:
            _k32.UnmapViewOfFile(self._base)
            _k32.CloseHandle(self._handle)
            self._base = 0

    def __enter__(self) -> "TransmitReader":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    @property
    def published(self) -> int:
        return self._header.published

    @property
    def active(self) -> bool:
        """Premiere is running the plugin and has its video output switched on."""
        return self._header.video_active > 0 and _process_alive(self._header.writer_pid)

    def latest(self) -> Frame | None:
        """The newest complete frame, or None if there is none or every copy tore."""
        for _ in range(TORN_RETRIES):
            index = self._header.latest_slot
            if index >= layout.SLOT_COUNT:
                return None
            address = self._base + layout.SLOTS_OFFSET + index * layout.SLOT_BYTES
            live = layout.Slot.from_address(address)
            seq = live.seq
            if seq & 1:
                continue
            slot = layout.Slot.from_buffer_copy(ctypes.string_at(address, _SLOT_SIZE))
            if slot.width == 0 or slot.width * slot.height > layout.MAX_PIXELS:
                return None
            bgra = ctypes.string_at(address + _SLOT_SIZE, slot.width * slot.height * layout.BYTES_PER_PIXEL)
            if slot.seq == seq and live.seq == seq:
                return Frame(
                    slot.frame_no, slot.ticks, slot.width, slot.height, slot.play_mode, slot.quality,
                    slot.timeline_width, slot.timeline_height, slot.timeline_id, slot.written_us, bgra,
                )
        return None

    def wait_for_new_frame(self, after: int, timeout_s: float, ticks: int | None = None) -> Frame | None:
        """The first frame published after `after` (a `published` value read earlier), at `ticks`
        if given; None at the timeout."""
        deadline = time.perf_counter() + timeout_s
        while True:
            if self._header.published != after:
                frame = self.latest()
                if frame is not None and frame.frame_no != after and (ticks is None or frame.ticks == ticks):
                    return frame
            if time.perf_counter() >= deadline:
                return None
            time.sleep(0.0002)
