"""The pause ruler (scripts/timeline_listen/pause_ruler.py) counts pause disagreements exactly:
PAUSE_RULER.md's P1 and P2 on hand-made geometry, before any real source."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "timeline_listen"))

import pause_ruler as pr  # noqa: E402

F = 1000 / 30  # one frame at 30 fps, ms
# Words (ms): a sentence, a pause, a sentence; then a removed sentence; then more.
WORDS = [(0, 400), (450, 900), (1600, 2000), (2050, 2500), (3000, 3400), (4000, 4400), (4450, 4800)]


def _piece(i0, i1, t0):
    return (i0, i1, t0, t0 + i1 - i0)


def test_a_removed_pause_is_scored_and_a_removed_sentence_is_not():
    # Piece 1 keeps 0-1200 (words 1-2 and part of the pause), the user drops 1200-1550 (no word: a pause),
    # piece 2 keeps 1550-2700, the user drops 2700-3900 (holds the word at 3000: content), piece 3 keeps 3900-4800.
    pieces = [_piece(0, 1200, 0), _piece(1550, 2700, 1200), _piece(3900, 4800, 2350)]
    region, keep, removed = pr.scored(pieces, WORDS, F)
    assert removed == 1
    # Scored: first word to the removed pause, the pause, piece 2 up to its last word, piece 3 from its first word.
    assert region == [(0, 2500), (4000, 4800)]
    assert keep == [(0, 1200), (1550, 2700), (3900, 4800)]


def test_the_users_own_cut_scores_zero_and_a_shifted_cut_scores_two():
    pieces = [_piece(0, 1200, 0), _piece(1550, 2700, 1200)]
    region, keep, _ = pr.scored(pieces, WORDS, F)
    own = pr.minus([(0, 3000)], keep)
    assert pr.disagreements(region, keep, own, F)["over"] == 0
    assert pr.disagreements(region, keep, own, F)["under"] == 0
    shifted = pr.disagreements(region, keep, [(1300, 1650)], F)  # 100 ms late on both sides
    assert (shifted["over"], shifted["under"]) == (1, 1)
    within_a_frame = pr.disagreements(region, keep, [(1220, 1570)], F)  # 20 ms late: no edit
    assert (within_a_frame["over"], within_a_frame["under"]) == (0, 0)


def test_a_cut_inside_a_kept_pause_is_over_and_a_kept_removed_pause_is_under():
    pieces = [_piece(0, 1200, 0), _piece(1550, 2700, 1200)]
    region, keep, _ = pr.scored(pieces, WORDS, F)
    result = pr.disagreements(region, keep, [(1000, 1200)], F)  # cuts kept pause, keeps the removed one
    assert (result["over"], result["under"]) == (1, 1)
    assert result["over_ms"] == 200 and result["under_ms"] == 350


def test_planted_disagreements_are_counted_exactly():
    words = [(i * 3000, i * 3000 + 800) for i in range(40)]
    pieces, t = [], 0
    for i in range(40):  # each piece: a word and 1.7 s of pause after it; the user drops 500 ms of each pause
        a, b = i * 3000, i * 3000 + 2500
        pieces.append(_piece(a, b, t))
        t += b - a
    region, keep, removed = pr.scored(pieces, words, F)
    assert removed == 39
    for n in (1, 5, 10):
        cuts = pr.plant(region, keep, words, F, n, seed=n)
        got = pr.disagreements(region, keep, cuts, F)
        assert (got["over"], got["under"]) == (n, n)


def test_compare_is_b_minus_a_per_minute():
    rows = [{"source": d, "setting": s, "over": o, "under": 0, "kept_min": 1.0}
            for d, s, o in (("d1", "a", 10), ("d1", "b", 4), ("d2", "a", 8), ("d2", "b", 2))]
    got = pr.compare(rows, "a", "b", iters=200)
    assert got["a_per_min"] == 9 and got["b_per_min"] == 3 and got["delta"] == -6
    assert got["ci95"][1] < 0


def test_a_stretch_played_twice_does_not_hide_the_bodys_removed_pause():
    # A hook (1550-2500) plays first; then the body plays 0-1200 and 1550-2700 with the pause 1200-1550 removed.
    pieces = [_piece(1550, 2500, 0), _piece(0, 1200, 950), _piece(1550, 2700, 2150)]
    region, keep, removed = pr.scored(pieces, WORDS, F)
    assert removed == 1 and keep == [(0, 1200), (1550, 2700)]
    assert pr.disagreements(region, keep, [(1250, 1500)], F)["under"] == 2  # the removed pause, kept at both ends


def _seq(*clips):
    """A1 clips as (media, src_in_s, src_out_s, tl_start_s)."""
    return {"audio_tracks": [{"clips": [{"disabled": False, "media_path": m, "source_in": i, "source_out": o,
                                         "start": t, "end": t + o - i} for m, i, o, t in clips]}]}


def _cut_pieces(seq, media="m"):
    end_ms = pr.cut_end(seq) * 1000  # as prepare() filters
    return [p for p in pr.ordered_pieces(seq, media, F) if p[2] < end_ms]


def test_a_parked_tail_after_a_long_gap_is_dropped():
    cut = [("m", 0, 1.2, 0), ("m", 1.55, 2.7, 1.2)]
    seq = _seq(*cut, ("m", 0, 4.8, 40.0))  # the raw parked 37.65 s after the cut ends
    assert pr.scored(pr.ordered_pieces(seq, "m", F), WORDS, F)[2] == 0  # unfiltered, the parked raw wins
    region, keep, removed = pr.scored(_cut_pieces(seq), WORDS, F)
    assert removed == 1 and keep == [(0, 1200), (1550, 2700)]
    assert _cut_pieces(_seq(*cut)) == pr.ordered_pieces(_seq(*cut), "m", F)  # no gap: unchanged
    assert pr.cut_end(_seq(*cut)) == float("inf")


def test_a_gap_another_source_fills_is_not_a_gap():
    seq = _seq(("m", 0, 1.2, 0), ("o", 0, 40, 1.2), ("m", 1.55, 2.7, 41.2))
    assert len(_cut_pieces(seq)) == 2 and pr.cut_end(seq) == float("inf")
