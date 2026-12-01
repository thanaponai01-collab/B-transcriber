"""Do the particles the user removes sound different from the kept ones? (WORD_RULER.md round 14)

python scripts/timeline_listen/particle_sound.py [--ctc output/word_ruler/r12/ctc]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).parent))

import numpy as np  # noqa: E402

import word_ruler as wr  # noqa: E402

WORDS = ("ครับ", "ว่า", "แบบ", "ก็", "เนี่ย", "นะครับ", "แล้ว")


def rows_for(entry, prep):
    from cutdeck.timeline_transcript import _norm
    lv = np.asarray(prep["levels"], dtype=float)
    sw = sorted(prep["source_words"], key=lambda w: w.start_ms)
    owns = [s for r in prep["removals"] if r["kind"] == "stumble" for s in r["own"]]
    keep = prep["keep"]
    out = []
    for k, w in enumerate(sw):
        t = _norm(w.text)
        if t not in WORDS:
            continue
        mid = (w.start_ms + w.end_ms) / 2
        removed = any(a <= mid <= b for a, b in owns)
        kept = any(a <= mid <= b for a, b in keep)
        if removed == kept:
            continue
        i, j = int(w.start_ms // 10), max(int(w.end_ms // 10), int(w.start_ms // 10) + 1)
        ctx = lv[max(int(mid // 10) - 100, 0):int(mid // 10) + 100]
        seg = lv[i:j] if j <= len(lv) else lv[i:i + 1]
        if not len(seg) or not len(ctx):
            continue
        base = float(np.median(ctx))
        before = w.start_ms - sw[k - 1].end_ms if k else 2000
        after = sw[k + 1].start_ms - w.end_ms if k + 1 < len(sw) else 2000
        out.append({"day": entry["source"], "word": t, "removed": int(removed),
                    "dur": w.end_ms - w.start_ms, "mean": float(seg.mean()) - base, "peak": float(seg.max()) - base,
                    "before": min(max(before, 0), 2000), "after": min(max(after, 0), 2000),
                    "first": int(k == 0 or sw[k - 1].cue != w.cue), "last": int(k + 1 == len(sw) or sw[k + 1].cue != w.cue)})
    return out


def main() -> None:
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--ctc", type=Path)
    args = ap.parse_args()
    wr.CTC_DIR = args.ctc
    entries = [e for e in json.loads(wr.SET.read_text(encoding="utf-8"))["cuts"] if e["family"] == "hks" and e["split"] == "tune"]
    dbs = [p for p in (wr.OUT / "store-main.db", wr.OUT / "store-rsi-loop.db") if p.is_file()]
    lv = wr.MAIN / "output" / "timeline_transcripts" / "levels"
    projects, rows = {}, []
    for e in entries:
        prep, why = wr.prepare(e, dbs, lv, projects)
        if prep is None:
            print(e["source"], "SKIPPED", why)
            continue
        got = rows_for(e, prep)
        rows += got
        print(e["source"], Path(e["media"]).name, "instances", len(got), "removed", sum(r["removed"] for r in got), flush=True)
    feats = ["dur", "mean", "peak", "before", "after", "first", "last"]
    onehot = lambda r: [float(r["word"] == w) for w in WORDS]  # noqa: E731
    X_full = np.array([[r[f] for f in feats] + onehot(r) for r in rows])
    X_id = np.array([onehot(r) for r in rows])
    y = np.array([r["removed"] for r in rows])
    days = np.array([r["day"] for r in rows])
    scores = {"full": np.zeros(len(y)), "identity": np.zeros(len(y))}
    for d in sorted(set(days)):
        tr, te = days != d, days == d
        for name, X in (("full", X_full), ("identity", X_id)):
            mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9
            m = LogisticRegression(max_iter=2000, class_weight="balanced").fit((X[tr] - mu) / sd, y[tr])
            scores[name][te] = m.predict_proba((X[te] - mu) / sd)[:, 1]
    base = y.mean()
    rep = {"instances": int(len(y)), "removed": int(y.sum()), "base_rate": round(float(base), 4)}
    for name, s in scores.items():
        order = np.argsort(-s)
        hits = np.cumsum(y[order])
        k = int(np.searchsorted(hits, 0.25 * y.sum())) + 1
        rep[name] = {"auc": round(float(roc_auc_score(y, s)), 3), "precision_at_25pct_recall": round(float(hits[k - 1] / k), 4)}
    rep["per_word"] = {w: [int(sum(r["removed"] for r in rows if r["word"] == w)), sum(r["word"] == w for r in rows)] for w in WORDS}
    rep["feature_means_removed_vs_kept"] = {f: [round(float(X_full[y == 1, i].mean()), 1), round(float(X_full[y == 0, i].mean()), 1)]
                                            for i, f in enumerate(feats)}
    out = wr.OUT / "r14" / "particles.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
