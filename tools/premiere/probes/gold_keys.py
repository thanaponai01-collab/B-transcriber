"""Gold actions a-c (docs/research/premiere-coverage-rounds.md Round 5): the user's own shortcuts
for the three Apply Transition commands, on the open fixture copy after `ec_state.py g-base
setup-edit` with the timeline focused. Each key step is gated (ui_step.blocked); each result is
saved, compared with the menu-route golden, then undone and checked back at the base.
"""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools" / "premiere"))
import snapshot  # noqa: E402
import ui_step  # noqa: E402
import shutil  # noqa: E402

LONG = chr(92) * 2 + "?" + chr(92)


def save(name: str) -> Path:
    snapshot.guard_fixture(ui_step.premiere("list_project", {})["path"])
    path = ui_step.premiere("save_project", {})["path"]
    snapshot.guard_fixture(path)
    dst = REPO / "output" / "coverage" / "ui-steps" / f"{name}.prproj"
    shutil.copyfile(path.removeprefix(LONG), dst)
    return dst


GOLD = REPO / "docs" / "research" / "premiere-goldens"
CTRL, SHIFT, A, D = 0x11, 0x10, 0x41, 0x44
CASES = [("a", "transitions-apply-audio-at-edit", [[CTRL, SHIFT, D]]),
         ("b", "transitions-apply-video-at-edit", [[CTRL, D]]),
         ("c", "transitions-apply-default-to-selection", [[CTRL, A], [SHIFT, D]])]

base = save("g-base2")
report = []
for tag, golden, keys in CASES:
    for combo in keys:
        why = ui_step.blocked()
        if why:
            raise SystemExit(f"STOP before gold {tag}: {why}")
        ui_step.ui.press(*combo)
    after = save(f"g-{tag}")
    got = snapshot.effect(base, after)
    want = json.loads((GOLD / f"{golden}.json").read_text(encoding="utf-8"))["effect"]
    ui_step.premiere("menu_command", {"path": "Edit > Undo", "focus": None})
    if tag == "c":  # Ctrl+A's selection is view state; clear it so the base compares
        ui_step.premiere("select_clips", {"sequence": "fixture simple", "clips": []})
    undone = snapshot.effect(base, save(f"g-{tag}-undo"))
    row = {"gold": tag, "golden": golden, "equal": got == want, "undo_empty": not undone,
           "diff_of_diffs": snapshot.json_diff(want, got)[:20]}
    report.append(row)
    print(json.dumps(row, ensure_ascii=False))
(REPO / "output" / "coverage" / "ui-steps" / "gold-keys.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
