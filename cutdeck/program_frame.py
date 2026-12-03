"""export_frame from the Program Monitor's frame in memory (the CutDeck Frame Transmit plugin),
instead of a render through the panel; `None` whenever that frame can't be trusted, so the helper
falls back to the panel.

The frame is served only when all of these hold (docs/PREMIERE_FACTS.md, "Transmit plugin"):
- PNG at full size, with `sequence` and `ticks` given; the plugin is publishing.
- After the helper's own `set_playhead`, the newest frame is a still at the sequence's size, at
  exactly `ticks`, and was pushed after the helper's last write. Premiere pushes a new frame
  4-235 ms after an edit, and nothing when the playhead is already there and nothing changed.
- It came from the asked sequence: its timeline id is the one learned from a push that followed
  a `set_playhead` that moved this sequence's playhead (ids change when Premiere remakes the
  plugin's instances, so a mismatch falls back and relearns).
The PNG goes to `CutDeck\\Frames` beside the open project, named like the panel's.
"""

import asyncio
import ctypes
import os
import time
from pathlib import Path

import numpy as np
from PIL import Image

from cutdeck import screenshot, transmit_layout
from cutdeck.transmit_reader import TransmitReader

MAPPING = transmit_layout.NAME  # tests point this elsewhere
WAIT_S = 0.3  # for a frame newer than the last write, or for the push a moved playhead gives
TITLE_PREFIX = "Adobe Premiere - "


def _now_us() -> int:
    return int(time.perf_counter() * 1e6)  # QueryPerformanceCounter, the plugin's clock too


def project_of(title: str) -> Path | None:
    """The project a Premiere window title names: "<path>" when saved, "<path>.prproj *" with
    unsaved changes (both seen live, 27.0.0.88)."""
    if not title.startswith(TITLE_PREFIX):
        return None
    shown = title[len(TITLE_PREFIX):].strip().strip("*").strip()
    return Path(shown if shown.lower().endswith(".prproj") else shown + ".prproj")


def frames_dir() -> Path | None:
    """`CutDeck\\Frames` beside the project the Premiere window has open."""
    try:
        hwnd = screenshot.premiere_window()
    except Exception:
        return None
    buffer = ctypes.create_unicode_buffer(1024)
    ctypes.windll.user32.GetWindowTextW(hwnd, buffer, len(buffer))
    project = project_of(buffer.value)
    return project.parent / "CutDeck" / "Frames" if project is not None and project.is_file() else None


def _write_png(frame, folder: Path) -> Path:
    rgba = np.frombuffer(frame.bgra, np.uint8).reshape(frame.height, frame.width, 4)[:, :, [2, 1, 0, 3]]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"cutdeck-frame-{int(time.time() * 1000)}.png"
    partial = path.with_suffix(".part")
    Image.fromarray(rgba, "RGBA").save(partial, format="PNG", compress_level=1)
    os.replace(partial, path)
    return path


class ProgramFrame:
    def __init__(self):
        self._reader: TransmitReader | None = None
        self._last_write_us = 0
        self._timelines: dict[str, int] = {}

    def wrote(self) -> None:
        """The helper finished a command that may have changed the picture."""
        self._last_write_us = _now_us()

    def _active_reader(self) -> TransmitReader | None:
        if self._reader is not None and not self._reader.active:
            self._reader.close()
            self._reader = None
        if self._reader is None:
            self._reader = TransmitReader.open(MAPPING)
        return self._reader if self._reader is not None and self._reader.active else None

    async def export(self, args: dict, premiere) -> dict | None:
        if args.get("format") != "png" or args.get("scale") not in (None, 1, 1.0):
            return None
        sequence, ticks = args.get("sequence"), args.get("ticks")
        if not sequence or ticks is None or (reader := self._active_reader()) is None:
            return None
        target = int(ticks)
        before = reader.latest()
        landed = await premiere("set_playhead", {"sequence": sequence, "ticks": ticks})
        name = landed.get("name") if isinstance(landed, dict) else None
        if name is None or str(landed.get("playhead_ticks")) != ticks:
            return None
        not_before = self._last_write_us
        moved = before is None or before.ticks != target
        deadline = time.perf_counter() + WAIT_S
        frame = None
        while time.perf_counter() < deadline:
            latest = reader.latest()
            if (latest is not None and latest.ticks == target and latest.written_us > not_before
                    and (not moved or before is None or latest.frame_no != before.frame_no)):
                frame = latest
                break
            await asyncio.sleep(0.001)
        if frame is None or not frame.full_frame_still:
            return None
        if moved:
            self._timelines[name] = frame.timeline_id
        elif self._timelines.get(name) != frame.timeline_id:
            return None
        if (folder := frames_dir()) is None:
            return None
        path = await asyncio.to_thread(_write_png, frame, folder)
        return {"name": name, "ticks": ticks, "width": frame.width, "height": frame.height, "format": "png",
                "path": str(path), "bytes": path.stat().st_size, "via": "transmit"}
