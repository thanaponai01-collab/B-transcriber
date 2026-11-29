"""CutDeck Phase 2 acceptance tests (docs/archive/HANDOFF_CUTDECK_WORDLEVEL.md Phase 2).

Covers:
  2.1 filler_cuts revived on the Word timeline (not phrase-cue tokens).
  2.2 repeat_cuts — stutter / duplicated-word removal.
  2.3 the blade contract — CutSpan.blade, plan round-trip, XML crossfade.

All GPU-free. Run: python -m pytest tests/test_cutdeck_phase2.py -v
"""


from cutdeck.contracts import (
    BLADE_WORD,
    CUT,
    CutConfig,
    CutSpan,
    Segment,
    Timebase,
)
from cutdeck.rules import build_cut_spans, filler_cuts, repeat_cuts
from transcribe.words import Word

NTSC2997 = Timebase(fps_num=30000, fps_den=1001, duration_ms=3_600_000)


def _seg(id_, start, end, ids=None, text=""):
    return Segment(id=id_, start_ms=start, end_ms=end, token_ids=ids or [], text=text)


# ── 2.1 filler_cuts on the word timeline ──────────────────────────────────────


def test_filler_cuts_direct_empty_words_warns_and_returns_nothing(caplog):
    cfg = CutConfig(fillers_enabled=True, filler_lexicon=("เอ่อ",))
    with caplog.at_level("WARNING"):
        out = filler_cuts([], [], cfg, job_id=29)
    assert out == []
    assert any("job 29" in r.message for r in caplog.records)


def test_contextual_filler_only_cut_when_isolated_word_level():
    cfg = CutConfig(fillers_enabled=True, filler_lexicon=(),
                    filler_lexicon_contextual=("แบบ",), contextual_isolation_ms=200,
                    min_clip_ms=0)
    word = Word("แบบ", 1000, 1200, 0.9)

    # Not isolated (no surrounding silence) → kept.
    assert filler_cuts([word], [], cfg) == []

    # Isolated by >=200ms silence on both sides → cut.
    silences = [(800, 1000), (1200, 1400)]
    cuts = filler_cuts([word], silences, cfg)
    assert cuts and cuts[0][2] == "filler" and cuts[0][4] == BLADE_WORD


# ── 2.2 repeat_cuts — stutter / duplicated words ──────────────────────────────


def test_repeat_cuts_multi_word_ngram_keeps_last():
    cfg = CutConfig(repeats_enabled=True)
    words = [
        Word("เดือน", 0, 200, 0.9), Word("นึง", 200, 400, 0.9),
        Word("เดือน", 450, 650, 0.9), Word("นึง", 650, 850, 0.9),
    ]
    seg = _seg(0, 0, 850)
    cuts = repeat_cuts(words, [seg], cfg)
    assert len(cuts) == 1
    assert (cuts[0][0], cuts[0][1]) == (0, 400)  # first "เดือน นึง" cut, second kept


def test_repeat_cuts_mai_yamok_is_not_a_repeat():
    cfg = CutConfig(repeats_enabled=True)
    words = [Word("เด็ก", 0, 200, 0.9), Word("ๆ", 200, 300, 0.9)]
    seg = _seg(0, 0, 300)
    assert repeat_cuts(words, [seg], cfg) == []


def test_repeat_cuts_wired_through_build_cut_spans():
    cfg = CutConfig(repeats_enabled=True, min_clip_ms=0)
    words = [Word("ไป", 0, 200, 0.9), Word("ไป", 250, 450, 0.9), Word("ไป", 500, 700, 0.9)]
    seg = _seg(0, 0, 700)
    out = build_cut_spans([], None, 700, cfg, words=words, segments=[seg])
    cuts = [(s.src_in_ms, s.src_out_ms, s.reason, s.blade) for s in out if s.action == CUT]
    assert cuts == [(0, 200, "repeat", BLADE_WORD), (250, 450, "repeat", BLADE_WORD)]


# ── 2.3 the blade contract ────────────────────────────────────────────────────
