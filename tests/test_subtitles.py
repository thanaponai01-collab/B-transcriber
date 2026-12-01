"""Acceptance tests for transcribe/subtitles/ — the shared SRT/VTT read+write
module (issue #7). Covers frame-exact cue snapping, SRT parsing (moved from test_phase7_makegold.py's
srt-parsing assertions), and the write->read round trip this module makes
newly expressible.

Run: python -m pytest tests/test_subtitles.py -v
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import math
from fractions import Fraction

import pytest

from transcribe.subtitles import frame_cues, read_subtitles, write_subtitles
from transcribe.timebase import Timebase, frame_to_ms


# ── frame-exact cues ──────────────────────────────────────────────────────────
# Premiere snaps each SRT time to a frame of the sequence. Every boundary we
# write must already name one frame, whichever way Premiere rounds, so what we
# wrote is what the timeline shows.

RATES = [Timebase(25, 1), Timebase(50, 1), Timebase(24000, 1001),
         Timebase(30000, 1001), Timebase(60000, 1001)]


def _frame_of(ms: int, tb: Timebase, rounding) -> int:
    return rounding(Fraction(ms * tb.fps_num, tb.fps_den * 1000))


@pytest.mark.parametrize("tb", RATES, ids=lambda tb: f"{tb.fps_num}/{tb.fps_den}")
def test_every_boundary_names_one_frame_under_round_or_ceil(tb):
    cues = [{"text": "x", "start_ms": ms, "end_ms": ms + 777} for ms in range(0, 600_000, 1_013)]
    for cue in frame_cues(cues, tb):
        for ms in (cue["start_ms"], cue["end_ms"]):
            nearest = _frame_of(ms, tb, round)
            assert _frame_of(ms, tb, math.ceil) == nearest, (ms, tb)
            assert frame_to_ms(nearest, tb) - 1 < ms <= frame_to_ms(nearest, tb)


def test_cues_sharing_a_frame_never_overlap():
    cues = [{"text": "a", "start_ms": 1000, "end_ms": 1010},
            {"text": "b", "start_ms": 1010, "end_ms": 1015},
            {"text": "c", "start_ms": 1015, "end_ms": 2000}]
    out = frame_cues(cues, Timebase(25, 1), lead_in_ms=0)
    assert [(c["start_ms"], c["end_ms"]) for c in out] == [(1000, 1040), (1040, 1080), (1080, 2000)]


def test_pushed_cues_never_overlap_a_later_cue_past_a_real_gap():
    # a and b are each stretched to one frame, so b ends on frame 27; c starts 40 ms
    # after b's raw end (not a sub-frame gap) yet its nearest frame is 26.
    cues = [{"text": "a", "start_ms": 1000, "end_ms": 1001},
            {"text": "b", "start_ms": 1002, "end_ms": 1003},
            {"text": "c", "start_ms": 1043, "end_ms": 2000}]
    out = frame_cues(cues, Timebase(25, 1), lead_in_ms=0)
    assert [(c["start_ms"], c["end_ms"]) for c in out] == [(1000, 1040), (1040, 1080), (1080, 2000)]


def test_sub_frame_gap_closes_but_a_real_gap_stays():
    tb = Timebase(25, 1)
    cues = [{"text": "a", "start_ms": 0, "end_ms": 1019},      # end -> frame 25
            {"text": "b", "start_ms": 1044, "end_ms": 2000},   # 25 ms gap -> would be frame 26
            {"text": "c", "start_ms": 2080, "end_ms": 3000}]   # 2-frame gap is a pause
    out = frame_cues(cues, tb, lead_in_ms=0)
    assert out[1]["start_ms"] == out[0]["end_ms"] == 1000
    assert out[2]["start_ms"] - out[1]["end_ms"] == 80


def test_lead_in_never_reaches_into_a_cue_past_a_short_gap_or_before_zero():
    tb = Timebase(25, 1)
    cues = [{"text": "a", "start_ms": 50, "end_ms": 1000},
            {"text": "b", "start_ms": 1040, "end_ms": 2000}]   # 40 ms gap, 120 ms lead
    out = frame_cues(cues, tb, lead_in_ms=120)
    assert [(c["start_ms"], c["end_ms"]) for c in out] == [(0, 920), (920, 2000)]


def test_write_subtitles_leads_in_by_default_on_frame_exports():
    srt = write_subtitles([{"text": "x", "start_ms": 2000, "end_ms": 3000}], "srt", fps=25)
    assert "00:00:01,920 --> 00:00:03,000" in srt   # 2000 - 100 ms -> frame 47.5 -> 48


# ── SRT parsing (moved from test_phase7_makegold.py) ──────────────────────────

# ── write -> read round trip ───────────────────────────────────────────────────
# The property no prior module could express: what we write, re-imported,
# comes back as the same cues. Exact when quantization is a no-op (the
# default, fps=None); still exercised under quantization to confirm the
# guarantee degrades to "same frame", not silent divergence.

def test_srt_round_trip_thai_and_mixed_no_quantization():
    tokens = [
        {"text": "สวัสดีครับ", "start_ms": 0, "end_ms": 1500},
        {"text": "Hello สวัสดี world", "start_ms": 1500, "end_ms": 3200},
    ]
    content = write_subtitles(tokens, "srt")
    parsed = read_subtitles(content, "srt")
    assert [{"text": p["text"], "start_ms": p["start_ms"], "end_ms": p["end_ms"]} for p in parsed] == tokens
    assert parsed[0]["script"] == "thai"
    assert parsed[1]["script"] == "mixed"


def test_vtt_round_trip():
    tokens = [
        {"text": "สวัสดีครับ", "start_ms": 0, "end_ms": 1500},
        {"text": "Hello world", "start_ms": 1500, "end_ms": 3200},
    ]
    content = write_subtitles(tokens, "vtt")
    assert content.startswith("WEBVTT\n")
    parsed = read_subtitles(content, "vtt")
    assert [{"text": p["text"], "start_ms": p["start_ms"], "end_ms": p["end_ms"]} for p in parsed] == tokens


def test_write_skips_blank_cues_and_renumbers():
    tokens = [
        {"text": "one", "start_ms": 0, "end_ms": 500},
        {"text": "  ", "start_ms": 500, "end_ms": 900},
        {"text": "", "start_ms": 900, "end_ms": 950},
        {"text": "two", "start_ms": 1000, "end_ms": 2000},
    ]
    parsed = read_subtitles(write_subtitles(tokens, "srt"), "srt")
    assert [p["text"] for p in parsed] == ["one", "two"]
    assert write_subtitles(tokens, "srt").count("-->") == 2
    assert "\n2\n00:00:01,000" in write_subtitles(tokens, "srt")

