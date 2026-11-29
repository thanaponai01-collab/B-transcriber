"""Effect Controls value inventory, read from what Premiere saves (no UI, no input).

    python tools/premiere/inventory.py transitions [--limit N]
    python tools/premiere/inventory.py effects [--limit N]

On the open fixture copy (cdv.py fixture-copy), for each video transition (or video effect) that
premiere_list_effects names: add it to `fixture simple` V1@0 with the UXP route, save, read the
saved object with cutdeck.prproj_reader, Undo, and check the save is back at the baseline. Writes
docs/research/premiere-values-<kind>.json: one row per value (object, saved name, value, range,
routes that set it). Stops at the first item whose Undo does not restore.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / ".claude" / "skills" / "verify-cutdeck" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import snapshot  # noqa: E402
from cdv import premiere  # noqa: E402
from cutdeck.prproj_reader import read_project  # noqa: E402

SEQ = "fixture simple"
OUT = REPO / "output" / "coverage" / "inventory"


def saved() -> dict:
    """Save the fixture copy and read `fixture simple` V1 from the save."""
    snapshot.guard_fixture(premiere("list_project", {}).get("path"))
    path = premiere("save_project", {})["path"]
    snapshot.guard_fixture(path)
    OUT.mkdir(parents=True, exist_ok=True)
    copy = OUT / "last.prproj"
    shutil.copyfile(path.removeprefix("\\\\?\\"), copy)
    seq = next(s for s in read_project(copy)["sequences"] if s["name"] == SEQ)
    return seq["video_tracks"][0]


def run(kind: str, limit: int | None) -> None:
    listing = premiere("list_effects", {})
    items = listing["video_transitions"] if kind == "transitions" else [e["match_name"] for e in listing["video_effects"]]
    items = items[:limit] if limit else items
    premiere("open_sequence", {"sequence": SEQ})
    baseline = saved()
    rows, objects = [], []
    for name in items:
        if kind == "transitions":
            premiere("add_transition", {"sequence": SEQ, "clips": ["V1@0"], "transition": name})
            got = saved().get("transitions") or []
            obj = got[0] if got else None
        else:
            premiere("add_effect", {"sequence": SEQ, "clips": ["V1@0"], "effect": name})
            effects = saved()["clips"][0]["effects"]
            obj = next((e for e in effects if e["match_name"] == name), None)
        premiere("menu_command", {"path": "Edit > Undo", "focus": None})
        if saved() != baseline:
            objects.append({"match_name": name, "result": "UNDO-INCOMPLETE"})
            print(f"STOP  {name}: one Undo did not restore the save")
            break
        if obj is None:
            objects.append({"match_name": name, "result": "NOT-SAVED"})
            print(f"NOT-SAVED  {name}")
            continue
        objects.append({"match_name": name, "display": obj.get("name"), "result": "READ",
                        "params": len(obj.get("params") or {}), "settings": len(obj.get("settings") or {})})
        for sname, value in (obj.get("settings") or {}).items():
            rows.append({"object": name, "display": obj.get("name"), "saved_name": sname, "value": value,
                         "range": None, "routes": {"read": "saved .prproj (prproj_reader settings)", "set": None}})
        for pname, p in (obj.get("params") or {}).items():
            rows.append({"object": name, "display": obj.get("name"), "saved_name": pname,
                         "value": p.get("value"), "range": p.get("range"),
                         "routes": {"read": "saved .prproj (prproj_reader)",
                                    "set": "set_param (UXP)" if kind == "effects" else None}})
        print(f"READ  {name}: {len(obj.get('params') or {})} params, {len(obj.get('settings') or {})} settings")
    out = REPO / "docs" / "research" / f"premiere-values-{kind}.json"
    out.write_text(json.dumps({"premiere": "27.0.0.88", "objects": objects, "values": rows},
                              indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(objects)} objects, {len(rows)} values -> {out}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("kind", choices=("transitions", "effects"))
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    run(a.kind, a.limit)


if __name__ == "__main__":
    main()
