"""Rough Cut must cut silence only: audible sound (a held "ahhh", a fading tail) is never cut.

The failure: Silero VAD plus the RMS gate decide "speech", and a sustained vowel can
score as non-speech, so it fell into a silence span and was cut. The guard reclaims any
run that is measurably louder than the file's own noise floor.
"""
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
import yaml

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from audio_synth import SR, build  # noqa: E402
from cutdeck.contracts import CUT, CutConfig  # noqa: E402
from cutdeck.commands.rough_cut import ROOT, presets  # noqa: E402
from cutdeck.rough_cut import analysis_ingest_kwargs  # noqa: E402
from cutdeck.sequence_mixdown import plan_from_mixdown  # noqa: E402
from transcribe.pipeline import ingest as ingest_mod  # noqa: E402
from transcribe.timebase import Timebase  # noqa: E402

CONFIG = Path(__file__).parent.parent / "transcribe" / "config.yaml"
WIN = int(0.02 * SR)


def _raw_config(preset: str = "standard") -> dict:
    from cutdeck.rough_cut import _deep_update
    raw = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    overlay = presets()[preset]["overlay"]
    if overlay:
        _deep_update(raw, yaml.safe_load((ROOT / overlay).read_text(encoding="utf-8")))
    return raw


@pytest.fixture(scope="module")
def synth(tmp_path_factory):
    audio, marks = build()
    path = tmp_path_factory.mktemp("synth") / "synth.wav"
    sf.write(path, audio, SR)
    return str(path), audio, marks


def _db(w):
    return 20 * np.log10(np.sqrt(np.mean(w ** 2) + 1e-9))


def _audible_windows_ms(audio):
    """Start-ms of every 20 ms window louder than the file's noise floor + 15 dB."""
    n = len(audio) // WIN
    dbs = np.array([_db(audio[i * WIN:(i + 1) * WIN]) for i in range(n)])
    floor = max(float(np.percentile(dbs, 5)), -65.0)
    return [i * 20 for i in range(n) if dbs[i] >= floor + 15.0]


def _plan(path, raw, monkeypatch, vad_segments=None):
    if vad_segments is not None:
        monkeypatch.setattr(ingest_mod, "_vad_chunks", lambda *a, **k: vad_segments)
    cfg = CutConfig.from_yaml(raw)
    res = ingest_mod.ingest(path, denoise=False, materialize_chunks=False,
                            **analysis_ingest_kwargs(raw))
    return plan_from_mixdown(path, 0, cfg, timebase=Timebase.from_decimal_fps(30),
                             ingest_result=res)


def _cuts(plan):
    return [(s.src_in_ms, s.src_out_ms) for s in plan.spans if s.action == CUT]


def _cut_ms_inside(cuts, start_ms, end_ms):
    return sum(max(0, min(b, end_ms) - max(a, start_ms)) for a, b in cuts)


def _lost(cuts, audible_ms):
    return [t for t in audible_ms if any(a <= t < b for a, b in cuts)]


def _blind_vad(marks):
    """A VAD that hears the short words but misses the held vowel (the reported failure)."""
    return [(int(marks[k][0] * SR), int(marks[k][1] * SR)) for k in ("word1", "word2")]


# Every preset in cutdeck/rough_cut_presets.yaml, so a new or tuned one is held to the same rule.
@pytest.mark.parametrize("preset", sorted(presets()))
def test_vad_finding_nothing_still_keeps_all_audible_sound(synth, monkeypatch, preset):
    path, audio, _ = synth
    cuts = _cuts(_plan(path, _raw_config(preset), monkeypatch, vad_segments=[]))
    assert _lost(cuts, _audible_windows_ms(audio)) == []


@pytest.mark.parametrize("preset", sorted(presets()))
def test_true_silence_is_still_cut_aggressively(synth, monkeypatch, preset):
    path, _, marks = synth
    cuts = _cuts(_plan(path, _raw_config(preset), monkeypatch, _blind_vad(marks)))
    silence = [(int(marks[k][0] * 1000), int(marks[k][1] * 1000))
               for k in ("sil1", "sil2", "sil3", "sil4")]
    total = sum(b - a for a, b in silence)
    removed = sum(_cut_ms_inside(cuts, a, b) for a, b in silence)
    # 4 silences, each keeps at most the pads plus the fade-out margin on one side
    assert removed >= total - 4 * 400, f"removed {removed} of {total} ms of silence"


def test_real_vad_keeps_held_vowel(synth, monkeypatch):
    pytest.importorskip("torch")
    try:
        ingest_mod._load_silero()
    except Exception:
        pytest.skip("silero VAD unavailable offline")
    path, audio, marks = synth
    cuts = _cuts(_plan(path, _raw_config(), monkeypatch))
    assert _lost(cuts, _audible_windows_ms(audio)) == []


def test_aggressive_cut_keeps_40ms_pre_60ms_post_and_never_cuts_under_150ms(monkeypatch):
    """Aggressive cuts leave 40ms pre / 60ms post and cut every pause of 250ms or more, so no
    cut is shorter than 150ms: a shorter one saves nothing audible and costs a jump cut and
    two razor edits on every track."""
    cfg = _raw_config("aggressive")
    assert cfg["cut"]["pad_pre_ms"] == 40
    assert cfg["cut"]["pad_post_ms"] == 60
    from cutdeck.contracts import CutConfig
    from cutdeck.rules import build_cut_spans
    from transcribe.pipeline.ingest import SpeechSpan
    # Pauses of 240ms (a 140ms cut: kept), 250ms (cut 2060-2210, 150ms) and 300ms (cut 3060-3260).
    spans = [
        SpeechSpan(0, 0, 1000, "speech"),
        SpeechSpan(1, 1000, 1240, "silence"),
        SpeechSpan(2, 1240, 2000, "speech"),
        SpeechSpan(3, 2000, 2250, "silence"),
        SpeechSpan(4, 2250, 3000, "speech"),
        SpeechSpan(5, 3000, 3300, "silence"),
        SpeechSpan(6, 3300, 4000, "speech"),
    ]
    cut_cfg = CutConfig.from_yaml(cfg)
    plan_spans = build_cut_spans(tokens=[], spans=spans, duration_ms=4000, cfg=cut_cfg)
    cuts = [(s.src_in_ms, s.src_out_ms) for s in plan_spans if s.action == CUT]

    assert not any(1000 <= a and b <= 1240 for a, b in cuts)
    assert (2060, 2210) in cuts
    assert (3060, 3260) in cuts
    assert min(b - a for a, b in cuts) >= 150
