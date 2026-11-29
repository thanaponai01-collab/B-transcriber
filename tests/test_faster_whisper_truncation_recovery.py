"""Truncated-tail recovery for the faster-whisper long-span decode path.

Covers the failure mode where faster-whisper stops generating early within a
long-span window and stretches the last word's timestamp out to the window's
end to fill the gap (see docs/ENGINES.md, "Early end-of-speech") —
and the fix's own pitfall: a fixed-offset cut can land mid-syllable and
reproduce a stray piece on both sides, since Thai subword pieces don't align
to word boundaries. _find_safe_cut is tested for choosing a real inter-token
gap instead of an arbitrary offset.
"""

import numpy as np
import pytest

from transcribe.contracts import RecognizedToken
from transcribe.engines.faster_whisper import (
    FasterWhisperEngine,
    _SR,
    _TRUNCATION_LOOKBACK_MS,
)


def _tok(text, start_ms, end_ms):
    return RecognizedToken(text, start_ms, end_ms, 0.9, "thai")


class _FakeWord:
    def __init__(self, word, start, end, probability=0.9):
        self.word = word
        self.start = start
        self.end = end
        self.probability = probability


class _FakeSegment:
    def __init__(self, words):
        self.words = words


# ── _find_safe_cut ──────────────────────────────────────────────────────────

def test_find_safe_cut_picks_largest_gap_not_fixed_offset():
    tokens_before = [_tok("มา", 0, 300), _tok("เขา", 2000, 2300)]
    # anchor 2300ms: the 1700ms gap between the two tokens is the only
    # candidate and should be chosen regardless of any fixed offset.
    idx = FasterWhisperEngine._find_safe_cut(tokens_before, anchor_ms=2300)
    assert idx == 0


def test_find_safe_cut_none_when_fewer_than_two_in_range():
    tokens_before = [_tok("มา", 0, 300)]
    assert FasterWhisperEngine._find_safe_cut(tokens_before, anchor_ms=2300) is None
    assert FasterWhisperEngine._find_safe_cut([], anchor_ms=2300) is None


def test_find_safe_cut_ignores_gaps_outside_lookback():
    # A big early gap sits outside the lookback window from the anchor, so
    # the (smaller) in-range gap must win instead of the biggest gap overall.
    far_gap_end = 0
    tokens_before = [
        _tok("a", far_gap_end, 100),
        _tok("b", 100 + _TRUNCATION_LOOKBACK_MS * 3, 100 + _TRUNCATION_LOOKBACK_MS * 3 + 50),
        _tok("c", 100 + _TRUNCATION_LOOKBACK_MS * 3 + 200, 100 + _TRUNCATION_LOOKBACK_MS * 3 + 260),
    ]
    anchor = tokens_before[-1].end_ms + 10
    idx = FasterWhisperEngine._find_safe_cut(tokens_before, anchor_ms=anchor)
    assert idx == 1  # the b/c gap, not the huge a/b gap far outside lookback


def test_find_safe_cut_prefers_word_start_over_bigger_mid_word_gap():
    # Real shape (HKS 168, 1:25): the biggest gap sat inside "ไม่" (ไม | ่มี),
    # and the re-decode from there dropped "ไม่มีเพื่อนครบ". A smaller gap before
    # a space-led piece is a word start and must win.
    tokens_before = [_tok(" แล้ว", 0, 300), _tok("เขาไม", 300, 600),
                     _tok("่มี", 900, 1100), _tok("เพื่อน", 1100, 1400),
                     _tok(" เพราะ", 1500, 1800), _tok("ว่า", 1800, 2000)]
    idx = FasterWhisperEngine._find_safe_cut(tokens_before, anchor_ms=2000)
    assert idx == 3  # cut before " เพราะ", not before "่มี"


# ── _recover_truncated_tail ─────────────────────────────────────────────────

