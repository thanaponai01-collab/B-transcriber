"""cer_thai / wer_latin of the gold dump, optionally with edits applied. Usage: score_gold.py [edits.json]"""
import json, sys
from pathlib import Path
import yaml
from transcribe.eval.metrics import EvalMetrics, compute_metrics

here = Path(__file__).parent
config = yaml.safe_load(Path("transcribe/config.yaml").read_text(encoding="utf-8"))
clips = json.loads((here / "gold_dump.json").read_text(encoding="utf-8"))
edits = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")) if len(sys.argv) > 1 else []
by_id = {}
for e in edits:
    by_id.setdefault(e["id"], []).append(e)
applied = missed = 0
ms = []
for c in clips:
    hyp = []
    for i, t in enumerate(c["hyp"]):
        t = dict(t)
        for e in by_id.get(f"{c['clip']}#{i}", []):
            if e["find"] in t["text"]:
                t["text"] = t["text"].replace(e["find"], e["replace"], 1); applied += 1
            else:
                missed += 1
        hyp.append(t)
    ms.append(compute_metrics(c["ref"], hyp, config=config, boundary_tol_ms=300.0))
a = EvalMetrics.aggregate(ms)
print(f"edits applied {applied} missed {missed}  cer_thai {a.cer_thai:.4f}  wer_latin {a.wer_latin:.4f}  BER {a.boundary_error_rate:.4f}")
