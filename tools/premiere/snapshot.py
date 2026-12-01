"""One state snapshot and one diff, the same code for every Premiere command.

A snapshot is what Premiere itself reports and writes:
- `timeline`: premiere_read_timeline with every parameter, per sequence
- `project`: premiere_list_project (sequence names and project items)
- `prproj`: a save of the open fixture copy, copied aside and read by cutdeck.prproj_reader
- `frames`: frames premiere_export_frame renders at fixed times
- `menu`: the menu items Premiere shows checked (View > Display Mode and other view state the save
  does not hold), less the lists named after sequences and projects

`diff(before, after)` is empty when nothing changed. A command's effect is diff(before, after);
its Undo check is diff(before, after_undo) == empty. Offline, `effect()` turns a kept pair of
saves back into the diff the golden recorded. Not built yet: the History panel's last entry
(cutdeck/ocr.py is not in this checkout).
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from cutdeck import prproj_reader, save_diff

# Fields that change on every save without any edit (measured noise goes here, nothing else).
NOISE: tuple[str, ...] = ("path", "guid", "timings", "media", "media_path")  # timings: read latency (measured 2026-11-29); media paths: where the checkout sits
# View state (a setup's or a drive's) that Undo does not restore: ignored by the replay's diffs.
VIEW: tuple[str, ...] = ("active", "playhead_ticks", "selected")
TOP_MENUS = ("File", "Edit", "Clip", "Sequence", "Markers", "Graphics and Titles", "View", "Window")  # list_menu returns at most 400
NAMED_LISTS = re.compile(r"^Window > (Timelines|Program Monitor|Source Monitor|Reference Monitor|Audio Track Mixer|Projects) > ")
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
            png = Path(premiere("export_frame", {"sequence": seq, "ticks": t, "format": "png"})["path"])
            try:
                frames[f"{seq}@{t}"] = str(shutil.copyfile(png, frames_out / f"{tag}-{len(frames)}.png"))
            finally:
                png.unlink(missing_ok=True)
    snap = {"timeline": {s: premiere("read_timeline", {"sequence": s, "effects": "params"}) for s in sequences},
            "project": _strip(project, NOISE), "prproj": str(prproj), "frames": frames, "menu": checked(premiere)}
    (out / f"{tag}.json").write_text(json.dumps(snap, indent=1, ensure_ascii=False), encoding="utf-8")
    return snap


def checked(premiere) -> list[str]:
    """The checked menu paths (menu.items reads MF_CHECKED), the sequence and project name lists left out."""
    items = [it for top in TOP_MENUS for it in premiere("list_menu", {"query": f"{top} > "})["items"]
             if it["path"].startswith(f"{top} > ")]
    if items and "checked" not in items[0]:
        raise RuntimeError("the helper's list_menu has no check marks (it predates round 26): cdv.py launch --restart-helper")
    return sorted({it["path"] for it in items if it["checked"] and not NAMED_LISTS.match(it["path"])})


def menu_change(a: list[str], b: list[str]) -> list[str]:
    return [f"-{p}" for p in a if p not in b] + [f"+{p}" for p in b if p not in a]


def _project(project: dict, ignore: tuple[str, ...]) -> dict:
    """The project part with its items as a set: Undo of Remove Unused re-adds an item last (round 29)."""
    p = _strip(project, ignore)
    return {**p, "items": sorted(p.get("items", []), key=lambda i: json.dumps(i, sort_keys=True))}


def diff(before: dict, after: dict, ignore: tuple[str, ...] = ()) -> dict:
    """Everything that differs between two snapshots; every part empty means nothing changed.
    `ignore` drops more keys from the reads (VIEW, for a baseline check)."""
    frames = {k: round(frame_change(Path(v), Path(after["frames"][k])), 6)
              for k, v in before["frames"].items() if k in after["frames"]}
    return {
        "timeline": json_diff(_strip(before["timeline"], NOISE + ignore), _strip(after["timeline"], NOISE + ignore)),
        "project": json_diff(_project(before["project"], ignore), _project(after["project"], ignore)),
        "prproj": effect(Path(before["prproj"]), Path(after["prproj"])),
        "frames": {k: v for k, v in frames.items() if v},
        "menu": [] if "menu" in ignore else menu_change(before.get("menu", []), after.get("menu", [])),
    }


def is_empty(d: dict) -> bool:
    return not any(d.values())
