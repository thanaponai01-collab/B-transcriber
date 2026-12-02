"""CTC re-timing of a scored source's words (WORD_RULER.md round 12). Reads the store copy, never writes it.

python scripts/timeline_listen/ctc_retime.py --family hks --split tune --model E:/.../models/wav2vec2-th-ctc.pt

Per source: the transcript job's words and cues, only the cues overlapping time within 5 s of kept
time, re-timed by the pipeline's own step (`word_align.align_words`, config `word_align`). Writes
`output/word_ruler/r12/ctc/<key>.json`: [[text, old_start, old_end, new_start, new_end], ...].
One model at a time: each source loads and unloads it.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

import word_ruler as wr  # noqa: E402

OUT = wr.OUT / "r12" / "ctc"


def main() -> None:
    import yaml
    from transcribe.db import store
    from transcribe.pipeline import word_align
    from transcribe.pipeline.ingest import load_audio
    from transcribe.words import words_for_job
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="hks")
    ap.add_argument("--split", default="tune")
    ap.add_argument("--model", required=True)
    ap.add_argument("--levels", type=Path, default=wr.MAIN / "output" / "timeline_transcripts" / "levels")
    args = ap.parse_args()
    cfg = {**(yaml.safe_load((ROOT / "transcribe" / "config.yaml").read_text(encoding="utf-8"))["word_align"]),
           "model": args.model}
    entries = [e for e in json.loads(wr.SET.read_text(encoding="utf-8"))["cuts"]
               if e["family"] == args.family and e["split"] == args.split]
    dbs = [p for p in (wr.OUT / "store-main.db", wr.OUT / "store-rsi-loop.db") if p.is_file()]
    projects: dict = {}
    OUT.mkdir(parents=True, exist_ok=True)
    for e in entries:
        out = OUT / f"{wr.judge_key(e)}.json"
        if out.is_file():
            print(e["source"], "cached", flush=True)
            continue
        prep, why = wr.prepare(e, dbs, args.levels, projects)
        if prep is None:
            print(e["source"], "SKIPPED", why, flush=True)
            continue
        conn = store.connect(prep["db"])
        try:
            words = words_for_job(conn, prep["job"])
            cues = [SimpleNamespace(start_ms=t.start_ms, end_ms=t.end_ms) for t in store.get_tokens(conn, prep["job"])]
        finally:
            conn.close()
        near = [(a - 5000, b + 5000) for a, b in prep["keep"]]
        cues = sorted((c for c in cues if any(c.start_ms < b and a < c.end_ms for a, b in near)), key=lambda c: c.start_ms)
        inside = lambda w: any(c.start_ms <= (w.start_ms + w.end_ms) / 2 <= c.end_ms for c in cues)  # noqa: E731
        mine = sorted((w for w in words if inside(w)), key=lambda w: (w.start_ms, w.end_ms))
        audio, sr = load_audio(e["media"])
        new = word_align.align_words([{"text": w.text, "start_ms": w.start_ms, "end_ms": w.end_ms} for w in mine],
                                     cues, audio, sr, "cuda", cfg)
        assert [n["text"] for n in new] == [w.text for w in mine], "CTC changed the words"
        rows = [[w.text, w.start_ms, w.end_ms, int(n["start_ms"]), int(n["end_ms"])] for w, n in zip(mine, new)]
        out.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        moved = sum(r[1] != r[3] for r in rows)
        print(e["source"], Path(e["media"]).name, "words", len(rows), "starts moved", moved, flush=True)
        del audio


if __name__ == "__main__":
    main()
