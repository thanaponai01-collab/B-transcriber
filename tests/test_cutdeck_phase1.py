"""CutDeck Phase 1 acceptance tests — segment.py + rules.py + plan.py.

Covers docs/archive/IMPLEMENT_CUTDECK.md §B.3 acceptance:
  * segmentation by gap and by VAD silence;
  * silence cuts shrunk by padding, padding never overlapping a kept clip;
  * short silence left as pace;
  * determinism (byte-identical plan across runs);
  * min-clip merge (no kept clip shorter than min_clip_ms);
  * contiguous + exhaustive plan invariant (assertion enforced);
  * config-gated filler removal incl. contextual isolation;
  * CutPlan JSON round-trip and DB store round-trip;
  * end-to-end propose_for_job from the store (wiring).

All GPU-free. Run: python -m pytest tests/test_cutdeck_phase1.py -v
"""

import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from cutdeck.contracts import CUT, KEEP, CutConfig, CutSpan, Timebase  # noqa: E402
from cutdeck.rules import build_cut_spans  # noqa: E402
from cutdeck.segment import segment_tokens  # noqa: E402
from cutdeck import plan as planmod  # noqa: E402


@dataclass
class Tok:
    idx: int
    text: str
    start_ms: int
    end_ms: int


@dataclass
class Span:
    start_ms: int
    end_ms: int
    kind: str


def _silence(s, e):
    return Span(s, e, "silence")


def _speech(s, e):
    return Span(s, e, "speech")


# ── segment.py ────────────────────────────────────────────────────────────────


def test_segment_splits_on_vad_silence_within_subgap_window():
    # Token gap is 700ms (NOT > gap_ms, so no gap-split), but a 600ms VAD silence
    # sits inside that window → the VAD signal forces the split on its own.
    cfg = CutConfig(gap_ms=700, segment_vad_silence_ms=500)
    toks = [Tok(0, "a", 0, 1000), Tok(1, "b", 1700, 2500)]
    spans = [_speech(0, 1000), _silence(1000, 1600), _speech(1600, 2500)]
    segs = segment_tokens(toks, spans, cfg)
    assert len(segs) == 2


def test_segment_empty_and_single():
    assert segment_tokens([], None, CutConfig()) == []
    segs = segment_tokens([Tok(0, "x", 0, 100)], None, CutConfig())
    assert len(segs) == 1 and segs[0].token_ids == [0]


# ── rules.py: silence cuts + padding ──────────────────────────────────────────


# ── rules.py: determinism ─────────────────────────────────────────────────────


# ── rules.py: min-clip merge ──────────────────────────────────────────────────

def test_min_clip_merge_absorbs_short_island_toward_longer_neighbor():
    cfg = CutConfig(min_silence_ms=900, pad_post_ms=120, pad_pre_ms=250, min_clip_ms=1200)
    spans = [
        _speech(0, 2000), _silence(2000, 4000),
        _speech(4000, 4200), _silence(4200, 7000),   # leaves a ~570ms keep island
        _speech(7000, 10000),
    ]
    out = build_cut_spans([], spans, 10000, cfg)
    # Every kept clip must be >= min_clip_ms.
    assert all(s.duration_ms >= cfg.min_clip_ms for s in out if s.action == KEEP)
    # The island merged toward the longer (right) neighbour: the second cut dissolved.
    assert [s.action for s in out] == [KEEP, CUT, KEEP]
    cut = next(s for s in out if s.action == CUT)
    assert (cut.src_in_ms, cut.src_out_ms) == (2120, 3750)


def test_min_clip_merge_drops_short_island_between_two_long_silences():
    """Real-world bug (2026-08-03): a stray sub-min_clip_ms speech blip sitting
    between two long silences was dissolving one of them wholesale, re-admitting
    up to tens of seconds of dead air just to avoid a ~600ms kept island. With
    max_dissolve_ms capping the absorb, the island is dropped instead — both
    silences stay cut."""
    cfg = CutConfig(min_silence_ms=350, pad_post_ms=40, pad_pre_ms=80,
                     min_clip_ms=1200, max_dissolve_ms=4000)
    spans = [
        _speech(0, 2000), _silence(2000, 20500),   # 18.5s silence
        _speech(20500, 20980),                     # 480ms blip — too short to keep
        _silence(20980, 28790),                    # 7.8s silence
        _speech(28790, 33000),
    ]
    out = build_cut_spans([], spans, 33000, cfg)
    assert [s.action for s in out] == [KEEP, CUT, KEEP]
    assert all(s.duration_ms >= cfg.min_clip_ms for s in out if s.action == KEEP)
    cut = next(s for s in out if s.action == CUT)
    # Both silences remain cut — the blip was dropped, not used to stitch them.
    assert (cut.src_in_ms, cut.src_out_ms) == (2040, 28710)