def test_recovers_dropped_tail_and_cuts_at_real_gap():
    eng = FasterWhisperEngine()
    win_dur_ms = 9000
    tokens = [
        _tok("มา", 0, 300),
        _tok("เขา", 2000, 2300),          # real gap before this = safe cut point
        _tok("อง", 2300, win_dur_ms),      # stretched to fill the window: the bug
    ]
    sub_audio = np.zeros(int(win_dur_ms / 1000 * _SR), dtype=np.float32)

    captured = {}

    def fake_decode(audio_arr, clip_timestamps, vad_filter, common_kwargs, bs):
        captured["len"] = len(audio_arr)
        return [_FakeSegment([_FakeWord(" recovered", 0.0, 1.0)])], bs

    eng._decode = fake_decode
    merged, bs = eng._recover_truncated_tail(tokens, sub_audio, {}, 8)

    assert bs == 8
    # kept only "มา" — the cut lands at the real 1700ms gap, not at "เขา"'s
    # own suspicious-adjacent boundary, so "เขา" is dropped from kept and
    # left entirely to the fresh redecode (avoiding a straddled duplicate).
    assert [t.text for t in merged[:1]] == ["มา"]
    recovered = merged[1:]
    assert len(recovered) == 1
    assert recovered[0].text == " recovered"
    # tail redecode started at "เขา"'s own start (2000ms), offset applied
    assert recovered[0].start_ms == 2000
    assert recovered[0].end_ms == 3000
    assert captured["len"] == len(sub_audio) - int(2000 / 1000 * _SR)


def test_recovers_when_suspicious_word_ends_well_short_of_window_end():
    """2026-08-10 fix (TODO_LEDGER.md incident investigation): a suspicious
    word no longer has to be stretched all the way to the window's own end
    to trigger recovery. Confirmed on real production audio that requiring
    that silently skipped genuine content loss where the model produced a
    stray fragment and then simply stopped, well short of the window
    boundary, with real speech still sitting undecoded in the rest of the
    window's audio."""
    eng = FasterWhisperEngine()
    win_dur_ms = 9000
    tokens = [
        _tok("มา", 0, 300),
        _tok("เขา", 2000, 2300),
        _tok("อง", 2300, 4000),  # suspicious (>=1500ms) but ends 5s short of win_dur_ms
    ]
    sub_audio = np.zeros(int(win_dur_ms / 1000 * _SR), dtype=np.float32)

    def fake_decode(audio_arr, clip_timestamps, vad_filter, common_kwargs, bs):
        return [_FakeSegment([_FakeWord(" recovered", 0.0, 1.0)])], bs

    eng._decode = fake_decode
    merged, bs = eng._recover_truncated_tail(tokens, sub_audio, {}, 8)

    assert bs == 8
    assert [t.text for t in merged] == ["มา", " recovered"]


def _redecode_to(text):
    def fake_decode(audio_arr, clip_timestamps, vad_filter, common_kwargs, bs):
        return [_FakeSegment([_FakeWord(text, 0.0, 1.0)])], bs
    return fake_decode


def _no_redecode(*a, **k):
    raise AssertionError("should not redecode")


@pytest.mark.parametrize("tokens,sub_audio", [
    pytest.param([_tok("มา", 0, 300), _tok("เขา", 2000, 2300)], np.zeros(_SR), id="normal_last_word"),
    # one token before the suspicious tail: _find_safe_cut has nothing to compare, so bail out
    pytest.param([_tok("มา", 0, 300), _tok("อง", 300, 9000)], np.zeros(int(9.0 * _SR)), id="no_safe_cut"),
    # the safe cut (at เขา's start) leaves only 300 ms of audio to redecode
    pytest.param([_tok("มา", 0, 300), _tok("เขา", 2000, 2300), _tok("อง", 2300, 4000)],
                 np.zeros(int(2.3 * _SR), dtype=np.float32), id="tail_audio_too_short"),
    # the window ends only 200 ms after the last word
    pytest.param([_tok("มา", 0, 300), _tok("เขา", 2000, 2300)], np.zeros(int(2.5 * _SR)),
                 id="window_ends_close_to_last_word"),
])
def test_no_recovery(tokens, sub_audio):
    eng = FasterWhisperEngine()
    eng._decode = _no_redecode
    merged, bs = eng._recover_truncated_tail(tokens, sub_audio, {}, 8)
    assert merged is tokens
    assert bs == 8


