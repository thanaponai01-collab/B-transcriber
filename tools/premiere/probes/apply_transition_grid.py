"""Round 3 probe P3 (docs/research/premiere-coverage-rounds.md): the three Apply Transition menu
commands on the no-input menu route (WM_COMMAND, focus null, after open_sequence), on the open
fixture copy. Setup: Add Edit at 3 s on `fixture simple` (golden sequence-add-edit). Grid: playhead
on the edit (3 s) or off it (1 s), x nothing selected or all four halves selected. Each cell: run,
save, diff against the setup save, one Undo, check the save is back. Writes report.json.
"""
import json
import re
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, "tools/premiere")
sys.path.insert(0, ".claude/skills/verify-cutdeck/scripts")
import snapshot  # noqa: E402
from cdv import premiere  # noqa: E402

LONG = chr(92) * 2 + "?" + chr(92)
OUT = Path("output/coverage/apply-transition-grid")
OUT.mkdir(parents=True, exist_ok=True)
SEQ = "fixture simple"
EDIT = "762048000000"  # 3 s
COMMANDS = ["Sequence > Apply Audio Transition", "Sequence > Apply Video Transition",
            "Sequence > Apply Default Transitions to Selection"]
PLAYHEAD = {"on edit": EDIT, "off edit": "254016000000"}
SELECT = {"none": [], "all halves": ["V1@0", f"V1@{EDIT}", "A1@0", f"A1@{EDIT}"]}


def save(tag):
    snapshot.guard_fixture(premiere("list_project", {})["path"])
    p = premiere("save_project", {})["path"]
    snapshot.guard_fixture(p)
    dst = OUT / f"{tag}.prproj"
    shutil.copyfile(p.removeprefix(LONG), dst)
    raw = dst.read_text(encoding="utf-8", errors="replace")
    return dst, len(re.findall(r"<(?:Video|Audio)TransitionTrackItem\b", raw))


def undo():
    premiere("menu_command", {"path": "Edit > Undo", "focus": None})


premiere("open_sequence", {"sequence": SEQ})
premiere("set_playhead", {"sequence": SEQ, "ticks": EDIT})
premiere("menu_command", {"path": "Sequence > Add Edit", "sequence": SEQ, "focus": None})
base, base_raw = save("base")
report = {"base_raw_transitions": base_raw, "cells": []}
for cmd in COMMANDS:
    for ph_label, ph in PLAYHEAD.items():
        for sel_label, sel in SELECT.items():
            tag = f"{cmd.split('> ')[1][:12].replace(' ', '')}-{ph_label[:3]}-{sel_label[:3]}"
            premiere("set_playhead", {"sequence": SEQ, "ticks": ph})
            premiere("select_clips", {"sequence": SEQ, "clips": sel})
            t0 = time.perf_counter()
            premiere("menu_command", {"path": cmd, "sequence": SEQ, "focus": None})
            seconds = round(time.perf_counter() - t0, 3)
            after, raw = save(tag)
            effect = snapshot.effect(base, after)
            cell = {"command": cmd, "playhead": ph_label, "selection": sel_label, "seconds": seconds,
                    "raw_transitions": raw, "effect": effect}
            if effect or raw != base_raw:
                undo()
                back, back_raw = save(tag + "-undo")
                cell["undo_effect"] = snapshot.effect(base, back)
                cell["undo_raw_transitions"] = back_raw
                if cell["undo_effect"] or back_raw != base_raw:
                    report["cells"].append(cell)
                    report["stopped"] = f"{tag}: one Undo did not restore"
                    break
            report["cells"].append(cell)
            print(tag, "raw", raw, "changes", len(effect), "seconds", seconds, flush=True)
        if report.get("stopped"):
            break
    if report.get("stopped"):
        break
premiere("select_clips", {"sequence": SEQ, "clips": []})
(OUT / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
print("stopped:", report.get("stopped"))