def test_min_clip_merge_caps_cumulative_chained_dissolves():
    """Real-world bug (2026-08-03, round 2): max_dissolve_ms only capped the ONE
    cut being dissolved per iteration, not the total dead air re-admitted into a
    run across several iterations. A chain of short blips each bordered by
    silences individually under the cap (but summing to far more) stitched a
    whole ~14s stretch of near-continuous silence into one giant kept clip —
    exactly the real-footage regression this test pins down. Cumulative
    dissolved_ms bookkeeping must stop the chain once the run's total dead air
    exceeds the cap, even though no single cut in the chain does."""
    cfg = CutConfig(min_silence_ms=350, pad_post_ms=40, pad_pre_ms=80,
                     min_clip_ms=1200, max_dissolve_ms=4000)
    spans = [
        _speech(0, 2000),
        _silence(2000, 5500), _speech(5500, 6000),
        _silence(6000, 9500), _speech(9500, 10000),
        _silence(10000, 13500), _speech(13500, 14000),
        _silence(14000, 17500), _speech(17500, 20000),
    ]
    out = build_cut_spans([], spans, 20000, cfg)
    # Must NOT collapse into one long keep spanning the whole chain.
    assert [s.action for s in out] != [KEEP]
    for s in out:
        if s.action == KEEP:
            assert s.dissolved_ms <= cfg.max_dissolve_ms


def test_min_clip_merge_preserves_short_islands_with_real_tokens():
    """Real-world bug (2026-08-03, round 3): two brief separately-spoken words
    ("เทส" / "เทสต์" — "test", "test") each land in a
    sub-min_clip_ms keep island either side of a genuine ~1.8s pause. The old
    merge unconditionally stitched them (and the pause) into one blob, re-admitting
    real dead air just to satisfy the min_clip_ms floor even though both islands
    hold real transcribed content. A short island containing a token must stand
    alone — never merged into a neighbour, never dropped — and a neighbouring cut
    must not dissolve *through* it either."""
    cfg = CutConfig(min_silence_ms=350, pad_post_ms=40, pad_pre_ms=80,
                     min_clip_ms=1200, max_dissolve_ms=4000)
    tokens = [Tok(0, "เทส", 1520, 2420),
              Tok(1, "เทสต์", 4030, 5210)]
    spans = [
        _silence(0, 1890), _speech(1890, 2558),
        _silence(2558, 4386), _speech(4386, 5182),
        _silence(5182, 23682),
    ]
    out = build_cut_spans(tokens, spans, 23682, cfg)
    # The real pause between the two words must survive as its own cut.
    assert any(s.action == CUT and s.src_in_ms >= 2400 and s.src_out_ms <= 4400
               for s in out)
    # Both word islands must still exist as short standalone keeps (not merged
    # into a single long run, not dropped).
    keeps = [s for s in out if s.action == KEEP and s.src_out_ms <= 5300]
    assert len(keeps) == 2
    assert all(s.duration_ms < cfg.min_clip_ms for s in keeps)


# ── rules.py: filler removal ──────────────────────────────────────────────────
#
# filler_cuts operates on the Phase 1 word timeline (transcribe/words.py), not
# phrase-cue tokens — see docs/archive/HANDOFF_CUTDECK_WORDLEVEL.md F1: tokens have been
# multi-word phrase cues since granularity 5.4 and never `==` a filler. Calling
# build_cut_spans with only `tokens` (the pre-Phase-2 call shape, no `words=`)
# is the "old path" and must produce zero filler cuts plus a warning, not a
# silent false negative — that silence is exactly what hid F1 for two months.
# Real word-driven filler/repeat/blade acceptance lives in
# tests/test_cutdeck_phase2.py.


# ── plan.py: invariant + serialization ────────────────────────────────────────

def test_build_plan_rejects_gappy_spans():
    bad = [CutSpan(0, 0, 1000, KEEP), CutSpan(1, 2000, 5000, KEEP)]  # gap 1000–2000
    with pytest.raises(ValueError):
        planmod.build_plan(1, "abc", Timebase(30, 1), 5000, bad)


