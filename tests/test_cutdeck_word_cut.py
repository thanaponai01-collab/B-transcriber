"""Cut by words: cuts land in the pauses around the removed words, in whole frames."""
import pytest

from cutdeck import word_cut
from cutdeck.timeline_transcript import TimelineWord

MS = 254016000
TPF = 8467200000  # 30 fps: 33.3 ms


def w(text, s, e):
    return TimelineWord(text, s * MS, e * MS, "A1@0", "a.mp4", s, e, 0, None)


# "one" 0.0-0.4, pause 600 ms, "two three" 1.0-1.8, pause 400 ms, "four" 2.2-2.6, "five" 2.6-3.0
WORDS = [w("one", 0, 400), w("two", 1000, 1400), w("three", 1400, 1800), w("four", 2200, 2600),
         w("five", 2600, 3000)]
END = 4000 * MS


def frames_s(cut):
    return [round(f * TPF / MS) for f in cut]


def test_cut_sits_in_the_pauses_and_keeps_a_natural_pause():
    p = word_cut.plan(WORDS, [{"text": "two three"}], TPF, END, keep_ms=250)
    (cut,) = p["cuts_frames"]
    a, b = frames_s(cut)
    assert 400 <= a <= 1000 and 1800 <= b <= 2200          # never into "one" or "four"
    kept_pause = (a - 400) + (2200 - b)
    assert 200 <= kept_pause <= 300                          # ~250 ms left at the join
    assert p["removals"][0]["pause_before_ms"] == 600 and p["removals"][0]["pause_after_ms"] == 400


def test_touching_words_cut_exactly_at_the_boundary_and_are_flagged_tight():
    p = word_cut.plan(WORDS, [{"text": "four"}], TPF, END)
    a, b = frames_s(p["cuts_frames"][0])
    assert 1800 <= a <= 2200 and b <= 2600 + 34              # ends at "five"'s start, within a frame
    assert p["removals"][0]["tight"] is True


def test_occurrence_and_errors():
    words = WORDS + [w("two", 3500, 3700)]
    with pytest.raises(ValueError, match="said 2 times"):
        word_cut.plan(words, [{"text": "two"}], TPF, END)
    p = word_cut.plan(words, [{"text": "two", "occurrence": 2}], TPF, END)
    assert frames_s(p["cuts_frames"][0])[0] >= 3000
    with pytest.raises(ValueError, match="not said"):
        word_cut.plan(WORDS, [{"text": "six"}], TPF, END)


def test_tick_span_and_overlapping_removals_merge():
    p = word_cut.plan(WORDS, [{"from_ticks": 950 * MS, "to_ticks": 1450 * MS}, {"text": "three"}], TPF, END)
    assert len(p["cuts_frames"]) == 1


def test_count():
    assert word_cut.count(WORDS, "two three") == 1 and word_cut.count(WORDS, "six") == 0


def test_a_phrase_inside_a_longer_word_is_not_cut():
    words = WORDS + [w("ten", 3500, 3700)]
    with pytest.raises(ValueError, match="inside longer words"):
        word_cut.plan(WORDS, [{"text": "hre"}], TPF, END)          # inside "three"
    p = word_cut.plan(words + [w("te", 3800, 3900)], [{"text": "te"}], TPF, END)  # "ten" skipped
    assert frames_s(p["cuts_frames"][0])[0] >= 3700


def _src(words):
    from cutdeck.timeline_transcript import SourceWord
    return {"a.mp4": [SourceWord(w.text, w.src_start_ms, w.src_end_ms, 0) for w in words]}


def test_plan_pieces_places_edges_in_the_source_pauses_in_the_order_given():
    # On a rough cut "four" sits right after "two three" (pause removed); in the source the
    # pause 1.8-2.2 s is still there. The piece must use the source's pause.
    from dataclasses import replace
    rough = [replace(w(t, a, b), src_start_ms=s, src_end_ms=e) for t, a, b, s, e in
             [("two", 0, 400, 1000, 1400), ("three", 400, 800, 1400, 1800), ("four", 800, 1200, 2200, 2600)]]
    four, = word_cut.plan_pieces(rough, [{"text": "four"}], TPF, _src(WORDS))
    a, b = int(four["in_ticks"]) // MS, int(four["out_ticks"]) // MS
    assert 1800 <= a <= 2200 and 2200 - a >= 20           # starts in the source pause, ~30 ms before (PAD_IN_MS)
    assert 2600 <= b <= 2600 + 34                          # "five" touches: ends at the boundary
    one, four2 = word_cut.plan_pieces(WORDS, [{"text": "one"}, {"text": "four"}], TPF, _src(WORDS))
    assert int(one["in_ticks"]) == 0 and 450 <= int(one["out_ticks"]) // MS <= 1000


