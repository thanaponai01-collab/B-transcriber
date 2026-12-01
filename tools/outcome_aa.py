"""outcome_aa.py: round 1 Q1, the outcome's A/A on HKS days (projects/hks/gates/prereg/round-01.json).

"Does the outcome read 0 when nothing changed?" For each HKS day with a final (picked as
``ruler_audit outcomes`` picks it), every snapshotted save of that day (tools/harvest.py) whose
final sequence has the same cut as the final (``hks_gate_store.cut_hash``: every clip's place,
source range, label and enable state, independent of the outcome code) is scored against the final
over the final's body range. Pass: exactly 0.0 on every such save. Saves with a different cut are
listed too, with their distance, so the edit history is visible.

    PYTHONIOENCODING=utf-8 python tools/outcome_aa.py --root F:\\Me\\Works [--out aa.json]
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.harvest import MAIN  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    from cutdeck.edit_distance import body_of, distance
    from cutdeck.hks_gate_store import cut_hash
    from cutdeck.prproj_reader import read_project
    from cutdeck.hks_gates_backtest import day_folder, day_project
    from tools.harvest import file_sha
    from tools.ruler_audit import user_finals

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--store", type=Path, default=MAIN / "output/harvest")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    report = {}
    for day, (fid, fseq, fbf, fend) in sorted(user_finals(a.root).items()):
        name, final_cut = fseq["name"], cut_hash(fseq)
        final = body_of(fseq, fbf, fend)
        folder = next(p for p in a.store.iterdir() if p.name.startswith(day) and "โหน" in p.name)
        own = f".{file_sha(day_project(day_folder(a.root, day), day))[:16]}.prproj"  # the final's file itself
        rows = []
        for snap in sorted(folder.rglob("*.prproj"), key=lambda p: p.stat().st_mtime):
            if snap.name.endswith(own):
                continue
            try:
                project = read_project(str(snap))
            except ET.ParseError:  # Premiere left the save half-written
                rows.append({"save": snap.name, "same_cut": None, "per_min": None})
                continue
            seqs = [s for s in project["sequences"]
                    if s["name"] == name and any(t["clips"] for t in s["audio_tracks"])]
            if len(seqs) != 1:
                continue
            same = cut_hash(seqs[0]) == final_cut
            rows.append({"save": snap.name, "same_cut": same,
                         "per_min": distance(body_of(seqs[0], fbf, fend), final).per_min})
        aa = [r["per_min"] for r in rows if r["same_cut"]]
        report[day] = {"final": fid, "aa_saves": len(aa), "aa_max": max(aa, default=None), "saves": rows}
        print(f"{day} {name}: {len(aa)} saves with the final's cut, max {max(aa, default='-')}; "
              f"{sum(r['same_cut'] is False for r in rows)} other saves, "
              f"{sum(r['same_cut'] is None for r in rows)} unreadable", flush=True)
    measured = [d for d in report.values() if d["aa_saves"]]
    passed = all(d["aa_max"] == 0.0 for d in measured)
    print(f"Q1: {'PASS' if passed else 'FAIL'}: {len(measured)} days measured, "
          f"{sum(d['aa_saves'] for d in measured)} saves")
    if a.out:
        a.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
