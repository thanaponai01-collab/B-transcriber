"""The surrogate audit (tools/ruler_audit.py): fault injectors, the outcome on them, and the statistics."""

import pytest

from cutdeck.edit_distance import body_of, distance
from tools.ruler_audit import cut_off_ends, day_bootstrap, ripple_remove, spearman, table

M = "G:/main.mp4"


def clip(start, end, src_in):
    return {"start": start, "end": end, "source_in": src_in, "source_out": src_in + end - start,
            "media_path": M, "label": 1, "disabled": False}


def final(n=10):
    sound = [clip(10 * i, 10 * i + 10, 100 * i) for i in range(n)]
    return {"name": "s", "audio_tracks": [{"clips": sound}],
            "video_tracks": [{"clips": [dict(c) for c in sound]}]}


def test_dropped_context_ripples_and_the_outcome_counts_two_edges_a_piece():
    seq = final()
    m, info = ripple_remove(seq, 0, 100, 0.2)
    assert info["removed_s"] == 20
    starts = [c["start"] for c in m["audio_tracks"][0]["clips"]]
    assert starts == [0, 10, 20, 30, 40, 50, 60, 70]  # no gap left behind
    assert len(m["video_tracks"][0]["clips"]) == 8
    assert distance(body_of(m, 0, 80), body_of(seq, 0, 100)).dialogue_edges == 4


def test_cut_off_ends_moves_one_edge_per_piece_and_closes_the_gap():
    seq = final()
    m, info = cut_off_ends(seq, 0, 100, 0.5, 0.3)
    assert info["ends_cut"] == 5
    a1 = m["audio_tracks"][0]["clips"]
    assert a1[0]["end"] == pytest.approx(9.7) and a1[1]["start"] == pytest.approx(9.7)
    assert distance(body_of(m, 0, 98.5), body_of(seq, 0, 100)).dialogue_edges == 10


def test_spearman_ranks_ties_and_bootstrap_needs_two_days():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert spearman([1, 1, 1], [1, 2, 3]) is None
    assert day_bootstrap([("d1", 1, 1), ("d1", 2, 2)]) is None
    lo, hi = day_bootstrap([("d1", 1, 1), ("d1", 2, 2), ("d2", 3, 3), ("d2", 4, 4), ("d3", 5, 5)])
    assert lo <= hi <= 1.0


def row(rid, day, kind, v):
    return {"id": rid, "day": day, "kind": kind,
            "gates": {g: {"value": v} for g in ("same_frame_share", "near_miss_covers", "source_repeats",
                                                "draft_labels")}}


def test_table_mde_and_days_to_see_the_gap():
    bt = {"rows": [row(f"f{i}", f"d{i}", "final", 0.1 * (i % 2)) for i in range(4)]
          + [row("x1", "d0", "draft", 0.5), row("x2", "d0", "draft", 0.7), row("x3", "d2", "draft", 0.9)]}
    t = table(bt, {"x1": 1.0, "x2": 2.0, "x3": 3.0})["same_frame_share"]
    sd = 0.0577  # stdev of the finals 0, 0.1, 0, 0.1
    assert t["between_day_sd"] == pytest.approx(sd, abs=1e-4)
    assert t["mde_two_groups_at_n_days"] == pytest.approx(2.8 * sd * (2 / 4) ** 0.5, abs=1e-3)
    assert t["draft_days"] == 2  # d0's two drafts are one day: mean 0.6, then d2 0.9
    assert t["draft_minus_final_mean"] == pytest.approx(0.75 - 0.05)
    assert t["days_per_group_to_see_gap"] == 1
    assert (t["outcome_rho"], t["outcome_pairs"], t["outcome_days"]) == (1.0, 3, 2)
