"""Check a cut copy against the cut plan applied offline to its saved source (exact ticks), for when the
control cannot produce a reference. Every source clip minus the cuts, shifted left by what was cut before it,
must appear on the same lane with the same media, source In/Out, disabled state, effects and keyframes.

    python scripts/apply_engines/check_plan.py FILE.prproj SOURCE_SEQ RESULT_SEQ cuts.json
"""
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[2])); sys.path.insert(0, str(HERE))
import compare_saved  # noqa: E402  (exact ticks)


def expected(src, cuts):
    def shift(t):
        return sum(min(b, t) - a for a, b in cuts if a < t)
    out = {}
    for kind in ("video_tracks", "audio_tracks"):
        for t in src[kind]:
            pieces = []
            for c in t["clips"]:
                segs, cur = [], c["start"]
                for a, b in cuts:
                    if b <= cur or a >= c["end"]:
                        continue
                    if a > cur:
                        segs.append((cur, a))
                    cur = max(cur, b)
                if cur < c["end"]:
                    segs.append((cur, c["end"]))
                for a, b in segs:
                    p = copy.deepcopy(c)
                    p["start"], p["end"] = a - shift(a), b - shift(a)
                    p["source_in"] = c["source_in"] + (a - c["start"])
                    p["source_out"] = p["source_in"] + (b - a)
                    pieces.append(p)
            out[(kind, t["index"])] = pieces
    return out


def strip(c):
    c = {k: v for k, v in c.items() if k not in ("clip_time",)}
    for e in c.get("effects", []):  # keyframe times relative to the clip change with a head trim; keep media time
        for p in (e.get("params") or {}).values():
            for k in p.get("keyframes", []):
                k.pop("clip_time", None)
    return c


if __name__ == "__main__":
    path, srcname, resname, cutfile = sys.argv[1:5]
    cj = json.loads(Path(cutfile).read_text())
    tpf = int(cj["ticks_per_frame"])
    cuts = [(a * tpf, b * tpf) for a, b in cj["cuts_frames"]]
    src, res = compare_saved.norm(path, srcname), compare_saved.norm(path, resname)
    exp = expected(src, cuts)
    problems, n = [], 0
    for kind in ("video_tracks", "audio_tracks"):
        for t in res[kind]:
            want = [strip(c) for c in exp[(kind, t["index"])]]
            got = [strip(c) for c in t["clips"]]
            n += len(got)
            problems += [f"{kind[0].upper()}{t['index'] + 1} {d}" for d in compare_saved.walk_diff(want, got, cap=3)]
    print(json.dumps({"clips_checked": n, "problems": problems[:12], "ok": not problems}, indent=1))
