"""ruler_audit.py: is each HKS gate a valid surrogate for the primary outcome? (docs/MEASUREMENT.md)

The primary outcome is ``cutdeck.edit_distance``: edits per body minute between an agent build and
the user's final. A gate stays only if it (1) predicts that outcome across real builds and (2) kills
the faults of a challenge set built from the user's finished cuts. Four commands:

``challenge``: every fault, at the dose the agent's own drafts showed, put into a copy of each user
final; every gate and the outcome run on every mutant (a full matrix, not one fault per gate).
A kill = the gate passed the real final and fails the mutant. The .prproj files are only read.

``outcomes``: the outcome for every draft the agent handed over, against that day's final.

``lock``: freeze a round's preregistration (projects/hks/gates/prereg/): its pass lines and the
hashes of the outcome and audit code, before any of its data is run.

``table``: per gate, the A/A noise (spread over the user's finals, which are all acceptable cuts;
a rerun on the same save is the challenge's ``noop`` row), the minimum detectable
effect at the number of source days, and the days needed to see the drafts' gap. Reads the
backtest output (``hks_gates_backtest``) and, when given, the outcome per draft (``--outcomes``),
for the Spearman correlation with a bootstrap over source days.

    python tools/ruler_audit.py challenge --root G:\\Me\\Works --out output/ruler_audit
    python tools/ruler_audit.py challenge --prproj X.prproj --sequence "1 YOUTUBE final" --from 26.76
    python tools/ruler_audit.py outcomes --root G:\\Me\\Works --out output/ruler_audit
    python tools/ruler_audit.py table --backtest output/hks_gates/backtest.json [--outcomes o.json]
    python tools/ruler_audit.py lock projects/hks/gates/prereg/round-01.json
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cutdeck import hks_gates  # noqa: E402
from cutdeck.edit_distance import body_of, distance  # noqa: E402
from tools.hks_gates_mutate import (GATES, cut_times, overlap_source, same_frame_count,  # noqa: E402
                                    shift_covers, uncover, unlabel, verdict)

Z = 1.96 + 0.84  # two-sided alpha 0.05, power 0.8

# Doses from the agent's drafts, never from a gate's line (a dose sized to cross the line is a kill
# by construction). One fault per flagged draft, so a draft the gate missed stays a miss here.
# Source: projects/hks/gates/backtest.md and memory rules-into-gates.
DOSE = {
    "same_frame_share": (0.371, 0.696, 0.705),  # 1123 v4, 1124 v2, 1125 v1: the drafts the user flagged
    "near_miss": 0.20,          # 1123 v4, the one flagged draft
    "repeats": 4,               # 1125 v1 at 19:34
    "unlabelled": 1.0,          # 1123 v1 and v2 carried no labels at all
    "dropped_context": 0.16,    # 1125: the user put back 189 s of about 1200 s
    "cut_off_ends": 0.10,       # GUESS: 1125 ended pieces mid-thought; no count was recorded
    "cut_off_s": 0.3,           # GUESS: about one Thai syllable
}


def ripple_remove(seq: dict, lo: float, hi: float, share: float) -> tuple[dict, dict]:
    """Drop every k-th body A1 piece with everything above it in that span, and close the gap."""
    m = copy.deepcopy(seq)
    pieces = hks_gates.body_audio(m, lo, hi)
    goal, step, removed = share * sum(c["end"] - c["start"] for c in pieces), max(round(1 / share), 1), 0.0
    for c in pieces[1::step][::-1]:  # last first, so earlier times stay valid
        if removed >= goal:
            break
        a, b = c["start"], c["end"]
        for t in m["audio_tracks"] + m["video_tracks"]:
            kept = []
            for x in t["clips"]:
                if x["start"] >= a - 1e-6 and x["end"] <= b + 1e-6:
                    continue
                if x["start"] >= b - 1e-6:
                    x["start"], x["end"] = x["start"] - (b - a), x["end"] - (b - a)
                kept.append(x)
            t["clips"] = kept
        removed += b - a
    return m, {"removed_s": round(removed, 2)}


def cut_off_ends(seq: dict, lo: float, hi: float, share: float, cut_s: float) -> tuple[dict, dict]:
    """End ``share`` of the body A1 pieces ``cut_s`` early, picture with them, and close the gap."""
    m = copy.deepcopy(seq)
    pieces = hks_gates.body_audio(m, lo, hi)
    picked = pieces[::max(round(1 / share), 1)]
    for c in picked[::-1]:
        b = c["end"]
        for t in m["audio_tracks"] + m["video_tracks"]:
            for x in t["clips"]:
                if abs(x["end"] - b) < 1e-6 and x["start"] < b - cut_s:
                    x["end"] -= cut_s
                    x["source_out"] -= cut_s
                elif x["start"] >= b - 1e-6:
                    x["start"], x["end"] = x["start"] - cut_s, x["end"] - cut_s
    return m, {"ends_cut": len(picked)}


def faults(seq: dict, lo: float, hi: float) -> dict:
    """name -> (mutant, info, body_from, show_end)."""
    n_cuts = len(cut_times(seq, lo, hi))
    sf_now = same_frame_count(seq, lo, hi)
    near = max(round(DOSE["near_miss"] * n_cuts), 1)
    rep, info = copy.deepcopy(seq), {"pairs": 0}
    for _ in range(DOSE["repeats"]):
        rep, i = overlap_source(rep, lo, hi)
        info["pairs"] += "pair_at_s" in i
    info["reached"] = info["pairs"] == DOSE["repeats"]

    def near_miss(late: bool):
        m, i = shift_covers(seq, lo, hi, late=late, limit=near)
        return m, {**i, "reached": i["covers_shifted"] >= near}, lo, hi
    body_n = len(hks_gates.body_audio(seq, lo, hi))
    dropped, di = ripple_remove(seq, lo, hi, DOSE["dropped_context"])
    cut, ci = cut_off_ends(seq, lo, hi, DOSE["cut_off_ends"], DOSE["cut_off_s"])
    uncovered = {f"uncovered_cuts@{d}": (*uncover(seq, lo, hi, max(round(d * n_cuts) - sf_now, 0)), lo, hi)
                 for d in DOSE["same_frame_share"]}
    return {
        "noop": (copy.deepcopy(seq), {}, lo, hi),
        **uncovered,
        "near_miss_early": near_miss(False),
        "near_miss_late": near_miss(True),
        "source_repeats": (rep, info, lo, hi),
        "unlabelled": (*unlabel(seq, lo, hi, math.ceil(DOSE["unlabelled"] * body_n)), lo, hi),
        "dropped_context": (dropped, di, lo, hi - di["removed_s"]),
        "cut_off_ends": (cut, ci, lo, hi - DOSE["cut_off_s"] * ci["ends_cut"]),
        "body_from_half_show": (copy.deepcopy(seq), {}, 0.5 * hi, hi),
    }


def challenge_one(seq: dict, sources: dict, body_from: float, show_end: float) -> dict:
    final = body_of(seq, body_from, show_end)
    base = verdict(seq, sources, body_from, show_end)
    rows = {}
    for name, (m, info, lo, hi) in faults(seq, body_from, show_end).items():
        r = verdict(m, sources, lo, hi)
        killed = [g for g in GATES if g in r["failed"] and g not in base["failed"]]
        rows[name] = {"info": info, "killed_by": killed, "values": r["values"],
                      "outcome_per_min": distance(body_of(m, lo, hi), final).per_min}
    return {"baseline_failed": base["failed"], "faults": rows}


def challenge_matrix(results: list[dict]) -> dict:
    """fault -> {ruler: share of finals where it killed the fault}; 'outcome' = edits/min > 0.
    A final where the fault could not reach its dose is left out of that fault's shares."""
    out = {}
    for name in results[0]["faults"]:
        rows = [x for r in results if (x := r["faults"][name])["info"].get("reached", True)]
        if not rows:
            out[name] = {"reached_on": 0}
            continue
        out[name] = {g: round(sum(g in x["killed_by"] for x in rows) / len(rows), 3) for g in GATES}
        out[name]["reached_on"] = len(rows)
        out[name]["outcome"] = round(sum(x["outcome_per_min"] > 0 for x in rows) / len(rows), 3)
        out[name]["outcome_median_per_min"] = statistics.median(x["outcome_per_min"] for x in rows)
    return out


