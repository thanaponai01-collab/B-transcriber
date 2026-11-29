"""Read the helper's command log (output/premiere/premiere_commands.jsonl and .1) and say where the
calls, the time and the failures went.

    python tools/helper_log.py                      the whole log, agent work only
    python tools/helper_log.py --since 2026-11-24   from that local date or time on
    python tools/helper_log.py --who all            every caller (bench | poll | agent | all)

Callers are split three ways: `bench` (the bench and stress scripts in BENCH), `poll` (no caller:
the panel's own `hks_status` poll) and `agent` (everything else, MCP tools and inline scripts).
A helper command's panel calls are its children: by the `parent` id the helper logs, or, in older
records without one, by the same caller and a time inside the parent's.

Failures are grouped into incidents: the same command and error repeating with under GAP_S between
them. One agent waiting on a dead panel makes hundreds of failures but is one incident.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
import sys

LOG = Path(__file__).resolve().parent.parent / "output/premiere/premiere_commands.jsonl"
GAP_S = 600
FRAME_RUN_GAP_S = 10  # export_frame calls under this apart, from one caller, are one run
BENCH = frozenset({"short_route_bench.py", "soak.py", "stale_exp.py", "animate.py", "paste.py", "paste2.py",
                   "cdv.py"})
SIZES = ((200_000, "< 200 KB"), (1_000_000, "200 KB - 1 MB"), (float("inf"), ">= 1 MB"))


def who(caller) -> str:
    if not caller:
        return "poll"
    return "bench" if str(caller).split()[0] in BENCH else "agent"


def calls(log: Path, since: str = "") -> list[dict]:
    """One dict per finished call: id, parent, command, caller, args, start, end, seconds, ok,
    error, result_bytes (reads) and result (writes)."""
    starts, out = {}, []
    for path in (log.with_name(log.name + ".1"), log):
        if not path.exists():
            continue
        for line in path.open(encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("event") == "start":
                starts[r["call"]] = r
            elif r.get("event") == "end" and r.get("call") in starts:
                s = starts.pop(r["call"])
                if s["time"] < since:
                    continue
                t0, t1 = datetime.fromisoformat(s["time"]), datetime.fromisoformat(r["time"])
                out.append({"call": s["call"], "parent": s.get("parent"), "logged_parent": "parent" in s,
                            "command": s["command"],
                            "caller": s.get("caller"), "args": s.get("args") or {}, "start": t0, "end": t1,
                            "seconds": (t1 - t0).total_seconds(), "ok": r.get("ok", False),
                            "error": r.get("error", ""), "result_bytes": r.get("result_bytes"),
                            "result": r.get("result")})
    nest(out)
    for row in out:  # a child is the work of whoever ran its parent
        top = row
        while top["parent"]:
            top = top["_parent"]
        row["who"] = who(top["caller"])
    return out


def composites() -> frozenset:
    """The commands the helper runs itself (and so may call the panel on the way)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from cutdeck.driver_commands import COMMANDS
    return frozenset(name for name, spec in COMMANDS.items() if spec.run is not None)


def nest(rows: list[dict]) -> None:
    """Give each row `_parent` (the row it ran inside, or None) and `children`. A start record
    that has a `parent` field is taken as logged; an older one gets the innermost composite by the
    same caller whose time holds it."""
    by_id = {r["call"]: r for r in rows}
    helper_run = composites()
    for r in rows:
        r["children"] = []
    open_by_caller: dict = defaultdict(list)  # caller -> stack of composites still running
    for r in sorted(rows, key=lambda r: (r["start"], -r["seconds"])):
        stack = open_by_caller[r["caller"]]
        while stack and stack[-1]["end"] < r["end"]:
            stack.pop()
        if r["logged_parent"]:
            parent = by_id.get(r["parent"]) if r["parent"] else None
        else:
            parent = stack[-1] if stack else None
        r["_parent"] = parent
        r["parent"] = parent["call"] if parent else None
        if parent:
            parent["children"].append(r)
        if r["command"] in helper_run:
            stack.append(r)


