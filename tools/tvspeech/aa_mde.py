"""A/A difference and paired video-clustered MDE. usage: aa_mde.py A A2 B1 [--variant prereg]  (run from worktree, PYTHONPATH set)"""
import sys, json, argparse
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
import numpy as np
from scipy import stats
import score
sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser(); ap.add_argument("A"); ap.add_argument("A2"); ap.add_argument("B1"); ap.add_argument("--variant", default="prereg")
ap.add_argument("--field", default="final"); a = ap.parse_args()
meta = json.load(open(score.R2 / "out" / "meta.json", encoding="utf-8"))
H = {n: score.load(n, a.field) for n in (a.A, a.A2, a.B1)}
def vid_arr(n):
    return score.by_video(score.table(H[n], meta, a.variant))
vids, N, EA = vid_arr(a.A); _, _, EA2 = vid_arr(a.A2); _, _, EB = vid_arr(a.B1)
nv = len(vids); rng = np.random.default_rng(11)
print(f"variant={a.variant} field={a.field} videos={nv} utterances={len(meta)} thai-chars={int(N.sum())}")
def paired_boot(d, N, B=20000):
    idx = rng.integers(0, nv, (B, nv)); return np.percentile(d[idx].sum(1) / N[idx].sum(1), [2.5, 97.5])
# ---- A/A
nd = sum(H[a.A][m["audio_id"]] != H[a.A2][m["audio_id"]] for m in meta)
d = EA - EA2
print(f"\n(a) A/A: pooled CER A={EA.sum()/N.sum():.5f} A2={EA2.sum()/N.sum():.5f} diff={d.sum()/N.sum():+.5f} "
      f"edit-diff={int(d.sum())} chars; utterances with different text: {nd}/{len(meta)}")
if np.all(d == 0): print("   all per-video differences are exactly 0 -> interval [0,0]")
else:
    lo, hi = paired_boot(d, N); print(f"   paired video-bootstrap 95% CI of diff [{lo:+.5f},{hi:+.5f}]")
# ---- MDE
def mde_block(label, EX, EY):
    dd = EX - EY; delta = dd.sum() / N.sum(); Nbar = N.mean()
    u = (dd - delta * N) / Nbar                       # linearised per-video contribution, in CER units
    sd_u = u.std(ddof=1); se = sd_u / np.sqrt(nv)
    tcrit = stats.t.ppf(.975, nv - 1) + stats.t.ppf(.8, nv - 1)
    c = dd / N; sd_c = c.std(ddof=1)
    print(f"\n(b) noise model {label}: pooled delta {delta:+.5f} (X {EX.sum()/N.sum():.4f} vs Y {EY.sum()/N.sum():.4f}); videos {nv}")
    print(f"   SD of per-video delta: linearised (pooled-ratio) {sd_u:.5f}; unweighted per-video CER delta {sd_c:.5f}")
    print(f"   MDE = 2.8*SD/sqrt(n): pooled-linearised {2.8*se:.5f}; unweighted {2.8*sd_c/np.sqrt(nv):.5f}; "
          f"with t(df={nv-1}) multiplier {tcrit:.2f}: {tcrit*se:.5f}")
    lo, hi = paired_boot(dd, N); print(f"   paired video-bootstrap 95% CI of the delta [{lo:+.5f},{hi:+.5f}]")
    # simulation: resample centred residuals, add true delta D, test with video-cluster bootstrap CI (excludes 0)
    res = dd - delta * N
    def power(D, reps=600, B=400):
        hit = 0
        for _ in range(reps):
            i = rng.integers(0, nv, nv); Ns = N[i]; ds = res[i] + D * Ns
            bi = rng.integers(0, nv, (B, nv)); bd = ds[bi].sum(1) / Ns[bi].sum(1)
            lo_, hi_ = np.percentile(bd, [2.5, 97.5]); hit += (lo_ > 0 or hi_ < 0)
        return hit / reps
    fp = power(0.0)
    lo_, hi_ = 0.0, 0.08
    for _ in range(9):
        mid = (lo_ + hi_) / 2
        lo_, hi_ = (mid, hi_) if power(mid) < .8 else (lo_, mid)
    print(f"   SIM (resampled residuals, video-bootstrap-CI test): false-positive rate at 0 = {fp:.3f}; power-0.8 MDE = {hi_:.5f}")
mde_block(f"{a.A} vs {a.B1} (beam 5 vs beam 1)", EA, EB)
mde_block(f"{a.A} vs {a.A2} (A/A, degenerate if deterministic)", EA, EA2)