# --- reading the day folders -------------------------------------------------------------------

# Drafts the backtest does not list: 20261126, where the user cut their own D1 and left v1 alone.
EXTRA_DRAFTS = [("20261126", "1 YOUTUBE agent v1", 0.0)]
EXTRA_FINALS = {"20261126": "1 YOUTUBE D1"}


def _seq(project: dict, name: str) -> dict:
    return next(s for s in project["sequences"] if s["name"] == name and any(t.get("clips") for t in s["audio_tracks"]))


def user_finals(root: Path) -> dict:
    """day -> (id, parsed YT final, body_from, show_end), picked as the gate backtest picks them."""
    from cutdeck.hks_gates_backtest import FINAL_SEQUENCE, day_folder, day_project, entries
    from cutdeck.hks_gold import OUTPUTS, _pick, output_cut
    from cutdeck.prproj_reader import read_project
    days = [(e["day"], e["folder"], e["prproj"], e["sequence"], e["body_from"]) for e in entries(root)
            if e["kind"] == "final"]
    for day, name in EXTRA_FINALS.items():
        if day not in FINAL_SEQUENCE:
            folder = day_folder(root, day)
            days = [d for d in days if d[0] != day] + [(day, folder, day_project(folder, day), name, None)]
    out = {}
    for day, folder, prproj, name, body_from in days:
        project = read_project(prproj)
        names = {p.name.lower() for p in (folder / "1. FOOTAGE").glob("*.mp4")}
        seq = _seq(project, name) if name else _pick(
            project, "yt", lambda n: n.startswith(OUTPUTS["yt"]) and "agent" not in n, [])
        oc = seq and output_cut(seq, names, seq["name"], [])
        if oc:
            bf = body_from if body_from is not None else (oc.hook_end or 0.0)
            out[day] = (f"{day} {seq['name']}", seq, bf, oc.show_end)
    return out


