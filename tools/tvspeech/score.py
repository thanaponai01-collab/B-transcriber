"""Scoring for TVSpeech (prereg: PUBLIC_SETS.md Round 1). Run from the repo worktree (imports transcribe.*).
usage: score.py A.jsonl [B.jsonl ...]   (field via --field final|raw, default final)
Variants of CER: 
  prereg   = pythainlp.util.normalize both, drop whitespace + Unicode P* chars, edit distance on Thai chars [U+0E00-0E7F]
  allchar  = same normalisation, edit distance on all remaining chars ("[ns]" tags removed from the ref)
  harness  = pipeline.normalize.normalize (config.yaml) both sides, then Thai chars (the cer_thai normaliser)
  paper    = prereg, plus the hyp's mai yamok 'wordๆ' expanded to 'word word' (the ref side uses that convention, Na-Thalang)
Unit of resampling: video (audio_id minus the last two '_' fields)."""
import os
import sys, json, re, unicodedata, random, argparse
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np
from rapidfuzz.distance import Levenshtein
from pythainlp.util import normalize as pnorm
R2 = Path(os.environ.get("TVSPEECH_DIR", "output/tvspeech"))
THAI = re.compile(r"[\u0e00-\u0e7f]")
NS = re.compile(r"\[ns\]")

def drop_ps(s):
    return "".join(c for c in s if not c.isspace() and unicodedata.category(c)[0] not in "PZC")
def thai(s): return "".join(THAI.findall(s))
_cfg = None
def harness_norm(s):
    global _cfg
    import yaml
    from transcribe.pipeline.normalize import normalize
    if _cfg is None: _cfg = yaml.safe_load(Path("transcribe/config.yaml").read_text(encoding="utf-8"))
    return normalize(s, _cfg)
def expand_yamok(s):
    from pythainlp.tokenize import word_tokenize
    toks = word_tokenize(s, engine="newmm", keep_whitespace=True); out = []
    for t in toks:
        if t.startswith("ๆ") and out:
            prev = next((x for x in reversed(out) if not x.isspace()), None)
            if prev: out.append(prev)
            t = t[1:]
            if t: out.append(t)
        else: out.append(t)
    return "".join(out)
def variants(ref, hyp):
    ref0 = NS.sub(" ", ref)
    r, h = pnorm(ref0), pnorm(hyp)
    out = {}
    out["prereg"] = (thai(drop_ps(r)), thai(drop_ps(h)))
    out["allchar"] = (drop_ps(r), drop_ps(h))
    out["harness"] = (thai(harness_norm(ref0).replace(" ", "")), thai(harness_norm(hyp).replace(" ", "")))
    out["paper"] = (out["prereg"][0], thai(drop_ps(pnorm(expand_yamok(h)))))
    return out
def load(name, field):
    d = {}
    for l in open(R2 / "out" / f"{name}.jsonl", encoding="utf-8"):
        j = json.loads(l); d[j["audio_id"]] = j[field]
    return d
def table(hyps, meta, variant):
    rows = []
    for m in meta:
        if m["audio_id"] not in hyps: continue
        r, h = variants(m["ref"], hyps[m["audio_id"]])[variant]
        rows.append((m["audio_id"], m["video"], len(r), Levenshtein.distance(r, h)))
    return rows   # id, video, N, E
def by_video(rows):
    d = {}
    for _, v, n, e in rows:
        a = d.setdefault(v, [0, 0]); a[0] += n; a[1] += e
    vids = sorted(d); return vids, np.array([d[v][0] for v in vids], float), np.array([d[v][1] for v in vids], float)
def boot_ci(N, E, B=20000, seed=7):
    rng = np.random.default_rng(seed); n = len(N); idx = rng.integers(0, n, (B, n))
    c = E[idx].sum(1) / N[idx].sum(1); return np.percentile(c, [2.5, 97.5])
if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("names", nargs="+"); ap.add_argument("--field", default="final")
    a = ap.parse_args()
    meta = json.load(open(R2 / "out" / "meta.json", encoding="utf-8"))
    for nm in a.names:
        h = load(nm, a.field)
        print(f"== {nm} [{a.field}] n_utt={len(h)}")
        for v in ["prereg", "allchar", "harness", "paper"]:
            rows = table(h, meta, v); vids, N, E = by_video(rows)
            lo, hi = boot_ci(N, E)
            print(f"  {v:8} CER {E.sum()/N.sum():.4f}  95% video-bootstrap [{lo:.4f},{hi:.4f}]  edits {int(E.sum())}/{int(N.sum())}  videos {len(vids)}")
