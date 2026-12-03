"""cutdeck/multicam.py on a stub Premiere whose rules follow PREMIERE_FACTS "Multicam" (live 2026-11-30):
an import selects the new items; the dialog names its result <first clip><name>; Add Edit splits the
clip under the playhead; Clip > Multi-Camera > [N] items list the selected clip's angles; a save
shows each multicam segment's camera."""
import asyncio

import pytest

from cutdeck import driver_commands, multicam

S = 254016000000


class _Host:
    def __init__(self, select_on_import=True):
        self.items = [{"name": "camA.mp4", "media": "D:\\m\\camA.mp4"}]
        self.select_on_import = select_on_import
        self.clips = [{"start": 0, "end": 12 * S, "camera": 1}]  # V1 of the edit sequence
        self.playhead = 0
        self.selected = None
        self.calls = []

    async def premiere(self, command, args=None):
        self.calls.append(command)
        if command == "list_project":
            return {"sequences": [], "items": [dict(it) for it in self.items]}
        if command == "import_files":
            for it in self.items:
                it.pop("selected", None)
            for p in args["paths"]:
                self.items.append({"name": p.split("/")[-1], "media": p, "selected": self.select_on_import})
            return {}
        if command == "finish_multicam":
            return {"name": args["name"], "bin": [], "multicam": True}
        if command == "save_project":
            return {"path": "p.prproj"}
        if command == "read_timeline":
            clips = [{"id": f"V1@{c['start']}", "name": "MC", "start_ticks": str(c["start"]), "end_ticks": str(c["end"])}
                     for c in self.clips]
            return {"tracks": [{"id": "V1", "clips": clips}] + getattr(self, "extra_tracks", [])}
        if command == "set_playhead":
            self.playhead = int(args["ticks"])
            return {}
        if command == "menu_command" and args["path"] == "Sequence > Add Edit to All Tracks":
            c = next(c for c in self.clips if c["start"] < self.playhead < c["end"])
            self.clips.insert(self.clips.index(c) + 1, {**c, "start": self.playhead})
            c["end"] = self.playhead
            return {}
        if command in ("open_sequence", "read_sequence"):  # keys.run_focused focuses the timeline
            return {"name": "Edit"}
        if command == "select_clips":
            self.selected = int(args["clips"][0].split("@")[1])
            return {}
        if command == "menu_command" and args["path"].startswith("Clip > Multi-Camera > ["):
            n = int(args["path"].split("[")[1].split("]")[0])
            next(c for c in self.clips if c["start"] == self.selected)["camera"] = n
            return {}
        raise AssertionError(f"unexpected {command} {args}")

    def saved(self, path):
        clips = [{"start": c["start"] / S, "end": c["end"] / S, "source_in": 0.0, "camera": c["camera"],
                  "media_path": None} for c in self.clips]
        return {"sequences": [{"name": "Edit", "video_tracks": [{"clips": clips}]}]}


@pytest.fixture
def host(monkeypatch):
    h = _Host()
    monkeypatch.setattr(multicam.prproj_reader, "read_project", h.saved)
    monkeypatch.setattr(multicam.menu, "invoke", lambda path, front=False: {})
    monkeypatch.setattr(multicam.keys, "_bring_to_front", lambda hwnd: True)
    monkeypatch.setattr(multicam.keys.screenshot, "premiere_window", lambda: 1)
    monkeypatch.setattr(multicam.menu, "items", lambda: [{"path": "Clip > Multi-Camera > [1] camA.mp4"},
                                                         {"path": "Clip > Multi-Camera > [2] camB.mp4"}])
    real_sleep = asyncio.sleep
    monkeypatch.setattr(multicam.asyncio, "sleep", lambda s: real_sleep(0))
    return h


def _cut(h, cuts):
    args = driver_commands.COMMANDS["multicam_cut"].prepare({"sequence": "Edit", "cuts": cuts}, None)
    return asyncio.run(multicam.multicam_cut(h.premiere, args))


def test_multicam_cut_razors_then_switches_and_reads_the_save(host):
    out = _cut(host, [{"at_ticks": "0", "camera": 2}, {"at_ticks": str(3 * S), "camera": 1}, {"at_ticks": str(7 * S), "camera": 2}])
    assert [s["camera"] for s in out["segments"]] == [2, 1, 2]
    assert [s["start_ticks"] for s in out["segments"]] == ["0", str(3 * S), str(7 * S)]
    assert out["undo_steps"] == 5  # two Add Edits, three switches


def test_multicam_cut_refuses_a_cut_through_another_clip(host):
    host.extra_tracks = [{"id": "V2", "clips": [{"id": "V2@0", "name": "Title", "start_ticks": "0", "end_ticks": str(5 * S)}]}]
    with pytest.raises(ValueError, match="would cut"):
        _cut(host, [{"at_ticks": str(3 * S), "camera": 2}])
    assert "menu_command" not in host.calls


def test_multicam_cut_refuses_a_camera_premiere_does_not_offer(host):
    with pytest.raises(RuntimeError, match="no camera 9"):
        _cut(host, [{"at_ticks": "0", "camera": 9}])


def test_multicam_cut_arguments():
    prepare = driver_commands.COMMANDS["multicam_cut"].prepare
    for bad in ({"cuts": [{"at_ticks": "0", "camera": 1}]},  # no sequence
                {"sequence": "E", "cuts": []}, {"sequence": "E", "cuts": [{"at_ticks": "0", "camera": 0}]},
                {"sequence": "E", "cuts": [{"at_ticks": "0", "camera": 1}, {"at_ticks": "0", "camera": 2}]},
                {"sequence": "E", "track": "A1", "cuts": [{"at_ticks": "0", "camera": 1}]}):
        with pytest.raises(ValueError):
            prepare(bad, None)


def test_create_multicam_stops_before_the_dialog_when_the_selection_is_not_the_cameras(host, monkeypatch):
    host.select_on_import = False
    monkeypatch.setattr(multicam.premiere_ui, "multicam_dialog", lambda name: pytest.fail("dialog opened"))
    monkeypatch.setattr(multicam.keys, "focus_panel", lambda panel: pytest.fail("keys pressed"))
    args = {"media": ["D:/m/camA.mp4", "D:/m/camB.mp4"], "name": "MC"}
    with pytest.raises(RuntimeError, match="not exactly the camera files"):
        asyncio.run(multicam.create_multicam(host.premiere, args))


def test_create_multicam_refuses_a_name_in_use(host):
    with pytest.raises(ValueError, match="already has an item named"):
        asyncio.run(multicam.create_multicam(host.premiere, {"media": ["D:/m/a.mp4", "D:/m/b.mp4"], "name": "camA.mp4"}))


def test_create_multicam_arguments(tmp_path):
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    a.write_bytes(b""), b.write_bytes(b"")
    prepare = driver_commands.COMMANDS["create_multicam"].prepare
    assert prepare({"media": [str(a), str(b)], "name": "MC"}, None) == {"media": [str(a), str(b)], "name": "MC"}
    for bad in ({"media": [str(a)], "name": "MC"}, {"media": [str(a), str(a)], "name": "MC"},
                {"media": [str(a), str(tmp_path / "missing.mp4")], "name": "MC"}, {"media": [str(a), str(b)], "name": ""}):
        with pytest.raises(ValueError):
            prepare(bad, None)
