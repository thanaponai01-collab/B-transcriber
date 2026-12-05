"""A sequence frame as pixels, from the Program Monitor's frame in memory (the CutDeck Frame
Transmit plugin) when Premiere pushes one for this seek, else from export_frame.

    from pp import call
    image, via = read_frame(call, "CutDeck verify (scratch)", "254016000000")   # via: "transmit" | "export_frame"

Only a frame Premiere pushes after this call's own `set_playhead`, at exactly `ticks`, as a still
at the sequence's size, is taken; that push is rendered after the seek, so it shows the timeline
as it is then. When the playhead is already at `ticks` Premiere pushes nothing (live 2026-12-03),
so that call, and any call while the plugin is off, falls back to export_frame.
"""

import asyncio
from collections.abc import Callable
from pathlib import Path
import time

from PIL import Image

from cutdeck.transmit_reader import TransmitReader

PUSH_WAIT_S = 0.5  # set_playhead to pushed frame: p90 145 ms, max 348 ms (PREMIERE_FACTS "Transmit plugin")
STAY_WAIT_S = 0.06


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


def _write_transmit_frame(frame, frames_dir: Path, fmt: str, scale: float | None) -> tuple[Path, int, int]:
    img = Image.frombuffer("RGBA", (frame.width, frame.height), frame.bgra, "raw", "BGRA", 0, 1)
    if scale is not None and scale < 1.0:
        w = max(1, round(img.width * scale))
        h = max(1, round(img.height * scale))
        img = img.resize((w, h), Image.Resampling.BILINEAR)
    frames_dir.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time() * 1000)
    out_path = frames_dir / f"cutdeck-frame-{stamp}.{fmt}"
    if out_path.exists():
        out_path = frames_dir / f"cutdeck-frame-{time.time_ns() // 1000}.{fmt}"
    if fmt == "jpg":
        img.convert("RGB").save(out_path, format="JPEG", quality=90)
    else:
        img.save(out_path, format="PNG", compress_level=1)
    return out_path, img.width, img.height


async def try_export_frame_via_transmit(
    call_driver: Callable,
    args: dict,
    frames_dir: Path,
    reader: TransmitReader | None = None,
) -> dict | None:
    """Fast-path `export_frame` via CutDeckTransmit shared memory when `ticks` is given and
    format is JPEG or scaled (skipping full-res PNG which is slower to encode in the helper)."""
    ticks = args.get("ticks")
    fmt = args.get("format", "jpg")
    scale = args.get("scale")
    if not ticks or (fmt == "png" and scale is None):
        return None
    own = reader is None
    reader = TransmitReader.open() if own else reader
    if reader is None:
        return None
    try:
        if not reader.active:
            return None
        shown = reader.latest()
        wait = STAY_WAIT_S if shown is not None and shown.ticks == int(ticks) else PUSH_WAIT_S
        before = reader.published
        seek_args = {"ticks": ticks, **({"sequence": args["sequence"]} if "sequence" in args else {})}
        landed = await call_driver("set_playhead", seek_args)
        if not isinstance(landed, dict) or str(landed.get("playhead_ticks")) != ticks:
            return None
        frame = await asyncio.to_thread(reader.wait_for_new_frame, before, wait, ticks=int(ticks))
        if frame is None or not frame.full_frame_still:
            return None
        out_path, width, height = await asyncio.to_thread(_write_transmit_frame, frame, frames_dir, fmt, scale)
        return {
            "path": str(out_path),
            "ticks": ticks,
            "width": width,
            "height": height,
            "route": "transmit",
        }
    except Exception:
        return None
    finally:
        if own:
            reader.close()
