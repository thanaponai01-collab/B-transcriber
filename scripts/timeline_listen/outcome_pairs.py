"""Outcome-day pairing table for the user to label (WORD_RULER.md round 10). Reads only.

python scripts/timeline_listen/outcome_pairs.py PROJECT.prproj [...] > table.md

Per project, every sequence with 20 or more footage audio pieces, and the other sequence nearest to
it by `cutdeck.edit_distance` (the candidate it was cut from), with the share of its piece edges
within a frame of that one's. Which is an agent build and which the user's final is NOT decided here:
the table is unconfirmed until the user labels it.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def main() -> None:
    from cutdeck.edit_distance import body_of, distance
    from cutdeck.prproj_reader import read_project
    sys.stdout.reconfigure(encoding="utf-8")
    print("| project | sequence | pieces | body min | nearest other (candidate parent) | edits/min from it | shared edges |")
    print("|---|---|---|---|---|---|---|")
    for path in sys.argv[1:]:
        try:
            project = read_project(path)
        except Exception as e:  # noqa: BLE001
            print(f"| {Path(path).parent.parent.parent.name} | unreadable: {e} | | | | | |")
            continue
        bodies = {}
        for s in project["sequences"]:
            try:
                b = body_of(s, 0.0)
            except Exception:  # noqa: BLE001
                continue
            if len(b.keeps) >= 20 and b.minutes > 0:
                bodies[(s["guid"], s.get("name"))] = b
        for (g, name), b in bodies.items():
            best = None
            for (g2, name2), b2 in bodies.items():
                if g2 == g:
                    continue
                d = distance(b2, b)
                if best is None or d.per_min < best[1].per_min:
                    best = (name2, d, b2)
            if best is None:
                continue
            edges = [x for k in b.keeps for x in (k.source_in, k.source_out)]
            other = [x for k in best[2].keeps for x in (k.source_in, k.source_out)]
            shared = sum(any(abs(e - f) <= 1 / 30 for f in other) for e in edges) / max(len(edges), 1)
            print(f"| {Path(path).parts[-4]} | {name} | {len(b.keeps)} | {b.minutes:.1f} | {best[0]} | "
                  f"{best[1].per_min} | {shared:.2f} |", flush=True)


if __name__ == "__main__":
    main()
