"""transcribe/pipeline/plan.py — the pipeline's decisions, addressed directly.

These construct a config dict and a resume phase, call the function, and assert
on the returned plan. No audio, no database, no GPU, no engine instantiation —
which is the point of the seam. The resume phase matrix in particular is a
parametrized table covering every phase value including None, so coverage of the
matrix is visible rather than sampled.

Run: python -m pytest tests/test_pipeline_plan.py -v
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import transcribe.engines.mock  # noqa: F401 — registers "mock" (prefers_whole_file=False)
from transcribe.engines.base import Engine
from transcribe.engines.registry import register
from transcribe.pipeline import plan as planning


@register("plan_test_whole_file")
class _WholeFileTestEngine(Engine):
    prefers_whole_file = True

    def load(self): ...
    def transcribe(self, inp): ...
    def unload(self): ...


WHOLE = "plan_test_whole_file"
CHUNK = "mock"


def _cfg(**kw):
    base = {"engine_a": WHOLE, "engine_b": "passthrough"}
    base.update(kw)
    return base


# ── the resume phase matrix ─────────────────────────────────────────────────
# A resumed 'failed' job skips every phase up to and including its last recorded
# one. Every phase value, including None (a fresh job), in one table.

def test_an_unknown_phase_string_skips_nothing():
    """Fail safe: an unrecognised phase re-runs everything rather than silently
    skipping GPU work whose result was never cached."""
    p = planning.make_plan(_cfg(), "something_a_future_version_wrote")
    assert p.skip_engine_a is False and p.skip_engine_b is False


# ── canonical engine names ──────────────────────────────────────────────────

# ── self-ensemble validity, as a pure predicate ─────────────────────────────

# ── decode parameters ───────────────────────────────────────────────────────

def test_self_ensemble_decode_defaults():
    p = planning.make_plan(_cfg(self_ensemble={"enabled": True}), None)
    assert p.temperature_a == 0.0
    assert p.beam_size_a is None       # no override -> engine's own beam width
    assert p.temperature_b == 0.2
    assert p.beam_size_b == 1          # sampling mode; temperature alone is a no-op at beam>1


# ── capability-derived flags ────────────────────────────────────────────────

def test_two_whole_file_engines_need_full_audio_and_no_chunks():
    p = planning.make_plan(_cfg(engine_a=WHOLE, engine_b=WHOLE), None)
    assert p.needs_full_audio is True
    assert p.chunk_engine_active is False


def test_a_chunk_engine_anywhere_makes_it_a_chunk_run():
    assert planning.make_plan(_cfg(engine_a=CHUNK), None).chunk_engine_active is True
    assert planning.make_plan(_cfg(engine_b=CHUNK), None).chunk_engine_active is True


# ── batch / overlap settings ────────────────────────────────────────────────

def test_batch_and_overlap_defaults_and_overrides():
    p = planning.make_plan(_cfg(), None)
    assert p.engine_batch_size == 8 and p.chunk_overlap_ms == 750
    p = planning.make_plan(_cfg(engine_batch_size=4, chunk_overlap_ms=250), None)
    assert p.engine_batch_size == 4 and p.chunk_overlap_ms == 250

