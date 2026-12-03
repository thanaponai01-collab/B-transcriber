"""A sequence frame as pixels, from the Program Monitor's frame in memory (the CutDeck Frame
Transmit plugin) when Premiere pushes one for this seek, else from export_frame.

    from pp import call
    image, via = read_frame(call, "CutDeck verify (scratch)", "254016000000")   # via: "transmit" | "export_frame"

Only a frame Premiere pushes after this call's own `set_playhead`, at exactly `ticks`, as a still
at the sequence's size, is taken; that push is rendered after the seek, so it shows the timeline
as it is then. When the playhead is already at `ticks` Premiere pushes nothing (live 2026-12-03),
so that call, and any call while the plugin is off, falls back to export_frame.
"""

from collections.abc import Callable
from pathlib import Path

from PIL import Image

from cutdeck.transmit_reader import TransmitReader

PUSH_WAIT_S = 0.5  # set_playhead to pushed frame: p90 145 ms, max 348 ms (PREMIERE_FACTS "Transmit plugin")
STAY_WAIT_S = 0.06  # when the newest frame is already at the tick


def _from_memory(premiere: Callable, sequence: str, ticks: str, reader: TransmitReader) -> Image.Image | None:
    shown = reader.latest()
    # Already showing this tick: the playhead is likely there, and Premiere pushes nothing then.
    wait = STAY_WAIT_S if shown is not None and shown.ticks == int(ticks) else PUSH_WAIT_S
    before = reader.published
    landed = premiere("set_playhead", {"sequence": sequence, "ticks": ticks})
    if str(landed.get("playhead_ticks")) != ticks:
        return None
    frame = reader.wait_for_new_frame(before, wait, ticks=int(ticks))
    if frame is None or not frame.full_frame_still:
        return None
    return Image.frombuffer("RGBA", (frame.width, frame.height), frame.bgra, "raw", "BGRA", 0, 1)


def read_frame(premiere: Callable, sequence: str, ticks: str, reader: TransmitReader | None = None
               ) -> tuple[Image.Image, str]:
    """The RGBA frame of `sequence` at `ticks`, and where it came from. `premiere(command, args)`
    runs a CutDeck command (pp.call, or the helper's own premiere)."""
    own = reader is None
    reader = TransmitReader.open() if own else reader
    try:
        if reader is not None and reader.active and (image := _from_memory(premiere, sequence, ticks, reader)):
            return image, "transmit"
    finally:
        if own and reader is not None:
            reader.close()
    path = Path(premiere("export_frame", {"sequence": sequence, "ticks": ticks, "format": "png"})["path"])
    with Image.open(path) as image:
        return image.convert("RGBA"), "export_frame"
