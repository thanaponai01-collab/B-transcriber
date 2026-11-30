"""Save the open fixture copy as NAME and print `fixture simple` V1/A1 transitions with their own
settings (prproj_reader), optionally after a setup or an Undo. No input: UXP and the menu route.

    python tools/premiere/probes/ec_state.py NAME [setup-dissolve | setup-edit | undo]
"""
import json
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools" / "premiere"))
sys.path.insert(0, str(REPO / ".claude" / "skills" / "verify-cutdeck" / "scripts"))
import snapshot  # noqa: E402
from cdv import premiere  # noqa: E402
from cutdeck.prproj_reader import read_project  # noqa: E402

LONG = chr(92) * 2 + "?" + chr(92)
OUT = REPO / "output" / "coverage" / "ui-steps"
SEQ = "fixture simple"
EDIT = "762048000000"  # 3 s

name, action = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else None)
OUT.mkdir(parents=True, exist_ok=True)
if action == "setup-dissolve":  # a Cross Dissolve at V1@0's end (5-6 s), the round's subject
    premiere("open_sequence", {"sequence": SEQ})
    premiere("add_transition", {"sequence": SEQ, "clips": ["V1@0"], "transition": "AE.AE_Impact_Dissolve"})
elif action == "setup-edit":  # Add Edit at 3 s, the gold actions' starting state (goldens transitions-*)
    premiere("open_sequence", {"sequence": SEQ})
    premiere("set_playhead", {"sequence": SEQ, "ticks": EDIT})
    premiere("menu_command", {"path": "Sequence > Add Edit", "sequence": SEQ, "focus": None})
elif action == "undo":
    premiere("menu_command", {"path": "Edit > Undo", "focus": None})
snapshot.guard_fixture(premiere("list_project", {})["path"])
path = premiere("save_project", {})["path"]
snapshot.guard_fixture(path)
dst = OUT / f"{name}.prproj"
shutil.copyfile(path.removeprefix(LONG), dst)
seq = next(s for s in read_project(dst)["sequences"] if s["name"] == SEQ)
out = {}
for kind in ("video_tracks", "audio_tracks"):
    for t in seq[kind][:1]:
        out[kind[0].upper() + "1"] = [{"name": x["name"], "start": round(x["start"], 3), "end": round(x["end"], 3),
                                       "cut_at": round(x["cut_at"], 3),
                                       "params": {k: v.get("value") for k, v in (x.get("params") or {}).items()
                                                  if not k.startswith("_")}}
                                      for x in t.get("transitions") or []]
print(json.dumps(out, ensure_ascii=False))
print("saved", dst)
