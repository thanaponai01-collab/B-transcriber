"""Full 1,407-cut run of one engine in a fresh Premiere on its own project copy; saves the project after.
    python scripts/apply_engines/full.py ENGINE
"""
import json, os, sys
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1])); sys.path.insert(0, str(HERE))
import bench, engines
engine = sys.argv[1]
proj = bench.fresh_copy(os.environ.get("TAG", "") + f"full-{engine}")
print(json.dumps(bench.restart(str(proj))), flush=True)
full = json.loads((bench.OUT / os.environ.get("CUTS", "cuts-1407.json")).read_text())
out = engines.apply(engine, os.environ.get("SOURCE", "Editing"), full, f"full {engine}")
out["saved"] = bench.call("save_project")["saved"]
with open(bench.OUT / "full.jsonl", "a") as f:
    f.write(json.dumps(out) + "\n")
print(json.dumps(out), flush=True)
