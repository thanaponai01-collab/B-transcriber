"""Tests for speech_windows derivation from ingest speech spans (issue #72)."""

import numpy as np

from transcribe.audio import WindowPolicy, speech_windows

_AUDIO = np.zeros(60 * 16000, dtype=np.float32)
_NO_SPLIT = WindowPolicy(max_span_s=10_000.0)


def _ranges(wins):
    return [(w.start_s, w.end_s) for w in wins]


def test_speech_spans_padding_and_merging():
    # Gap < 800ms (300ms gap between 5000 and 5300) -> midpoint padding -> gap 0 -> merged
    # Gap >= 800ms (2600ms gap between 9000 and 11600) -> 400ms padding each -> remains separated
    spans = [(1000, 5000), (5300, 9000), (11600, 15000)]
    wins = speech_windows(_AUDIO, _NO_SPLIT, speech_spans=spans)
    # Span 1+2 merge to [0.6, 9.4], Span 3 becomes [11.2, 15.4]
    assert _ranges(wins) == [(0.6, 9.4), (11.2, 15.4)]


def test_speech_spans_clamped_to_audio_duration():
    # 2-second audio array (32000 samples)
    short_audio = np.zeros(2 * 16000, dtype=np.float32)
    spans = [(100, 1900)]
    wins = speech_windows(short_audio, _NO_SPLIT, speech_spans=spans)
    # Start clamped at 0.0, end clamped at 2.0
    assert _ranges(wins) == [(0.0, 2.0)]
