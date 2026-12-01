"""Survey 1RaceClub long-form hand finals for the word ruler (WORD_RULER.md round 10). Reads only.

python scripts/timeline_listen/survey_longform.py [--root E:/Me/2.Tasks] [--out output/word_ruler/r10/survey.json]

A project qualifies when its .prproj was last saved before 2026-11-22 (no CutDeck word cut can be in
it) and no sequence name holds "CutDeck" (no CutDeck rough cut). Its final is the sequence that keeps
the most time from one source file on audio track 1 (8 minutes or more, 20 pieces or more), parked
raw dropped. The footage must still be on disk.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).parent))

from pause_ruler import ordered_pieces  # noqa: E402
from word_ruler import parked  # noqa: E402

CUTOFF = time.mktime((2026, 11, 22, 0, 0, 0, 0, 0, -1))
FRAME_MS = 1000 / 30


def main() -> None:
    from cutdeck.prproj_reader import read_project
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path("E:/Me/2.Tasks"))
    ap.add_argument("--out", type=Path, default=Path("output/word_ruler/r10/survey.json"))
    args = ap.parse_args()
    rows = []
    for proj in sorted(args.root.glob("*/4. PROJECTS/1. PREMIERE PRO/*.prproj")):
        if proj.stat().st_mtime >= CUTOFF or "Auto-Save" in str(proj):
            continue
        try:
            project = read_project(proj)
        except Exception as e:  # noqa: BLE001 - a survey reports and moves on
            print("UNREADABLE", proj, e, flush=True)
            continue
        seqs = project["sequences"]
        if any("cutdeck" in (s.get("name") or "").lower() for s in seqs):
            continue
        best = None
        for s in seqs:
            if not s.get("audio_tracks"):
                continue
            stop = parked(s)
            media = {c.get("media_path") for c in s["audio_tracks"][0]["clips"] if c.get("media_path")}
            for m in media:
                pieces = [p for p in ordered_pieces(s, m, FRAME_MS) if p[2] < stop]
                kept = sum(p[1] - p[0] for p in pieces) / 60000
                if kept >= 8 and len(pieces) >= 20 and (best is None or kept > best["kept_min"]):
                    best = {"project": str(proj).replace("\\", "/"), "day": proj.parts[-4], "final": s.get("name"),
                            "final_guid": s["guid"], "media": m, "kept_min": round(kept, 1), "pieces": len(pieces),
                            "footage_on_disk": Path(m).is_file(),
                            "saved": time.strftime("%Y-%m-%d", time.localtime(proj.stat().st_mtime))}
        if best:
            rows.append(best)
            print(best["day"], best["final"], best["kept_min"], best["pieces"], best["footage_on_disk"], flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(rows), "projects;", sum(r["footage_on_disk"] for r in rows), "with footage on disk")


if __name__ == "__main__":
    main()
