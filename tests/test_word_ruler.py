"""The word ruler (scripts/timeline_listen/word_ruler.py) counts wrong cuts and misses exactly:
WORD_RULER.md's P1 and P2 on hand-made geometry, before any real source."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "timeline_listen"))

import word_ruler as wr  # noqa: E402

F = 1000 / 30


def _prep(final_pieces, base_keep, sound):
    """sound: (start_ms, end_ms) spans over the line; 10 s of source."""
    over = np.full(1000, -10.0)
    for a, b in sound:
        over[a // 10:b // 10] = 5.0
    pieces = [(a, b, t, t + b - a) for a, b, t in final_pieces]
    runs = wr.chains(pieces, F)
    region = wr.union((r[0][0], r[-1][1]) for r in runs)
    keep = wr.union((p[0], p[1]) for r in runs for p in r)
    rem = wr.classify(wr.removals(region, keep, base_keep, F), over, [])
    return {"region": region, "keep": keep, "base_keep": base_keep, "over": over, "frame_ms": F, "removals": rem}


# Speech 0-1000, a stumble 1200-1500, speech 1600-3000; the rough cut removed 2000-2100 (a pause
# inside the speech), the user removed the stumble and 5000-9500 (content).
SOUND = [(0, 1000), (1200, 1500), (1600, 1990), (2110, 3000), (3100, 4900), (5000, 9500), (9600, 9990)]
BASE = [(0, 2000), (2100, 10000)]
FINAL = [(0, 1100, 0), (1550, 2000, 1100), (2100, 4950, 1550), (9550, 10000, 4400)]


def test_kinds_and_identity_scores_zero():
    p = _prep(FINAL, BASE, SOUND)
    assert [r["kind"] for r in p["removals"]] == ["stumble", "content"]
    got = wr.score(p, wr.identity(p), [])
    assert (got["wrong"], got["misses"], got["stumbles"], got["content_removals"]) == (0, 0, 1, 1)


def test_a_cut_across_a_rough_join_is_one_wrong_cut():
    p = _prep(FINAL, BASE, SOUND)
    got = wr.score(p, wr.identity(p) + [(1900, 2000), (2100, 2200)], [])  # one plan cut, mapped in two
    assert got["wrong"] == 1


def test_a_cut_of_kept_pause_only_is_not_wrong_and_a_half_found_stumble_is_found():
    p = _prep(FINAL, BASE, SOUND)
    got = wr.score(p, [(1000, 1100), (1350, 1550), (5000, 9500)], [])  # pause 1000-1100; stumble 150 of 300 ms
    assert (got["wrong"], got["misses"]) == (0, 0)
    got = wr.score(p, [(1400, 1550), (5000, 9500)], [])  # 100 of 300 ms: missed
    assert got["misses"] == 1


def test_markers_count_inside_the_scored_region():
    p = _prep(FINAL, BASE, SOUND)
    got = wr.score(p, wr.identity(p), [(1200, 1500, "repeat"), (20000, 20100, "filler")])
    assert got["markers"] == 1 and got["sum"] == 1
