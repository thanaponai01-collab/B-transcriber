"""Word ruler: CutDeck's word clean-up against the user's own hand clean-up (offline).

python scripts/timeline_listen/word_ruler.py self [--plant 3] [--db STORE ...]
python scripts/timeline_listen/word_ruler.py run --setting default [--setting fillers] [--db STORE ...]
python scripts/timeline_listen/word_ruler.py compare A B --family F --split heldout [--count sum]

The set is `word_set.json`: per source file, the sequence the user finished and the one the user
started it from (a CutDeck rough cut, or none: cut from the raw file). The user's own removals are
the source time the final drops that the starting sequence still plays, between two pieces that
continue the same file forward. A **stumble** is such a removal of at most STUMBLE_MAX_MS with at
least SOUND_MIN_MS of sound in it (size, position and the level envelope only: no transcript text).
The plan is clean_speech's (`speech_clean.find` + `plan`) on the starting sequence, mapped to
source time. See WORD_RULER.md for the counts and the pass lines. Never transcribes: a source no
`--db` has is skipped.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

from edge_ruler import frame_grid  # noqa: E402
from pause_ruler import intersect, minus, ordered_pieces, total, union  # noqa: E402

HERE = Path(__file__).parent
SET = HERE / "word_set.json"
OUT = ROOT / "output" / "word_ruler"
MAIN = Path("E:/Me/5.Claude/Transcriber_v2")  # the shared checkout: its level cache is read, never its store
TPS = 254016000000
STUMBLE_MAX_MS = 4000  # a removal longer than this is a content choice, reported apart
SOUND_MIN_MS = 100     # a removal (or a wrong cut) with less sound than this is a pause
HIT_SHARE = 0.5        # a stumble is found when the plan removes at least this share of its sound
WORD_OVERLAP_MS = 20
PARKED_GAP_MS = 60000
ROUGH_CUT: str | None = None  # round 20: a Rough Cut preset applied to the base before clean-up (--rough-cut)
CTC_DIR: Path | None = None  # round 12: re-timed words (ctc_retime.py), read when set by --ctc  # an empty stretch this long on A1: what follows is parked raw
PLAN_CODE = ("cutdeck/speech_clean.py", "cutdeck/word_cut.py", "cutdeck/timeline_transcript.py",
             "transcribe/config.yaml", "scripts/timeline_listen/word_ruler.py")
SETTINGS = {  # name -> clean_speech arguments (driver defaults otherwise)
    "default": {},
    "fillers": {"kinds": ["filler"]},
    "cut_restarts": {"cut_restarts": True},
    "source_gaps": {"source_gaps": True},  # round 21
    "filler_edges": {"source_gaps": True, "filler_edges": True},  # round 27
    "oracle_planner": {},  # O1: the user's stumbles, as words, through word_cut.plan (no quiet gate)
    "oracle_find": {},     # O2: the same findings through speech_clean.plan (today's placement)
    "oracle_place": {},    # O3: today's findings, placed exactly
    "oracle_place_words": {},  # round 7: speech_clean.find_words' findings, placed exactly
    "oracle_place_judge": {},  # round 9: an agent judge's word ids, placed exactly
    "oracle_place_judge_fs": {},  # round 11: the judge shown the user's own cuts
    "identity": {},        # round 4: the user's removals as the plan (the guard's reference rate)
    **{f"oracle_find_dip{r}": {"dip_ms": r} for r in (60, 100, 160)},  # round 4: O2 with dip placement
    **{f"default_dip{r}": {"dip_ms": r} for r in (60, 100, 160)},      # round 4: today's findings, dip placement
    **{f"oracle_find_dip160_reach{w}": {"dip_ms": 160, "wordless_ms": w} for w in (100, 200, 400)},  # round 6
    **{f"default_dip160_reach{w}": {"dip_ms": 160, "wordless_ms": w} for w in (100, 200, 400)},      # round 6
}


# ---- sound ----

def sound_ms(levels_over, spans) -> float:
    """Milliseconds of `spans` (source ms) whose 10 ms window is over the quiet rule's sound line."""
    if levels_over is None:
        return 0.0
    n = 0
    for a, b in spans:
        i, j = max(int(a // 10), 0), min(int(b // 10), len(levels_over))
        if j > i:
            n += int((levels_over[i:j] > 0).sum())
    return n * 10.0


def loud_at(levels_over, ms: float) -> bool:
    """Sound within 20 ms of a source time (timeline_transcript.level_at's window)."""
    if levels_over is None:
        return False
    i = int(ms // 10)
    near = levels_over[max(i - 2, 0):i + 2]
    return bool(len(near)) and float(near.max()) >= 0


# ---- the user's side ----

def chains(pieces, frame_ms: float) -> list[list]:
    """Runs of pieces where each continues the same file forward, back to back on the timeline;
    longest first, a run whose source span overlaps one already taken is left out (a stretch played
    twice, a hook then the body)."""
    runs, start = [], 0
    for k in range(1, len(pieces) + 1):
        if k == len(pieces) or not (abs(pieces[k][2] - pieces[k - 1][3]) <= frame_ms / 2
                                    and pieces[k][0] >= pieces[k - 1][1] - frame_ms / 2):
            runs.append(pieces[start:k])
            start = k
    taken, out = [], []
    for run in sorted(runs, key=lambda r: -sum(p[1] - p[0] for p in r)):
        hull = (run[0][0], run[-1][1])
        if any(hull[0] < b and a < hull[1] for a, b in taken):
            continue
        taken.append(hull)
        out.append(run)
    return out


def removals(region, user_keep, base_keep, frame_ms: float) -> list[dict]:
    """The user's own removals: each gap between two pieces of a chain, with the part of it the
    starting sequence still plays (`own`). A gap that straddles a pause the rough cut removed is
    one removal, not two."""
    out = []
    for gap in minus(region, user_keep):
        own = [s for s in intersect([gap], base_keep) if s[1] - s[0] > 0]
        if total(own) > frame_ms:
            out.append({"span": gap, "own": own})
    return out


def merge_across(spans, base_keep, frame_ms: float) -> list:
    """Runs whose gap the starting sequence does not play (a rough-cut join) are one run."""
    out = []
    for a, b in union(spans):
        if out and total(intersect([(out[-1][1], a)], base_keep)) <= frame_ms:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def classify(rem: list[dict], over, words) -> list[dict]:
    for r in rem:
        size, snd = total(r["own"]), sound_ms(over, r["own"])
        r["sound_ms"], r["size_ms"] = snd, size
        r["kind"] = "pause" if snd < SOUND_MIN_MS else "stumble" if size <= STUMBLE_MAX_MS else "content"
        r["words"] = any(w[0] < b - WORD_OVERLAP_MS and w[1] > a + WORD_OVERLAP_MS for a, b in r["own"] for w in words)
    return rem


def parked(sequence: dict) -> float:
    """Timeline ms where the first stretch of PARKED_GAP_MS with no enabled clip on audio track 1
    starts (after the first clip): what follows it is parked, not the cut (inf: none)."""
    end = None
    for c in sorted((c for c in sequence["audio_tracks"][0]["clips"] if not c["disabled"]), key=lambda c: c["start"]):
        if end is not None and c["start"] * 1000 - end >= PARKED_GAP_MS:
            return end
        end = max(end or 0, c["end"] * 1000)
    return float("inf")


# ---- the plan's side ----

def one_clip_timeline(media: str, window, tpf: int) -> dict:
    lo, hi = round(window[0] * TPS / 1000 / tpf) * tpf, round(window[1] * TPS / 1000 / tpf) * tpf
    return {"name": "raw", "sequence_id": None, "ticks_per_frame": str(tpf), "end_ticks": str(hi - lo),
            "tracks": [{"id": "A1", "kind": "audio", "muted": False, "clips": [
                {"id": "A1@0", "start_ticks": "0", "end_ticks": str(hi - lo), "in_ticks": str(lo), "out_ticks": str(hi),
                 "media": media, "disabled": False, "speed": 1.0, "reversed": False}]}]}


def to_source(frames, clips, tpf: int, media: str) -> list[tuple[float, float]]:
    """Sequence frame spans -> source ms spans of `media`, through the clips that play there."""
    out = []
    for fa, fb in frames:
        a, b = fa * tpf, fb * tpf
        for c in clips:
            if c.media != media or c.end <= a or c.start >= b:
                continue
            lo, hi = max(a, c.start), min(b, c.end)
            out.append(((c.in_ + (lo - c.start) * c.speed) / (TPS / 1000), (c.in_ + (hi - c.start) * c.speed) / (TPS / 1000)))
    return union(out)


def plan(entry: dict, prep: dict, setting: str) -> dict:
    """clean_speech's cuts and markers for the starting sequence, in source ms of the entry's file."""
    from cutdeck import speech_clean, timeline_transcript as tt, word_cut
    from cutdeck.driver_commands import _retake_markers
    args = {"kinds": list(speech_clean.KINDS), "cut_restarts": False, "keep_ms": word_cut.KEEP_MS, **SETTINGS[setting]}
    if setting == "identity":
        return {"cuts": identity(prep), "marks": [], "found": {}}
    if setting == "oracle_place_judge":
        return judge_plan(entry, prep)
    if setting == "oracle_place_judge_fs":
        return judge_plan(entry, prep, OUT / "r11" / "out")
    code = hashlib.sha256(b"".join((ROOT / f).read_bytes() for f in PLAN_CODE)).hexdigest()[:12]
    key = hashlib.sha256(json.dumps([entry, setting, args, code, prep["job"]] + ([str(CTC_DIR)] if CTC_DIR else [])
                                    + ([f"rough_cut:{ROUGH_CUT}:v1"] if ROUGH_CUT else []),
                                    sort_keys=True, ensure_ascii=False)
                         .encode()).hexdigest()[:20]
    cache = OUT / "plans" / f"{key}.json"
    if cache.is_file():
        got = json.loads(cache.read_text(encoding="utf-8"))
        return {k: [tuple(s) for s in v] if k in ("cuts", "marks") else v for k, v in got.items()}
    tl = rough_cut_base(entry, prep) if ROUGH_CUT else prep["base_timeline"]
    found_by_media = prep["lookup"]
    built = tt.build(tl, track="A1", limit=1, keep_words=True, lookup=found_by_media)
    if built["missing"]:
        raise SystemExit(f"{entry['source']}: starting sequence has untranscribed sources: {built['missing'][:3]}")
    words, tpf = built["word_objects"], int(tl["ticks_per_frame"])
    found = speech_clean.find(words, _retake_markers(), tuple(args["kinds"]), args["cut_restarts"],
                              args.get("source_gaps", False))
    clips = built["clip_objects"]
    if setting.startswith("oracle"):
        out = oracle(setting, entry, prep, words, found, tpf, int(tl["end_ticks"]), built["level_at"], clips,
                     args.get("dip_ms", 0), args.get("wordless_ms", 0))
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        return out
    planned = speech_clean.plan(words, found, tpf, int(tl["end_ticks"]), args["keep_ms"], built["level_at"],
                                args.get("dip_ms", 0), args.get("wordless_ms", 0), args.get("filler_edges", False))
    tick_ms = lambda s: s * 1000  # noqa: E731  (at_s on the sequence, seconds)
    marks = []
    for f in planned["marked"]:
        a, b = f["at_s"]
        src = to_source([(int(tick_ms(a) * TPS / 1000 // tpf), -(-int(tick_ms(b) * TPS / 1000) // tpf))], clips, tpf,
                        entry["media"])
        marks += [(s[0], s[1], f["kind"]) for s in src]
    out = {"cuts": to_source(planned["cuts_frames"], clips, tpf, entry["media"]), "marks": marks,
           "found": {k: sum(f["kind"] == k for f in found) for k in speech_clean.KINDS}}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def rough_cut_base(entry: dict, prep: dict) -> dict:
    """The one-clip base with Rough Cut's plan (preset ROUGH_CUT, production path through
    pause_ruler.plan_cuts) applied: one clip per kept piece, back to back (WORD_RULER.md round 20)."""
    import pause_ruler
    tl = prep["base_timeline"]
    clip = tl["tracks"][0]["clips"]
    assert len(tl["tracks"]) == 1 and len(clip) == 1, "rough cut simulation needs a one-clip base"
    clip, tpf = clip[0], int(tl["ticks_per_frame"])
    lo, hi = int(clip["in_ticks"]) / pause_ruler.T, int(clip["out_ticks"]) / pause_ruler.T
    cuts = pause_ruler.plan_cuts(entry, ROUGH_CUT, prep["db"], tpf, (lo, hi), prep["job"])
    keep, at = [], lo
    for a, b in sorted(cuts):
        if a > at:
            keep.append((at, a))
        at = max(at, b)
    if at < hi:
        keep.append((at, hi))
    clips, start = [], 0
    for k, (a, b) in enumerate(keep):
        fa, fb = round((a - lo) * pause_ruler.T / tpf), round((b - lo) * pause_ruler.T / tpf)
        if fb <= fa:
            continue
        in_t = int(clip["in_ticks"]) + fa * tpf
        clips.append({**clip, "id": f"A1@{k}", "start_ticks": str(start), "end_ticks": str(start + (fb - fa) * tpf),
                      "in_ticks": str(in_t), "out_ticks": str(in_t + (fb - fa) * tpf)})
        start += (fb - fa) * tpf
    return {**tl, "name": f"raw + rough cut {ROUGH_CUT}", "end_ticks": str(start),
            "tracks": [{**tl["tracks"][0], "clips": clips}]}


def stumble_words(words, prep: dict, media: str) -> list[list[int] | None]:
    """Per stumble, the (first, last) index of the base timeline words whose middle lies in its own
    part, or None when it holds none."""
    out = []
    for r in (r for r in prep["removals"] if r["kind"] == "stumble"):
        idx = [i for i, w in enumerate(words) if w.media == media
               and any(a <= (w.src_start_ms + w.src_end_ms) / 2 <= b for a, b in r["own"])]
        out.append([idx[0], idx[-1]] if idx else None)
    return out


def oracle(setting: str, entry: dict, prep: dict, words, found, tpf: int, end_ticks: int, level_at, clips,
           dip_ms: int = 0, wordless_ms: int = 0) -> dict:
    """Round 2's oracle plans (WORD_RULER.md), in source ms."""
    from cutdeck import speech_clean, word_cut
    media = entry["media"]
    ranges = stumble_words(words, prep, media)
    held = sum(r is not None for r in ranges)
    if setting in ("oracle_place", "oracle_place_words"):
        stumbles = [r["own"] for r in prep["removals"] if r["kind"] == "stumble"]
        cuts, marks = [], []
        kinds: dict = {}
        if setting == "oracle_place_words":
            found = speech_clean.find_words(words)
        for f in found:
            i, j = f["word_range"]
            if words[i].media != media or words[j].media != media:
                continue
            span = (words[i].src_start_ms, words[j].src_end_ms)
            if f["action"] != "cut":
                marks.append((*span, f["kind"]))
                continue
            hit = [own for own in stumbles if any(a < span[1] and span[0] < b for a, b in own)]
            cuts += [s for own in hit for s in own] if hit else [span]
            k = kinds.setdefault(f["kind"], {"n": 0, "on_stumble": 0, "touched": set()})
            k["n"] += 1
            k["on_stumble"] += bool(hit)
            k["touched"].update(id(own) for own in hit)
        by_kind = {name: {"n": k["n"], "on_stumble": k["on_stumble"], "stumbles_touched": len(k["touched"])}
                   for name, k in kinds.items()}
        return {"cuts": union(cuts), "marks": marks, "found": {"stumbles_with_timeline_words": held, "by_kind": by_kind}}
    findings = [{"kind": "oracle", "action": "cut", "word_range": r, "text": "-", "why": "oracle"}
                for r in ranges if r is not None]
    if setting == "oracle_planner":
        frames = word_cut.plan(words, [{"word_range": f["word_range"], "text": "-"} for f in findings], tpf, end_ticks,
                               word_cut.KEEP_MS, level_at)["cuts_frames"] if findings else []
        return {"cuts": to_source(frames, clips, tpf, media), "marks": [],
                "found": {"stumbles_with_timeline_words": held}}
    planned = speech_clean.plan(words, findings, tpf, end_ticks, word_cut.KEEP_MS, level_at, dip_ms, wordless_ms)
    marks = []
    for f in planned["marked"]:
        a, b = f["at_s"]
        marks += [(x, y, "oracle") for x, y in to_source([(int(a * TPS // tpf), -(-int(b * TPS) // tpf))], clips, tpf, media)]
    return {"cuts": to_source(planned["cuts_frames"], clips, tpf, media), "marks": marks,
            "found": {"stumbles_with_timeline_words": held, "marked_no_quiet": len(planned["marked"])}}


# ---- scoring ----

PARTICLES_NEUTRAL = False  # round 24: the user's rule, a particle may be kept or cut


def particles_only(prep: dict, spans) -> bool:
    """Round 24: the stored words whose middle lies in `spans` are not empty and are all particles."""
    from particle_sound import WORDS
    from cutdeck.timeline_transcript import _norm
    texts = [_norm(w.text) for w in prep["source_words"]
             if any(a <= (w.start_ms + w.end_ms) / 2 <= b for a, b in spans)]

    def split(s):  # s is a run of particles, whole
        return s == "" or any(s.startswith(p) and split(s[len(p):]) for p in WORDS)
    return bool(texts) and all(x and split(x) for x in texts)


def score(prep: dict, cuts, marks) -> dict:
    """The counts of WORD_RULER.md for one plan (cuts and marks in source ms)."""
    region, keep, over, frame_ms = prep["region"], prep["keep"], prep["over"], prep["frame_ms"]
    cuts = intersect(cuts, region)
    kept_min = total(intersect(region, keep)) / 60000
    runs = merge_across(intersect(cuts, keep), prep["base_keep"], frame_ms)
    wrong = [s for s in runs if total(intersect([s], keep)) > frame_ms
             and sound_ms(over, intersect([s], keep)) >= SOUND_MIN_MS]
    stumbles = [r for r in prep["removals"] if r["kind"] == "stumble"]
    neutral = {"particle_stumbles": 0, "particle_cuts": 0}
    if PARTICLES_NEUTRAL:
        kept_s = [r for r in stumbles if not particles_only(prep, r["own"])]
        kept_w = [s for s in wrong if not particles_only(prep, intersect([s], keep))]
        neutral = {"particle_stumbles": len(stumbles) - len(kept_s), "particle_cuts": len(wrong) - len(kept_w)}
        stumbles, wrong = kept_s, kept_w
    missed = [r for r in stumbles if sound_ms(over, intersect(cuts, r["own"])) < HIT_SHARE * r["sound_ms"]]
    # Round 3: the stumble sound a plan leaves on the stumbles it counts as found.
    left = [r["sound_ms"] - sound_ms(over, intersect(cuts, r["own"])) for r in stumbles if r not in missed]
    touches = lambda m, spans: any(m[0] < b and a < m[1] for a, b in spans)  # noqa: E731
    marks_region = [m for m in marks if touches(m, region)]
    # A marker counts where the user would look at it: on time they kept, or on a stumble (amendment 2).
    marks_in = [m for m in marks_region if touches(m, keep) or touches(m, [s for r in stumbles for s in r["own"]])]
    on_stumble = sum(any(m[0] < r["span"][1] and r["span"][0] < m[1] for m in marks_in) for r in missed)
    heard = sum(any(region[i][0] < e < region[i][1] for i in range(len(region))) and loud_at(over, e)
                for a, b in cuts for e in (a, b))
    content = [r for r in prep["removals"] if r["kind"] == "content"]
    per = lambda n: round(n / kept_min, 3) if kept_min else None  # noqa: E731
    return {**neutral, "kept_min": round(kept_min, 3), "stumbles": len(stumbles),
            "stumbles_with_words": sum(r["words"] for r in stumbles), "content_removals": len(content),
            "wrong": len(wrong), "misses": len(missed), "markers": len(marks_in), "markers_in_region": len(marks_region), "missed_but_marked": on_stumble,
            "joins_heard": heard, "plan_cuts": len(cuts),
            "residue_ms": sum(left), "residue_hits": sum(x > frame_ms for x in left), "sum": len(wrong) + len(missed) + len(marks_in),
            "wrong_per_min": per(len(wrong)), "misses_per_min": per(len(missed)), "markers_per_min": per(len(marks_in)),
            "joins_heard_per_min": per(heard), "sum_per_min": per(len(wrong) + len(missed) + len(marks_in))}


def identity(prep: dict) -> list:
    """The user's own removals as the plan (P1: must score 0 wrong cuts, 0 misses)."""
    return [s for r in prep["removals"] for s in r["own"]]


def planted(prep: dict, n: int, seed: int = 0):
    """P2: the identity plan with n stumbles left uncut and n 200 ms cuts in kept, continuously
    sounded time: must score exactly n misses and n wrong cuts. None when the source has no room."""
    rng = random.Random(seed)
    stumbles = [r["own"] for r in prep["removals"] if r["kind"] == "stumble"]
    over, kept = prep["over"], intersect(prep["region"], prep["keep"])
    loud = []  # kept stretches with 400 ms or more of unbroken sound
    if over is not None:
        for a, b in kept:
            i, start = int(a // 10) + 1, None
            while i < int(b // 10):
                if over[i] > 0 and start is None:
                    start = i
                elif over[i] <= 0 and start is not None:
                    if i - start >= 40:
                        loud.append((start * 10, i * 10))
                    start = None
                i += 1
            if start is not None and i - start >= 40:
                loud.append((start * 10, i * 10))
    if len(stumbles) < n or len(loud) < n:
        return None
    dropped = set(rng.sample(range(len(stumbles)), n))
    # One wrong cut straddles a rough-cut join when there is one with sound on both sides: it must
    # still count once.
    straddle = [(a - 100, b + 100) for a, b in minus(prep["region"], prep["base_keep"])
                if sound_ms(over, [(a - 100, a)]) >= 60 and sound_ms(over, [(b, b + 100)]) >= 60
                and total(intersect([(a - 100, a), (b, b + 100)], kept)) >= 200]
    picks = rng.sample(loud, n - 1) + [straddle[0]] if straddle else rng.sample(loud, n)
    extra = [s if s in straddle else ((s[0] + s[1]) / 2 - 100, (s[0] + s[1]) / 2 + 100) for s in picks]
    return [s for k, own in enumerate(stumbles) if k not in dropped for s in own] + \
        [s for r in prep["removals"] if r["kind"] != "stumble" for s in r["own"]] + extra


# ---- loading ----

def prepare(entry: dict, dbs: list[Path], levels: Path, projects: dict):
    from cutdeck import timeline_transcript as tt
    from transcribe.audio import levels as lv
    from cutdeck.prproj_reader import read_project
    from transcribe.db import store
    project = projects.get(entry["project"]) or projects.setdefault(entry["project"], read_project(entry["project"]))
    by_guid = {s["guid"]: s for s in project["sequences"]}
    final, base = by_guid.get(entry["final_guid"]), by_guid.get(entry.get("base_guid")) if entry.get("base_guid") else None
    if final is None or (entry.get("base_guid") and base is None):
        return None, "sequence guid not in the project"
    found_cache: dict = {}

    def lookup(media):
        if media not in found_cache:
            found_cache[media] = None
            for db in dbs:
                got = tt.source_words(media, db, levels, bars=True)
                if got is not None:
                    found_cache[media] = (got[0], got[1], got[2], got[3], got[4], got[5], db)
                    break
        return found_cache[media]

    got = lookup(entry["media"])
    if got is None:
        return None, "not transcribed in any --db"
    if CTC_DIR is not None:
        from dataclasses import replace
        path = CTC_DIR / f"{judge_key(entry)}.json"
        if not path.is_file():
            return None, "no CTC re-timing for this source"
        new = {(t, a, b): (c, d) for t, a, b, c, d in json.loads(path.read_text(encoding="utf-8"))}
        words = [replace(w, start_ms=new[k][0], end_ms=new[k][1]) if (k := (w.text, w.start_ms, w.end_ms)) in new else w
                 for w in got[1]]
        # Original order kept: CTC starts never go backwards, and the judges' ids index this order.
        found_cache[entry["media"]] = got = (got[0], words, *got[2:])
    db = got[6]
    conn = store.connect(db)
    try:
        row = store.get_media_by_sha256(conn, tt.media_sha256(entry["media"], db))
    finally:
        conn.close()
    tpf, _ = frame_grid(row.fps_num, row.fps_den, row.is_vfr)
    frame_ms = tpf / (TPS / 1000)
    duration = row.duration_ms
    whole = lambda p: duration and p[0] <= frame_ms and p[1] >= duration - frame_ms  # noqa: E731
    pieces = [p for p in ordered_pieces(final, entry["media"], frame_ms) if not whole(p) and p[2] < parked(final)]
    if not pieces:
        return None, "no pieces of this source in the final"
    runs = chains(pieces, frame_ms)
    region = union((r[0][0], r[-1][1]) for r in runs)
    keep = union((p[0], p[1]) for r in runs for p in r)
    if base is not None:
        base_keep = union((p[0], p[1]) for p in ordered_pieces(base, entry["media"], frame_ms))
        base_tl = tt.timeline_from_prproj(base, fps=TPS / tpf)
    else:
        lo, hi = min(a for a, _ in region) - 2000, max(b for _, b in region) + 2000
        base_keep = [(max(lo, 0), min(hi, duration or hi))]
        base_tl = one_clip_timeline(entry["media"], base_keep[0], tpf)
    over = lv.over(got[2], lv.QUIET) if got[2] is not None else None
    words = [(w.start_ms, w.end_ms) for w in got[1]]
    rem = classify(removals(region, keep, base_keep, frame_ms), over, words)
    return {"db": db, "job": got[0], "frame_ms": frame_ms, "region": region, "keep": keep, "base_keep": base_keep,
            "over": over, "levels": got[2], "final": final, "project": project, "duration": duration, "source_words": got[1], "removals": rem, "base_timeline": base_tl, "lookup": lambda m: lookup(m) and lookup(m)[:6],
            "pieces": len(pieces), "chains": len(runs)}, None


def row(entry: dict, prep: dict, setting: str, result: dict) -> dict:
    return {"source": entry["source"], "family": entry["family"], "split": entry["split"], "media": entry["media"],
            "db": str(prep["db"]), "transcript_job": prep["job"], "setting": setting, "pieces": prep["pieces"],
            "chains": prep["chains"], **result}


# ---- round 3: where the user's stumble edges sit ----

def edges(entry: dict, prep: dict, seed: int = 0) -> dict:
    """Per stumble edge: offsets to the nearest stored word boundary and to the lowest level within
    100 ms, for the user's edge and a shifted control; per stumble, the user's join rank by level
    match, and O1's spill split (WORD_RULER.md round 3). Signed: positive = toward the removed side."""
    import bisect
    import numpy as np
    rng = random.Random(seed)
    lv, fm = prep["levels"], prep["frame_ms"]
    sw = sorted(prep["source_words"], key=lambda w: w.start_ms)
    bounds = sorted({x for w in sw for x in (w.start_ms, w.end_ms)})
    out = {"edges": [], "joins": [], "spill": [], "dropped": 0}
    if lv is None:
        out["dropped"] = sum(r["kind"] == "stumble" for r in prep["removals"]) * 2
        return out
    lv = np.asarray(lv, dtype=float)

    def at(ms):
        i = int(ms // 10)
        return float(lv[i]) if 0 <= i < len(lv) else None

    def mean(a, b):
        i, j = max(int(a // 10), 0), min(int(-(-b // 10)), len(lv))
        return float(lv[i:j].mean()) if j > i else None

    def measure(e, sign):
        k = bisect.bisect_left(bounds, e)
        near = min((bounds[x] for x in (k - 1, k) if 0 <= x < len(bounds)), key=lambda b: abs(e - b), default=None)
        i, j = max(int((e - 100) // 10), 0), min(int((e + 100) // 10) + 1, len(lv))
        m = i + int(np.argmin(lv[i:j]))
        dip = m * 10 + 5
        return {"word_off": None if near is None else sign * (e - near),
                "inside": any(w.start_ms < e - fm and w.end_ms > e + fm for w in sw),
                "dip_off": sign * (e - dip), "at_dip": abs(e - dip) <= fm, "db_over_dip": at(e) - float(lv[m])}

    o1 = plan(entry, prep, "oracle_planner")["cuts"]
    for r in (r for r in prep["removals"] if r["kind"] == "stumble"):
        if len(r["own"]) != 1 or at(r["own"][0][0] - 100) is None or at(r["own"][0][1] + 100) is None:
            out["dropped"] += 2
            continue
        a, b = r["own"][0]
        for e, sign, side in ((a, 1, "start"), (b, -1, "end")):
            shift = rng.uniform(60, 200) * rng.choice((-1, 1))
            out["edges"].append({"side": side, "user": measure(e, sign), "control": measure(e + shift, sign)})
        cost = lambda x, y: abs(mean(x - 20, x) - mean(y, y + 20))  # noqa: E731
        mine = cost(a, b)
        others = [cost(a + dx * fm, b + dy * fm) for dx in range(-3, 4) for dy in range(-3, 4) if (dx, dy) != (0, 0)]
        out["joins"].append(1 + sum(c < mine for c in others))
        inw = [w for w in sw if a <= (w.start_ms + w.end_ms) / 2 <= b]
        hit = [s for s in o1 if s[0] < b and a < s[1]]
        if inw and hit:
            ws, we = inw[0].start_ms, inw[-1].end_ms
            ps, pe = min(s[0] for s in hit), max(s[1] for s in hit)
            out["spill"].append({"start": [a - ps, a - ws, ws - ps], "end": [pe - b, we - b, pe - we]})
    return out


def edges_report(found: list[dict]) -> dict:
    """WORD_RULER.md round 3's counts over the sources given."""
    import statistics as st
    med = lambda xs: round(st.median(xs), 1) if xs else None  # noqa: E731
    rep = {"sources": len(found), "dropped_edges": sum(f["dropped"] for f in found)}
    allx = [x for f in found for x in f["edges"]]
    for side in ("both", "start", "end"):
        es = [x for x in allx if side == "both" or x["side"] == side]
        row = {"n": len(es)}
        for who in ("user", "control"):
            ms = [x[who] for x in es]
            wo = [m["word_off"] for m in ms if m["word_off"] is not None]
            row[who] = {"word_off_median": med(wo), "word_off_abs_median": med([abs(v) for v in wo]),
                        "inside_word_share": round(sum(m["inside"] for m in ms) / len(ms), 3) if ms else None,
                        "at_dip_share": round(sum(m["at_dip"] for m in ms) / len(ms), 3) if ms else None,
                        "dip_off_median": med([m["dip_off"] for m in ms]),
                        "db_over_dip_median": med([m["db_over_dip"] for m in ms])}
        rep[side] = row
    joins = [j for f in found for j in f["joins"]]
    rep["join_rank"] = {"n": len(joins), "median": med(joins), "share_top10": round(sum(j <= 10 for j in joins) / len(joins), 3) if joins else None}
    sp = [x for f in found for x in f["spill"]]
    rep["o1_spill"] = {side: {"n": len(sp), "planner_minus_user": med([x[side][0] for x in sp]),
                              "word_edge_part": med([x[side][1] for x in sp]),
                              "planner_part": med([x[side][2] for x in sp])} for side in ("start", "end")}
    return rep


# ---- round 5: where the residue sits ----

def residue_split(entry: dict, prep: dict, setting: str) -> list[dict]:
    """Per stumble the plan counts as found but leaves more than a frame of sound on: the leftover
    sound (ms) outside and inside the span of the stored words whose middle lies in it, and at its
    start or end half (WORD_RULER.md round 5)."""
    over, fm = prep["over"], prep["frame_ms"]
    cuts = intersect(plan(entry, prep, setting)["cuts"], prep["region"])
    out = []
    for r in (r for r in prep["removals"] if r["kind"] == "stumble"):
        if over is None or sound_ms(over, intersect(cuts, r["own"])) < HIT_SHARE * r["sound_ms"]:
            continue
        left = r["sound_ms"] - sound_ms(over, intersect(cuts, r["own"]))
        if left <= fm:
            continue
        inw = [w for w in prep["source_words"] if any(a <= (w.start_ms + w.end_ms) / 2 <= b for a, b in r["own"])]
        ws, we = (inw[0].start_ms, inw[-1].end_ms) if inw else (None, None)
        mid = (r["own"][0][0] + r["own"][-1][1]) / 2
        got = {"left_ms": left, "outside": 0.0, "inside": 0.0, "start_half": 0.0, "end_half": 0.0, "no_words": not inw}
        for a, b in r["own"]:
            for i in range(max(int(a // 10), 0), min(int(b // 10), len(over))):
                t = i * 10 + 5
                if over[i] <= 0 or any(x <= t < y for x, y in cuts):
                    continue
                got["inside" if inw and ws <= t <= we else "outside"] += 10
                got["start_half" if t < mid else "end_half"] += 10
        out.append(got)
    return out


# ---- round 9: the agent judge ----

JUDGE = OUT / "r9"


def judge_key(entry: dict) -> str:
    return hashlib.sha256((entry["source"] + entry["media"]).encode("utf-8")).hexdigest()[:12]


def judge_words(prep: dict) -> list:
    """The judge's input: source words whose middle lies within 5 s of kept time, in order, with
    their index in the sorted source words."""
    sw = sorted(prep["source_words"], key=lambda w: w.start_ms)
    near = [(a - 5000, b + 5000) for a, b in prep["keep"]]
    return [(i, w) for i, w in enumerate(sw) if any(a <= (w.start_ms + w.end_ms) / 2 <= b for a, b in near)]


def judge_export(entry: dict, prep: dict) -> Path:
    lines, last = [], None
    for i, w in judge_words(prep):
        if last is not None and w.start_ms - last > 2000:
            lines.append("[...]")
        lines.append(f"{i}\t{w.text}")
        last = w.end_ms
    path = JUDGE / "in" / f"{judge_key(entry)}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def judge_plan(entry: dict, prep: dict, out_dir: Path = JUDGE / "out") -> dict:
    """The judge's ids, grouped, placed as O3 places (round 9)."""
    ids = json.loads((out_dir / f"{judge_key(entry)}.json").read_text(encoding="utf-8"))
    # The ids the judge was shown: its input file (re-timed words can move a word out of the 5 s window).
    shown = (JUDGE / "in" / f"{judge_key(entry)}.txt").read_text(encoding="utf-8").splitlines()
    allowed = {int(x.split("\t")[0]) for x in shown if x and x != "[...]"}
    bad = [i for i in ids if i not in allowed]
    if bad:
        raise SystemExit(f"{entry['source']}: judge returned ids not in its input: {bad[:5]}")
    sw = sorted(prep["source_words"], key=lambda w: w.start_ms)
    groups: list[list[int]] = []
    for i in sorted(set(ids)):
        if groups and i == groups[-1][1] + 1:
            groups[-1][1] = i
        else:
            groups.append([i, i])
    stumbles = [r["own"] for r in prep["removals"] if r["kind"] == "stumble"]
    cuts, on = [], 0
    for a, b in groups:
        span = (sw[a].start_ms, sw[b].end_ms)
        hit = [own for own in stumbles if any(x < span[1] and span[0] < y for x, y in own)]
        on += bool(hit)
        cuts += [x for own in hit for x in own] if hit else [span]
    in_scored = sum(any(x < sw[b].end_ms and sw[a].start_ms < y for x, y in prep["region"]) for a, b in groups)
    return {"cuts": union(cuts), "marks": [], "found": {"judge_ids": len(set(ids)), "groups": len(groups),
                                                        "groups_on_stumble": on, "groups_in_region": in_scored}}


COMMON = ("ครับ", "ว่า", "แบบ", "ก็", "เนี่ย", "นะครับ")


def judge_examples(preps: list[dict], n: int = 40, seed: int = 0) -> str:
    """Round 11: snippets of the user's removals (in [[ ]]) with 15 kept words either side, and how
    often the commonest removed words were removed against kept."""
    from cutdeck.timeline_transcript import _norm
    rng = random.Random(seed)
    snippets, removed, kept = [], {}, {}
    for prep in preps:
        sw = sorted(prep["source_words"], key=lambda w: w.start_ms)
        mid = lambda w: (w.start_ms + w.end_ms) / 2  # noqa: E731
        owns = [r["own"] for r in prep["removals"] if r["kind"] == "stumble"]
        gone = lambda w: any(a <= mid(w) <= b for own in owns for a, b in own)  # noqa: E731
        stays = lambda w: any(a <= mid(w) <= b for a, b in prep["keep"])  # noqa: E731
        for w in sw:
            t = _norm(w.text)
            if t in COMMON:
                if gone(w):
                    removed[t] = removed.get(t, 0) + 1
                elif stays(w):
                    kept[t] = kept.get(t, 0) + 1
        for own in owns:
            idx = [i for i, w in enumerate(sw) if any(a <= mid(w) <= b for a, b in own)]
            if not idx:
                continue
            lo, hi = max(idx[0] - 15, 0), min(idx[-1] + 16, len(sw))
            words = [f"[[{sw[i].text}]]" if i in idx else sw[i].text for i in range(lo, hi)
                     if i in idx or stays(sw[i])]
            snippets.append(" ".join(words))
    picked = rng.sample(snippets, min(n, len(snippets)))
    head = ["Counts from these days (removed / kept by the editor):"]
    head += [f"  {t}: removed {removed.get(t, 0)}, kept {kept.get(t, 0)}" for t in COMMON]
    return "\n".join(head + ["", "Examples (words in [[ ]] were removed; all others kept):", ""] +
                     [f"{k + 1}. {x}" for k, x in enumerate(picked)]) + "\n"


# ---- round 8: the floor and what the stumbles are ----

def floor(entry: dict, prep: dict) -> dict:
    """Q1 of WORD_RULER.md round 8: the final's stumble agreement with every other sequence that cuts
    the same file (chains of 10 pieces or more), and whether that one is a copy of the final."""
    fm, over, media = prep["frame_ms"], prep["over"], entry["media"]
    dur = prep["duration"]
    mine = [r for r in prep["removals"] if r["kind"] == "stumble"]

    def cut_of(seq):
        whole = lambda q: dur and q[0] <= fm and q[1] >= dur - fm  # noqa: E731
        pieces = [q for q in ordered_pieces(seq, media, fm) if not whole(q) and q[2] < parked(seq)]
        runs = chains(pieces, fm)
        if sum(len(r) for r in runs) < 10:
            return None
        region = union((r[0][0], r[-1][1]) for r in runs)
        keep = union((q[0], q[1]) for r in runs for q in r)
        edges = sorted(x for r in runs for q in r for x in (q[0], q[1]))
        rem = classify(removals(region, keep, prep["base_keep"], fm), over, [])
        return {"region": region, "removed": minus(region, keep), "edges": edges,
                "stumbles": [r for r in rem if r["kind"] == "stumble"]}

    def agree(a_st, b):  # share of a's stumbles inside b's region that b removes too
        inside = [r for r in a_st if total(intersect(r["own"], b["region"])) >= total(r["own"]) - fm]
        both = [r for r in inside if sound_ms(over, intersect(r["own"], b["removed"])) >= HIT_SHARE * r["sound_ms"]]
        return len(both), len(inside)

    ref = cut_of(prep["final"])
    out = []
    for seq in prep["project"]["sequences"]:
        other = cut_of(seq)
        if other is None or ref is None:
            continue
        shared = sum(any(abs(e - f) <= fm for f in ref["edges"]) for e in other["edges"])
        f_in_o, f_n = agree(ref["stumbles"], other)
        o_in_f, o_n = agree(other["stumbles"], ref)
        out.append({"name": seq.get("name"), "self": seq["guid"] == entry["final_guid"],
                    "pieces_edges": len(other["edges"]), "shared_edges": round(shared / len(other["edges"]), 3),
                    "final_in_other": [f_in_o, f_n], "other_in_final": [o_in_f, o_n],
                    "other_stumbles": len(other["stumbles"])})
    return {"final_stumbles": len(mine), "pairs": out}


def stumble_kinds(prep: dict) -> list[dict]:
    """Q2 of WORD_RULER.md round 8: what each stumble holds (text described, never used to scope)."""
    from cutdeck.timeline_transcript import _norm
    sw = sorted(prep["source_words"], key=lambda w: w.start_ms)
    out = []
    for r in (r for r in prep["removals"] if r["kind"] == "stumble"):
        a, b = r["own"][0][0], r["own"][-1][1]
        inw = [w for w in sw if a <= (w.start_ms + w.end_ms) / 2 <= b]
        text = _norm("".join(w.text for w in inw))
        after = _norm("".join(w.text for w in sw if b <= w.start_ms < b + 3000))
        out.append({"no_word": not r["words"], "clipped": bool(r["words"]) and not inw, "short": r["size_ms"] < 400,
                    "said_again": len(text) >= 2 and text in after, "text": text, "size_ms": r["size_ms"]})
    return out


# ---- comparing settings ----

def compare(rows: list[dict], a: str, b: str, count: str, iters: int = 2000, seed: int = 0) -> dict:
    """Paired change in `count` per kept minute (b minus a), bootstrap over recording days."""
    by_day: dict[str, list] = {}
    for x in rows:
        if x["setting"] in (a, b):
            d = by_day.setdefault(x["source"], [0, 0, 0.0])
            d[0 if x["setting"] == a else 1] += x[count]
            d[2] += x["kept_min"] / 2
    days = sorted(by_day)
    stat = lambda pick: (sum(d[1] for d in pick) - sum(d[0] for d in pick)) / (sum(d[2] for d in pick) or 1)  # noqa: E731
    rng = random.Random(seed)
    boots = sorted(stat([by_day[rng.choice(days)] for _ in days]) for _ in range(iters if days else 0))
    rate = lambda i: sum(d[i] for d in by_day.values()) / (sum(d[2] for d in by_day.values()) or 1)  # noqa: E731
    return {"a": a, "b": b, "count": count, "days": len(days), "a_per_min": round(rate(0), 3),
            "b_per_min": round(rate(1), 3), "delta": round(stat(list(by_day.values())), 3),
            "ci95": [round(boots[int(0.025 * len(boots))], 3), round(boots[int(0.975 * len(boots)) - 1], 3)] if boots else None,
            "per_day": {k: [v[0], v[1], round(v[2], 2)] for k, v in by_day.items()}}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "self", "edges", "residue", "floor", "judge-export", "judge-examples"):
        p = sub.add_parser(name)
        p.add_argument("--db", type=Path, action="append", help="store copies, first match wins")
        p.add_argument("--levels", type=Path, default=MAIN / "output" / "timeline_transcripts" / "levels")
        p.add_argument("--family")
        p.add_argument("--split")
        p.add_argument("--source", action="append", help="only these recording days")
    for name in ("run", "edges"):
        sub.choices[name].add_argument("--ctc", type=Path, help="re-timed words (round 12)")
    sub.choices["run"].add_argument("--rough-cut", help="Rough Cut preset applied to the base first (round 20)")
    for name in ("run", "self"):
        sub.choices[name].add_argument("--particles-neutral", action="store_true", help="round 24: the user's particle rule")
    sub.choices["run"].add_argument("--setting", action="append", choices=sorted(SETTINGS))
    sub.choices["run"].add_argument("--out", type=Path, default=OUT / "runs.json")
    sub.choices["self"].add_argument("--plant", type=int, default=3)
    c = sub.add_parser("compare")
    c.add_argument("a"); c.add_argument("b")
    c.add_argument("--family", required=True)
    c.add_argument("--split", default="heldout")
    c.add_argument("--count", default="sum")
    c.add_argument("--runs", type=Path, default=OUT / "runs.json")
    args = ap.parse_args()
    if args.cmd == "compare":
        rows = [x for x in json.loads(args.runs.read_text(encoding="utf-8"))
                if x["family"] == args.family and x["split"] == args.split]
        print(json.dumps(compare(rows, args.a, args.b, args.count), indent=1))
        return
    global CTC_DIR
    CTC_DIR = getattr(args, "ctc", None)
    global PARTICLES_NEUTRAL
    PARTICLES_NEUTRAL = getattr(args, "particles_neutral", False)
    global ROUGH_CUT
    ROUGH_CUT = getattr(args, "rough_cut", None)
    entries = [e for e in json.loads(SET.read_text(encoding="utf-8"))["cuts"]
               if (not args.family or e["family"] == args.family) and (not args.split or e["split"] == args.split)
               and (not getattr(args, "source", None) or e["source"] in args.source)]
    dbs = args.db or [p for p in (OUT / "store-main.db", OUT / "store-rsi-loop.db") if p.is_file()]
    projects, rows = {}, []
    for e in entries:
        prep, why = prepare(e, dbs, args.levels, projects)
        if prep is None:
            print(e["source"], Path(e["media"]).name, "SKIPPED:", why, flush=True)
            continue
        if args.cmd == "judge-examples":
            rows.append(prep)
            print(e["source"], Path(e["media"]).name, "example source", flush=True)
            continue
        if args.cmd == "judge-export":
            path = judge_export(e, prep)
            rows.append({"source": e["source"], "family": e["family"], "split": e["split"], "media": e["media"],
                         "input": str(path), "output": str(JUDGE / "out" / path.name.replace(".txt", ".json")),
                         "words": len(judge_words(prep))})
            print(e["source"], Path(e["media"]).name, rows[-1]["words"], path.name, flush=True)
            continue
        if args.cmd == "floor":
            got = {"source": e["source"], "family": e["family"], "split": e["split"], "media": e["media"],
                   **floor(e, prep), "kinds": stumble_kinds(prep)}
            rows.append(got)
            print(e["source"], Path(e["media"]).name, "final stumbles", got["final_stumbles"], flush=True)
            for x in got["pairs"]:
                print("   ", x, flush=True)
            continue
        if args.cmd == "residue":
            for setting in ("oracle_find_dip160", "oracle_planner"):
                rows += [{**x, "setting": setting, "family": e["family"], "split": e["split"], "source": e["source"]}
                         for x in residue_split(e, prep, setting)]
            print(e["source"], Path(e["media"]).name, "residue rows", len(rows), flush=True)
            continue
        if args.cmd == "edges":
            got = edges(e, prep)
            got.update(family=e["family"], split=e["split"], source=e["source"])
            rows.append(got)
            print(e["source"], Path(e["media"]).name, "edges", len(got["edges"]), "dropped", got["dropped"], flush=True)
            continue
        if args.cmd == "self":
            exact = score(prep, identity(prep), [])
            cuts = planted(prep, args.plant)
            got = score(prep, cuts, []) if cuts is not None else None
            ok = exact["wrong"] == exact["misses"] == exact["residue_ms"] == 0 and (
                got is None or (got["wrong"], got["misses"]) == (args.plant, args.plant))
            print(e["source"], Path(e["media"]).name, "PASS" if ok else "FAIL", "identity", exact["wrong"], exact["misses"],
                  "planted", "no room" if got is None else (got["wrong"], got["misses"]),
                  "stumbles", exact["stumbles"], "with words", exact["stumbles_with_words"],
                  "residue", exact["residue_ms"], flush=True)
            continue
        for setting in args.setting or ["default"]:
            p = plan(e, prep, setting)
            r = row(e, prep, setting, {**score(prep, p["cuts"], p["marks"]), "found": p["found"]})
            rows.append(r)
            print(r["source"], Path(r["media"]).name, setting,
                  {k: r[k] for k in ("kept_min", "stumbles", "wrong", "misses", "markers", "joins_heard")}, flush=True)
    if args.cmd == "judge-examples":
        out = OUT / "r11" / "examples.txt"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(judge_examples(rows), encoding="utf-8")
        print(out)
    if args.cmd == "judge-export":
        (JUDGE / f"manifest-{args.split or 'all'}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1),
                                                                    encoding="utf-8")
    if args.cmd == "floor":
        (OUT / "floor-r8.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.cmd == "residue":
        rep = {}
        for fam, sp, st in sorted({(r["family"], r["split"], r["setting"]) for r in rows}):
            xs = [r for r in rows if (r["family"], r["split"], r["setting"]) == (fam, sp, st)]
            tot = sum(x["left_ms"] for x in xs)
            rep[f"{fam}/{sp}/{st}"] = {"hits": len(xs), "left_ms": tot, "no_words": sum(x["no_words"] for x in xs),
                                       **{k: round(sum(x[k] for x in xs) / tot, 3) if tot else None
                                          for k in ("outside", "inside", "start_half", "end_half")},
                                       "split_adds_up": abs(sum(x["outside"] + x["inside"] for x in xs) - tot) < 1}
        (OUT / "residue-r5.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
        print(json.dumps(rep, indent=1))
    if args.cmd == "edges":
        rep = {f"{fam}/{sp}": edges_report([r for r in rows if (r["family"], r["split"]) == (fam, sp)])
               for fam, sp in sorted({(r["family"], r["split"]) for r in rows})}
        (OUT / ("edges-r12-ctc.json" if CTC_DIR else "edges-r3.json")).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    if args.cmd == "run":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        old = json.loads(args.out.read_text(encoding="utf-8")) if args.out.is_file() else []
        mine = {(r["media"], r["setting"]) for r in rows}
        args.out.write_text(json.dumps([r for r in old if (r["media"], r["setting"]) not in mine] + rows,
                                       ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
