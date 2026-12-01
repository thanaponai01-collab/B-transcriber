"""Rough Cut analysis with VAD lanes forced to N: the cut list and wall time, to compare lanes 0 vs 32.

    python scripts/rough_cut_10x/analysis_eq.py SEQUENCE.json LANES OUT.json
"""
import json, sys, time
from pathlib import Path
import psutil, threading
import yaml
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cutdeck import sequence_model, rough_cut
import transcribe.pipeline.ingest as ing

seq_path, lanes, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
real = ing.ingest
ing.ingest = lambda *a, **k: real(*a, **{**k, "vad_lanes": lanes})
raw = yaml.safe_load((ROOT / "transcribe/config.yaml").read_text(encoding="utf-8"))
rough_cut._deep_update(raw, yaml.safe_load((ROOT / "transcribe/config.aggressive_cut.yaml").read_text(encoding="utf-8")))
seq = sequence_model.from_panel_json(json.loads(Path(seq_path).read_text(encoding="utf-8-sig")))
peak, stop = [0], threading.Event()
def sample():
    p = psutil.Process()
    while not stop.wait(0.5):
        peak[0] = max(peak[0], p.memory_info().rss)
threading.Thread(target=sample, daemon=True).start()
t = time.perf_counter()
plan, cuts = rough_cut.analyze(seq, raw, asr=False, db=ROOT / "output/rc-eq/rc.db")
wall = time.perf_counter() - t
stop.set()
json.dump({"lanes": lanes, "wall_s": round(wall, 1), "peak_rss_gb": round(peak[0] / 2**30, 2), "cuts": [list(c) for c in cuts]}, open(out, "w"))
print(json.dumps({"lanes": lanes, "cuts": len(cuts), "wall_s": round(wall, 1), "peak_rss_gb": round(peak[0] / 2**30, 2)}))