def error_class(error: str) -> str:
    """The error without its specifics: the first sentence, cut at a quote."""
    return error.split(". ")[0].split('"')[0].strip().rstrip(".")[:90]


def incidents(rows: list[dict], gap_s: float = GAP_S) -> list[dict]:
    """Runs of failures with the same command and error class, each under gap_s from the last."""
    open_runs, done = {}, []
    for row in sorted((r for r in rows if not r["ok"]), key=lambda r: r["start"]):
        key = (row["command"], error_class(row["error"]))
        run = open_runs.get(key)
        if run and (row["start"] - run["last"]).total_seconds() <= gap_s:
            run["count"] += 1
            run["last"] = row["start"]
            run["callers"].add(row["caller"])
        else:
            if run:
                done.append(run)
            open_runs[key] = {"command": key[0], "error": key[1], "first": row["start"], "last": row["start"],
                              "count": 1, "callers": {row["caller"]}}
    return sorted(done + list(open_runs.values()), key=lambda r: -r["count"])


def _p(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(len(s) * q))] if s else 0.0


def nesting(rows: list[dict]) -> list[str]:
    """Each composite command: its mean time per run, split into each child command's share and
    the composite's own time."""
    lines = [f"{'composite':22} {'runs':>5} {'mean s':>7}  own %  children (calls per run, % of time)"]
    by = defaultdict(list)
    for r in rows:
        if r["children"] and r["_parent"] is None:
            by[r["command"]].append(r)
    for command, runs in sorted(by.items(), key=lambda kv: -sum(r["seconds"] for r in kv[1])):
        total = sum(r["seconds"] for r in runs) or 1e-9
        child_s, child_n = defaultdict(float), defaultdict(int)
        for r in runs:
            for c in r["children"]:
                child_s[c["command"]] += c["seconds"]
                child_n[c["command"]] += 1
        own = total - sum(child_s.values())
        parts = ", ".join(f"{c} {child_n[c] / len(runs):.1f}x {100 * s / total:.0f}%"
                          for c, s in sorted(child_s.items(), key=lambda kv: -kv[1]))
        lines.append(f"{command:22} {len(runs):5} {total / len(runs):7.2f}  {100 * own / total:4.0f}%  {parts}")
    return lines


def read_sizes(rows: list[dict]) -> list[str]:
    """read_timeline by answer size, and how many asked for a range."""
    reads = [r for r in rows if r["command"] == "read_timeline" and r["ok"] and r["result_bytes"] is not None]
    lines = [f"read_timeline by answer size: {len(reads)} reads, "
             f"{sum(1 for r in reads if 'from_ticks' in r['args'] or 'to_ticks' in r['args'])} ranged, "
             f"{sum(1 for r in reads if r['args'].get('tracks'))} by track",
             f"  {'size':16} {'n':>5} {'total s':>8} {'p50 s':>7} {'p90 s':>7}"]
    low = 0
    for high, label in SIZES:
        s = [r["seconds"] for r in reads if low <= r["result_bytes"] < high]
        lines.append(f"  {label:16} {len(s):5} {sum(s):8.0f} {_p(s, .5):7.2f} {_p(s, .9):7.2f}")
        low = high
    return lines


