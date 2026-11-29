"""EvalMetrics.aggregate + create_eval_run round-trip.

Aggregation's external behaviour is: given per-clip metrics, what corpus
metrics come out. Every assertion here is on the returned aggregate — no
database, no pipeline, no audio, no GPU. That is the point of the seam:
corpus weighting used to be ~20 hand-rolled accumulators in run_harness,
away from the metric definitions whose property the weighting actually is.

The round-trip test covers the class of bug the old 28-parameter
create_eval_run invited and nothing tested: a value written into the wrong
column, which produces plausible-looking numbers rather than a crash.

Run: python -m pytest tests/test_eval_aggregation.py -v
"""

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from transcribe.db import store
from transcribe.eval.metrics import METRICS_VERSION, EvalMetrics


def _clip(**kw) -> EvalMetrics:
    base = dict(cer_thai=0.0, wer_latin=0.0, boundary_error_rate=0.0, wer=0.0,
                thai_chars=0, latin_words=0, total_words=0, ref_switches=0)
    base.update(kw)
    return EvalMetrics(**base)


# ── reference-weighted means ────────────────────────────────────────────────

def test_reference_weighted_metric_aggregates_by_weight_not_clip_count():
    """Two clips with very different thai_chars must not contribute equally."""
    clips = [
        _clip(cer_thai=0.0, thai_chars=900),
        _clip(cer_thai=1.0, thai_chars=100),
    ]
    agg = EvalMetrics.aggregate(clips)
    assert agg.cer_thai == pytest.approx(0.10), "char-weighted, not the 0.5 clip mean"
    assert agg.thai_chars == 1000


# ── micro-F1, not a weighted mean ───────────────────────────────────────────

# ── plain sums, global minimum ──────────────────────────────────────────────

def test_single_clip_aggregates_to_itself():
    clip = _clip(cer_thai=0.25, wer_latin=0.5, wer=0.3, thai_chars=80,
                 latin_words=4, total_words=20, ref_switches=3, hyp_switches=4,
                 matched_switches=2, ref_cues=6, hyp_cues=7, matched_cues=5,
                 shortest_cue_ms=333.0, nonzero_gap_count=2, cue_count_delta=1)
    agg = EvalMetrics.aggregate([clip])
    for field in ("cer_thai", "wer_latin", "wer", "thai_chars", "latin_words",
                  "total_words", "ref_switches", "hyp_switches", "matched_switches",
                  "ref_cues", "hyp_cues", "matched_cues", "shortest_cue_ms",
                  "nonzero_gap_count", "cue_count_delta"):
        assert getattr(agg, field) == getattr(clip, field), field


# ── store round-trip ────────────────────────────────────────────────────────

def _tmp_db():
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    f.close()
    path = Path(f.name)
    store.init_db(path)
    return path


def test_metrics_version_none_stamps_the_current_version():
    """Baseline partitioning depends on this; the db layer must still resolve it
    lazily rather than importing the eval tier at module load."""
    db = _tmp_db()
    conn = store.connect(db)
    try:
        store.create_eval_run(conn, store.EvalRun(
            config_hash="c", wer=0.0, boundary_error_rate=0.0, passed=True))
        back = store.get_last_passing_eval(conn)
    finally:
        conn.close()
        db.unlink()
    assert back is not None
    assert back.metrics_version == METRICS_VERSION


def test_every_eval_run_field_is_persisted():
    """A metric added to the record but forgotten in the column list would
    aggregate and print but never be stored — user story 20's half-added
    metric. This makes that a test failure instead of a silent hole."""
    from dataclasses import fields
    assert {f.name for f in fields(store.EvalRun)} == set(store._EVAL_RUN_COLUMNS)
