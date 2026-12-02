"""Compare two sequences clip by clip from read_timeline (the quick per-rung check; the saved-file check is compare_saved.py)."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2])); sys.path.insert(0, str(Path(__file__).parent))
import bench

def shape(seq):
    r = bench.call("read_timeline", sequence=seq)
    return {t["name"]: [(c["start_ticks"], c["end_ticks"], c["in_ticks"], c["out_ticks"], c["disabled"], c["speed"], c["media"]) for c in t["clips"]] for t in r["tracks"]}, r["end_ticks"]

def diff(a, b):
    (sa, ea), (sb, eb) = shape(a), shape(b)
    out = []
    if ea != eb: out.append(f"end {ea} vs {eb}")
    for k in sa:
        if sa[k] != sb.get(k):
            x, y = sa[k], sb.get(k) or []
            first = next((i for i in range(max(len(x), len(y))) if (x[i:i+1] != y[i:i+1])), None)
            out.append(f"{k}: {len(x)} vs {len(y)} clips; first diff at {first}: {x[first:first+1]} vs {y[first:first+1]}")
    return out

if __name__ == "__main__":
    d = diff(sys.argv[1], sys.argv[2]); print(json.dumps(d, indent=1) if d else "SAME")

def dump(seq, path):
    s, e = shape(seq)
    Path(path).write_text(json.dumps({"end": e, "tracks": s}))

def diff_files(a, b):
    x, y = json.loads(Path(a).read_text()), json.loads(Path(b).read_text())
    out = [] if x["end"] == y["end"] else [f"end {x['end']} vs {y['end']}"]
    for k in x["tracks"]:
        if x["tracks"][k] != y["tracks"].get(k):
            out.append(f"{k}: {len(x['tracks'][k])} vs {len(y['tracks'].get(k) or [])} clips differ")
    return out
