"""Pixel logic of cutdeck/premiere_ui.py on real Premiere 27.0 captures (live 2026-11-21).

Fixtures (tests/fixtures/premiere_ui/): the Clip Speed/Duration dialog as opened (speed_tab0),
after one Tab (speed_tab1: focus ring on Reverse) and with Ripple edit ticked (speed_r9s); the
Tools panel (tools_panel); the Program Monitor area of the window with a "OLD TEXT" Graphic on and
off (monitor_on/off) and the rendered frames, halved, on and off (frame_on/off).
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


def test_text_is_located_in_the_monitor_from_the_frames():
    where = ui.locate_in_window(_img("frame_on"), _img("frame_off"), _img("monitor_on"), _img("monitor_off"))
    x, y = where["point"]
    assert abs(x - 320) <= 6 and abs(y - 223) <= 4  # "OLD TEXT" in the monitor (live click point 1610, 313)
    assert abs(where["scale"] - 0.408) < 0.03


def test_text_split_by_a_word_gap_is_located_as_one_line():
    # "RUS ชนกำแพง" (live 2026-11-22): the gap splits the monitor change into two blobs.
    where = ui.locate_in_window(_img("split_frame_on"), _img("split_frame_off"), _img("split_monitor_on"), _img("split_monitor_off"))
    x, y = where["point"]
    assert abs(x - 211) <= 6 and abs(y - 206) <= 4
    assert abs(where["scale"] - 0.542) < 0.03


def test_frames_without_a_change_are_refused():
    with pytest.raises(RuntimeError, match="draws nothing"):
        ui.locate_in_window(_img("frame_on"), _img("frame_on"), _img("monitor_on"), _img("monitor_off"))


def test_paste_attributes_boxes_read_from_the_dialog():
    image = _img("paste_attributes")  # Paste Attributes as opened, live 2026-11-22: Motion, Opacity, Effects ticked
    assert image.size == ui.PASTE_SIZE
    assert all(ui.ticked(image, *box) for box in ui.PASTE_BOXES.values())
    assert not ui.ticked(image, 44, 197)  # Time Remapping, unticked in the same capture


def test_paste_attributes_reports_clips_that_differ(monkeypatch):
    import asyncio

    def clip(cid, opacity):
        return {"id": cid, "effects": [{"match_name": "AE.ADBE Opacity", "params": [{"index": 0, "value": opacity}]}]}

    calls = []

    async def premiere(command, args=None):
        calls.append(command)
        if command == "read_timeline":
            return {"tracks": [{"clips": [clip("V4@0", 80), clip("V4@10", 80), clip("V4@20", 100)]}]}
        return {}

    async def run_focused(premiere_, focus, sequence, action):
        return {"sequence": "S"}

    monkeypatch.setattr(ui.keys, "run_focused", run_focused)
    out = asyncio.run(ui.paste_attributes(premiere, {"source": "V4@0", "clips": ["V4@10", "V4@20", "V4@30"]}))
    assert out["matching"] == 1 and out["differ"] == ["V4@20", "V4@30"]
    assert calls == ["select_clips", "select_clips", "read_timeline"]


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


def test_window_wait_gives_the_last_grab_after_its_timeout(monkeypatch):
    on = _img("monitor_on")
    monkeypatch.setattr(ui, "window_image", lambda: on)
    assert ui.window_when(lambda a, b: False, timeout_s=0.05) is on


# Restyle by Linked style: OCR of the window with a 4-layer Graphic selected (layer 2 picked in
# Effect Controls, Properties showing Linked style "None"; live 2026-11-27, 2576x1408) and of the
# Linked style popup with a "CutDeck restyle aaaaaa" style in the project.
from cutdeck import ocr  # noqa: E402


def _ocr(name):
    return ocr.parse((FIX / f"ocr_{name}.txt").read_text(encoding="utf-8"), ocr.UPSCALE)


def test_ocr_lines_come_back_in_window_pixels():
    linked = next(line for line in _ocr("window") if "Linked style" in line["text"])
    assert linked["box"] == (2104, 621, 2182, 632)
    assert [w["text"] for w in linked["words"]][-2:] == ["Linked", "style"]


def test_effect_controls_text_rows_in_chain_order():
    rows = ui.effect_text_rows(_ocr("window"), 4)
    assert [y for _, y in rows] == sorted(y for _, y in rows) and len(rows) == 4
    assert all(abs(x - rows[0][0]) <= 2 for x, _ in rows) and 340 < rows[0][1] < 360
    with pytest.raises(RuntimeError, match="4 text layer rows.*3"):
        ui.effect_text_rows(_ocr("window"), 3)


def test_linked_style_dropdown_is_the_line_under_its_heading():
    x, y = ui.dropdown_under(_ocr("window"), "Linked style", [])
    assert 2150 <= x <= 2176 and 661 <= y <= 670
    assert ui.dropdown_under(_ocr("style_popup"), "Linked style", []) is None
    # Linked style at the panel's bottom: the line under it is the next panel's tab (live 2026-11-27).
    edges = [760 + y for y in ui.panel_edges(_img("linked_style_at_edge"), 0, 300)]
    assert edges and all(824 < y < 852 for y in edges)
    assert ui.dropdown_under(_ocr("window_style_at_edge"), "Linked style", edges) is None


def test_popup_row_is_picked_by_its_name_despite_ocr_slips():
    lines = _ocr("style_popup")
    x, y = ui.popup_row(lines, "CutDeck restyle aaaaaa")
    assert 140 < y < 165  # the 4th row, not "CutDeck probe style"
    assert ui.popup_row(lines, "None")[1] < 40
    with pytest.raises(RuntimeError, match="no row"):
        ui.popup_row(lines, "Lower third")


def test_multicam_dialog_reads_audio_sync_and_the_processed_bin_box():
    image = _img("multicam_dialog")  # as opened, live 2026-11-30: Audio track channel chosen, box unticked
    assert image.size == ui.MULTICAM_SIZE
    assert ui.radio_chosen(image, *ui.MULTICAM_AUDIO_RADIO)
    assert not any(ui.radio_chosen(image, 44, y) for y in (127, 151, 175, 271))  # In, Out, Timecode, Other Timecode
    assert not ui.ticked(image, *ui.MULTICAM_PROCESSED_BOX)