def test_plan_pieces_with_no_pause_ends_at_the_word_boundary():
    level = lambda media, t: 8.0
    (piece,) = word_cut.plan_pieces(WORDS, [{"text": "four"}], TPF, _src(WORDS), level)
    assert abs(int(piece["out_ticks"]) - 2600 * MS) <= TPF and piece["no_quiet"]["end"] == 8.0


def test_plan_pieces_refuses_a_phrase_that_crosses_a_cut_in_its_source():
    from dataclasses import replace
    # "one" then "five" on this timeline, but 2.6 s apart in the source (the cut removed the middle).
    joined = [replace(w("one", 0, 400), src_start_ms=0, src_end_ms=400),
              replace(w("five", 400, 800), src_start_ms=2600, src_end_ms=3000)]
    with pytest.raises(ValueError, match="not one stretch"):
        word_cut.plan_pieces(joined, [{"text": "one five"}], TPF, _src(WORDS))


def test_a_pause_shorter_than_a_frame_takes_the_boundary_that_intrudes_least():
    # "x" ends at 1010 ms, "y" (removed) starts at 1020 ms: no frame boundary in the 10 ms pause.
    # Frame 30 = 1000 ms cuts 10 ms into the kept "x"; frame 31 = 1033 ms keeps 13 ms of "y".
    words = [w("x", 500, 1010), w("y", 1020, 1500), w("z", 1600, 2000)]
    p = word_cut.plan(words, [{"text": "y"}], TPF, END, keep_ms=0)
    assert p["cuts_frames"][0][0] == 30


