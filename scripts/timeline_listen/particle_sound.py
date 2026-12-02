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
        third = max((j - i) // 3, 1)
        slope = float(seg[-third:].mean() - seg[:third].mean()) if len(seg) >= 2 else 0.0
        near = [x for x in sw[max(k - 40, 0):k + 40] if x is not w and abs((x.start_ms + x.end_ms) / 2 - mid) <= 1500]
        same_cue = [x for x in sw[max(k - 60, 0):k + 60] if x.cue == w.cue]
        pos = same_cue.index(w) / max(len(same_cue) - 1, 1) if w in same_cue else 0.0
        again = any(_norm(x.text) == t and 0 < mid - (x.start_ms + x.end_ms) / 2 <= 3000 for x in sw[max(k - 30, 0):k])
        out.append({"day": entry["source"], "word": t, "removed": int(removed),
                    "slope": slope, "rate": len(near) / 3.0, "again": int(again), "cue_pos": pos,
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
    # dur_z: duration against the same word's median on the same day (round 15)
    from collections import defaultdict
    med = defaultdict(list)
    for r in rows:
        med[(r["day"], r["word"])].append(r["dur"])
    for r in rows:
        r["dur_z"] = r["dur"] / max(float(np.median(med[(r["day"], r["word"])])), 1.0)
    feats14 = ["dur", "mean", "peak", "before", "after", "first", "last"]
    feats = feats14 + ["dur_z", "rate", "slope", "again", "cue_pos"]
    onehot = lambda r: [float(r["word"] == w) for w in WORDS]  # noqa: E731
    X_full = np.array([[r[f] for f in feats] + onehot(r) for r in rows])
    X_14 = np.array([[r[f] for f in feats14] + onehot(r) for r in rows])
    X_id = np.array([onehot(r) for r in rows])
    y = np.array([r["removed"] for r in rows])
    days = np.array([r["day"] for r in rows])
    from sklearn.ensemble import HistGradientBoostingClassifier
    scores = {k: np.zeros(len(y)) for k in ("identity", "logistic_r14", "logistic_r15", "boosted_r15")}
    for d in sorted(set(days)):
        tr, te = days != d, days == d
        for name, X in (("identity", X_id), ("logistic_r14", X_14), ("logistic_r15", X_full)):
            mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9
            m = LogisticRegression(max_iter=2000, class_weight="balanced").fit((X[tr] - mu) / sd, y[tr])
            scores[name][te] = m.predict_proba((X[te] - mu) / sd)[:, 1]
        g = HistGradientBoostingClassifier(random_state=0).fit(X_full[tr], y[tr])
        scores["boosted_r15"][te] = g.predict_proba(X_full[te])[:, 1]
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
    # round 17: risk-coverage of round 14's model
    r14 = scores["logistic_r14"]
    idn = [x for x in json.loads((wr.OUT / "r13" / "runs-r13-tune.json").read_text(encoding="utf-8"))
           if x["family"] == "hks" and x["setting"] == "identity"]
    kept_min = sum(x["kept_min"] for x in idn)
    order = np.argsort(-r14)
    hits = np.cumsum(y[order])
    curve = []
    for k in range(1, len(y) + 1):
        if k in (5, 10, 15, 20, 30, 40, 60, 80, 100, 150, 200, 300, 400, 600, 900, 1200) or k == len(y):
            curve.append({"picks": k, "threshold": round(float(r14[order][k - 1]), 3), "coverage": round(float(hits[k - 1] / y.sum()), 3),
                          "precision": round(float(hits[k - 1] / k), 3), "wrong_per_min": round(float((k - hits[k - 1]) / kept_min), 3)})
    rep["curve_r14"] = {"kept_min": round(kept_min, 1), "auc": round(float(roc_auc_score(y, r14)), 3), "points": curve}
    out = wr.OUT / "r15" / "particles.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