def outcomes(root: Path) -> dict:
    """The primary outcome for every handed-over draft: edits per minute to the user's final."""
    from cutdeck.hks_gates_backtest import DRAFTS, day_folder, day_project
    from cutdeck.hks_gold import output_cut
    from cutdeck.prproj_reader import read_project
    finals = user_finals(root)
    out = {}
    for d in DRAFTS + EXTRA_DRAFTS:
        day, name, bf = d[0], d[1], d[2]
        if day not in finals:
            continue
        folder = day_folder(root, day)
        prproj = folder / "4. PROJECTS" / "1. PREMIERE PRO" / d[3] if len(d) > 3 else day_project(folder, day)
        _, fseq, fbf, fend = finals[day]
        dseq = _seq(read_project(prproj), name)
        names = {p.name.lower() for p in (folder / "1. FOOTAGE").glob("*.mp4")}
        oc = output_cut(dseq, names, name, [])  # its show end, so a pool after the show is not read
        dist = distance(body_of(dseq, bf, oc.show_end if oc else None), body_of(fseq, fbf, fend))
        out[f"{day} {name}"] = dist.per_min
        print(day, name, "end:", "show end" if oc else "last footage audio", dist, flush=True)
    return out


# --- the ruler table ---------------------------------------------------------------------------

def spearman(xs: list[float], ys: list[float]) -> float | None:
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    if len(xs) < 3:
        return None
    rx, ry = ranks(xs), ranks(ys)
    mx, my = statistics.mean(rx), statistics.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return None if den == 0 else num / den


def day_bootstrap(rows: list[tuple[str, float, float]], n: int = 2000, seed: int = 0) -> tuple | None:
    """95% interval of Spearman rho, resampling whole source days (drafts of one day are one cluster)."""
    days = sorted({d for d, _, _ in rows})
    if len(days) < 2:
        return None
    rng, rhos = random.Random(seed), []
    for _ in range(n):
        pick = [r for d in rng.choices(days, k=len(days)) for r in rows if r[0] == d]
        rho = spearman([x for _, x, _ in pick], [y for _, _, y in pick])
        if rho is not None:
            rhos.append(rho)
    if not rhos:
        return None
    rhos.sort()
    return round(rhos[int(0.025 * len(rhos))], 3), round(rhos[int(0.975 * len(rhos)) - 1], 3)


