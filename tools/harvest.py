"""harvest.py: keep every day's Premiere saves, score HKS agent builds, and cut caption gold.

Issue #256. For every day folder (its name starts with 8 digits) under each ``--root``; a root that
is not there (an unmounted drive) is skipped:

1. **snapshot**: every .prproj in ``4. PROJECTS/1. PREMIERE PRO`` and its Auto-Save folder is copied
   to ``--store`` under its content hash, so a pristine build outlives Auto-Save rotation and an
   unmounted drive. Content already stored is not copied again.
2. **score**, HKS only (the one project with listed builds): each listed agent build
   (``hks_gates_backtest.DRAFTS`` + ``ruler_audit.EXTRA_DRAFTS``) against that day's final, the final
   picked as ``ruler_audit outcomes`` picks it. The build is read from its snapshot. One ``outcome``
   row per (build save, final save, scoring code); a pair already scored is skipped.
3. **gold**: the timeline captions of the day's final (its newest top-level .prproj, read from the
   snapshot) are mapped back to footage audio by ``cutdeck.caption_gold``. Each clip becomes
   ``<n>.wav`` (16 kHz mono, the exact source span) and ``<n>.json`` (harness gold tokens and meta)
   in ``<store>/gold/<folder>/<final sha[:16]>/``, beside ``manifest.json``. A final saved today is
   still being edited and waits. A new final replaces the folder's older gold once it is complete.

A second run with no new saves changes nothing. Builds stay a hand-kept list: a sequence named
"agent" is not always a build (the user cut 20261125's final inside "1 YOUTUBE agent v1"), so a day
with a final and no listed build is reported, not guessed. The scoring loop repeats
``ruler_audit.outcomes`` because that file is frozen by round 1's preregistration.

    PYTHONIOENCODING=utf-8 python tools/harvest.py --root G:\\Me\\Works --root E:\\Me\\2.Tasks
    PYTHONIOENCODING=utf-8 python tools/harvest.py --list

To run it nightly, register it once by hand (this script registers nothing):

    schtasks /Create /SC DAILY /ST 03:00 /TN harvest /TR "cmd /c cd /d E:\\Me\\5.Claude\\Transcriber_v2 && set PYTHONIOENCODING=utf-8&& python tools\\harvest.py --root G:\\Me\\Works --root E:\\Me\\2.Tasks >> output\\harvest.log 2>&1"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import asdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from transcribe.db import store  # noqa: E402

MAIN = Path(__file__).resolve().parent.parent
PROJECTS = Path("4. PROJECTS") / "1. PREMIERE PRO"
AUTO = "Adobe Premiere Pro Auto-Save"
# The code an outcome number depends on: a change to any of them scores every pair again.
SCORER = ("cutdeck/edit_distance.py", "cutdeck/prproj_reader.py", "cutdeck/hks_gold.py",
          "cutdeck/hks_gates_backtest.py", "tools/ruler_audit.py")


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def scorer_sha() -> str:
    from tools.ruler_audit import text_sha
    return hashlib.sha256("".join(text_sha(MAIN / f) for f in SCORER).encode()).hexdigest()


# (what is matched, text, project): the first row that matches a day folder names its project.
REGISTRY = (("root", "2.Tasks", "1raceclub"), ("name", "โหน", "hks"), ("name", "CFD", "cfd"),
            ("name", "MGI", "mgi"), ("name", "พุธทอล์ค", "puttalk"))


def project_of(folder: Path) -> str:
    return next((project for where, text, project in REGISTRY
                 if (folder.parent.name == text if where == "root" else text in folder.name)), "other")


def day_folders(roots: list[Path]) -> list[Path]:
    return sorted(p for root in roots for p in root.iterdir() if p.is_dir() and p.name[:8].isdigit())


def snapshot(folders: list[Path], out: Path) -> tuple[dict[Path, tuple[str, Path]], int]:
    """live save -> (sha256, stored copy) for every save of every day, and how many were new."""
    saves, new = {}, 0
    for folder in folders:
        base = folder / PROJECTS
        for src in sorted([*base.glob("*.prproj"), *(base / AUTO).glob("*.prproj")]):
            sha = file_sha(src)
            dst = out / folder.name / src.relative_to(base).parent / f"{src.stem}.{sha[:16]}.prproj"
            if not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                part = dst.with_suffix(".part")
                shutil.copy2(src, part)
                if file_sha(part) != sha:
                    part.unlink()
                    print(f"{src}: saved while being copied; the next run takes it")
                    continue
                part.replace(dst)
                new += 1
            saves[src.resolve()] = (sha, dst)
    return saves, new


def score(root: Path, saves: dict[Path, tuple[str, Path]], conn) -> tuple[int, int]:
    """Score every listed build against its day's final; (rows added, pairs already scored)."""
    from cutdeck.edit_distance import body_of, distance
    from cutdeck.hks_gates_backtest import DRAFTS, day_folder, day_project
    from cutdeck.hks_gold import output_cut
    from cutdeck.prproj_reader import read_project
    from tools.ruler_audit import EXTRA_DRAFTS, _seq, user_finals

    scorer = scorer_sha()
    finals = user_finals(root)
    drafts = DRAFTS + EXTRA_DRAFTS
    for day in sorted(set(finals) - {d[0] for d in drafts}):
        print(f"{day}: a final ({finals[day][0]}), no listed agent build")
    added = known = 0
    for d in drafts:
        day, name, build_from = d[0], d[1], d[2]
        if day not in finals:
            print(f"{day} {name}: no final picked for the day")
            continue
        folder = day_folder(root, day)
        build = folder / PROJECTS / d[3] if len(d) > 3 else day_project(folder, day)
        final = day_project(folder, day)
        if build.resolve() not in saves or final.resolve() not in saves:
            print(f"{day} {name}: save not snapshotted ({build.name})")
            continue
        build_sha, build_copy = saves[build.resolve()]
        final_sha = saves[final.resolve()][0]
        if file_sha(final) != final_sha:
            print(f"{day}: the final was saved during the run; the next run scores it")
            continue
        _, fseq, final_from, final_end = finals[day]
        key = {"build_sha256": build_sha, "build_sequence": name, "final_sha256": final_sha,
               "final_sequence": fseq["name"], "scorer_sha256": scorer}
        if store.has_outcome(conn, **key):
            known += 1
            continue
        dseq = _seq(read_project(str(build_copy)), name)
        footage = {p.name.lower() for p in (folder / "1. FOOTAGE").glob("*.mp4")}
        oc = output_cut(dseq, footage, name, [])  # its show end, so a pool after the show is not read
        dist = distance(body_of(dseq, build_from, oc.show_end if oc else None),
                        body_of(fseq, final_from, final_end))
        store.add_outcome(conn, project="hks", day=day, **key, **asdict(dist))
        added += 1
        print(f"{day} {name} -> {fseq['name']}: {dist.per_min} edits/min ({dist.edits} edits)", flush=True)
    return added, known


