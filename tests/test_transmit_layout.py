import ctypes
from pathlib import Path

from cutdeck import transmit_layout as layout

HEADER = Path(__file__).resolve().parents[1] / "tools" / "native-transmit" / "cutdeck_transmit_layout.h"


def test_committed_c_header_is_generated_from_the_python_layout():
    assert HEADER.read_text(encoding="utf-8") == layout.c_header()


def test_layout_has_no_padding_and_slots_hold_the_largest_frame():
    assert ctypes.sizeof(layout.Header) == 64
    assert ctypes.sizeof(layout.Slot) == 64
    assert layout.SLOTS_OFFSET >= ctypes.sizeof(layout.Header)
    assert layout.SLOT_BYTES >= ctypes.sizeof(layout.Slot) + layout.MAX_PIXELS * layout.BYTES_PER_PIXEL
    assert layout.SLOT_BYTES % layout.PAGE == 0
