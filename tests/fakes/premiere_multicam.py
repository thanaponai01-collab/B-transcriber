"""The helper-side fake with a multicam edit sequence, as run 20261203-131817-multicam-srt-focus made it:
`FT mc edit` holds one 12 s multicam clip of the source ` FT mc` on V1 and A1, showing camera 1.

The rules are the ones PREMIERE_FACTS "Multicam" measured live (2026-11-30):
- Clip > Multi-Camera > [N] <camera> items are listed only while a multicam clip is selected and its
  timeline has focus, one per camera of the source; posting one sets the selected segment's angle.
- The save holds the angle as Clip/IsMulticam and Clip/SelectedTrackIndex, read by prproj_reader as
  `camera` (1-based), and the source as a sequence with one video track per camera.
`cmd.multicam.choosenocut.camera<N>` through the Bridge sets the angle as the menu item does, and only
with the timeline focused (FakePremiere.bridge), which is what its live proof has to show.
"""
from __future__ import annotations

import re

from premiere_input import TICKS, FakePremiere

SOURCE = " FT mc"
MENU_ID = 900000  # ids for the camera items, outside the catalogue's
CAMERA = re.compile(r"Clip > Multi-Camera > \[(\d+)\] |cmd\.multicam\.choosenocut\.camera(\d+)$")


class FakeMulticamPremiere(FakePremiere):

    def __init__(self, cameras: int = 2, multicam: bool = True, name: str = "FT mc edit"):
        super().__init__(name)
        self.cameras = cameras
        clip = {"start": 0, "end": 12 * TICKS, "in": 0, "out": 12 * TICKS, "label": 7, "link": 1}
        self.tracks["V1"] = [{**clip, **({"camera": 1} if multicam else {})}]
        self.tracks["A1"] = [dict(clip)]
        self.by_id.update({MENU_ID + n: self._camera_item(n) for n in range(1, cameras + 1)})

    @staticmethod
    def _camera_item(n: int) -> str:
        return f"Clip > Multi-Camera > [{n}] cam{'AB'[n - 1] if n <= 2 else n}.mp4"

    async def premiere(self, command: str, args: dict | None = None):
        args = args or {}
        if command == "read_timeline":
            wanted = args.get("tracks")
            return {"tracks": [{"id": t, "clips": [{"id": f"{t}@{c['start']}", "name": SOURCE, "start_ticks": str(c["start"]),
                                                    "end_ticks": str(c["end"])} for c in cs]}
                               for t, cs in self.tracks.items() if wanted is None or t in wanted]}
        if command == "save_project":
            return {"path": "fake.prproj"}
        return await super().premiere(command, args)

    def saved(self, path) -> dict:
        """The save as prproj_reader reads it: the edit sequence's video tracks and the multicam source."""
        def record(c):
            out = {"name": SOURCE, "start": c["start"] / TICKS, "end": c["end"] / TICKS, "nested_sequence": SOURCE}
            return {**out, "camera": c["camera"]} if "camera" in c else out
        edit = {"name": self.name, "video_tracks": [{"clips": [record(c) for c in cs]} for t, cs in self.tracks.items() if t[0] == "V"]}
        source = {"name": SOURCE, "video_tracks": [{"clips": []} for _ in range(self.cameras)]}
        return {"sequences": [edit, source]}

    def _multicam_selected(self) -> list[dict]:
        return [c for _, c in self._selected_clips("V") if "camera" in c]

    def items(self, window=None) -> list[dict]:
        cameras = [{"path": self._camera_item(n), "keys": None, "id": MENU_ID + n, "enabled_hint": True}
                   for n in range(1, self.cameras + 1)] if self.focus == "timeline" and self._multicam_selected() else []
        return super().items(window) + cameras

    def run(self, path: str) -> None:
        found = CAMERA.match(path)
        if found is None:
            return super().run(path)
        n = int(found.group(1) or found.group(2))
        before = self.snapshot()
        for c in self._multicam_selected():
            if n <= self.cameras:
                c["camera"] = n
        self.changed(before)
