"""Plant one break on a fresh duplicate of `layered test`, run Extract unguarded (show the damage with
check_plan) and guarded (show the preflight's refusal).
    python scripts/apply_engines/breaks.py target|select
"""
import json, os, subprocess, sys
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1])); sys.path.insert(0, str(HERE))
import bench, engines
call = bench.call
kind = sys.argv[1]
src = f"pf {kind}"
cuts = json.loads((bench.OUT / "cuts-layered.json").read_text())
call("duplicate_sequence", sequence_name="layered test", result_name=src)
call("open_sequence", sequence=src)
if kind == "target":
    print(bench.ask({"type": "premiere", "command": "key_command", "args": {"command": "cmd.tlnav.toggle.all.target.video", "sequence": src}})["result"])
elif kind == "select":
    clip = call("read_timeline", sequence=src, tracks=["V4"])["tracks"][0]["clips"][5]["id"]
    print(call("select_clips", sequence=src, clips=[clip]))
out = {}
for guarded in (False, True):
    name = f"{src} {'guarded' if guarded else 'unguarded'}"
    if guarded:
        os.environ.pop("NOPREFLIGHT", None)
    else:
        os.environ["NOPREFLIGHT"] = "1"
    try:
        r = engines.apply("extract", src, cuts, name)
        call("save_project")
        chk = subprocess.run([sys.executable, str(HERE / "check_plan.py"), call("list_project")["path"].replace("\\?\\", ""), src, name,
                              str(bench.OUT / "cuts-layered.json")], capture_output=True, text=True, encoding="utf-8").stdout
        out[name] = json.loads(chk)
    except SystemExit as e:
        out[name] = f"REFUSED: {e}"
print(json.dumps(out, indent=1, ensure_ascii=False))
