"""Pass line 1: two sequences in saved .prproj files hold the same copy (exact ticks).

    python scripts/apply_engines/compare_saved.py A.prproj "seq A" B.prproj "seq B"
    python scripts/apply_engines/compare_saved.py selftest A.prproj "seq A"   # planted faults must fail

Every clip field the reader gives (media, start, end, source in/out, disabled, speed fields, effects with
parameter values and keyframes, links, label) except the clip's display name, per lane in order; transitions;
markers; lane mute/lock. Times are compared in ticks: the reader's seconds conversion is replaced by the raw tick.
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from cutdeck import prproj_reader  # noqa: E402

prproj_reader._seconds = lambda t: None if t is None else int(t)  # exact ticks


def norm(path, name):
    seqs = [s for s in prproj_reader.read_project(path)["sequences"] if s["name"] == name]
    if len(seqs) != 1:
        raise SystemExit(f"{len(seqs)} sequences named {name!r} in {path}")
    s = copy.deepcopy(seqs[0])
    for k in ("name", "guid"):
        s.pop(k, None)
    for t in s["video_tracks"] + s["audio_tracks"]:
        for c in t["clips"]:
            c.pop("name", None)
    return s


def walk_diff(a, b, where="", out=None, cap=8):
    out = [] if out is None else out
    if len(out) >= cap:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            walk_diff(a.get(k), b.get(k), f"{where}.{k}", out, cap)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{where}: {len(a)} vs {len(b)} items")
        for i, (x, y) in enumerate(zip(a, b)):
            walk_diff(x, y, f"{where}[{i}]", out, cap)
    elif a != b:
        out.append(f"{where}: {a!r} vs {b!r}")
    return out


def selftest(path, name):
    s = norm(path, name)
    clip = next(c for t in s["video_tracks"] for c in t["clips"] if any("keyframes" in p for e in c["effects"] for p in (e.get("params") or {}).values()))
    tpf = 8467200000
    shifted = copy.deepcopy(s)
    next(c for t in shifted["audio_tracks"] for c in t["clips"])["source_in"] += tpf
    moved = copy.deepcopy(s)
    c2 = next(c for t in moved["video_tracks"] for c in t["clips"] if c["start"] == clip["start"] and c["end"] == clip["end"])
    kf = next(p for e in c2["effects"] for p in (e.get("params") or {}).values() if "keyframes" in p)["keyframes"][0]
    kf["time"] += tpf
    res = {"same": walk_diff(s, norm(path, name)), "in_shift": walk_diff(s, shifted), "keyframe_moved": walk_diff(s, moved)}
    print(json.dumps(res, indent=1))
    ok = not res["same"] and res["in_shift"] and res["keyframe_moved"]
    print("SELFTEST", "PASS" if ok else "FAIL")


if __name__ == "__main__":
    if sys.argv[1] == "selftest":
        selftest(sys.argv[2], sys.argv[3])
    else:
        d = walk_diff(norm(sys.argv[1], sys.argv[2]), norm(sys.argv[3], sys.argv[4]))
        print(json.dumps(d, indent=1) if d else "SAME")