def _cut(media: str, source_in: float, source_out: float, wav: Path) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{source_in:.6f}", "-to", f"{source_out:.6f}",
                    "-i", media, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)],
                   check=True, capture_output=True)


def gold(folders: list[Path], saves: dict[Path, tuple[str, Path]], out: Path) -> Counter:
    """Write each day's caption gold; totals: folders written / already done, clips, cues, dropped."""
    from cutdeck.caption_gold import gold_clips
    today = date.today()
    totals: Counter = Counter()
    for folder in folders:
        tops = list((folder / PROJECTS).glob("*.prproj"))
        if not tops:
            continue
        final = max(tops, key=lambda p: p.stat().st_mtime)
        if date.fromtimestamp(final.stat().st_mtime) == today:
            print(f"{folder.name}: final {final.name} saved today, still being edited; the next run takes it")
            continue
        if final.resolve() not in saves:
            continue
        sha, copy = saves[final.resolve()]
        dest = out / "gold" / folder.name
        done = dest / sha[:16]
        if done.exists():
            totals["known"] += 1
            continue
        clips, dropped = gold_clips(copy, folder)
        if not clips and not dropped:
            continue
        part = dest / f"{sha[:16]}.part"
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir(parents=True)
        n = cues = 0
        for clip in clips:
            try:
                _cut(clip.media, clip.source_in, clip.source_out, part / f"{n}.wav")
            except (subprocess.CalledProcessError, OSError):
                dropped["cut_failed"] += len(clip.cues)
                continue
            meta = {"project": project_of(folder), "day": folder.name[:8], "final_sha256": sha,
                    "sequence": clip.sequence, "source": clip.source, "media": clip.media, "source_in": clip.source_in,
                    "source_out": clip.source_out, "cues_in_agent_srt": [c["in_agent_srt"] for c in clip.cues]}
            tokens = [{k: c[k] for k in ("text", "start_ms", "end_ms", "script")} for c in clip.cues]
            (part / f"{n}.json").write_text(json.dumps({"tokens": tokens, "meta": meta}, ensure_ascii=False, indent=1),
                                            encoding="utf-8")
            n += 1
            cues += len(clip.cues)
        (part / "manifest.json").write_text(json.dumps(
            {"project": project_of(folder), "folder": str(folder), "final": final.name, "final_sha256": sha,
             "clips": n, "cues": cues, "dropped": dict(dropped)}, ensure_ascii=False, indent=1), encoding="utf-8")
        part.rename(done)
        # Two roots can hold a folder of the same name (20261019 - gillette): replace only this folder's gold,
        # matched by root and folder name so a remounted drive letter still matches.
        for old in dest.iterdir():
            manifest = old / "manifest.json"
            owner = Path(json.loads(manifest.read_text(encoding="utf-8"))["folder"]) if manifest.is_file() else None
            if old != done and owner and owner.parts[-2:] == folder.parts[-2:]:
                shutil.rmtree(old)
        reasons = ", ".join(f"{k} {v}" for k, v in dropped.most_common())
        print(f"{folder.name}: {n} clips, {cues} cues ({sum(dropped.values())} dropped{': ' + reasons if reasons else ''})",
              flush=True)
        totals.update({"written": 1, "clips": n, "cues": cues, "dropped": sum(dropped.values())})
    return totals


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, action="append", help="a folder of day folders, e.g. G:\\Me\\Works; repeatable")
    ap.add_argument("--store", type=Path, default=MAIN / "output/harvest")
    ap.add_argument("--db", type=Path, default=MAIN / "transcriber.db")
    ap.add_argument("--list", action="store_true", help="print the outcome table and stop")
    a = ap.parse_args(argv)
    store.init_db(a.db)
    conn = store.connect(a.db)
    if a.list:
        for r in store.list_outcomes(conn):
            print(f"{r['project']} {r['day']} {r['build_sequence']} -> {r['final_sequence']}: "
                  f"{r['per_min']} edits/min  final {r['final_sha256'][:8]}  scorer {r['scorer_sha256'][:8]}")
        return 0
    if a.root is None:
        ap.error("--root is required unless --list")
    roots = []
    for root in a.root:
        if root.is_dir():
            roots.append(root)
        else:
            print(f"{root}: not found, skipped")
    folders = day_folders(roots)
    saves, new = snapshot(folders, a.store)
    print(f"snapshot: {len(saves)} saves, {new} new, in {a.store}")
    added = known = 0
    for root in roots:
        if any(f.parent == root and project_of(f) == "hks" for f in folders):
            root_added, root_known = score(root, saves, conn)
            added, known = added + root_added, known + root_known
    print(f"outcome: {added} scored, {known} already scored")
    t = gold(folders, saves, a.store)
    print(f"gold: {t['written']} folders written, {t['known']} already done, {t['clips']} clips, "
          f"{t['cues']} cues, {t['dropped']} dropped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
