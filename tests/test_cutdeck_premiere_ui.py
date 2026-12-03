"""Pixel logic of cutdeck/premiere_ui.py on real Premiere 27.0 captures (live 2026-11-21).

Fixtures (tests/fixtures/premiere_ui/): the Clip Speed/Duration dialog as opened (speed_tab0),
after one Tab (speed_tab1: focus ring on Reverse) and with Ripple edit ticked (speed_r9s); the
Tools panel (tools_panel); the Program Monitor area of the window with a "OLD TEXT" Graphic on and
off (monitor_on/off) and the rendered frames, halved, on and off (frame_on/off). twoline_*: a
two-line Thai Basic Title the same way (window crop, frames halved; live 2026-11-30).
"""
from pathlib import Path

import pytest
from PIL import Image

pytest.importorskip("scipy")
from cutdeck import premiere_ui as ui  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "premiere_ui"


def _img(name):
    return Image.open(FIX / f"{name}.png").convert("RGB")


def test_focus_ring_marks_the_focused_checkbox_only():
    assert ui.ring_at(_img("speed_tab1"), *ui.REVERSE_BOX) > 30
    assert ui.ring_at(_img("speed_tab0"), *ui.REVERSE_BOX) < 30
    assert ui.ring_at(_img("speed_tab1"), *ui.RIPPLE_BOX) < 30


def test_ticked_box_is_told_from_an_empty_one():
    assert ui.ticked(_img("speed_r9s"), *ui.RIPPLE_BOX)
    assert not ui.ticked(_img("speed_tab0"), *ui.RIPPLE_BOX)
    assert not ui.ticked(_img("speed_tab0"), *ui.REVERSE_BOX)


def test_selection_tool_is_found_by_its_glyph():
    x, y = ui.find_selection_tool(_img("tools_panel"))
    assert abs(x - 33) <= 3 and abs(y - 32) <= 3  # the arrow at the top of the Tools panel


def test_selection_tool_missing_is_refused():
    with pytest.raises(RuntimeError, match="Selection tool"):
        ui.find_selection_tool(_img("frame_on"))


# "OLD TEXT" in the monitor (live click point 1610, 313); "RUS ชนกำแพง" (live 2026-11-22), whose word
# gap splits the monitor change into two blobs, is located as one line.
@pytest.mark.parametrize("prefix, point, scale", [("", (320, 223), 0.408), ("split_", (211, 206), 0.542)],
                         ids=["from_the_frames", "split_by_a_word_gap_as_one_line"])
def test_text_is_located_in_the_monitor(prefix, point, scale):
    where = ui.locate_in_window(*(_img(prefix + n) for n in ("frame_on", "frame_off", "monitor_on", "monitor_off")))
    x, y = where["point"]
    assert abs(x - point[0]) <= 6 and abs(y - point[1]) <= 4
    assert abs(where["scale"] - scale) < 0.03


# Two-line Thai Basic Title (Puttalk 241, live 2026-11-30): the lines are separate blobs whose rows
# do not overlap, and the clip's own disable also changed the timeline far below. The click point
# must land on a drawn letter, not the gap between the lines.
def test_two_line_text_is_located_and_clicked_on_a_letter():
    from scipy import ndimage
    frame_on, frame_off = _img("twoline_frame_on"), _img("twoline_frame_off")
    where = ui.locate_in_window(frame_on, frame_off, _img("twoline_monitor_on"), _img("twoline_monitor_off"))
    assert abs(where["scale"] - 0.93) < 0.05  # halved frame, so twice the live 0.466
    x, y = where["point"]
    near_text = ndimage.binary_dilation(ui._changed(_img("twoline_monitor_on"), _img("twoline_monitor_off"), 24), iterations=2)
    assert near_text[y, x]