def frame_runs(rows: list[dict], gap_s: float = FRAME_RUN_GAP_S) -> list[str]:
    """Do export_frame calls come in runs that one call could serve? A run: calls by one caller on
    one sequence, each starting under gap_s after the last one ended, nothing else in between."""
    runs, last = [], {}
    for r in sorted(rows, key=lambda r: r["start"]):
        if r["_parent"] is not None:
            continue
        key = r["caller"]
        if r["command"] != "export_frame":
            last.pop(key, None)
            continue
        prev = last.get(key)
        if prev and prev[-1]["args"].get("sequence") == r["args"].get("sequence") \
                and (r["start"] - prev[-1]["end"]).total_seconds() < gap_s:
            prev.append(r)
        else:
            prev = [r]
            runs.append(prev)
        last[key] = prev
    frames = sum(len(x) for x in runs)
    if not frames:
        return ["export_frame: no calls."]
    lines = [f"export_frame runs (one caller and sequence, under {gap_s} s apart, nothing between): "
             f"{frames} calls in {len(runs)} runs"]
    for lo, hi in ((1, 1), (2, 4), (5, 19), (20, 10**9)):
        group = [x for x in runs if lo <= len(x) <= hi]
        label = f"{lo}" if lo == hi else (f"{lo}+" if hi > 10**6 else f"{lo}-{hi}")
        calls_in = sum(len(x) for x in group)
        seconds = sum(c["seconds"] for x in group for c in x)
        set_between = sum(1 for x in group for c in x[1:] if "ticks" in c["args"])
        lines.append(f"  run of {label:6} {len(group):5} runs {calls_in:6} calls {seconds:7.0f} s"
                     f"  ({set_between} later calls named ticks)")
    return lines


def table(rows: list[dict]) -> list[str]:
    lines = [f"{'command':28} {'n':>5} {'total s':>8} {'p50 s':>7} {'p95 s':>7} {'failed':>6}"]
    by = defaultdict(list)
    for r in rows:
        by[r["command"]].append(r)
    for command, rs in sorted(by.items(), key=lambda kv: -sum(r["seconds"] for r in kv[1])):
        s = [r["seconds"] for r in rs]
        lines.append(f"{command:28} {len(s):5} {sum(s):8.0f} {_p(s, .5):7.2f} {_p(s, .95):7.2f} "
                     f"{sum(not r['ok'] for r in rs):6}")
    return lines


def report(rows: list[dict], view: str = "agent") -> str:
    if not rows:
        return "No finished calls in the log."
    shown = rows if view == "all" else [r for r in rows if r["who"] == view]
    top = [r for r in shown if r["_parent"] is None]
    split = defaultdict(lambda: [0, 0.0])
    for r in rows:
        if r["_parent"] is None:
            split[r["who"]][0] += 1
            split[r["who"]][1] += r["seconds"]
    lines = [f"{len(rows)} calls, {rows[0]['start']:%Y-%m-%d %H:%M} to {rows[-1]['start']:%Y-%m-%d %H:%M}, "
             f"{sum(not r['ok'] for r in rows)} failed",
             "Top-level calls by kind of caller: " + ", ".join(f"{k} {n} calls {s:.0f} s"
                                                               for k, (n, s) in sorted(split.items())),
             "", f"View: {view} ({len(shown)} calls, {len(top)} top-level, {sum(r['seconds'] for r in top):.0f} s "
                 "of waiting)", ""]
    lines += table(shown) + [""] + nesting(shown) + [""] + read_sizes(shown) + [""] + frame_runs(shown)
    lines += ["", f"Failure incidents (same command and error, under {GAP_S} s apart):"]
    for run in incidents(shown):
        callers = ", ".join(sorted(str(c) for c in run["callers"]))
        lines.append(f"{run['count']:5} x {run['command']}: {run['error']}  "
                     f"[{run['first']:%m-%d %H:%M} to {run['last']:%m-%d %H:%M}; caller {callers}]")
    callers = defaultdict(int)
    for r in shown:
        callers[r["caller"]] += 1
    lines += ["", "Calls by caller:"] + [f"{n:6}  {c}" for c, n in sorted(callers.items(), key=lambda kv: -kv[1])]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--log", type=Path, default=LOG)
    parser.add_argument("--since", default="", help="local ISO date or time, e.g. 2026-11-24T03:00")
    parser.add_argument("--who", choices=["agent", "bench", "poll", "all"], default="agent")
    args = parser.parse_args()
    print(report(calls(args.log, args.since), args.who))


if __name__ == "__main__":
    main()
