"""HKS: studio shots of a person who is on screen and not talking, for the day's ``Backup`` (HKS-X77, K80).

The user's covers from studio picture are short shots of someone who does not talk: a listening
face, a masked guest, the table in a wide shot. A shot is found in three steps:

1. Shots: studio layout (``hks_layout``) between the ``camera`` cut points (``hks_cutpoints``),
   ``EDGE_S`` trimmed off each end so a window never holds a camera change.
2. Faces: MediaPipe Face Landmarker on ``FPS`` frames a second at 960x540, cut into ``WINDOW_S``
   windows. Faces are linked frame to frame by their centre. A face talks when its lip gap (inner
   lips over face height) or its ``jawOpen`` moves: standard deviation over the window of at least
   ``GAP_SD`` or ``JAW_SD``.
3. Kinds per window: ``talking`` (a face talks), ``listening`` (faces, none talks), ``wide`` (no
   face at 960x540, but faces in the native-resolution quarters of the middle frame: people too
   small for a mouth to show), ``no_face`` (none at all: a hooded guest, the empty set, or footage
   that ``hks_layout`` reads as studio). Runs of ``listening`` / ``wide`` / ``no_face`` windows of
   at least ``MIN_RUN_S`` are the candidates, in that order of trust. Every candidate is still
   looked at by eye before it goes in ``Backup`` (HKS-X4): ``--sheet`` draws them.

Tuned on the eight tuning days (2026-12-02): motion alone does not tell the user's covers apart
(their shots rank at the 0.55 percentile of shot motion); the lip gap does (AUC 0.83 against
random 2 s studio windows; at these lines 23 of the 25 user covers with a face are kept, and 29 of
103 random windows with a face). ``--check`` scores the user's studio covers: the share that lies
inside a candidate run.

Output, in ``episode.json`` (``hks_episode``) keyed by footage file, in source seconds:

    "still_people": [[a, b, "listening" | "wide" | "no_face"], ...]

    python -m cutdeck.hks_still_people "<day folder>" [--sheet out.jpg] [--model PATH]
    python -m cutdeck.hks_still_people --all G:\\Me\\Works --check [--holdout]   # tuning days, or the holdout alone
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

from cutdeck import hks_episode

MODEL = Path("models/mediapipe/face_landmarker.task")  # download: build-plan / static-person-finder memory
W, H = 960, 540
FPS = 4
WINDOW_S = 2.0
EDGE_S = 0.2       # s trimmed off each shot end
MIN_RUN_S = 1.5    # shortest candidate run
GAP_SD = 0.006     # lip gap / face height: standard deviation over a window at which a face talks
JAW_SD = 0.04      # jawOpen blendshape, the same
LINK = 0.08        # a face links to the last frame's face whose centre is this close (frame widths)
MIN_TRACK = 3      # frames a face must be seen in a window to count
KINDS = ("listening", "wide", "no_face")


def studio_shots(entry: dict) -> list[tuple[float, float]]:
    """Studio-layout shots between camera cut points, trimmed by EDGE_S, at least MIN_RUN_S long."""
    cams = sorted(p[0] for p in entry.get("cut_points", []) if len(p) == 2 and p[1] == "camera")
    edges = sorted({0.0, float(entry["duration"]), *cams})
    studio = [(a, b) for a, b, k in entry.get("layout", []) if k == "studio"]
    out = []
    for a, b in zip(edges, edges[1:]):
        for sa, sb in studio:  # a shot can cross a layout change: keep only its studio part
            lo, hi = max(a, sa) + EDGE_S, min(b, sb) - EDGE_S
            if hi - lo >= MIN_RUN_S:
                out.append((lo, hi))
    return out


class Faces:
    """MediaPipe Face Landmarker, loaded once."""

    def __init__(self, model: Path = MODEL):
        from mediapipe.tasks import python as mpt
        from mediapipe.tasks.python import vision
        opts = vision.FaceLandmarkerOptions(
            base_options=mpt.BaseOptions(model_asset_path=str(model)), output_face_blendshapes=True,
            num_faces=6, min_face_detection_confidence=0.4, running_mode=vision.RunningMode.IMAGE)
        self.lm = vision.FaceLandmarker.create_from_options(opts)

    def __call__(self, rgb: np.ndarray) -> list[dict]:
        import mediapipe as mp
        r = self.lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
        out = []
        for k, lms in enumerate(r.face_landmarks):
            xs, ys = [p.x for p in lms], [p.y for p in lms]
            h = max(ys) - min(ys)
            jaw = next((c.score for c in r.face_blendshapes[k] if c.category_name == "jawOpen"), 0.0) if r.face_blendshapes else 0.0
            out.append({"cx": float(np.mean(xs)), "cy": float(np.mean(ys)),
                        "gap": float(abs(lms[14].y - lms[13].y) / h) if h else 0.0, "jaw": float(jaw)})
        return out


def frames(path, a: float, b: float, fps: float = FPS, w: int = W, h: int = H):
    """RGB frames of [a, b) at ``fps``, streamed from one ffmpeg."""
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(path),
           "-vf", f"fps={fps},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                            **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
    size = w * h * 3
    try:
        while (buf := proc.stdout.read(size)) and len(buf) == size:
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        proc.stdout.close()
        proc.wait()


def tracks(rows: list[list[dict]]) -> list[list[dict]]:
    """Faces linked frame to frame by centre (a face may skip one frame)."""
    ts: list[list[tuple[int, dict]]] = []
    for i, row in enumerate(rows):
        for f in row:
            near = [t for t in ts if i - 2 <= t[-1][0] < i]
            best = min(near, key=lambda t: abs(t[-1][1]["cx"] - f["cx"]) + abs(t[-1][1]["cy"] - f["cy"]), default=None)
            if best and abs(best[-1][1]["cx"] - f["cx"]) + abs(best[-1][1]["cy"] - f["cy"]) < LINK:
                best.append((i, f))
            else:
                ts.append([(i, f)])
    return [[f for _, f in t] for t in ts if len(t) >= MIN_TRACK]


def talks(track: list[dict]) -> bool:
    return (float(np.std([f["gap"] for f in track])) >= GAP_SD
            or float(np.std([f["jaw"] for f in track])) >= JAW_SD)


def window_kind(rows: list[list[dict]], small_faces) -> str:
    """``rows``: faces per frame of one window. ``small_faces()``: faces in the native quarters."""
    ts = tracks(rows)
    if any(talks(t) for t in ts):
        return "talking"
    if ts:
        return "listening"
    return "wide" if small_faces() else "no_face"


_dims_cache: dict[str, tuple[int, int]] = {}


def _video_dims(path) -> tuple[int, int]:
    key = str(path)
    if key not in _dims_cache:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height", "-of", "csv=p=0", key],
            capture_output=True, text=True,
            **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}),
        )
        fw, fh = (int(x) for x in probe.stdout.strip().split(",")[:2])
        _dims_cache[key] = (fw, fh)
    return _dims_cache[key]


def quarters(path, t: float, faces: Faces) -> int:
    """Faces in the four overlapping quarters of the native frame at ``t`` (people too small at 960x540)."""
    fw, fh = _video_dims(path)
    frame = next(frames(path, t, t + 1, 1, fw, fh), None)
    if frame is None:
        return 0
    qh, qw = fh * 6 // 10, fw * 6 // 10
    return sum(len(faces(frame[y:y + qh, x:x + qw])) for y in (0, fh - qh) for x in (0, fw - qw))


def runs(windows: list[tuple[float, float, str]]) -> list[list]:
    """Consecutive windows of one non-talking kind, merged, at least MIN_RUN_S."""
    out: list[list] = []
    for a, b, k in windows:
        if k == "talking":
            continue
        if out and out[-1][2] == k and abs(out[-1][1] - a) < 1e-6:
            out[-1][1] = b
        else:
            out.append([a, b, k])
    return [[round(a, 2), round(b, 2), k] for a, b, k in out if b - a >= MIN_RUN_S]


def shot_windows(path, a: float, b: float, faces: Faces) -> list[tuple[float, float, str]]:
    rows = [faces(fr) for fr in frames(path, a, b)]
    per = int(WINDOW_S * FPS)
    out = []
    for i in range(0, len(rows), per):
        chunk = rows[i:i + per]
        if len(chunk) < MIN_TRACK:
            break
        wa = a + i / FPS
        out.append((wa, wa + len(chunk) / FPS,
                    window_kind(chunk, lambda: quarters(path, wa + len(chunk) / FPS / 2, faces))))
    return out


_WORKER_FACES: Faces | None = None


def _init_worker(model: Path) -> None:
    global _WORKER_FACES
    _WORKER_FACES = Faces(model)


def _scan_shot(task: tuple[str, float, float]) -> list[list]:
    path, a, b = task
    assert _WORKER_FACES is not None
    return runs(shot_windows(path, a, b, _WORKER_FACES))


def find(path, shots: list[tuple[float, float]], faces: Faces | None = None,
         *, model: Path = MODEL, workers: int = 1) -> list[list]:
    if faces is None and workers > 1 and len(shots) > 1:
        with ProcessPoolExecutor(max_workers=min(workers, len(shots)),
                                 initializer=_init_worker, initargs=(model,)) as pool:
            found = []
            for part in pool.map(_scan_shot, [(str(path), a, b) for a, b in shots]):
                found += part
            return found
    active = faces or Faces(model)
    found = []
    for a, b in shots:
        found += runs(shot_windows(path, a, b, active))
    return found


def footage_paths(folder: Path) -> dict[str, Path]:
    return {p.name.lower(): p for p in folder.rglob("*.mp4")}


def completed(day: str, name: str, entry: dict, path: Path, out: Path) -> dict:
    """The store entry with its cut points (a new day: ``hks_cutpoints`` has not written them yet,
    so they are detected and stored) and its duration."""
    if "cut_points" not in entry:
        from cutdeck.hks_cutpoints import detect_file
        entry["cut_points"] = detect_file(path).section()
        hks_episode.update(day, name, "cut_points", entry["cut_points"], out)
    if "duration" not in entry:
        from cutdeck.hks_gold import _duration
        entry["duration"] = _duration(path)
    return entry


def run_day(folder: Path, model: Path = MODEL, out: Path = hks_episode.OUT,
            workers: int | None = None) -> dict:
    day = folder.name[:8]
    ep = hks_episode.load(day, out)
    paths = footage_paths(folder)
    workers = min(6, os.cpu_count() or 1) if workers is None else workers
    faces = Faces(model) if workers <= 1 else None
    result = {}
    for name, entry in ep["files"].items():
        path = paths.get(name.lower())
        if path is None or "layout" not in entry:
            continue
        result[name] = find(path, studio_shots(completed(day, name, entry, path, out)),
                            faces, model=model, workers=workers)
        hks_episode.update(day, name, "still_people", result[name], out)
    return result


def sheet(folder: Path, found: dict, dest: Path) -> None:
    """Three frames per candidate (0.3 s in, middle, 0.3 s before the end) for the eye check."""
    from PIL import Image, ImageDraw
    paths = footage_paths(folder)
    rows = []
    for name, rs in found.items():
        for a, b, k in rs:
            row = Image.new("RGB", (3 * 320, 180))
            for j, t in enumerate((a + 0.3, (a + b) / 2, b - 0.3)):
                fr = next(frames(paths[name.lower()], t, t + 1, 1, 320, 180), None)
                if fr is not None:
                    row.paste(Image.fromarray(fr), (j * 320, 0))
            d = ImageDraw.Draw(row)
            d.rectangle([0, 0, 260, 12], fill="black")
            d.text((2, 0), f"{len(rows)} {a:.2f}-{b:.2f} {k}", fill="yellow")
            rows.append(row)
    if not rows:
        return
    cols = 2
    img = Image.new("RGB", (cols * 960, -(-len(rows) // cols) * 180))
    for i, r in enumerate(rows):
        img.paste(r, ((i % cols) * 960, (i // cols) * 180))
    img.save(dest, quality=80)


def check_day(folder: Path, model: Path, faces: Faces | None = None, out: Path = hks_episode.OUT) -> dict:
    """The user's studio covers in the YT body: the share inside a candidate run. Only the shots that
    hold a cover are scanned (the store's ``still_people`` is not needed)."""
    from cutdeck.hks_gold import body, read_day
    gold = read_day(folder)
    ep = hks_episode.load(folder.name[:8], out)
    paths = footage_paths(folder)
    faces = faces or Faces(model)
    keeps, _ = body(gold.yt)
    first = keeps[0].tl_start if keeps else 0.0
    hits = {k: 0 for k in KINDS}
    total = 0
    for c in gold.yt.covers:
        entry = next((v for k, v in ep["files"].items() if k.lower() == c.media.lower()), None)
        if c.tl_start < first or entry is None or c.media.lower() not in paths:
            continue
        mid = (c.source_in + c.source_out) / 2
        entry = completed(folder.name[:8], next(k for k in ep["files"] if k.lower() == c.media.lower()),
                          entry, paths[c.media.lower()], out)
        shot = next(((a, b) for a, b in studio_shots(entry) if a <= mid < b), None)
        if shot is None:
            continue  # not studio, or a shot under MIN_RUN_S: the finder does not look there
        total += 1
        kind = next((k for a, b, k in find(paths[c.media.lower()], [shot], faces) if a - 0.5 <= mid < b + 0.5), None)
        if kind:
            hits[kind] += 1
    return {"day": folder.name[:8], "covers": total, "found": sum(hits.values()), **hits}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("folder", nargs="?", type=Path)
    p.add_argument("--all", type=Path)
    p.add_argument("--check", action="store_true")
    p.add_argument("--holdout", action="store_true")
    p.add_argument("--sheet", type=Path)
    p.add_argument("--model", type=Path, default=MODEL)
    p.add_argument("--store", type=Path, default=hks_episode.OUT)
    args = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.check:
        from cutdeck.hks_gold import day_folders
        tuning, holdout = day_folders(args.all)
        faces = Faces(args.model)
        for group, folders in ((("holdout", holdout),) if args.holdout else (("tuning", tuning),)):
            for folder in folders:
                print(group, json.dumps(check_day(folder, args.model, faces, args.store)), flush=True)
        return 0
    found = run_day(args.folder, args.model, args.store)
    for name, rs in found.items():
        secs = {k: round(sum(b - a for a, b, kk in rs if kk == k), 1) for k in KINDS}
        print(json.dumps({"file": name, "runs": len(rs), "seconds": secs}, ensure_ascii=False))
    if args.sheet:
        sheet(args.folder, found, args.sheet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