@pytest.mark.parametrize("tokens,audio_s", [
    pytest.param([_tok("มา", 0, 300), _tok("ไป", 900, 1100), _tok("อ้า", 1100, 3100),
                  _tok("ก็", 3100, 3300), _tok("ได้", 3300, 3500)], 3.6, id="2_s_piece_then_normal_pieces"),
    pytest.param([_tok("มา", 0, 300), _tok("เขา", 2000, 2200), _tok("นะ", 2200, 2240)], 2.4,
                 id="normal_piece_then_short_piece"),
    pytest.param([_tok("มา", 0, 300), _tok("เขา", 2000, 2200), _tok("นะ", 2200, 2200)], 2.4,
                 id="normal_piece_then_0_ms_piece"),
    pytest.param([_tok("มา", 0, 300), _tok("ไป", 900, 1100), _tok("อะไร", 1100, 2400)], 2.6,
                 id="1300_ms_last_piece_no_0_ms_pieces"),
])
def test_issue_94_piece_is_not_redecoded(tokens, audio_s):
    eng = FasterWhisperEngine()
    eng._decode = _no_redecode
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(int(audio_s * _SR)), {}, 8)
    assert merged is tokens


def test_empty_tokens_returns_unchanged():
    eng = FasterWhisperEngine()
    merged, bs = eng._recover_truncated_tail([], np.zeros(_SR), {}, 8)
    assert merged == []
    assert bs == 8


# ── failure mode (B): normal-looking last word, real audio left undecoded ──

def test_recovers_trailing_gap_after_normal_last_word():
    """2026-08-10 incident (production job, 45.6s long-span clip): faster-
    whisper stopped generating with an ordinary-duration last word while real
    speech still sat undecoded in the rest of the window -- mode (A)'s
    stretched-word check can't see this since no word looks anomalous."""
    eng = FasterWhisperEngine()
    win_dur_ms = 9000
    tokens = [
        _tok("มา", 0, 300),
        _tok("เขา", 2000, 2180),  # ordinary 180ms duration, not suspicious
    ]
    sub_audio = np.zeros(int(win_dur_ms / 1000 * _SR), dtype=np.float32)

    def fake_decode(audio_arr, clip_timestamps, vad_filter, common_kwargs, bs):
        return [_FakeSegment([_FakeWord(" recovered", 0.0, 1.0)])], bs

    eng._decode = fake_decode
    merged, bs = eng._recover_truncated_tail(tokens, sub_audio, {}, 8)

    assert bs == 8
    # both original tokens kept -- the last word was never suspect -- plus
    # the redecoded tail appended after it
    assert [t.text for t in merged] == ["มา", "เขา", " recovered"]
    assert merged[-1].start_ms == 2180
    assert merged[-1].end_ms == 3180


# ── issue #94: zero-length pieces trail the stretched one ───────────────────

