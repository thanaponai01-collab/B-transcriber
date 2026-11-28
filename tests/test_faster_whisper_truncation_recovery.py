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


def test_no_recovery_when_last_word_duration_is_normal():
    eng = FasterWhisperEngine()
    tokens = [_tok("มา", 0, 300), _tok("เขา", 2000, 2300)]
    eng._decode = lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not redecode"))
    merged, bs = eng._recover_truncated_tail(tokens, np.zeros(_SR), {}, 8)
    assert merged is tokens
    assert bs == 8


def test_no_recovery_when_no_safe_cut_available():
    eng = FasterWhisperEngine()
    win_dur_ms = 9000
    # Only one token before the suspicious tail -> _find_safe_cut has nothing
    # to compare and returns None -> bail out rather than guess a boundary.
    tokens = [_tok("มา", 0, 300), _tok("อง", 300, win_dur_ms)]
    eng._decode = lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not redecode"))
    merged, bs = eng._recover_truncated_tail(tokens, np.zeros(int(win_dur_ms / 1000 * _SR)), {}, 8)
    assert merged is tokens
    assert bs == 8


def test_no_recovery_when_tail_audio_too_short():
    """The safe-cut point (tokens_before's own largest gap, ahead of the
    suspicious word) lands close enough to sub_audio's own end that there's
    under 0.5s of real leftover audio to redecode -- still correctly a no-op
    even though the boundary-proximity gate itself is gone."""
    eng = FasterWhisperEngine()
    tokens = [
        _tok("มา", 0, 300),
        _tok("เขา", 2000, 2300),   # safe cut lands at this token's own start
        _tok("อง", 2300, 4000),    # suspicious (>=1500ms)
    ]
    sub_audio = np.zeros(int(2.3 * _SR), dtype=np.float32)  # only 300ms left after the cut
    eng._decode = lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not redecode"))
    merged, bs = eng._recover_truncated_tail(tokens, sub_audio, {}, 8)
    assert merged is tokens
    assert bs == 8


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


def test_no_trailing_gap_recovery_when_window_ends_close_to_last_word():
    eng = FasterWhisperEngine()
    tokens = [_tok("มา", 0, 300), _tok("เขา", 2000, 2300)]
    eng._decode = lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not redecode"))
    # window ends only 200ms after the last word -- well under the threshold
    merged, bs = eng._recover_truncated_tail(tokens, np.zeros(int(2.5 * _SR)), {}, 8)
    assert merged is tokens
    assert bs == 8


# ── issue #94: zero-length pieces trail the stretched one ───────────────────

def _redecode_to(text):
    def fake_decode(audio_arr, clip_timestamps, vad_filter, common_kwargs, bs):
        return [_FakeSegment([_FakeWord(text, 0.0, 1.0)])], bs
    return fake_decode


def _no_redecode(*a, **k):
    raise AssertionError("should not redecode")


def test_stretched_piece_hidden_behind_a_zero_length_piece_is_recovered():
    eng = FasterWhisperEngine()
    tokens = [_tok("เดิม", 0, 400), _tok("ไป", 900, 1100),
              _tok("เรื่อย", 1100, 2600), _tok("เร", 2600, 2600)]
    eng._decode = _redecode_to("ไปเรื่อยเรื่อย")
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(int(2.8 * _SR)), {}, 8)
    assert [t.text for t in merged] == ["เดิม", "ไปเรื่อยเรื่อย"]
    assert merged[-1].start_ms == 900


def test_job_59_shape_is_recovered():
    # Last window of job 59: a 1300 ms vowel mark, two 0 ms pieces, ~210 ms left.
    eng = FasterWhisperEngine()
    tokens = [_tok("เดิม", 18000, 18400), _tok("ม", 18900, 19000), _tok("ไป", 19000, 19160),
              _tok("เร", 19160, 19360), _tok("ื่", 19360, 20660),
              _tok("อย", 20660, 20660), _tok("เร", 20660, 20660)]
    eng._decode = _redecode_to("มันก็จะเฉือนเราไปเรื่อยเรื่อย")
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(int(20.867 * _SR)), {}, 8)
    assert [t.text for t in merged] == ["เดิม", "มันก็จะเฉือนเราไปเรื่อยเรื่อย"]