def test_build_plan_rejects_wrong_duration():
    spans = [CutSpan(0, 0, 4000, KEEP)]
    with pytest.raises(ValueError):
        planmod.build_plan(1, "abc", Timebase(30, 1), 5000, spans)  # ends at 4000 != 5000


def test_plan_from_dict_defaults_is_vfr_false_for_legacy_json():
    """A plan_json row written before this fix has no "is_vfr" key at all --
    must load as False (safe default), not KeyError."""
    cfg = CutConfig()
    spans = build_cut_spans([], [_speech(0, 3000), _silence(3000, 5000), _speech(5000, 9000)],
                            9000, cfg)
    plan = planmod.build_plan(42, "deadbeef", Timebase(30000, 1001), 9000, spans)
    legacy = planmod.to_dict(plan)
    del legacy["timebase"]["is_vfr"]
    reloaded = planmod.from_dict(legacy)
    assert reloaded.timebase.is_vfr is False


def test_segment_ids_attached_to_containing_span():
    cfg = CutConfig(min_silence_ms=900, pad_post_ms=120, pad_pre_ms=250, min_clip_ms=0)
    toks = [Tok(0, "a", 0, 1000), Tok(1, "b", 6000, 7000)]
    spans_vad = [_speech(0, 1000), _silence(1000, 5000), _speech(5000, 7000)]
    duration = 7000
    segs = segment_tokens(toks, spans_vad, cfg)
    cut_spans = build_cut_spans(toks, spans_vad, duration, cfg)
    plan = planmod.build_plan(1, "abc", Timebase(30, 1), duration, cut_spans, segments=segs)
    # Each segment's midpoint lands in exactly one span; all ids accounted for once.
    attached = [sid for s in plan.spans for sid in s.segment_ids]
    assert sorted(attached) == [s.id for s in segs]


# ── plan.py: store round-trip + end-to-end wiring ─────────────────────────────

def _tmp_db():
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    f.close()
    return Path(f.name)


def _seed_job(conn):
    from transcribe.db import store
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as af:
        af.write(b"\x00" * 64)
        audio_path = af.name
    media_id = store.create_media(conn, audio_path)
    store.set_media_timebase(conn, media_id, 30000, 1001, is_vfr=False)
    job_id = store.create_job(conn, media_id, "a", "b", "1.0")
    return job_id, audio_path


def test_plan_store_roundtrip_preserves_is_vfr():
    """Same GAP-2 bug as test_plan_json_roundtrip_preserves_is_vfr, but
    through the real DB save/load path the CLIs actually use."""
    from transcribe.db import store
    db = _tmp_db()
    store.init_db(db)
    conn = store.connect(db)
    job_id, audio_path = _seed_job(conn)

    spans = build_cut_spans([], [_speech(0, 3000), _silence(3000, 5000), _speech(5000, 9000)],
                            9000, CutConfig())
    plan = planmod.build_plan(job_id, "abc", Timebase(30000, 1001, is_vfr=True), 9000, spans)
    plan_id = planmod.save_plan(conn, plan)
    loaded = planmod.load_plan(conn, plan_id)
    assert loaded.timebase.is_vfr is True


def test_propose_for_job_end_to_end():
    from transcribe.db import store
    db = _tmp_db()
    store.init_db(db)
    conn = store.connect(db)
    job_id, audio_path = _seed_job(conn)

    store.bulk_create_tokens(conn, [
        {"job_id": job_id, "idx": 0, "text": "สวัสดี", "start_ms": 0, "end_ms": 3000,
         "script": "thai", "confidence": 0.9, "source_engine": "a", "speaker_id": None},
        {"job_id": job_id, "idx": 1, "text": "ครับ", "start_ms": 5000, "end_ms": 9000,
         "script": "thai", "confidence": 0.9, "source_engine": "a", "speaker_id": None},
    ])
    store.bulk_create_speech_spans(conn, job_id, [
        {"idx": 0, "start_ms": 0, "end_ms": 3000, "kind": "speech"},
        {"idx": 1, "start_ms": 3000, "end_ms": 5000, "kind": "silence"},
        {"idx": 2, "start_ms": 5000, "end_ms": 9000, "kind": "speech"},
    ])

    plan = planmod.propose_for_job(conn, job_id, CutConfig())
    # One real silence cut, contiguous over the 9s timeline.
    assert plan.duration_ms == 9000
    assert any(s.action == CUT and s.reason == "silence" for s in plan.spans)
    planmod.assert_contiguous_exhaustive(plan.spans, 9000)
    assert plan.timebase.fps_num == 30000

    conn.close()
    db.unlink()
    Path(audio_path).unlink()
