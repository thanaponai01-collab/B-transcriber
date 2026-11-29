"""One state snapshot and one diff, the same code for every Premiere command.

A snapshot is what Premiere itself reports and writes:
- `timeline`: premiere_read_timeline with every parameter, per sequence
- `project`: premiere_list_project (sequence names and project items)
- `prproj`: a save of the open fixture copy, copied aside and read by cutdeck.prproj_reader
- `frames`: frames premiere_export_frame renders at fixed times

`diff(before, after)` is empty when nothing changed. A command's effect is diff(before, after);
its Undo check is diff(before, after_undo) == empty. Offline, `effect()` turns a kept pair of
saves back into the diff the golden recorded. Not built yet: the History panel's last entry
(cutdeck/ocr.py is not in this checkout).
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from cutdeck import prproj_reader, save_diff

# Fields that change on every save without any edit (measured noise goes here, nothing else).
NOISE: tuple[str, ...] = ("path", "guid", "timings", "media", "media_path")  # timings: read latency (measured 2026-11-29); media paths: where the checkout sits
# View state a case's setup sets and Undo does not restore: ignored only when checking a baseline.
VIEW: tuple[str, ...] = ("active", "playhead_ticks", "selected")
FIXTURE_DIR = Path(__file__).resolve().parents[2] / "output" / "verify-cutdeck" / "fixture"


def _strip(value, noise: tuple[str, ...]):
    if isinstance(value, dict):
        return {k: _strip(v, noise) for k, v in value.items() if k not in noise}
    if isinstance(value, list):
        return [_strip(v, noise) for v in value]
    return value


def effect(before: Path, after: Path, noise: tuple[str, ...] = NOISE) -> list[dict]:
    """The canonical change list from one saved .prproj to another, in a stable order."""
    changes = save_diff.diff(_strip(prproj_reader.read_project(before), noise),
                             _strip(prproj_reader.read_project(after), noise))
    return sorted((_strip(c, noise) for c in changes), key=lambda c: json.dumps(c, sort_keys=True))


def json_diff(a, b, at: str = "") -> list[str]:
    """Every leaf that differs between two JSON values, as 'path: before -> after'."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [line for k in sorted(a.keys() | b.keys(), key=str)
                for line in json_diff(a.get(k), b.get(k), f"{at}.{k}")]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [line for i, (x, y) in enumerate(zip(a, b)) for line in json_diff(x, y, f"{at}[{i}]")]
    return [] if a == b else [f"{at or '.'}: {json.dumps(a, ensure_ascii=False)} -> {json.dumps(b, ensure_ascii=False)}"]


def frame_change(a: Path, b: Path) -> float:
    """Share of pixels that differ between two rendered frames (0.0 = identical)."""
    from PIL import Image, ImageChops
    ia, ib = Image.open(a).convert("RGBA"), Image.open(b).convert("RGBA")
    if ia.size != ib.size:
        return 1.0
    changed = sum(1 for px in ImageChops.difference(ia, ib).getdata() if any(px))
    return changed / (ia.size[0] * ia.size[1])


def guard_fixture(project_path: str) -> None:
    """Stop unless the active project is a fixture copy: call before every save and every close."""
    p = Path((project_path or "").removeprefix("\\\\?\\")).resolve()  # Premiere reports \?\E:\...
    if FIXTURE_DIR.resolve() not in p.parents or not p.name.startswith("copy-"):
        raise RuntimeError(f"active project {project_path!r} is not a fixture copy under {FIXTURE_DIR}")


def take(premiere, sequences: list[str], out: Path, tag: str, frame_ticks: tuple[str, ...] = ("0",),
         frames_out: Path | None = None) -> dict:
    """A live snapshot. `premiere(command, args)` is the helper call cdv.py uses. Frames go to
    `frames_out` (default `out`): a run folder, so kept pairs hold only saves and JSON."""
    out.mkdir(parents=True, exist_ok=True)
    frames_out = frames_out or out
    frames_out.mkdir(parents=True, exist_ok=True)
    project = premiere("list_project", {})
    guard_fixture(project.get("path"))
    saved = premiere("save_project", {})
    guard_fixture(saved.get("path"))  # the project actually saved, not only the one asked about
    prproj = out / f"{tag}.prproj"
    shutil.copyfile(saved["path"], prproj)
    frames = {}
    for seq in sequences:
        for t in frame_ticks:
            png = Path(premiere("export_frame", {"sequence": seq, "ticks": t})["path"])
            frames[f"{seq}@{t}"] = str(shutil.copyfile(png, frames_out / f"{tag}-{len(frames)}.png"))
    snap = {"timeline": {s: premiere("read_timeline", {"sequence": s, "effects": "params"}) for s in sequences},
            "project": _strip(project, NOISE), "prproj": str(prproj), "frames": frames}
    (out / f"{tag}.json").write_text(json.dumps(snap, indent=1, ensure_ascii=False), encoding="utf-8")
    return snap


def diff(before: dict, after: dict, ignore: tuple[str, ...] = ()) -> dict:
    """Everything that differs between two snapshots; every part empty means nothing changed.
    `ignore` drops more keys from the reads (VIEW, for a baseline check)."""
    frames = {k: round(frame_change(Path(v), Path(after["frames"][k])), 6)
              for k, v in before["frames"].items() if k in after["frames"]}
    return {
        "timeline": json_diff(_strip(before["timeline"], NOISE + ignore), _strip(after["timeline"], NOISE + ignore)),
        "project": json_diff(_strip(before["project"], ignore), _strip(after["project"], ignore)),
        "prproj": effect(Path(before["prproj"]), Path(after["prproj"])),
        "frames": {k: v for k, v in frames.items() if v},
    }


def is_empty(d: dict) -> bool:
    return not any(d.values())
