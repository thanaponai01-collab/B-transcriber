"""ingest() speech spans on one media file, straight pass vs 32 VAD lanes (Rough Cut's settings).

    python scripts/rough_cut_10x/vad_eq.py MEDIA
"""
import sys, time
from pathlib import Path
import yaml
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cutdeck import rough_cut
from transcribe.pipeline.ingest import ingest, load_audio

raw = yaml.safe_load((ROOT / "transcribe/config.yaml").read_text(encoding="utf-8"))
kw = rough_cut.analysis_ingest_kwargs(raw)
audio, sr = load_audio(sys.argv[1])
out = {}
for lanes in (0, 32):
    t = time.perf_counter()
    r = ingest(sys.argv[1], denoise=False, audio=audio, sr=sr, materialize_chunks=False, **{**kw, "vad_lanes": lanes})
    out[lanes] = [(s.start_ms, s.end_ms) if hasattr(s, "start_ms") else tuple(vars(s).values()) for s in r.spans]
    print(lanes, len(out[lanes]), round(time.perf_counter() - t, 1), "s", f"{len(audio) / sr / 60:.0f} min")
print("IDENTICAL" if out[0] == out[32] else f"DIFFER: {len(set(out[0]) ^ set(out[32]))} spans")
