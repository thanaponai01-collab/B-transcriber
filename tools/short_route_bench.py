"""Measure how a Short is derived from a parent sequence, route by route, on a scratch project.

Every Premiere call goes through the helper exactly as an agent's MCP tool does (helper_protocol.ask).
After each call it records wall time and Premiere's process counters (private bytes, working set,
handles, GDI and USER objects); the helper's own command log gives the panel calls behind it.

    python tools/short_route_bench.py --route D --n 5 --parent yt --template "TT template" \
        --pieces pieces.json --out output/short-bench/D-5.jsonl

Routes (see the PR for the numbers):
  D  paste_from per piece into a copy of the template (today's fallback)
  A  make_subsequence of the span, cut_copy to the pieces, arrange into story order, one
     paste_from of the whole result into a copy of the template, temporaries removed
  replay  the fixed replay for the speed loop (docs/rsi-cutdeck-speed-prompt.md): read, ranged
     read, audio-only read, transcript, select, (with --frames) export_frame, (with --menu) menu_command and (with --cut) cut_copy cases on one large and
     one small sequence of a COPIED project, --runs times each, every variant in turn within a
     run (order flipped each run). A variant adds arguments to commands, so an experiment keeps
     its old and new path in one panel:
         python tools/short_route_bench.py --route replay --large yt --small "TT small" \
             --runs 5 --variant 'new={"read_timeline": {"reader": "batched"}}' --out out.jsonl
     Prints medians and spread per case and variant, the panel's own `timings`, and whether
     each variant's answers equal the first variant's.
Needs psutil (pip install psutil), which requirements.txt leaves out. Never saves, never exports
(cut_copy saves the project itself); the caller saves the scratch project when it wants a .prproj to read.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import statistics
import sys
import time
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cutdeck.commands.pieces import _commit_free_gb  # noqa: E402
from cutdeck.helper_protocol import ask  # noqa: E402

PIECE = " (CutDeck piece)"


def premiere_pid() -> int | None:
    for p in psutil.process_iter(["name"]):
        if p.info["name"] == "Adobe Premiere Pro.exe":
            return p.pid
    return None


def counters(pid: int | None) -> dict:
    if pid is None or not psutil.pid_exists(pid):
        return {"alive": False}
    p = psutil.Process(pid)
    mem = p.memory_info()
    handle = ctypes.windll.kernel32.OpenProcess(0x0400 | 0x0010, False, pid)  # QUERY_INFORMATION | VM_READ
    try:
        gdi = ctypes.windll.user32.GetGuiResources(handle, 0)
        user = ctypes.windll.user32.GetGuiResources(handle, 1)
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)
    return {"alive": True, "private_mb": round(mem.private / 2**20), "ws_mb": round(mem.rss / 2**20),
            "handles": p.num_handles(), "gdi": gdi, "user": user}


class Bench:
    def __init__(self, out: Path, route: str, n: int):
        self.out, self.route, self.n = out, route, n
        self.pid = premiere_pid()
        self.calls = 0
        out.parent.mkdir(parents=True, exist_ok=True)
        self.log = out.open("a", encoding="utf-8")
        self.row({"event": "baseline", **counters(self.pid), "items": self.items()})

    def row(self, record: dict) -> None:
        self.log.write(json.dumps({"route": self.route, "n": self.n, "t": time.time(), **record}, ensure_ascii=False) + "\n")
        self.log.flush()

    def items(self) -> int | None:
        try:
            project = ask({"type": "premiere", "command": "list_project", "args": {"depth": 9}})["result"]
        except Exception:
            return None
        return sum(1 for _ in _walk(project))

    def __call__(self, command: str, args: dict, step: str = "") -> dict:
        self.calls += 1
        start = time.perf_counter()
        try:
            result, error = ask({"type": "premiere", "command": command, "args": args})["result"], None
        except Exception as exc:  # recorded, then raised: a route stops at its first failure
            result, error = None, str(exc)
        seconds = round(time.perf_counter() - start, 3)
        after = counters(self.pid)
        self.row({"event": "call", "i": self.calls, "command": command, "step": step, "s": seconds,
                  "ok": error is None, "error": error, **after,
                  "items": self.items() if after.get("alive") else None,
                  "summary": _summary(result)})
        print(f"{self.calls:3d} {command:18s} {step:14s} {seconds:7.2f}s {'OK ' if error is None else 'ERR'} "
              f"priv {after.get('private_mb')} MB h {after.get('handles')} gdi {after.get('gdi')} user {after.get('user')}"
              + (f"  {error[:120]}" if error else ""), flush=True)
        if error:
            raise RuntimeError(f"{command} ({step}): {error}")
        return result


def _walk(node):
    for child in (node or {}).get("items") or []:
        yield child
        yield from _walk(child)


def _summary(result):
    if not isinstance(result, dict):
        return None
    return {k: result[k] for k in ("name", "clips", "missing", "unexpected", "left_at_park", "end_ticks", "steps",
                                   "cuts", "splits", "removed", "sequence") if k in result}


def clips(timeline: dict) -> list[list]:
    return sorted([t["id"][0], int(t["id"][1:]), int(c["start_ticks"]), int(c["end_ticks"]), int(c["in_ticks"])]
                  for t in timeline["tracks"] for c in t["clips"])


def plan(parent: dict, pieces: list[tuple[int, int]], at: int) -> list[list]:
    """Where every parent clip inside each piece should sit in the Short, pieces in play order."""
    out = []
    for a, b in pieces:
        for k, n, s, e, i in clips(parent):
            if s < b and e > a:
                lo, hi = max(s, a), min(e, b)
                out.append([k, n, at + lo - a, at + hi - a, i + lo - s])
        at += b - a
    return sorted(out)


def route_d(call, parent, template, short, pieces, at):
    call("duplicate_sequence", {"sequence_name": template, "result_name": short}, "template")
    for j, (a, b) in enumerate(pieces):
        out = call("paste_from", {"source": parent, "in_ticks": str(a), "out_ticks": str(b), "target": short,
                                  "at_ticks": str(at), "per_piece_reason": "route D baseline (short_route_bench)"},
                   f"piece {j + 1}")
        if j >= 2 and out.get("fallback") != "route D baseline (short_route_bench)":
            raise RuntimeError("paste_from did not report the per-piece fallback")
        at += b - a


def route_a(call, parent, template, short, pieces, at, tpf):
    span = (min(a for a, _ in pieces), max(b for _, b in pieces))
    sub = f"{short} span{PIECE}"
    call("make_subsequence", {"sequence": parent, "in_ticks": str(span[0]), "out_ticks": str(span[1]),
                              "result_name": sub}, "subsequence")
    # Cut the span to the pieces (keep_words' engine, with exact frames instead of word pauses).
    kept = sorted((a - span[0], b - span[0]) for a, b in pieces)
    cuts, edge = [], 0
    for a, b in kept:
        if a > edge:
            cuts.append([edge // tpf, a // tpf])
        edge = b
    if edge < span[1] - span[0]:
        cuts.append([edge // tpf, (span[1] - span[0]) // tpf])
    cut = f"{short} cut{PIECE}"
    call("cut_copy", {"sequence_name": sub, "result_name": cut,
                      "cuts": {"ticks_per_frame": str(tpf), "cuts_frames": cuts}}, "cut")
    # Kept pieces now play back to back in time order; arrange puts them in play order.
    where, t = {}, 0
    for a, b in kept:
        where[(a, b)] = (t, t + b - a)
        t += b - a
    order = [where[(a - span[0], b - span[0])] for a, b in pieces]
    source = cut
    if order != sorted(order):
        source = f"{short} order{PIECE}"
        call("arrange", {"sequence": cut, "result_name": source,
                         "blocks": [{"from_ticks": str(f), "to_ticks": str(e)} for f, e in order]}, "arrange")
    call("duplicate_sequence", {"sequence_name": template, "result_name": short}, "template")
    call("paste_from", {"source": source, "in_ticks": "0", "out_ticks": str(t), "target": short,
                        "at_ticks": str(at)}, "paste whole")
    for name in dict.fromkeys([sub, cut, source]):
        call("remove_piece", {"name": name}, "remove temp")


# ---- the fixed replay -------------------------------------------------------------------------

# Fields that differ between two identical reads (clocks, selection, playhead, which is active)
# or that a run names itself; everything else in an answer must be equal across variants.
VOLATILE = frozenset({"timings", "elapsed_seconds", "selected", "playhead_ticks", "active", "full_path"})


def normalise(answer, names=()):
    if isinstance(answer, dict):
        return {k: normalise(v, names) for k, v in answer.items() if k not in VOLATILE}
    if isinstance(answer, list):
        return [normalise(v, names) for v in answer]
    if isinstance(answer, str):
        for n in names:
            answer = answer.replace(n, "<run name>")
    return answer


def pixels_sha256(png: Path) -> str:
    """A PNG's decoded pixels, hashed. Premiere writes fresh XMP ids and times into every frame it
    exports, so the same frame's file bytes differ run to run (live 2026-11-29); its pixels do not."""
    from PIL import Image
    with Image.open(png) as image:
        return hashlib.sha256(image.convert("RGBA").tobytes()).hexdigest()