def test_gold_short2_shape_stretched_piece_behind_a_20_ms_piece_is_recovered():
    # Gold Short2 at -1.2 dB, first long window (0-25 s): a 6.8 s vowel mark, then 20 ms and
    # 0 ms pieces. 17.1-21.3 s of speech was never decoded (2026-11-25).
    eng = FasterWhisperEngine()
    tokens = [_tok("ทั้งนั้น", 15240, 15740), _tok("อย่าให้เขารู้ส", 16340, 17080),
              _tok("ึ", 17080, 23900), _tok("ก", 23900, 23920), _tok("ต", 23920, 23920)]
    eng._decode = _redecode_to("อย่าให้เขารู้สึกตัวเอง")
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(25 * _SR), {}, 8)
    assert [t.text for t in merged] == ["ทั้งนั้น", "อย่าให้เขารู้สึกตัวเอง"]
    assert merged[-1].start_ms == 16340


def test_gold_short3_shape_stretched_piece_behind_a_40_ms_piece_is_recovered():
    eng = FasterWhisperEngine()
    tokens = [_tok("ใจ", 17000, 17300), _tok("ของ", 18000, 19040),
              _tok("ภ", 19040, 24940), _tok("ร", 24940, 24980), _tok("ร", 24980, 24980)]
    eng._decode = _redecode_to("ของภรรยาเรา")
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(25 * _SR), {}, 8)
    assert [t.text for t in merged] == ["ใจ", "ของภรรยาเรา"]


def test_gold_short2_at_minus_12_db_gross_stretch_behind_a_1020_ms_piece_is_recovered():
    eng = FasterWhisperEngine()
    tokens = [_tok("ทั้งนั้น", 15240, 15740), _tok("อย่าให้เขารู้ส", 16340, 17080),
              _tok("ึ", 17080, 23900), _tok("ก", 23900, 23920), _tok("ต", 23920, 23920),
              _tok("ั", 23920, 24940)]
    eng._decode = _redecode_to("อย่าให้เขารู้สึกตัวเอง")
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(25 * _SR), {}, 8)
    assert [t.text for t in merged] == ["ทั้งนั้น", "อย่าให้เขารู้สึกตัวเอง"]


def test_gold_short3_at_minus_12_db_gross_stretch_behind_a_540_ms_piece_is_recovered():
    eng = FasterWhisperEngine()
    tokens = [_tok("ใจ", 17000, 17300), _tok("ของ", 18000, 19040), _tok("ภ", 19040, 24440),
              _tok("ร", 24440, 24980), _tok("ร", 24980, 24980), _tok("ย", 24980, 24980),
              _tok("า", 24980, 24980)]
    eng._decode = _redecode_to("ของภรรยาเรา")
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(25 * _SR), {}, 8)
    assert [t.text for t in merged] == ["ใจ", "ของภรรยาเรา"]


def test_gross_stretch_behind_many_zero_length_pieces_is_recovered():
    # Collapsed pieces don't use up the scan: five 0 ms marks after the 540 ms piece.
    eng = FasterWhisperEngine()
    tokens = [_tok("ใจ", 17000, 17300), _tok("ของ", 18000, 19040), _tok("ภ", 19040, 24440),
              _tok("ร", 24440, 24980)] + [_tok("ะ", 24980, 24980) for _ in range(5)]
    eng._decode = _redecode_to("ของภรรยาเรา")
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(25 * _SR), {}, 8)
    assert [t.text for t in merged] == ["ใจ", "ของภรรยาเรา"]


def test_2_s_piece_followed_by_normal_pieces_is_not_redecoded():
    eng = FasterWhisperEngine()
    tokens = [_tok("มา", 0, 300), _tok("ไป", 900, 1100), _tok("อ้า", 1100, 3100),
              _tok("ก็", 3100, 3300), _tok("ได้", 3300, 3500)]
    eng._decode = _no_redecode
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(int(3.6 * _SR)), {}, 8)
    assert merged is tokens


def test_normal_piece_before_a_short_piece_is_not_redecoded():
    eng = FasterWhisperEngine()
    tokens = [_tok("มา", 0, 300), _tok("เขา", 2000, 2200), _tok("นะ", 2200, 2240)]
    eng._decode = _no_redecode
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(int(2.4 * _SR)), {}, 8)
    assert merged is tokens


def test_normal_piece_before_a_zero_length_piece_is_not_redecoded():
    eng = FasterWhisperEngine()
    tokens = [_tok("มา", 0, 300), _tok("เขา", 2000, 2200), _tok("นะ", 2200, 2200)]
    eng._decode = _no_redecode
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(int(2.4 * _SR)), {}, 8)
    assert merged is tokens


def test_1300_ms_last_piece_without_zero_length_pieces_is_not_redecoded():
    eng = FasterWhisperEngine()
    tokens = [_tok("มา", 0, 300), _tok("ไป", 900, 1100), _tok("อะไร", 1100, 2400)]
    eng._decode = _no_redecode
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(int(2.6 * _SR)), {}, 8)
    assert merged is tokens


