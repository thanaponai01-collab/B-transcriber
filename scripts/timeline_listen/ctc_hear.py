"""Does the CTC model hear the wordless stumble sound? (WORD_RULER.md round 16)

python scripts/timeline_listen/ctc_hear.py --model E:/.../models/wav2vec2-th-ctc.pt
Greedy CTC decode of sound runs under no stored word (stumble, kept) and under a stored word (worded).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

import numpy as np  # noqa: E402

import word_ruler as wr  # noqa: E402

PAD_MS, MIN_MS = 500, 100


def runs(over, spans, covered):
    """Runs (lo, hi) ms of 10 ms frames over QUIET inside ``spans`` and not under ``covered``."""
    out = []
    for a, b in spans:
        cur = None
        for i in range(max(int(a // 10), 0), min(int(b // 10), len(over))):
            t = i * 10 + 5
            ok = over[i] > 0 and not any(x <= t < y for x, y in covered)
            if ok and cur is None:
                cur = [i * 10, i * 10 + 10]
            elif ok:
                cur[1] = i * 10 + 10
            elif cur is not None:
                out.append(tuple(cur))
                cur = None
        if cur is not None:
            out.append(tuple(cur))
    return [r for r in out if r[1] - r[0] >= MIN_MS]


def main() -> None:
    import torch
    from transcribe.pipeline.ingest import load_audio
    from transcribe.pipeline.word_align import ThaiCTCAligner
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    args = ap.parse_args()
    entries = [e for e in json.loads(wr.SET.read_text(encoding="utf-8"))["cuts"] if e["family"] == "hks" and e["split"] == "tune"]
    dbs = [p for p in (wr.OUT / "store-main.db", wr.OUT / "store-rsi-loop.db") if p.is_file()]
    lv = wr.MAIN / "output" / "timeline_transcripts" / "levels"
    projects, rows, rng = {}, [], random.Random(0)
    for e in entries:
        prep, why = wr.prepare(e, dbs, lv, projects)
        if prep is None or prep["over"] is None:
            print(e["source"], "SKIPPED", why, flush=True)
            continue
        over = prep["over"]
        words = [(w.start_ms, w.end_ms) for w in prep["source_words"]]
        owns = [s for r in prep["removals"] if r["kind"] == "stumble" for s in r["own"]]
        kept = wr.intersect(prep["region"], prep["keep"])
        todo = [("stumble", r) for r in runs(over, owns, words)]
        kept_runs = runs(over, kept, words)
        todo += [("kept", r) for r in rng.sample(kept_runs, min(len(kept_runs), 150))]
        in_kept = [w for w in words if w[1] - w[0] >= 300 and any(a <= w[0] and w[1] <= b for a, b in kept)]
        for a, b in rng.sample(in_kept, min(len(in_kept), 100)):
            m = (a + b) // 2
            todo.append(("worded", (m - 100, m + 100)))
        audio, sr = load_audio(e["media"])
        al = ThaiCTCAligner(audio, sr, args.model, "cuda")
        al.load()
        inv = {v: k for k, v in al._vocab.items()}
        try:
            for kind, (lo, hi) in todo:
                wlo, whi = max(lo - PAD_MS, 0), hi + PAD_MS
                seg = audio[wlo * sr // 1000:whi * sr // 1000]
                seg = (seg - seg.mean()) / np.sqrt(seg.var() + 1e-7)
                x = torch.from_numpy(seg.astype(np.float32))[None].to("cuda").half()
                with torch.inference_mode():
                    ids = al._model(x)[0].float()[0].argmax(-1).tolist()
                fms = (whi - wlo) / len(ids)
                inside = [t for f, t in enumerate(ids) if lo <= wlo + (f + 0.5) * fms < hi]
                letters, prev = "", al._blank
                for t in inside:
                    if t != al._blank and t != prev:
                        ch = inv.get(t, "")
                        if ch and ch != "|" and not ch.startswith("<") and not ch.startswith("["):
                            letters += ch
                    prev = t
                rows.append({"day": e["source"], "kind": kind, "ms": hi - lo, "letters": letters})
        finally:
            al.unload()
            del al, audio
        print(e["source"], Path(e["media"]).name, {k: sum(r["kind"] == k for r in rows if r["day"] == e["source"])
                                                   for k in ("stumble", "kept", "worded")}, flush=True)
    rep = {}
    for k in ("stumble", "kept", "worded"):
        got = [r for r in rows if r["kind"] == k]
        rep[k] = {"runs": len(got), "with_letters": round(sum(bool(r["letters"].strip()) for r in got) / max(len(got), 1), 3),
                  "median_ms": float(np.median([r["ms"] for r in got])) if got else None}
    rep["stumble_letters"] = [r["letters"] for r in rows if r["kind"] == "stumble"]
    out = wr.OUT / "r16" / "ctc_hear.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": rep, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: rep[k] for k in ("stumble", "kept", "worded")}))


if __name__ == "__main__":
    main()
