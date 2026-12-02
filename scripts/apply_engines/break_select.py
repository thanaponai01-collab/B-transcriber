"""Plant a selected clip on the copy Extract will cut; run unguarded, then guarded."""
import sys, json, subprocess, os
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1])); sys.path.insert(0, str(HERE))
import bench, engines
call = bench.call
src = "pf sel"
cuts = json.loads((bench.OUT / "cuts-layered.json").read_text())
call("duplicate_sequence", sequence_name="layered test", result_name=src)
for name, guard in (("pf sel unguarded", False), ("pf sel guarded", True)):
    if guard:
        os.environ.pop("NOPREFLIGHT", None)
    else:
        os.environ["NOPREFLIGHT"] = "1"
    call("duplicate_sequence", sequence_name=src, result_name=name)
    call("open_sequence", sequence=name)
    clip = call("read_timeline", sequence=name, tracks=["V4"])["tracks"][0]["clips"][5]["id"]
    call("select_clips", sequence=name, clips=[clip])
    print(name, "selected", clip)
    j = engines.Journal(name, "extract", src, cuts)
    j.save(stage="copied")
    try:
        engines.apply_extract(src, cuts, name, j)
        call("save_project")
        p = call("list_project")["path"].replace("\\?\\", "")
        r = subprocess.run([sys.executable, str(HERE / "check_plan.py"), p, src, name, str(bench.OUT / "cuts-layered.json")],
                           capture_output=True, text=True, encoding="utf-8")
        print(name, (r.stdout or r.stderr).replace("\n", " ")[:400])
    except SystemExit as e:
        print(name, "REFUSED:", e)