def test_keep_ranges_keeps_the_phrases_in_place_and_cuts_the_rest():
    from cutdeck.timeline_transcript import Clip
    clips = [Clip("A1@0", 0, END, 0, END, "a.mp4")]
    r = word_cut.keep_ranges(WORDS, [{"text": "four"}, {"text": "one"}], TPF, clips, _src(WORDS))
    (one_a, one_b), (four_a, four_b) = r["keep_frames"]
    assert one_a == 0 and 400 <= one_b * TPF // MS <= 1000
    assert 1800 <= four_a * TPF // MS <= 2200 and four_b * TPF // MS <= 2600 + 34
    assert r["cuts_frames"] == [[one_b, four_a], [four_b, END // TPF]]


def test_keep_ranges_cuts_to_the_end_of_the_sequence_not_of_the_track():
    from cutdeck.timeline_transcript import Clip
    clips = [Clip("A1@0", 0, END, 0, END, "a.mp4")]
    r = word_cut.keep_ranges(WORDS, [{"text": "one"}], TPF, clips, _src(WORDS), end_ticks=10 * END)
    assert r["cuts_frames"][-1][1] == -(-10 * END // TPF)


def test_a_piece_takes_along_wordless_sound_that_touches_it():
    # A laugh at 0.70-0.95 s, no word on it, 50 ms before "two" (1.0 s); "one" ends at 0.4 s.
    level = lambda media, t: 5.0 if 700 * MS <= t < 950 * MS or 1000 * MS <= t < 1800 * MS else -5.0
    (piece,) = word_cut.plan_pieces(WORDS, [{"text": "two three"}], TPF, _src(WORDS), level, wordless_ms=600)
    assert int(piece["in_ticks"]) <= 700 * MS and int(piece["in_ticks"]) >= 400 * MS   # the laugh is kept, "one" is not
    far = lambda media, t: 5.0 if 450 * MS <= t < 600 * MS or 1000 * MS <= t < 1800 * MS else -5.0
    (piece,) = word_cut.plan_pieces(WORDS, [{"text": "two three"}], TPF, _src(WORDS), far, wordless_ms=600)
    assert int(piece["in_ticks"]) >= 800 * MS          # 400 ms of quiet between: not taken


def test_review2_wordless_reach_stops_short_of_the_next_words_onset_and_runs_past_the_last_word():
    from cutdeck.timeline_transcript import SourceWord
    words = [w("a", 0, 500), w("b", 610, 1000)]
    src = {"a.mp4": [SourceWord("a", 0, 500, 0), SourceWord("b", 610, 1000, 0)]}
    loud = lambda media, t: 5.0 if t < 500 * MS + 20 * MS or t >= 610 * MS - 20 * MS else -5.0  # ±20 ms read window
    (p,) = word_cut.plan_pieces(words, [{"text": "a"}], TPF, src, loud, wordless_ms=600)
    assert int(p["out_ticks"]) < 610 * MS - 20 * MS
    last = [w("a", 0, 500)]
    laugh = lambda media, t: 5.0 if t < 900 * MS else -5.0                  # a laugh after the file's last word
    (p,) = word_cut.plan_pieces(last, [{"text": "a"}], TPF, {"a.mp4": [SourceWord("a", 0, 500, 0)]}, laugh, wordless_ms=600)
    assert int(p["out_ticks"]) >= 890 * MS


def test_keep_ranges_edge_word_said_elsewhere_too():
    from cutdeck.timeline_transcript import Clip
    words = WORDS + [w("two", 3500, 3700)]            # "two" is said twice
    clips = [Clip("A1@0", 0, END, 0, END, "a.mp4")]
    r = word_cut.keep_ranges(words, [{"from_ticks": 950 * MS, "to_ticks": 1850 * MS}], TPF, clips, _src(words), end_ticks=END)
    (a, b), = r["keep_frames"]
    assert 400 <= a * TPF // MS <= 1000 and 1800 <= b * TPF // MS <= 2200


def test_overlapping_engine_words_are_still_one_stretch():
    from dataclasses import replace
    words = [replace(w("a", 0, 500), src_start_ms=1000, src_end_ms=1500),
             replace(w("b", 500, 900), src_start_ms=990, src_end_ms=1900)]   # b starts 10 ms before a
    (p,) = word_cut.plan_pieces(words, [{"text": "ab"}], TPF, _src(words))
    assert int(p["in_ticks"]) <= 990 * MS and int(p["out_ticks"]) >= 1900 * MS


def test_review3_zero_length_reordered_word_and_a_touching_jump_back_are_refused_or_ignored():
    from dataclasses import replace
    words = [replace(w("aa", 0, 400), src_start_ms=10000, src_end_ms=10400),
             replace(w("zz", 400, 400), src_start_ms=2000, src_end_ms=2000),
             replace(w("cc", 400, 800), src_start_ms=10400, src_end_ms=10800)]
    (p,) = word_cut.plan_pieces(words, [{"text": "aazzcc"}], TPF, _src(words))
    assert int(p["in_ticks"]) >= 9800 * MS                       # not back to the zero-length word
    back = [replace(w("aa", 0, 400), src_start_ms=10000, src_end_ms=10400),
            replace(w("bb", 400, 1300), src_start_ms=9100, src_end_ms=10001)]
    with pytest.raises(ValueError, match="not one stretch"):
        word_cut.plan_pieces(back, [{"text": "aabb"}], TPF, _src(back))


def test_quiet_frame_dip_moves_to_lowest_level_either_way():
    """WORD_RULER.md round 4: with no quiet frame, dip_ms moves the edge to the lowest level near it,
    in either direction; dip_ms 0 keeps the word boundary."""
    from cutdeck.word_cut import TICKS_PER_MS, _quiet_frame
    tpf = 40 * TICKS_PER_MS  # 25 fps
    levels = {8: 9.0, 9: 6.0, 10: 5.0, 11: 4.0, 12: 7.0}  # frame -> dB over the sound line (all loud)
    level_at = lambda t: levels.get(t // tpf, 20.0)  # noqa: E731
    assert _quiet_frame(10, 10 * tpf, 10 * tpf, tpf, level_at) == (10, 5.0)
    assert _quiet_frame(10, 10 * tpf, 10 * tpf, tpf, level_at, dip_ms=40) == (11, 4.0)
    levels[9] = 1.0
    assert _quiet_frame(10, 10 * tpf, 10 * tpf, tpf, level_at, dip_ms=40) == (9, 1.0)