def test_edit_text_turns_off_covering_clips_and_back_on(monkeypatch):
    import asyncio
    calls = []

    def clip(cid, start, end, text=False):
        fx = [{"match_name": "AE.ADBE Text"}] if text else []
        return {"id": cid, "start_ticks": str(start), "end_ticks": str(end), "effects": fx}

    async def premiere(command, args=None):
        calls.append((command, args))
        if command == "read_timeline":
            return {"tracks": [{"id": "V2", "clips": [clip("V2@0", 0, 100)]},
                               {"id": "V3", "clips": [clip("V3@10", 10, 50, text=True)]},
                               {"id": "V6", "clips": [clip("V6@0", 0, 100), clip("V6@60", 60, 90)]},
                               {"id": "V8", "clips": [clip("V8@0", 0, 100, text=True)]},
                               {"id": "A1", "clips": [clip("A1@0", 0, 100)]}]}
        if command == "read_sequence":
            return {"name": "S"}
        return {}

    async def frame(premiere_, seq, at):
        return _img("twoline_frame_on")

    monkeypatch.setattr(ui, "_frame", frame)
    monkeypatch.setattr(ui, "window_when", lambda *a, **k: _img("twoline_monitor_on"))
    monkeypatch.setattr(ui, "locate_in_window", lambda *a: (_ for _ in ()).throw(RuntimeError("not found")))
    with pytest.raises(RuntimeError, match="not found"):
        asyncio.run(ui.edit_text(premiere, {"clip": "V3@10", "text": "x", "at_ticks": "20"}))
    toggles = [(a["edits"][0]["op"], sorted(e["clip"] for e in a["edits"])) for c, a in calls if c == "edit_clips"]
    assert toggles[0] == ("disable", ["V6@0", "V8@0"])  # above V3 and showing at 20; not V2, V6@60 or audio
    assert toggles[-1] == ("enable", ["V6@0", "V8@0"])  # back on even though the edit failed


def test_frames_without_a_change_are_refused():
    with pytest.raises(RuntimeError, match="draws nothing"):
        ui.locate_in_window(_img("frame_on"), _img("frame_on"), _img("monitor_on"), _img("monitor_off"))


def test_paste_attributes_reports_clips_that_differ(monkeypatch):
    import asyncio

    def clip(cid, opacity):
        return {"id": cid, "effects": [{"match_name": "AE.ADBE Opacity", "params": [{"index": 0, "value": opacity}]}]}

    calls = []

    async def premiere(command, args=None):
        calls.append(command if command != "menu_command" else args["path"])
        if command == "read_timeline":
            return {"tracks": [{"clips": [clip("V4@0", 80), clip("V4@10", 80), clip("V4@20", 100)]}]}
        return {}

    async def run_focused(premiere_, focus, sequence, action):
        return {"sequence": "S"}

    monkeypatch.setattr(ui.keys, "run_focused", run_focused)
    out = asyncio.run(ui.paste_attributes(premiere, {"source": "V4@0", "clips": ["V4@10", "V4@20", "V4@30"]}))
    assert out["matching"] == 1 and out["differ"] == ["V4@20", "V4@30"]
    assert calls == ["select_clips", "Edit > Copy", "select_clips", "read_timeline"]  # Copy via menu_command: the Bridge when loaded


def test_paste_attributes_arguments_drop_the_source_and_need_a_target():
    from cutdeck.driver_commands import COMMANDS
    parse = COMMANDS["paste_attributes"].prepare
    assert parse({"source": "V4@0", "clips": ["V4@0", "V4@10"]}, None)["clips"] == ["V4@10"]
    with pytest.raises(ValueError, match="other than source"):
        parse({"source": "V4@0", "clips": ["V4@0"]}, None)


def test_window_wait_returns_the_first_grab_that_is_ready(monkeypatch):
    on, off = _img("monitor_on"), _img("monitor_off")
    grabs = iter([on, on, off, off, on])
    monkeypatch.setattr(ui, "window_image", lambda: next(grabs))
    got = ui.window_when(lambda a, b: ui._steady(a, b) and ui._moved(on, b) > 50)
    assert got is off and next(grabs) is on  # the redraw settled on the second "off" grab


def test_multicam_dialog_reads_audio_sync_and_the_processed_bin_box():
    image = _img("multicam_dialog")  # as opened, live 2026-11-30: Audio track channel chosen, box unticked
    assert image.size == ui.MULTICAM_SIZE
    assert ui.radio_chosen(image, *ui.MULTICAM_AUDIO_RADIO)
    assert not any(ui.radio_chosen(image, 44, y) for y in (127, 151, 175, 271))  # In, Out, Timecode, Other Timecode
    assert not ui.ticked(image, *ui.MULTICAM_PROCESSED_BOX)
