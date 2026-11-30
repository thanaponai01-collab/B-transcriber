"""harvest.py: keep every HKS day's Premiere saves and score each agent build against the user's final.

Issue #256, steps 1 and 2. For every HKS day folder under ``--root``:

1. **snapshot**: every .prproj in ``4. PROJECTS/1. PREMIERE PRO`` and its Auto-Save folder is copied
   to ``--store`` under its content hash, so a pristine build outlives Auto-Save rotation and an
   unmounted drive. Content already stored is not copied again.
2. **score**: each listed agent build (``hks_gates_backtest.DRAFTS`` + ``ruler_audit.EXTRA_DRAFTS``)
   against that day's final, the final picked as ``ruler_audit outcomes`` picks it. The build is read
   from its snapshot. One ``outcome`` row per (build save, final save, scoring code); a pair already
   scored is skipped.

A second run with no new saves changes nothing. Builds stay a hand-kept list: a sequence named
"agent" is not always a build (the user cut 20261125's final inside "1 YOUTUBE agent v1"), so a day
with a final and no listed build is reported, not guessed. The scoring loop repeats
``ruler_audit.outcomes`` because that file is frozen by round 1's preregistration.

    PYTHONIOENCODING=utf-8 python tools/harvest.py --root F:\\Me\\Works
    PYTHONIOENCODING=utf-8 python tools/harvest.py --list
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from dataclasses import asdict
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


def hks_days(root: Path) -> list[Path]:
    return sorted(p for p in root.iterdir() if p.is_dir() and p.name[:8].isdigit() and "โหน" in p.name)


def snapshot(root: Path, out: Path) -> tuple[dict[Path, tuple[str, Path]], int]:
    """live save -> (sha256, stored copy) for every save of every HKS day, and how many were new."""
    saves, new = {}, 0
    for folder in hks_days(root):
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, help="the folder of day folders, e.g. F:\\Me\\Works")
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
    saves, new = snapshot(a.root, a.store)
    print(f"snapshot: {len(saves)} saves, {new} new, in {a.store}")
    added, known = score(a.root, saves, conn)
    print(f"outcome: {added} scored, {known} already scored")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
