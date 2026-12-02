"""The cut-edge ruler (scripts/timeline_listen/edge_ruler.py): which edges count, and the per-fps hit window."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "edge_ruler", Path(__file__).resolve().parents[1] / "scripts" / "timeline_listen" / "edge_ruler.py")
er = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(er)

M = "E:/src.mp4"
F = 1 / 30


def clip(start, end, src_in, media=M, disabled=False):
    return {"start": start, "end": end, "source_in": src_in, "source_out": src_in + end - start,
            "media_path": media, "disabled": disabled}


def project(*clips, name="Main"):
    return {"sequences": [{"name": name, "audio_tracks": [{"clips": list(clips)}]}]}


def test_a_razor_cut_that_removed_nothing_is_no_edge():
    # 0-5 s and 5-9 s of source, back to back on the timeline: one piece, two edges.
    p = project(clip(10, 15, 0), clip(15, 19, 5), clip(19, 21, 30))
    assert er.pieces(p, M, F) == [(0, 9), (30, 32)]


def test_a_cut_that_removed_one_frame_stays_a_cut():
    p = project(clip(10, 15, 0), clip(15, 19, 5 + F))
    assert len(er.pieces(p, M, F)) == 2


def test_clips_that_do_not_touch_on_the_timeline_stay_apart():
    p = project(clip(10, 15, 0), clip(16, 20, 5))
    assert er.pieces(p, M, F) == [(0, 5), (5, 9)]


def test_a_clip_spanning_the_whole_file_is_no_piece():
    p = project(clip(0, 100.01, 0), clip(200, 210, 40))
    assert er.pieces(p, M, F, duration_s=100.0) == [(40, 50)]
    assert (0, 100.01) in er.pieces(p, M, F)  # no duration known: kept


def test_a_derived_sequence_adds_no_second_copy():
    p = {"sequences": project(clip(0, 5, 0), clip(5, 8, 5))["sequences"]
         + project(clip(3, 11, 0), name="YT")["sequences"]}
    assert er.pieces(p, M, F) == [(0, 8)]


def test_the_hit_window_is_one_frame_at_the_sources_rate():
    assert er.frame_grid(30, 1, 0) == (8467200000, 34)  # rows comparable with the 30 fps ruler
    assert er.frame_grid(25, 1, 0) == (10160640000, 40)
    assert er.frame_grid(1728600, 57623, 1) == (8467200000, 34)  # VFR phone clip: the whole rate
    row = {"diff": 38}
    assert er.hit(dict(row, win_ms=40)) == 1
    assert er.hit(dict(row, win_ms=34)) == 0
    assert er.hit(row) == 0  # a row written before the window was recorded: 34 ms
