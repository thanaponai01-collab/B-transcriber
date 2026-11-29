"""The standing Premiere verify fixture: one project every live probe copies fresh, so runs compare.

    python tools/premiere/fixture.py build --out <abs path under output/verify-cutdeck/fixture/>.prproj
    python tools/premiere/fixture.py check <saved .prproj>

`build` drives live Premiere through the helper (the path `cdv.py premiere()` takes), with only
commands that have a LIVE row in docs/PREMIERE_FACTS.md "Route proof per command". It leaves
the new project open and active. `check` is offline: it reads the saved file with
`cutdeck.prproj_reader` and compares it to docs/research/premiere-fixture-manifest.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import time
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from cutdeck.helper_protocol import ask  # noqa: E402
from cutdeck.prproj_reader import read_project  # noqa: E402

FIXTURE_DIR = REPO / "output" / "verify-cutdeck" / "fixture"
MANIFEST = REPO / "docs" / "research" / "premiere-fixture-manifest.json"
# Under half a frame at the preset's 30 fps.
DURATION_TOLERANCE_S = 1 / 60


def fail(message: str) -> None:
    print(f"FAIL  {message}", file=sys.stderr)
    raise SystemExit(1)


def premiere(command: str, args: dict | None = None):
    for attempt in range(5):  # the panel's own hks_status poll can hold it for a moment (live 2026-11-29)
        try:
            return ask({"type": "premiere", "command": command, "args": args or {}})["result"]
        except ValueError as exc:
            if "busy" not in str(exc) or attempt == 4:
                raise
            time.sleep(1)


def same_path(a: str, b: str) -> bool:
    """Equal paths; Premiere reports the active project with the long-path prefix (backslash backslash ? backslash, live 2026-11-29)."""
    def norm(p: str) -> str:
        return os.path.normcase(os.path.normpath(os.path.abspath(p.removeprefix("\\\\?\\"))))
    return norm(a) == norm(b)


def require_active(out: Path) -> None:
    """Every command acts on the active project: stop unless it is the fixture."""
    active = premiere("list_project", {"depth": 1})["path"]
    if not same_path(active or "", str(out)):
        fail(f"the active project is {active!r}, not {out}; stopping before touching it")


def ready_media(media: list[dict]) -> list[Path]:
    """Make each test clip with its recorded ffmpeg command if missing, and check its sha256."""
    paths = []
    for m in media:
        path = REPO / m["path"]
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", *m["ffmpeg"], str(path)], check=True)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        if sha != m["sha256"]:
            fail(f"{path} has sha256 {sha}, the manifest {m['sha256']} (made with ffmpeg {m['ffmpeg_version']})")
        paths.append(path)
    return paths


def build(out: Path) -> None:
    out = out.resolve()
    if out.suffix.lower() != ".prproj" or not out.is_relative_to(FIXTURE_DIR.resolve()):
        fail(f"--out must be a .prproj under {FIXTURE_DIR}")
    out.parent.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    preset = str(Path(manifest["preset"]))  # Windows form: the forward-slash path was "Preset file is invalid" (live 2026-11-29)
    clip1, clip2 = (str(p) for p in ready_media(manifest["media"]))

    # create_project: FACTS "Project.createProject" row, the new project becomes active.
    # A build that stopped after these steps resumes on its still-active project.
    resumed = out.exists() and same_path(premiere("list_project").get("path") or "", str(out))
    if not resumed:
        premiere("create_project", {"path": str(out)})
    require_active(out)  # list_project: FACTS route-proof row, run 20261121-233204-close-gaps
    if not resumed or not premiere("list_project").get("items"):
        premiere("import_files", {"paths": [clip1, clip2]})  # FACTS route-proof row, call 6bf5b3c7

    def new_sequence(name: str) -> bool:
        """Create and open a sequence; False when it already holds clips (a resumed build: skip it)."""
        # create_sequence + open_sequence, as cdv.py cmd_scratch does (FACTS route-proof rows).
        if not any(s["name"] == name for s in premiere("list_project")["sequences"]):
            premiere("create_sequence", {"name": name, "preset_path": preset})
        premiere("open_sequence", {"sequence": name})
        return not any(t["clips"] for t in premiere("read_timeline", {"sequence": name})["tracks"])

    def place(sequence: str, v: int, a: int, **source) -> None:
        # place_media: FACTS route-proof row, run 20261122-013033-timeline-listen-final.
        # Tracks are filled in ascending order, so an index is never past the track count.
        premiere("place_media", {"sequence": sequence, "at_ticks": "0", "v": v, "a": a, **source})

    if new_sequence("fixture simple"):
        place("fixture simple", 0, 0, media=clip1)

    layered = "fixture layered"
    if new_sequence(layered):
        place(layered, 0, 0, media=clip1)
        place(layered, 1, 1, media=clip2)
        # place_text: template and text key as run 20261121-230511-mogrttext 16-place_text-ppro. Its `a`
        # there named an empty existing audio track; A3 is one here (every 9x16 sequence in
        # output/debloat/live-212-216/scratch/verify-scratch.prproj has 4 or more audio tracks).
        premiere("place_text", {"sequence": layered, "template": manifest["text_template"],
                                "texts": {"TextLayer": manifest["text"]}, "at_ticks": "0", "v": 2, "a": 2})
        place(layered, 3, 3, media=clip1)
        # add_effect + set_param: as run 20261122-000256-maintain-timeline 86 and 88 (Tint, Amount to Tint).
        # Clip ids are V<track>@<start ticks> (uxp/cutdeck/timeline/control.js clipId).
        premiere("add_effect", {"sequence": layered, "clips": ["V4@0"], "effect": "AE.ADBE Tint"})
        premiere("set_param", {"sequence": layered, "clip": "V4@0", "component": "AE.ADBE Tint", "param": 2, "value": 50})

    # A sequence nested by place_media `nest`: FACTS "a sequence's project item (nesting)" row.
    if new_sequence("fixture nest"):
        place("fixture nest", 0, 0, nest="fixture simple")

    require_active(out)
    saved = premiere("save_project")  # FACTS route-proof row, run 20261123-223331-issue130-cross-seq-paste
    print(f"PASS  fixture saved: {saved}")
    for part in manifest["not_built"]:
        print(f"INFO  not built: {part['part']}: {part['reason']}")


def _clip(clip: dict) -> dict:
    """A saved clip in the manifest's terms."""
    media = clip.get("media_path")
    texts = [e["text"].get("text") for e in clip["effects"] if e.get("text")]
    return {
        "source": clip.get("nested_sequence") or (Path(media.replace("\\", "/")).name if media else None),
        "duration": clip["end"] - clip["start"],
        "effects": [e["match_name"] for e in clip["effects"]],
        "text": texts[0] if texts else None,
    }


