"""One-time B1 import: the 2026-12-03 gap-probe and bridge-copy verdicts -> docs/research/native-proofs.json.
Run from the b1 worktree root. Prints the reconciliation; writes only proofs for registry specs."""
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from cutdeck import native_registry as reg

RUNS = Path(r"E:/Me/5.Claude/Transcriber_v2/output/verify-cutdeck/runs")
GAP = "20261203-104917-native-gap-probe"
COPY = "20261203-122500-bridge-copy"
PREMIERE = "27.0.0.88"  # PREMIERE_FACTS rows 439 and 441 (live 2026-12-03, 27.0.0.88; fixture copy copy-20261203-104935)
specs = {s.id: s for s in reg.SPECS}

replay = json.loads((RUNS / GAP / "native_replay.json").read_text(encoding="utf-8"))
extra = json.loads((RUNS / GAP / "native_extra_part1.json").read_text(encoding="utf-8"))
print("replay verdicts:", dict(collections.Counter(r["verdict"] for r in replay)))
rows, skipped = [], []


def proof(r, effect, undo, file):
    assert r["reply"]["status"] == "dispatched" and r["reply"]["focus"] is None, r["id"]
    return {"context": r["context"], "id": r["id"], "effect": effect, "undo": undo, "foreground": "unasserted",
            "panel": "timeline", "table_hash": None, "premiere": PREMIERE, "run": GAP,
            "evidence": f"{file} case {r['case']}", "at": "2026-12-03"}


for r in replay:
    if r["verdict"] not in ("SAME-AS-MENU", "SAME-AS-MENU UNDO-INCOMPLETE"):
        continue
    if r["id"] not in specs:
        skipped.append((r["id"], r["verdict"]))
        continue
    assert specs[r["id"]].context == r["context"], r["id"]
    rows.append(proof(r, "SAME_AS_MENU", "incomplete" if "UNDO-INCOMPLETE" in r["verdict"] else "restores", "native_replay.json"))
for r in extra:
    if r["id"] in ("cmd.sequence.addvideotrack", "cmd.sequence.deletetracks.empty"):
        assert r["verdict"].startswith("CHANGED-NO-GOLDEN"), r
        rows.append(proof(r, "EFFECT_READ", "incomplete" if "UNDO-INCOMPLETE" in r["verdict"] else "restores", "native_extra_part1.json"))
copy = json.loads((RUNS / COPY / "09-menu_command-d-copy.json").read_text(encoding="utf-8"))
assert copy["result"]["route"] == "native" and copy["args"]["focus"] is None
rows.append({"context": "global", "id": "cmd.edit.copy", "effect": "EFFECT_READ", "undo": "unmeasured",
             "foreground": "unasserted", "panel": "timeline", "table_hash": None, "premiere": PREMIERE, "run": COPY,
             "evidence": "06-open_sequence-d1.json, 09-menu_command-d-copy.json, 12-menu_command-d-paste.json, 13-read_timeline-d-after.json",
             "at": "2026-12-03"})
order = {s.id: i for i, s in enumerate(reg.SPECS)}
rows.sort(key=lambda r: order[r["id"]])
print("SAME-AS-MENU kept off the Bridge (no spec):", skipped)
print("imported:", len(rows), dict(collections.Counter((r["effect"], r["undo"]) for r in rows)))
print("specs without a proof:", [s for s in specs if s not in {r["id"] for r in rows}])
reg.PROOFS.write_text(json.dumps({"proofs": rows}, indent=1) + "\n", encoding="utf-8")
