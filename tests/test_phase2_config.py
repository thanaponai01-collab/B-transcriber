"""Phase 2 acceptance — dead config reconnected.

Run: python -m pytest tests/test_phase2_config.py -v
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))


# ── 2.1 VAD config values must reach get_speech_timestamps ────────────────────

def test_vad_config_reaches_silero(monkeypatch):
    from transcribe.pipeline import ingest

    captured = {}

    def fake_get_speech_ts(audio, model, **kwargs):
        captured.update(kwargs)
        return [{"start": 0, "end": 100}]

    # Mock the model + fn so no real Silero (or network) is touched.
    monkeypatch.setattr(ingest, "_load_silero", lambda: (object(), fake_get_speech_ts))

    audio = np.zeros(16000, dtype=np.float32)
    ingest._vad_chunks(audio, 16000, threshold=0.35, min_speech_ms=250, min_silence_ms=500)

    assert captured["threshold"] == 0.35
    assert captured["min_speech_duration_ms"] == 250
    assert captured["min_silence_duration_ms"] == 500


# ── 2.2 Flywheel constants threaded through signatures ────────────────────────


def test_build_prompt_respects_budget():
    from transcribe.engines.bias_prompt import build_prompt, BiasTerm
    terms = [BiasTerm("alpha", 5.0), BiasTerm("beta", 1.0), BiasTerm("gamma", 0.1)]
    # budget 1 token → only the highest-weight term fits (each ~1 token here).
    out = build_prompt(terms, budget_tokens=1)
    assert out == "alpha"


# ── 2.3 Per-engine config → kwargs, engine swap is YAML-only ──────────────────