def _tracks(sequence: dict) -> dict[str, list[dict]]:
    """Tracks that hold clips, keyed V1, A1, ...: the preset's empty tracks are not compared."""
    out = {}
    for kind, letter in (("video_tracks", "V"), ("audio_tracks", "A")):
        for track in sequence[kind]:
            if track["clips"]:
                out[f"{letter}{track['index'] + 1}"] = [_clip(c) for c in track["clips"]]
    return out


def differences(project: dict, expected: dict) -> list[str]:
    """What the saved project lacks or has beyond `expected` (the manifest's `sequences`). A clip
    is compared on the fields its manifest entry names; effects must be present, not the whole
    chain (Premiere saves an untouched Motion on some clips only, verify-scratch.prproj)."""
    names = [s["name"] for s in project["sequences"]]
    diffs = [f"sequence {n!r} is not in the manifest" for n in sorted(set(names) - set(expected))]
    for name, want_tracks in expected.items():
        found = [s for s in project["sequences"] if s["name"] == name]
        if len(found) != 1:
            diffs.append(f"sequence {name!r}: found {len(found)}, want 1")
            continue
        have_tracks = _tracks(found[0])
        for track in sorted(set(have_tracks) | set(want_tracks)):
            have, want = have_tracks.get(track, []), want_tracks.get(track, [])
            if len(have) != len(want):
                diffs.append(f"{name} {track}: {len(have)} clip(s), want {len(want)}")
                continue
            for i, (h, w) in enumerate(zip(have, want)):
                where = f"{name} {track} clip {i + 1}"
                if "source" in w and h["source"] != w["source"]:
                    diffs.append(f"{where}: source {h['source']!r}, want {w['source']!r}")
                if "duration" in w and abs(h["duration"] - w["duration"]) > DURATION_TOLERANCE_S:
                    diffs.append(f"{where}: {h['duration']:.3f} s, want {w['duration']} s")
                missing = [e for e in w.get("effects", []) if e not in h["effects"]]
                if missing:
                    diffs.append(f"{where}: effects {h['effects']} lack {missing}")
                if "text" in w and h["text"] != w["text"]:
                    diffs.append(f"{where}: text {h['text']!r}, want {w['text']!r}")
    return diffs


def check(path: Path) -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    diffs = differences(read_project(path), manifest["sequences"])
    sys.stdout.reconfigure(encoding="utf-8")
    for d in diffs:
        print(f"DIFF  {d}")
    print(f"{'FAIL' if diffs else 'PASS'}  {path} against {MANIFEST.name}: {len(diffs)} difference(s)")
    raise SystemExit(1 if diffs else 0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="step", required=True)
    p = sub.add_parser("build")
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(fn=lambda a: build(a.out))
    p = sub.add_parser("check")
    p.add_argument("prproj", type=Path)
    p.set_defaults(fn=lambda a: check(a.prproj))
    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
