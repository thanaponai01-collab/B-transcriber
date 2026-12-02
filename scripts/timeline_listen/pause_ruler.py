"""Pause ruler: how many pause edits the user would still make after a Rough Cut preset (offline).

python scripts/timeline_listen/pause_ruler.py run [--presets aggressive,standard] [--db STORE ...] [--family F] [--split S]
python scripts/timeline_listen/pause_ruler.py self [--plant 10] [--db STORE ...]
python scripts/timeline_listen/pause_ruler.py compare A B --family 1raceclub --split heldout

The set is `pause_set.json`: the user's hand cuts of `edge_set.json`, each with the one finished
sequence pinned. The user's pieces of the source on audio track 1, in timeline order (for HKS only
those before the track's first gap of 30 s or more: the raw parked after the cut), are compared in
source time with Rough Cut's plan for the same span (cutdeck.rough_cut.analyze on a one-clip
sequence, speech protection on, from the stored transcript only). Only pause time is scored; see
PAUSE_RULER.md for the rules and the pass lines. `--db` may be given more than once: a source is read from the first store that has
its transcript, and a source no store has is skipped (this tool never transcribes). Plans are
cached in output/pause_ruler/plans by media, preset overlay, span and analysis code.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

from edge_ruler import TICKS_PER_S, frame_grid  # noqa: E402

HERE = Path(__file__).parent
SET = HERE / "pause_set.json"
OUT = ROOT / "output" / "pause_ruler"
T = TICKS_PER_S // 1000  # ticks per ms
WORD_OVERLAP_MS = 20  # a removed span "holds a word" when a word reaches this far into it
MARGIN_MS = 2000  # source analysed beyond the first and last piece
PARK_GAP_S = 30  # an A1 gap this long ends the cut: what follows is parked raw (prereg/pause-hks-01.json)
ANALYSIS_CODE = ("cutdeck/rough_cut.py", "cutdeck/rules.py", "cutdeck/sequence_mixdown.py", "cutdeck/contracts.py",
                 "cutdeck/audio_extract.py", "transcribe/pipeline/ingest.py", "transcribe/config.yaml")


# ---- spans: sorted lists of (start_ms, end_ms) ----

def union(spans):
    out = []
    for a, b in sorted(s for s in spans if s[1] > s[0]):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def intersect(xs, ys):
    out, i, j = [], 0, 0
    xs, ys = union(xs), union(ys)
    while i < len(xs) and j < len(ys):
        a, b = max(xs[i][0], ys[j][0]), min(xs[i][1], ys[j][1])
        if a < b:
            out.append((a, b))
        if xs[i][1] < ys[j][1]:
            i += 1
        else:
            j += 1
    return out


def minus(xs, ys):
    out, ys = [], union(ys)
    for a, b in union(xs):
        for c, d in ys:
            if d <= a or c >= b:
                continue
            if c > a:
                out.append((a, c))
            a = max(a, d)
        if a < b:
            out.append((a, b))
    return out


def total(spans):
    return sum(b - a for a, b in spans)


# ---- the user's side ----

def ordered_pieces(sequence: dict, media: str, frame_ms: float) -> list[tuple[float, float, float, float]]:
    """(src_in, src_out, tl_start, tl_end) in ms of `media`'s enabled clips on audio track 1, in timeline
    order; clips that continue each other (a razor cut that removed nothing) are one piece."""
    run = []
    clips = sorted((c for c in sequence["audio_tracks"][0]["clips"]
                    if not c["disabled"] and (c.get("media_path") or "") == media), key=lambda c: c["start"])
    for c in clips:
        i0, i1, t0, t1 = (c["source_in"] * 1000, c["source_out"] * 1000, c["start"] * 1000, c["end"] * 1000)
        if run and abs(run[-1][1] - i0) <= frame_ms / 2 and abs(run[-1][3] - t0) <= frame_ms / 2:
            run[-1] = (run[-1][0], i1, run[-1][2], t1)
        else:
            run.append((i0, i1, t0, t1))
    return run


def cut_end(sequence: dict) -> float:
    """Timeline start (s) of the first enabled A1 clip, of any media, after the first gap of PARK_GAP_S or
    more between clips; clips from there on are parked raw, not the cut. Infinity when no such gap.
    Applied to HKS only: 1raceclub cuts hold such gaps inside the cut (0706, 1117)."""
    clips = sorted((c for c in sequence["audio_tracks"][0]["clips"] if not c["disabled"]), key=lambda c: c["start"])
    return next((b["start"] for a, b in zip(clips, clips[1:]) if b["start"] - a["end"] >= PARK_GAP_S), float("inf"))


def scored(pieces, words, frame_ms: float) -> tuple[list, list, int]:
    """(scored time, the user's keep mask, scored removed pauses) in source ms; PAUSE_RULER.md's rules.

    Pieces joined by removed pauses form a chain, scored on its own: a stretch of source the user
    plays twice (a hook, then the body) would otherwise mark the body's removed pauses as kept.
    Chains are taken longest first; one whose source span overlaps a chain already taken is left out."""
    def holds_word(a, b):
        return any(w[0] < b - WORD_OVERLAP_MS and w[1] > a + WORD_OVERLAP_MS for w in words)

    pause_join = [False] * (len(pieces) + 1)  # pause_join[k]: the join before piece k is a removed pause
    for k in range(1, len(pieces)):
        (_, o0, _, t0), (i1, _, s1, _) = pieces[k - 1], pieces[k]
        pause_join[k] = abs(s1 - t0) <= frame_ms / 2 and i1 >= o0 - frame_ms / 2 and not holds_word(o0, i1)
    chains, start = [], 0
    for k in range(1, len(pieces) + 1):
        if k == len(pieces) or not pause_join[k]:
            chains.append(range(start, k))
            start = k
    taken, region, keep, removed = [], [], [], 0
    for chain in sorted(chains, key=lambda c: -sum(pieces[k][1] - pieces[k][0] for k in c)):
        hull = (pieces[chain[0]][0], pieces[chain[-1]][1])
        if any(hull[0] < b and a < hull[1] for a, b in taken):
            continue
        taken.append(hull)
        for k in chain:
            i0, i1 = pieces[k][0], pieces[k][1]
            keep.append((i0, i1))
            if k != chain[0]:
                region.append((pieces[k - 1][1], i0))
                removed += i0 - pieces[k - 1][1] > frame_ms
            inside = [w for w in words if i0 <= (w[0] + w[1]) / 2 <= i1]
            if not inside:
                continue
            a = i0 if k != chain[0] else min(w[0] for w in inside)
            b = i1 if k != chain[-1] else max(w[1] for w in inside)
            region.append((max(a, i0), min(b, i1)))
    return union(region), union(keep), removed


def disagreements(region, user_keep, plan_cuts, frame_ms: float) -> dict:
    over = intersect(intersect(region, user_keep), plan_cuts)  # plan cut what the user kept
    under = minus(minus(region, user_keep), plan_cuts)  # user cut what the plan kept
    runs = lambda spans: [s for s in spans if s[1] - s[0] > frame_ms]  # noqa: E731
    kept_min = total(intersect(region, user_keep)) / 60000
    o, u = runs(over), runs(under)
    return {"over": len(o), "under": len(u), "over_ms": round(total(o)), "under_ms": round(total(u)),
            "kept_min": round(kept_min, 3), "edits_per_min": round((len(o) + len(u)) / kept_min, 3) if kept_min else None}


def plant(region, user_keep, words, frame_ms: float, n: int, seed: int = 0):
    """The user's own cuts as a plan, with n extra cuts in kept wordless silence and n removed pauses
    kept: the plan P2 must score exactly n over and n under. None when the source has no room."""
    rng = random.Random(seed)
    size = 3 * frame_ms
    word_spans = union((w[0], w[1]) for w in words)
    quiet = [s for s in minus(intersect(region, user_keep), word_spans) if s[1] - s[0] >= size + 2 * frame_ms]
    gaps = [s for s in minus(region, user_keep) if s[1] - s[0] >= size]
    if len(quiet) < n or len(gaps) < n:
        return None
    cuts = minus([(min(a for a, _ in region) - 1, max(b for _, b in region) + 1)], user_keep)
    extra = [((a + b) / 2 - size / 2, (a + b) / 2 + size / 2) for a, b in rng.sample(quiet, n)]
    return union(minus(cuts, rng.sample(gaps, n)) + extra)


# ---- the plan's side ----

def source(entry: dict, dbs: list[Path], levels: Path):
    """(db, transcript job, words as (start_ms, end_ms), ticks per frame, window ms, duration ms) or None."""
    from cutdeck import timeline_transcript as tt
    from transcribe.db import store
    for db in dbs:
        got = tt.source_words(entry["media"], db, levels)
        if got is None:
            continue
        conn = store.connect(db)
        try:
            row = store.get_media_by_sha256(conn, tt.media_sha256(entry["media"], db))
        finally:
            conn.close()
        tpf, _ = frame_grid(row.fps_num, row.fps_den, row.is_vfr)
        return db, got[0], [(w.start_ms, w.end_ms) for w in got[1]], tpf, row.duration_ms
    return None


def plan_cuts(entry: dict, preset: str, db: Path, tpf: int, window: tuple[float, float], job: int) -> list:
    """Rough Cut's cuts for the source span `window`, in source ms, through the production path."""
    import yaml

    from cutdeck import rough_cut, sequence_model
    from cutdeck.commands.rough_cut import presets
    overlay = presets()[preset]["overlay"]
    code = hashlib.sha256(b"".join((ROOT / f).read_bytes() for f in ANALYSIS_CODE)).hexdigest()[:12]
    in_ticks = round(window[0] * T)
    frames = int((window[1] - window[0]) * T // tpf)
    raw = yaml.safe_load((ROOT / "transcribe/config.yaml").read_text(encoding="utf-8"))
    over = yaml.safe_load((ROOT / overlay).read_text(encoding="utf-8")) if overlay else {}
    key = hashlib.sha256(json.dumps([entry["media"], over, in_ticks, frames, tpf, code, job], sort_keys=True,
                                    ensure_ascii=False).encode()).hexdigest()[:20]
    cache = OUT / "plans" / f"{key}.json"
    if cache.is_file():
        return [tuple(c) for c in json.loads(cache.read_text(encoding="utf-8"))]
    rough_cut._deep_update(raw, over)
    seq = sequence_model.from_panel_json({"ticks_per_frame": str(tpf), "end_ticks": str(frames * tpf), "audio_tracks": [
        {"enabled": True, "clips": [{"path": entry["media"], "enabled": True, "start_ticks": "0",
                                     "in_ticks": str(in_ticks), "out_ticks": str(in_ticks + frames * tpf)}]}]})
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        _, cuts = rough_cut.analyze(seq, raw, asr=True, db=str(db))
    if "mapped the sources' own transcripts" not in log.getvalue():
        # analyze falls back to transcribing the window when mapping fails: never a ruler's plan
        raise SystemExit(f"{entry['media']}: speech protection did not come from the stored transcript:\n{log.getvalue()[-2000:]}")
    ms = [(window[0] + a * tpf / T, window[0] + b * tpf / T) for a, b in cuts]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(ms), encoding="utf-8")
    return ms


def prepare(entry: dict, dbs: list[Path], levels: Path, projects: dict):
    from cutdeck.prproj_reader import read_project
    got = source(entry, dbs, levels)
    if got is None:
        return None, "not transcribed in any --db"
    db, job, words, tpf, duration = got
    project = projects.get(entry["project"]) or projects.setdefault(entry["project"], read_project(entry["project"]))
    named = [s for s in project["sequences"] if s["guid"] == entry["guid"]]  # names repeat (copies)
    if len(named) != 1:
        return None, f"no sequence {entry['sequence']!r} with guid {entry['guid']}"
    frame_ms = tpf / T
    end_ms = cut_end(named[0]) * 1000 if entry["family"] == "hks" else float("inf")  # 1raceclub cuts hold 30 s gaps
    pieces = [p for p in ordered_pieces(named[0], entry["media"], frame_ms)  # the whole file is no choice (edge_ruler)
              if p[2] < end_ms and not (duration and p[0] <= frame_ms and p[1] >= duration - frame_ms)]
    if not pieces:
        return None, "no pieces of this source"
    region, keep, removed = scored(pieces, words, frame_ms)
    window = (max(0.0, min(p[0] for p in pieces) - MARGIN_MS),
              min(float(duration or 1e12), max(p[1] for p in pieces) + MARGIN_MS))
    return {"db": db, "job": job, "words": words, "tpf": tpf, "frame_ms": frame_ms, "region": region,
            "keep": keep, "removed_pauses": removed, "window": window, "pieces": len(pieces)}, None


def row(entry: dict, prep: dict, setting: str, cuts) -> dict:
    return {"source": entry["source"], "family": entry["family"], "split": entry["split"], "media": entry["media"],
            "sequence": entry["sequence"], "db": str(prep["db"]), "transcript_job": prep["job"], "setting": setting,
            "pieces": prep["pieces"], "removed_pauses": prep["removed_pauses"],
            "scored_min": round(total(prep["region"]) / 60000, 3),
            **disagreements(prep["region"], prep["keep"], cuts, prep["frame_ms"])}


# ---- comparing settings ----

def compare(rows: list[dict], a: str, b: str, iters: int = 2000, seed: int = 0) -> dict:
    """Paired change in pause edits per minute (b minus a), bootstrap over recording days."""
    by_day: dict[str, list] = {}
    for x in rows:
        if x["setting"] in (a, b):
            d = by_day.setdefault(x["source"], [0, 0, 0.0])
            d[0 if x["setting"] == a else 1] += x["over"] + x["under"]
            d[2] += x["kept_min"] / 2
    days = sorted(by_day)
    stat = lambda pick: (sum(d[1] for d in pick) - sum(d[0] for d in pick)) / (sum(d[2] for d in pick) or 1)  # noqa: E731
    rng = random.Random(seed)
    boots = sorted(stat([by_day[rng.choice(days)] for _ in days]) for _ in range(iters if days else 0))
    rate = lambda i: sum(d[i] for d in by_day.values()) / (sum(d[2] for d in by_day.values()) or 1)  # noqa: E731
    return {"a": a, "b": b, "days": len(days), "a_per_min": round(rate(0), 3), "b_per_min": round(rate(1), 3),
            "delta": round(stat(list(by_day.values())), 3),
            "ci95": [round(boots[int(0.025 * len(boots))], 3), round(boots[int(0.975 * len(boots)) - 1], 3)] if boots else None,
            "per_day": {k: [v[0], v[1], round(v[2], 2)] for k, v in by_day.items()}}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "self"):
        p = sub.add_parser(name)
        p.add_argument("--db", type=Path, action="append",
                       help="store(s), first match wins (default: transcriber.db, then output/pause_ruler/store-rsi-loop.db)")
        p.add_argument("--levels", type=Path, default=ROOT / "output" / "timeline_transcripts" / "levels")
        p.add_argument("--family")
        p.add_argument("--split")
    sub.choices["run"].add_argument("--presets", default="aggressive,standard")
    sub.choices["run"].add_argument("--out", type=Path, default=OUT / "runs.json")
    sub.choices["self"].add_argument("--plant", type=int, default=10)
    c = sub.add_parser("compare")
    c.add_argument("a"); c.add_argument("b")
    c.add_argument("--family", required=True)
    c.add_argument("--split", default="heldout")
    c.add_argument("--runs", type=Path, default=OUT / "runs.json")
    args = ap.parse_args()
    if args.cmd == "compare":
        rows = [x for x in json.loads(args.runs.read_text(encoding="utf-8"))
                if x["family"] == args.family and x["split"] == args.split]
        print(json.dumps(compare(rows, args.a, args.b), indent=1))
        return
    entries = [e for e in json.loads(SET.read_text(encoding="utf-8"))["cuts"]
               if (not args.family or e["family"] == args.family) and (not args.split or e["split"] == args.split)]
    dbs = args.db or [p for p in (ROOT / "transcriber.db", OUT / "store-rsi-loop.db") if p.is_file()]
    projects, rows = {}, []
    for e in entries:
        prep, why = prepare(e, dbs, args.levels, projects)
        if prep is None:
            print(e["source"], Path(e["media"]).name, "SKIPPED:", why, flush=True)
            continue
        if args.cmd == "self":
            exact = row(e, prep, "self", minus([(prep["window"][0], prep["window"][1])], prep["keep"]))
            cuts = plant(prep["region"], prep["keep"], prep["words"], prep["frame_ms"], args.plant)
            planted = row(e, prep, f"planted{args.plant}", cuts) if cuts else None
            ok = exact["over"] == exact["under"] == 0 and (planted is None or planted["over"] == planted["under"] == args.plant)
            print(e["source"], Path(e["media"]).name, "PASS" if ok else "FAIL", "self", exact["over"], exact["under"],
                  "planted", "no room" if planted is None else (planted["over"], planted["under"]), flush=True)
            continue
        for preset in args.presets.split(","):
            r = row(e, prep, preset, plan_cuts(e, preset, prep["db"], prep["tpf"], prep["window"], prep["job"]))
            rows.append(r)
            print(r["source"], Path(r["media"]).name, preset, {k: r[k] for k in ("over", "under", "kept_min", "edits_per_min")},
                  flush=True)
    if args.cmd == "run":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        old = json.loads(args.out.read_text(encoding="utf-8")) if args.out.is_file() else []
        mine = {(r["media"], r["setting"]) for r in rows}
        args.out.write_text(json.dumps([r for r in old if (r["media"], r["setting"]) not in mine] + rows,
                                       ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