def table(backtest: dict, outcomes: dict | None) -> dict:
    rows = backtest["rows"]
    finals = [r for r in rows if r["kind"] == "final"]
    drafts = [r for r in rows if r["kind"] == "draft"]
    out = {}
    for g in ("same_frame_share", "near_miss_covers", "source_repeats", "draft_labels"):
        fv = [r["gates"][g]["value"] for r in finals if g in r["gates"]]
        by_day: dict[str, list[float]] = {}
        for r in drafts:
            if g in r["gates"]:
                by_day.setdefault(r["day"], []).append(r["gates"][g]["value"])
        dv = [statistics.mean(v) for v in by_day.values()]  # one value per source day
        sd = statistics.stdev(fv)  # between-day spread of acceptable cuts
        pooled = math.sqrt(((len(fv) - 1) * statistics.variance(fv) + (len(dv) - 1) * statistics.variance(dv))
                           / (len(fv) + len(dv) - 2)) if len(dv) > 1 else sd
        gap = abs(statistics.mean(dv) - statistics.mean(fv))
        n_days = len({r["day"] for r in finals})
        row = {"finals_n": len(fv), "between_day_sd": round(sd, 4),
               "mde_two_groups_at_n_days": round(Z * sd * math.sqrt(2 / n_days), 4), "n_days": n_days,
               "draft_days": len(dv), "draft_minus_final_mean": round(gap, 4),
               # planning estimate: days per group for a two-group test to see this gap
               "days_per_group_to_see_gap": (math.ceil(2 * (Z * pooled / gap) ** 2) if gap and pooled
                                             else (1 if gap else None))}
        if outcomes:
            pts = [(r["day"], r["gates"][g]["value"], outcomes[r["id"]]) for r in drafts
                   if r["id"] in outcomes and g in r["gates"]]
            row["outcome_rho"] = None if (rho := spearman([p[1] for p in pts], [p[2] for p in pts])) is None \
                else round(rho, 3)
            row["outcome_rho_ci_by_day"] = day_bootstrap(pts)
            row["outcome_pairs"] = len(pts)
            row["outcome_days"] = len({p[0] for p in pts})
        out[g] = row
    return out


def text_sha(path: Path) -> str:
    """sha256 of a text file with CRLF read as LF, so a checkout's line endings never break a lock."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def lock(prereg: Path) -> str:
    """Fill the round's frozen_code hashes and write <round>.lock; refuse to re-lock a locked round."""
    lock_file = prereg.with_suffix(".lock")
    if lock_file.exists():
        raise SystemExit(f"{lock_file} exists: a locked round never changes; write the next round")
    data = json.loads(prereg.read_text(encoding="utf-8"))
    root = Path(__file__).resolve().parent.parent
    data["frozen_code"] = {f: text_sha(root / f) for f in data["frozen_code"]}
    prereg.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lock_file.write_text(text_sha(prereg) + "\n", encoding="utf-8")
    return lock_file.read_text(encoding="utf-8").strip()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("challenge")
    c.add_argument("--root", type=Path)
    c.add_argument("--prproj")
    c.add_argument("--sequence")
    c.add_argument("--from", dest="body_from", type=float, default=0.0)
    c.add_argument("--to", dest="show_end", type=float)
    c.add_argument("--db", type=Path, default=hks_gates.MAIN / "transcriber.db")
    c.add_argument("--levels", type=Path, default=hks_gates.MAIN / "output/timeline_transcripts/levels")
    c.add_argument("--out", type=Path, default=hks_gates.MAIN / "output/ruler_audit")
    o = sub.add_parser("outcomes")
    o.add_argument("--root", type=Path, required=True)
    o.add_argument("--out", type=Path, default=hks_gates.MAIN / "output/ruler_audit")
    t = sub.add_parser("table")
    t.add_argument("--backtest", type=Path, default=hks_gates.MAIN / "output/hks_gates/backtest.json")
    t.add_argument("--outcomes", type=Path, help="JSON {draft id: edits per minute}")
    k = sub.add_parser("lock")
    k.add_argument("prereg", type=Path)
    a = ap.parse_args(argv)

    if a.cmd == "lock":
        print(lock(a.prereg))
        return 0
    if a.cmd == "table":
        per_draft = json.loads(a.outcomes.read_text(encoding="utf-8")) if a.outcomes else None
        print(json.dumps(table(json.loads(a.backtest.read_text(encoding="utf-8")), per_draft), indent=1))
        return 0

    from cutdeck.prproj_reader import read_project
    if a.cmd == "outcomes":
        out = outcomes(a.root)
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "outcomes.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    if a.prproj:
        seq = next(s for s in read_project(a.prproj)["sequences"]
                   if s["name"] == a.sequence and any(t["clips"] for t in s["audio_tracks"]))
        end = a.show_end or max(c["end"] for t in seq["audio_tracks"] for c in t["clips"])
        finals = [(f"{Path(a.prproj).stem} {a.sequence}", seq, a.body_from, end)]
    else:
        finals = list(user_finals(a.root).values())
    results = []
    for fid, seq, bf, end in finals:
        r = challenge_one(seq, hks_gates.load_sources(seq, a.db, a.levels), bf, end)
        results.append({"final": fid, **r})
        print(fid, {k: (v["killed_by"], v["outcome_per_min"]) for k, v in r["faults"].items()}, flush=True)
    a.out.mkdir(parents=True, exist_ok=True)
    report = {"dose": DOSE, "finals": results, "matrix": challenge_matrix(results)}
    (a.out / "challenge.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report["matrix"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