def fingerprint(answer, names=()) -> str:
    return hashlib.sha256(json.dumps(normalise(answer, names), sort_keys=True, default=str).encode()).hexdigest()[:16]


def replay_cases(large: dict, small: dict, with_cut: bool, with_menu: bool = False,
                 with_frames: bool = False) -> list[dict]:
    """The set list. Each case: a name, the command, its arguments; a cut case also a cleanup.
    Built from one read of each sequence, so every run asks exactly the same thing."""
    mid, minute = int(large["end_ticks"]) // 2, 60 * 254016000000
    audio = [t["id"] for t in large["tracks"] if t["kind"] == "audio"]
    # 20 clips spread over the large sequence's busiest tracks: a select an agent makes after a read
    ids = [c["id"] for t in large["tracks"] for c in t["clips"][:: max(1, len(t["clips"]) // 4)]][:20]
    cases = [
        {"case": "read_large", "command": "read_timeline", "args": {"sequence": large["name"]}},
        {"case": "read_large_range", "command": "read_timeline",
         "args": {"sequence": large["name"], "from_ticks": str(mid), "to_ticks": str(mid + minute)}},
        {"case": "read_large_audio", "command": "read_timeline", "args": {"sequence": large["name"], "tracks": audio}},
        {"case": "read_small", "command": "read_timeline", "args": {"sequence": small["name"]}},
        {"case": "transcript_large", "command": "timeline_transcript", "args": {"sequence": large["name"]}},
        {"case": "transcript_small", "command": "timeline_transcript", "args": {"sequence": small["name"]}},
        {"case": "select_large", "command": "select_clips", "args": {"sequence": large["name"], "clips": ids},
         "cleanup": [("select_clips", {"sequence": large["name"], "clips": []})]},
    ]
    if with_frames:  # export_frame at fixed times (PNG hashed, then deleted), and set_playhead on the same
        # sequence: the round trip and sequence lookup a many-frames-in-one-call command could save
        end = int(small["end_ticks"])
        cases += [{"case": f"frame_small_{k}", "command": "export_frame", "frame": True,
                   "args": {"sequence": small["name"], "ticks": str(end * (2 * k + 1) // 10)}} for k in range(5)]
        cases.append({"case": "playhead_small", "command": "set_playhead",
                      "args": {"sequence": small["name"], "ticks": str(end // 2)}})
    if with_menu:  # the menu route with timeline focus; brings Premiere to the front, changes only the selection
        cases.append({"case": "menu_small", "command": "menu_command",
                      "args": {"path": "Edit > Deselect All", "sequence": small["name"]}})
    if with_cut:  # two one-second cuts in the small sequence's first half; the copy is removed after
        tpf, end = int(small["ticks_per_frame"]), int(small["end_ticks"])
        fps = round(254016000000 / tpf)
        frames = end // tpf
        cuts = [[frames // 6, frames // 6 + fps], [frames // 3, frames // 3 + fps]]
        cases.append({"case": "cut_small", "command": "cut_copy", "result": True,
                      "args": {"sequence_name": small["name"],
                               "cuts": {"ticks_per_frame": str(tpf), "cuts_frames": cuts}}})
    return cases


def _merge(args: dict, extra: dict) -> dict:
    return {**args, **extra}


def run_replay(a) -> int:
    variants = [("base", {})]
    for spec in a.variant:
        name, _, body = spec.partition("=")
        variants.append((name, json.loads(body or "{}")))
    if a.base_variant is not None:
        variants[0] = ("base", json.loads(a.base_variant))
    out = a.out.open("a", encoding="utf-8")
    pid = premiere_pid()

    def row(record):
        out.write(json.dumps({"t": time.time(), **record}, ensure_ascii=False, default=str) + "\n")
        out.flush()

    def call(command, args):
        start = time.perf_counter()
        result = ask({"type": "premiere", "command": command, "args": args})["result"]
        return result, round(time.perf_counter() - start, 4)

    large, _ = call("read_timeline", {"sequence": a.large})
    small, _ = call("read_timeline", {"sequence": a.small})
    cases = [c for c in replay_cases(large, small, a.cut, a.menu, a.frames) if not a.cases or c["case"] in a.cases]
    row({"event": "setup", "large": a.large, "small": a.small, "variants": variants, "cases": [c["case"] for c in cases],
         "large_clips": sum(len(t["clips"]) for t in large["tracks"]),
         "small_clips": sum(len(t["clips"]) for t in small["tracks"]), "commit_free_gb": _commit_free_gb(),
         **counters(pid)})
    print(f"large {a.large}: {sum(len(t['clips']) for t in large['tracks'])} clips; "
          f"small {a.small}: {sum(len(t['clips']) for t in small['tracks'])} clips; commit free {_commit_free_gb():.1f} GB")
    times: dict = {}
    first: dict = {}
    equal: dict = {}
    for run in range(a.runs):
        order = variants if run % 2 == 0 else variants[::-1]
        row({"event": "run", "run": run, "commit_free_gb": _commit_free_gb(), **counters(pid)})
        for case in cases:
            for vname, extra in order:
                args = _merge(case["args"], extra.get(case["command"], {}))
                names = ()
                if case.get("result"):
                    result_name = f"replay {case['case']} {vname} {run} {time.strftime('%H%M%S')}"
                    args["result_name"] = result_name
                    names = (result_name,)
                try:
                    result, seconds = call(case["command"], args)
                    error = None
                except Exception as exc:
                    result, seconds, error = None, None, str(exc)
                if case.get("frame") and error is None:  # the frame's pixels stand in for its path
                    png = Path(result.pop("path"))
                    result["pixels_sha256"] = pixels_sha256(png)
                    result.pop("bytes", None)  # the file size moves with Premiere's XMP metadata
                    png.unlink()
                for command, cleanup in case.get("cleanup", []):
                    call(command, cleanup)
                if case.get("result") and error is None:
                    call("open_sequence", {"sequence": a.small})
                    call("remove_rough_cuts", {"sequences": [names[0]]})
                fp = fingerprint(result, names) if error is None else None
                key = (case["case"], vname)
                if error is None:
                    times.setdefault(key, []).append(seconds)
                first.setdefault((case["case"], vname), fp)
                base_fp = first.get((case["case"], variants[0][0]))
                if base_fp is not None and fp is not None:
                    equal.setdefault(key, True)
                    equal[key] = equal[key] and fp == base_fp
                panel = (result or {}).get("timings") if isinstance(result, dict) else None
                if panel is None and isinstance(result, dict) and isinstance(result.get("cut_copy"), dict):
                    panel = result["cut_copy"].get("timings")
                row({"event": "call", "run": run, "case": case["case"], "variant": vname, "command": case["command"],
                     "s": seconds, "ok": error is None, "error": error, "fingerprint": fp, "timings": panel,
                     "bytes": len(json.dumps(result, default=str)) if result is not None else None})
                print(f"run {run} {case['case']:18} {vname:10} {seconds if seconds is not None else 'ERR':>8}"
                      f"  {fp}  {(error or '')[:100]}", flush=True)
    row({"event": "end", "commit_free_gb": _commit_free_gb(), **counters(pid)})
    print()
    print(f"{'case':18} {'variant':10} {'n':>3} {'median':>8} {'min':>8} {'max':>8} {'spread%':>8}  answers")
    summary = {}
    for case in cases:
        for vname, _ in variants:
            s = times.get((case["case"], vname), [])
            if not s:
                print(f"{case['case']:18} {vname:10}   0  (every run failed)")
                continue
            med = statistics.median(s)
            spread = 100 * (max(s) - min(s)) / med if med else 0
            same = "equal" if equal.get((case["case"], vname)) else "DIFFER"  # to the base's first answer
            summary[f"{case['case']}/{vname}"] = {"n": len(s), "median": med, "min": min(s), "max": max(s), "answers": same}
            print(f"{case['case']:18} {vname:10} {len(s):3} {med:8.3f} {min(s):8.3f} {max(s):8.3f} {spread:7.0f}%  {same}")
    row({"event": "summary", "summary": summary})
    return 0 if all(v["answers"] != "DIFFER" for v in summary.values()) else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--route", choices=["A", "D", "replay"], required=True)
    ap.add_argument("--n", type=int)
    ap.add_argument("--parent")
    ap.add_argument("--template")
    ap.add_argument("--pieces", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--at", type=int, default=0)
    ap.add_argument("--large", help="replay: the large sequence")
    ap.add_argument("--small", help="replay: the small sequence")
    ap.add_argument("--runs", type=int, default=5, help="replay: runs per variant")
    ap.add_argument("--variant", action="append", default=[],
                    help='replay: NAME={"command": {extra args}}; repeat for more')
    ap.add_argument("--base-variant", help="replay: extra args for the base variant, as JSON")
    ap.add_argument("--cases", nargs="*", help="replay: only these cases")
    ap.add_argument("--cut", action="store_true", help="replay: add the cut_copy case (saves the project)")
    ap.add_argument("--frames", action="store_true", help="replay: add export_frame cases (PNGs deleted after) and a set_playhead reference")
    ap.add_argument("--menu", action="store_true", help="replay: add a menu_command case (Edit > Deselect All, timeline focus; takes the foreground)")
    a = ap.parse_args(argv)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.route == "replay":
        if not (a.large and a.small):
            ap.error("replay needs --large and --small")
        return run_replay(a)
    if None in (a.n, a.parent, a.template, a.pieces):
        ap.error("routes A and D need --n, --parent, --template and --pieces")
    pieces = [(int(p["from_ticks"]), int(p["to_ticks"])) for p in json.loads(a.pieces.read_text())][: a.n]
    short = f"bench {a.route} N{a.n} {time.strftime('%H%M%S')}"
    bench = Bench(a.out, a.route, a.n)
    parent = ask({"type": "premiere", "command": "read_timeline", "args": {"sequence": a.parent}})["result"]
    tpf = int(parent["ticks_per_frame"])
    started = time.perf_counter()
    error = None
    try:
        if a.route == "D":
            route_d(bench, a.parent, a.template, short, pieces, a.at)
        else:
            route_a(bench, a.parent, a.template, short, pieces, a.at, tpf)
    except Exception as exc:
        error = str(exc)
    total = round(time.perf_counter() - started, 2)
    result = {"event": "done", "short": short, "total_s": total, "calls": bench.calls, "error": error,
              **counters(bench.pid)}
    if error is None:
        template = ask({"type": "premiere", "command": "read_timeline", "args": {"sequence": a.template}})["result"]
        got = ask({"type": "premiere", "command": "read_timeline", "args": {"sequence": short}})["result"]
        own = clips(template)
        want = plan(parent, pieces, a.at)
        # a template clip the paste overwrote leaves a piece of itself: the template's, not the Short's
        have = [c for c in clips(got) if not any(o[:2] == c[:2] and o[2] <= c[2] and c[3] <= o[3]
                                                 and c[4] - o[4] == c[2] - o[2] for o in own)]
        result.update({"missing": [c for c in want if c not in have][:20], "unexpected": [c for c in have if c not in want][:20],
                       "exact": want == have, "planned_clips": len(want)})
    bench.row(result)
    print(json.dumps(result, ensure_ascii=False)[:2000])
    return 0 if error is None and result.get("exact") else 1


if __name__ == "__main__":
    raise SystemExit(main())