@pytest.mark.parametrize("tokens,redecoded,audio_s,texts,tail_start_ms", [
    ([_tok("เดิม", 0, 400), _tok("ไป", 900, 1100), _tok("เรื่อย", 1100, 2600), _tok("เร", 2600, 2600)],
     "ไปเรื่อยเรื่อย", 2.8, ["เดิม", "ไปเรื่อยเรื่อย"], 900),
    # last window of job 59: a 1300 ms vowel mark, two 0 ms pieces, ~210 ms left
    ([_tok("เดิม", 18000, 18400), _tok("ม", 18900, 19000), _tok("ไป", 19000, 19160),
      _tok("เร", 19160, 19360), _tok("ื่", 19360, 20660), _tok("อย", 20660, 20660), _tok("เร", 20660, 20660)],
     "มันก็จะเฉือนเราไปเรื่อยเรื่อย", 20.867, ["เดิม", "มันก็จะเฉือนเราไปเรื่อยเรื่อย"], None),
    # gold Short2 at -1.2 dB, first long window: a 6.8 s vowel mark, then 20 ms and 0 ms pieces;
    # 17.1-21.3 s of speech was never decoded (2026-11-25)
    ([_tok("ทั้งนั้น", 15240, 15740), _tok("อย่าให้เขารู้ส", 16340, 17080),
      _tok("ึ", 17080, 23900), _tok("ก", 23900, 23920), _tok("ต", 23920, 23920)],
     "อย่าให้เขารู้สึกตัวเอง", 25, ["ทั้งนั้น", "อย่าให้เขารู้สึกตัวเอง"], 16340),
    # gold Short3: behind a 40 ms piece
    ([_tok("ใจ", 17000, 17300), _tok("ของ", 18000, 19040),
      _tok("ภ", 19040, 24940), _tok("ร", 24940, 24980), _tok("ร", 24980, 24980)],
     "ของภรรยาเรา", 25, ["ใจ", "ของภรรยาเรา"], None),
    # gold Short2 at -12 dB: a gross stretch behind a 1020 ms piece
    ([_tok("ทั้งนั้น", 15240, 15740), _tok("อย่าให้เขารู้ส", 16340, 17080),
      _tok("ึ", 17080, 23900), _tok("ก", 23900, 23920), _tok("ต", 23920, 23920), _tok("ั", 23920, 24940)],
     "อย่าให้เขารู้สึกตัวเอง", 25, ["ทั้งนั้น", "อย่าให้เขารู้สึกตัวเอง"], None),
    # gold Short3 at -12 dB: a gross stretch behind a 540 ms piece
    ([_tok("ใจ", 17000, 17300), _tok("ของ", 18000, 19040), _tok("ภ", 19040, 24440),
      _tok("ร", 24440, 24980), _tok("ร", 24980, 24980), _tok("ย", 24980, 24980), _tok("า", 24980, 24980)],
     "ของภรรยาเรา", 25, ["ใจ", "ของภรรยาเรา"], None),
    # collapsed pieces don't use up the scan: five 0 ms marks after the 540 ms piece
    ([_tok("ใจ", 17000, 17300), _tok("ของ", 18000, 19040), _tok("ภ", 19040, 24440),
      _tok("ร", 24440, 24980)] + [_tok("ะ", 24980, 24980) for _ in range(5)],
     "ของภรรยาเรา", 25, ["ใจ", "ของภรรยาเรา"], None),
    # trailing-gap recovery keeps a zero-length last piece: the redecode starts at its timestamp
    ([_tok("มา", 0, 300), _tok("เขา", 2000, 2180), _tok("ไง", 2180, 2180)],
     " recovered", 9, ["มา", "เขา", "ไง", " recovered"], None),
    # a stretched piece with no pause to cut on still gets trailing-gap recovery
    ([_tok("มา", 0, 2000), _tok("นะ", 2000, 2000)], " recovered", 9, ["มา", "นะ", " recovered"], None),
], ids=["hidden_behind_0_ms_piece", "job_59", "gold_short2", "gold_short3", "gold_short2_minus_12_db",
        "gold_short3_minus_12_db", "many_0_ms_pieces", "trailing_gap_keeps_0_ms_last_piece",
        "stretch_with_no_pause_to_cut_on"])
def test_zero_length_pieces_after_a_stretch(tokens, redecoded, audio_s, texts, tail_start_ms):
    eng = FasterWhisperEngine()
    eng._decode = _redecode_to(redecoded)
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(int(audio_s * _SR)), {}, 8)
    assert [t.text for t in merged] == texts
    if tail_start_ms is not None:
        assert merged[-1].start_ms == tail_start_ms
