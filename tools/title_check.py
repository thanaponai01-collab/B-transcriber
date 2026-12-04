"""title_check.py: is every title Graphic on a track clear of faces and inside the frame?

Rule: projects/cfd/rules.md CFD-R12 (user, 2026-12-04: "make it fit the frame, dont overlap with
hosts"). For each clip on `--track` that starts inside [--from, --to] s, at its middle:

1. render the sequence frame with the clip on, then with it disabled, then enable it again
   (`edit_clips` enable/disable: the timeline is the same afterwards); the pixels that differ
   are the title, glow and Wiggle included, whatever the background (a pink title over a pink TV
   screen is still found);
2. find faces in the frame without the title (MediaPipe Face Landmarker, models/mediapipe/) and
   grow each face box to the head (hair, headphones);
3. FAIL when title pixels fall inside a head box; FAIL when they leave the frame, WARN when they
   pass the 5% title-safe margin (`--safe 0` for titles inside a banner the template puts at the edge).
   Edges use the letters only (a strong change), heads use the glow too.

It writes a contact sheet (title boxes red, heads green) and prints one line per clip. Look at the
sheet too: the check knows heads and edges, not whether the quote marks hug the text (CFD-R12).

    python tools/title_check.py --track V5 --from 0 --to 20 --out output/title_check
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pp import pp  # noqa: E402

TICKS = 254016000000
MODEL = ROOT / "models/mediapipe/face_landmarker.task"
SAFE = 0.05          # title-safe margin, each side
HEAD_GROW = (0.45, 0.6)  # face box grown by this share of its width / height each side: hair, headphones


def frame(ticks: int) -> np.ndarray:
    path = pp.export_frame(ticks=str(ticks), format="png")["path"]
    return np.asarray(Image.open(path).convert("RGB"))


def heads(rgb: np.ndarray, landmarker) -> list[tuple[int, int, int, int]]:
    import mediapipe as mp
    # The landmarker misses faces that are small in the picture (a wide studio shot), so it looks
    # at overlapping tiles, as hks_still_people.quarters does, and keeps one box per face.
    H, W = rgb.shape[:2]
    tw, th = W // 2, H // 2
    out: list[tuple[int, int, int, int]] = []
    for x0 in (0, W // 4, W // 2):
        for y0 in (0, H // 4, H // 2):
            tile = np.ascontiguousarray(rgb[y0:y0 + th, x0:x0 + tw])
            for lms in landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=tile)).face_landmarks:
                xs, ys = [x0 + p.x * tw for p in lms], [y0 + p.y * th for p in lms]
                bw, bh = max(xs) - min(xs), max(ys) - min(ys)
                box = (int(min(xs) - HEAD_GROW[0] * bw), int(min(ys) - HEAD_GROW[1] * bh),
                       int(max(xs) + HEAD_GROW[0] * bw), int(max(ys) + 0.2 * bh))
                cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                if not any(b[0] < cx < b[2] and b[1] < cy < b[3] for b in out):
                    out.append(box)
    return out


def title_mask(on: np.ndarray, off: np.ndarray, level: int = 60) -> np.ndarray:
    """Pixels the title changes; `level` 60 keeps the glow (for heads), 200 only the letters (for edges)."""
    diff = np.abs(on.astype(int) - off.astype(int)).sum(axis=2) > level
    return ndimage.binary_opening(diff, iterations=1)


def check_clip(clip: dict, landmarker, sequence: str | None, safe: float = SAFE) -> dict:
    start, end = int(clip["start_ticks"]), int(clip["end_ticks"])
    mid = (start + end) // 2
    on = frame(mid)
    pp.edit_clips(edits=[{"clip": clip["id"], "op": "disable"}], sequence=sequence)
    try:
        off = frame(mid)
    finally:
        pp.edit_clips(edits=[{"clip": clip["id"], "op": "enable"}], sequence=sequence)
    mask = title_mask(on, off)
    h, w = mask.shape
    ys, xs = np.nonzero(title_mask(on, off, 200))  # the letters: a soft glow may run to the edge
    result = {"clip": clip["id"], "at": round(mid / TICKS, 2), "problems": [], "warnings": []}
    if not len(xs):
        result["problems"].append("no title pixels: clip invisible here?")
        return {**result, "_on": on, "_mask": mask, "_heads": [], "_box": None}
    box = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
    result["title_box"] = box
    found = heads(off, landmarker)
    result["heads"] = found
    for hx0, hy0, hx1, hy1 in found:
        inside = mask[max(hy0, 0):max(hy1, 0), max(hx0, 0):max(hx1, 0)].sum()
        if inside > 50:
            result["problems"].append(f"title over a head at {(hx0, hy0, hx1, hy1)} ({int(inside)} px)")
    if box[0] <= 0 or box[1] <= 0 or box[2] >= w - 1 or box[3] >= h - 1:
        result["problems"].append(f"title leaves the frame: {box}")
    elif box[0] < safe * w or box[1] < safe * h or box[2] > (1 - safe) * w or box[3] > (1 - safe) * h:
        result["warnings"].append(f"title past the {safe:.0%} title-safe margin: {box}")
    return {**result, "_on": on, "_mask": mask, "_heads": found, "_box": box}


def sheet(results: list[dict], dest: Path) -> None:
    tiles = []
    for r in results:
        im = Image.fromarray(r["_on"]).copy()
        d = ImageDraw.Draw(im)
        for b in r["_heads"]:
            d.rectangle(b, outline=(0, 255, 0), width=4)
        if r["_box"]:
            d.rectangle(r["_box"], outline=(255, 0, 0), width=4)
        w, h = im.size
        d.rectangle((SAFE * w, SAFE * h, (1 - SAFE) * w, (1 - SAFE) * h), outline=(255, 255, 0), width=2)
        tiles.append(im.resize((960, 540)))
    cols = 2
    m = Image.new("RGB", (960 * cols, 540 * ((len(tiles) + cols - 1) // cols)))
    for i, t in enumerate(tiles):
        m.paste(t, ((i % cols) * 960, (i // cols) * 540))
    m.save(dest)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--track", required=True, help="e.g. V5")
    ap.add_argument("--from", dest="start", type=float, default=0.0)
    ap.add_argument("--to", dest="end", type=float, default=1e9)
    ap.add_argument("--sequence", default=None)
    ap.add_argument("--out", default="output/title_check")
    ap.add_argument("--safe", type=float, default=SAFE,
                    help="title-safe margin; 0 for titles inside a designed banner at the frame edge (CFD clip titles)")
    a = ap.parse_args(argv)
    from mediapipe.tasks import python as mpt
    from mediapipe.tasks.python import vision
    landmarker = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=mpt.BaseOptions(model_asset_path=str(MODEL)), num_faces=6,
        min_face_detection_confidence=0.3, running_mode=vision.RunningMode.IMAGE))
    args = {"tracks": [a.track]} | ({"sequence": a.sequence} if a.sequence else {})
    clips = [c for c in pp.read_timeline(**args)["tracks"][0]["clips"]
             if a.start * TICKS <= int(c["start_ticks"]) < a.end * TICKS]
    results = [check_clip(c, landmarker, a.sequence, a.safe) for c in clips]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sheet(results, out / "sheet.jpg")
    report = [{k: v for k, v in r.items() if not k.startswith("_")} for r in results]
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    failed = 0
    for r in report:
        state = "FAIL" if r["problems"] else ("WARN" if r["warnings"] else "ok")
        failed += state == "FAIL"
        print(state, r["clip"], f"@{r['at']}s", *r["problems"], *r["warnings"])
    print(f"{len(report)} titles, {failed} failed; sheet {out / 'sheet.jpg'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
