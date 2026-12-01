"""Ladder: one fresh Premiere per engine, rungs 10/100/1000 on fresh copies of Editing; stop rule from PASS_LINE.md.
    python scripts/apply_engines/ladder.py ENGINE
"""
import json, os, subprocess, sys
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1])); sys.path.insert(0, str(HERE))
import bench, engines, compare_live

engine = sys.argv[1]
rungs = [int(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2 else [10, 100, 1000]
proj = bench.fresh_copy(os.environ.get("TAG", "") + f"ladder-{engine}")
print(json.dumps(bench.restart(str(proj))), flush=True)
full = json.loads((bench.OUT / os.environ.get("CUTS", "cuts-1407.json")).read_text())
ctl = {}
for l in (bench.OUT / "ladder.jsonl").read_text().splitlines() if (bench.OUT / "ladder.jsonl").exists() else []:
    d = json.loads(l)
    if d["engine"] == "clone" and d["result"].startswith("L"):
        ctl[d["cuts"]] = d
for n in rungs:
    name = f"L{n} {engine}"
    out = engines.apply(engine, os.environ.get("SOURCE", "Editing"), engines.subset(full, n), name)
    compare_live.dump(name, bench.OUT / f"shape-{n}-{engine}.json")
    if engine != "clone":
        out["same_as_control"] = compare_live.diff_files(bench.OUT / f"shape-{n}-clone.json", bench.OUT / f"shape-{n}-{engine}.json") or "SAME"
    with open(bench.OUT / "ladder.jsonl", "a") as f:
        f.write(json.dumps(out) + "\n")
    print(json.dumps(out), flush=True)
    if engine != "clone":
        c = ctl[n]
        slow = out["s_per_cut"] > 3 * c["s_per_cut"]
        mem_ok = out["mb_per_cut"] < 0.5 * c["mb_per_cut"]
        if out["same_as_control"] != "SAME" or (slow and not mem_ok):
            print(f"STOP at {n}: s/cut {out['s_per_cut']} vs control {c['s_per_cut']}, MB/cut {out['mb_per_cut']} vs {c['mb_per_cut']}, same={out['same_as_control']}")
            break