def test_trailing_gap_recovery_keeps_a_zero_length_last_piece():
    # The redecode starts at the piece's own timestamp, so dropping it loses it.
    eng = FasterWhisperEngine()
    tokens = [_tok("มา", 0, 300), _tok("เขา", 2000, 2180), _tok("ไง", 2180, 2180)]
    eng._decode = _redecode_to(" recovered")
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(9 * _SR), {}, 8)
    assert [t.text for t in merged] == ["มา", "เขา", "ไง", " recovered"]


def test_stretched_piece_with_no_pause_to_cut_on_still_gets_trailing_gap_recovery():
    eng = FasterWhisperEngine()
    tokens = [_tok("มา", 0, 2000), _tok("นะ", 2000, 2000)]
    eng._decode = _redecode_to(" recovered")
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(9 * _SR), {}, 8)
    assert [t.text for t in merged] == ["มา", "นะ", " recovered"]


# ── windows cut off at the decoder's token cap ──────────────────────────────

class _CappedSegment(_FakeSegment):
    def __init__(self, words, n_tokens):
        super().__init__(words)
        self.tokens = list(range(n_tokens))


def test_capped_window_drops_a_trailing_piece_with_a_broken_character():
    from transcribe.engines.faster_whisper import _TOKEN_CAP
    words = [_FakeWord(" ดู", 0.0, 0.2), _FakeWord("ของ", 3.0, 3.2), _FakeWord("เ�", 3.2, 3.3)]
    toks = FasterWhisperEngine._words_of([_CappedSegment(words, _TOKEN_CAP)])
    assert [t.text for t in toks] == [" ดู", "ของ"]
    toks = FasterWhisperEngine._words_of([_CappedSegment(words, _TOKEN_CAP - 1)])
    assert len(toks) == 3


def test_capped_window_redecodes_its_tail_even_when_little_audio_is_left():
    eng = FasterWhisperEngine()
    tokens = [_tok("มา", 0, 300), _tok("เขา", 8200, 8500)]
    eng._decode = _redecode_to(" recovered")
    assert eng._plan_truncated_tail(tokens, np.zeros(9 * _SR)) is None
    plan = eng._plan_truncated_tail(tokens, np.zeros(9 * _SR), capped=True)
    assert plan[3] == 8500
    merged, _ = eng._batch_recover_tails([(None, plan)], {}, 8)
    assert [t.text for t in merged[None]] == ["มา", "เขา", " recovered"]


def test_loop_test_flags_a_repeated_unit_but_not_doubling_or_one_held_character():
    from transcribe.engines.faster_whisper import _loops
    assert _loops("แตก แตก แตก แตก")
    assert _loops("แป๊กแป๊กแป๊กแป๊กแป๊ก")
    assert _loops("สิบเก้าสิบเก้าสิบเก้าสิบเก้า")
    assert not _loops("ไปเรื่อยเรื่อย เร็วเร็ว ผมว่าผมว่า")
    assert not _loops("ใช่ ใช่ ใช่")
    assert not _loops("ๆๆๆๆ 100000 บาท")


class _DecodedSegment(_FakeSegment):
    def __init__(self, start, text, n_tokens=10):
        super().__init__([_FakeWord(text, start, start + 1.0)])
        self.start, self.end, self.text, self.seek = start, start + 1.0, text, int(start * 100)
        self.tokens = list(range(n_tokens))


def test_a_looping_window_is_decoded_again_at_the_library_limit_and_replaces_its_first_decode():
    from transcribe.engines.faster_whisper import _LIBRARY_MAX_LENGTH, _MAX_LENGTH
    eng = FasterWhisperEngine()
    clips = [{"start": 0.0, "end": 25.0}, {"start": 21.0, "end": 46.0}]
    limits = []

    def fake_at(audio, clip, vad, common, bs, max_length):
        limits.append((max_length, len(clip)))
        if max_length == _MAX_LENGTH:
            # Segment starts are rounded to 10 ms frames: 20.996 belongs to the window at 21.0.
            return [_DecodedSegment(0.0, "สวัสดีครับ"), _DecodedSegment(20.996, "แตก แตก แตก แตก แตก")], bs
        return [_DecodedSegment(20.996, "แตกแล้วก็ไปต่อ")], bs

    eng._decode_at = fake_at
    segs, _ = eng._decode(np.zeros(46 * _SR), clips, False, {}, 8)
    assert [s.text for s in segs] == ["สวัสดีครับ", "แตกแล้วก็ไปต่อ"]
    assert limits == [(_MAX_LENGTH, 2), (_LIBRARY_MAX_LENGTH, 1)]
