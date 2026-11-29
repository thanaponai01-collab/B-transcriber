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

def test_find_safe_cut_prefers_word_start_over_bigger_mid_word_gap():
    # Real shape (HKS 168, 1:25): the biggest gap sat inside "ไม่" (ไม | ่มี),
    # and the re-decode from there dropped "ไม่มีเพื่อนครบ". A smaller gap before
    # a space-led piece is a word start and must win.
    tokens_before = [_tok(" แล้ว", 0, 300), _tok("เขาไม", 300, 600),
                     _tok("่มี", 900, 1100), _tok("เพื่อน", 1100, 1400),
                     _tok(" เพราะ", 1500, 1800), _tok("ว่า", 1800, 2000)]
    idx = FasterWhisperEngine._find_safe_cut(tokens_before, anchor_ms=2000)
    assert idx == 3  # cut before " เพราะ", not before "่มี"


def _redecode_to(text):
    def fake_decode(audio_arr, clip_timestamps, vad_filter, common_kwargs, bs):
        return [_FakeSegment([_FakeWord(text, 0.0, 1.0)])], bs
    return fake_decode


def _no_redecode(*a, **k):
    raise AssertionError("should not redecode")


# ── _recover_truncated_tail, issue #94: zero-length pieces trail the stretched one ──

def test_1300_ms_last_piece_without_zero_length_pieces_is_not_redecoded():
    eng = FasterWhisperEngine()
    tokens = [_tok("มา", 0, 300), _tok("ไป", 900, 1100), _tok("อะไร", 1100, 2400)]
    eng._decode = _no_redecode
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(int(2.6 * _SR)), {}, 8)
    assert merged is tokens


@pytest.mark.parametrize("tokens,redecoded,audio_s,texts,tail_start_ms", [
    ([_tok("เดิม", 0, 400), _tok("ไป", 900, 1100), _tok("เรื่อย", 1100, 2600), _tok("เร", 2600, 2600)],
     "ไปเรื่อยเรื่อย", 2.8, ["เดิม", "ไปเรื่อยเรื่อย"], 900),
    # collapsed pieces don't use up the scan: five 0 ms marks after the 540 ms piece
    ([_tok("ใจ", 17000, 17300), _tok("ของ", 18000, 19040), _tok("ภ", 19040, 24440),
      _tok("ร", 24440, 24980)] + [_tok("ะ", 24980, 24980) for _ in range(5)],
     "ของภรรยาเรา", 25, ["ใจ", "ของภรรยาเรา"], None),
    # a stretched piece with no pause to cut on still gets trailing-gap recovery
    ([_tok("มา", 0, 2000), _tok("นะ", 2000, 2000)], " recovered", 9, ["มา", "นะ", " recovered"], None),
], ids=["hidden_behind_0_ms_piece", "many_0_ms_pieces", "stretch_with_no_pause_to_cut_on"])
def test_zero_length_pieces_after_a_stretch(tokens, redecoded, audio_s, texts, tail_start_ms):
    eng = FasterWhisperEngine()
    eng._decode = _redecode_to(redecoded)
    merged, _ = eng._recover_truncated_tail(tokens, np.zeros(int(audio_s * _SR)), {}, 8)
    assert [t.text for t in merged] == texts
    if tail_start_ms is not None:
        assert merged[-1].start_ms == tail_start_ms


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
