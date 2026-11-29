"""Harvest Effect Controls' Duration timecode as pixels, labelled by a duration set through UXP.

    python tools/premiere/timecode_glyphs.py harvest N [N ...]   (on the open fixture copy)
    python tools/premiere/timecode_glyphs.py build                (templates from N 10-29, checked on the rest)

Windows OCR drops every dd:dd:dd:dd string (round 8), so a reader needs labelled samples:
`add_transition` puts a Cross Dissolve of N frames (30 fps) on the 3 s cut of `fixture simple`,
`set_transition_setting` selects it (an Alignment no-op), and the strip right of the Duration label
is kept with its label. Each sample is undone. Selecting takes the mouse: every step re-checks the
input queue's gate (tools/premiere/ui_step.py). Samples go to output/coverage/timecode-glyphs/.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools" / "premiere"))
sys.path.insert(0, str(REPO / ".claude" / "skills" / "verify-cutdeck" / "scripts"))

from cdv import premiere  # noqa: E402
from ui_step import blocked  # noqa: E402
from cutdeck import premiere_ui as ui  # noqa: E402

OUT = REPO / "output" / "coverage" / "timecode-glyphs"
SEQ = "fixture simple"
CUT = "762048000000"  # 3 s
FRAME = 8467200000  # ticks per frame at 30 fps


def timecode(frames: int) -> str:
    s, f = divmod(frames, 30)
    m, s = divmod(s, 60)
    return f"00:{m:02d}:{s:02d}:{f:02d}"


def undo() -> None:
    premiere("menu_command", {"path": "Edit > Undo", "sequence": SEQ, "focus": None})
    time.sleep(0.5)


def harvest(frames: list[int]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    premiere("open_sequence", {"sequence": SEQ})
    premiere("select_clips", {"sequence": SEQ, "clips": []})
    premiere("set_playhead", {"sequence": SEQ, "ticks": CUT})
    premiere("menu_command", {"path": "Sequence > Add Edit", "sequence": SEQ, "focus": None})
    try:
        for n in frames:
            why = blocked()
            if why:
                raise SystemExit(f"STOP before N={n}: {why}")
            premiere("add_transition", {"sequence": SEQ, "clips": ["V1@0"], "transition": "AE.AE_Impact_Dissolve",
                                        "duration_ticks": str(n * FRAME)})
            try:
                premiere("set_transition_setting", {"sequence": SEQ, "track": "V1", "at_ticks": CUT,
                                                    "setting": "Alignment", "value": "Center at Cut"})
                lines, _ = ui._ocr_window()
                box = ui._label_line(lines, "Duration")["box"]
                ui.timecode_strip(ui.window_image(), box).save(OUT / f"{n:03d}.png")
                (OUT / f"{n:03d}.json").write_text(json.dumps({"frames": n, "timecode": timecode(n), "label_box": box}))
                print("kept", n, timecode(n))
            finally:
                undo()
    finally:
        undo()  # the Add Edit


def build() -> None:
    """Mean glyph per digit from N 10-29 (every digit in the frames' units slot), written to
    cutdeck/timecode_glyphs.json; every other sample must then read back exactly."""
    import numpy as np
    from PIL import Image
    train: dict[str, list] = {}
    test = []
    for js in sorted(OUT.glob("[0-9]*.json")):
        sample = json.loads(js.read_text())
        glyphs = ui.timecode_glyphs(Image.open(js.with_suffix(".png")))
        if 10 <= sample["frames"] <= 29:
            for d, g in zip(sample["timecode"].replace(":", ""), glyphs):
                train.setdefault(d, []).append(g)
        else:
            test.append((sample["timecode"], js.with_suffix(".png")))
    if sorted(train) != list("0123456789"):
        raise SystemExit(f"digits missing from the training samples: have {sorted(train)}")
    means = {d: np.mean(v, axis=0) for d, v in sorted(train.items())}
    worst = max(float(((g - means[d]) ** 2).sum()) for d, v in train.items() for g in v)
    ui.GLYPHS.write_text(json.dumps({"from": "tools/premiere/timecode_glyphs.py build", "worst_in_class": round(worst),
                                     "digits": {d: np.rint(m).astype(int).tolist() for d, m in means.items()}}))
    ui._glyphs.cache_clear()
    wrong = [(tc, ui.read_timecode(Image.open(png))) for tc, png in test]
    wrong = [w for w in wrong if w[0] != w[1]]
    print(f"{len(test) - len(wrong)}/{len(test)} held-out samples read exactly", wrong or "")
    if wrong or not test:
        raise SystemExit(1)


if __name__ == "__main__":
    if sys.argv[1:2] == ["harvest"]:
        harvest([int(a) for a in sys.argv[2:]])
    elif sys.argv[1:2] == ["build"]:
        build()
    else:
        raise SystemExit(__doc__)
