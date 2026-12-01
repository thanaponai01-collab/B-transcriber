"""Time one round trip of each per-cut operation N times on a copy of Editing (rt copy).

A menu round trip counts only once a read shows the edit landed (Extract: sequence end moved;
Add Edit: one more clip on A1 near the playhead). Two menu variants: the helper's menu_command
(focuses the timeline every call) and a raw WM_COMMAND post from here with focus set once.

    python scripts/apply_engines/roundtrip.py [N]
"""
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
import bench  # noqa: E402
from cutdeck import menu  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 100
TPF = 8467200000
SEQ = f"rt Editing {int(time.time())}"
call = bench.call


def end_ticks() -> int:
    return int(call("read_sequence")["end_ticks"])


def a1_count(at: int) -> int:
    r = call("read_timeline", sequence=SEQ, tracks=["A1"], from_ticks=str(at - 5 * TPF), to_ticks=str(at + 5 * TPF))
    return sum(len(t["clips"]) for t in r["tracks"])


def until(test, cap=5.0):
    t = time.perf_counter()
    while time.perf_counter() - t < cap:
        if test():
            return True
    return False


def stats(xs):
    xs = sorted(xs)
    return {"n": len(xs), "median_ms": round(1000 * statistics.median(xs), 1), "p10_ms": round(1000 * xs[len(xs) // 10], 1),
            "p90_ms": round(1000 * xs[9 * len(xs) // 10], 1), "first_ms": None}


def main():
    global SEQ
    bench.guard_copy()
    names = {s["name"] for s in call("list_project")["sequences"]}
    if SEQ not in names:
        call("duplicate_sequence", sequence_name="Editing", result_name=SEQ)
    call("open_sequence", sequence=SEQ)
    out = {}
    misses = []
    # points well inside the 2 h clip, back to front, 10 s apart
    pts = [int(7000 * 254016000000) - i * 10 * 254016000000 for i in range(N + 1)]
    pts = [p - p % TPF for p in pts]

    t = []
    for p in pts[:N]:
        s = time.perf_counter(); call("set_playhead", ticks=str(p)); t.append(time.perf_counter() - s)
    out["set_playhead"] = stats(t)

    t = []
    for p in pts[:N]:
        s = time.perf_counter(); call("set_in_out", in_ticks=str(p), out_ticks=str(p + 2 * TPF)); t.append(time.perf_counter() - s)
    out["set_in_out"] = stats(t)

    t = []
    for _ in range(N):
        s = time.perf_counter(); end_ticks(); t.append(time.perf_counter() - s)
    out["read_sequence (landing check)"] = stats(t)

    # Extract, helper menu_command (refocus every call), landing = end moved
    S = 254016000000

    def extract_loop(label, run, first_focus=None):
        pts[:] = [p - 2 * S for p in pts]
        t, first = [], None
        if first_focus:
            first_focus()
        for i, p in enumerate(pts[:N]):
            call("set_in_out", in_ticks=str(p), out_ticks=str(p + TPF))
            e0 = end_ticks()
            s = time.perf_counter()
            run("Sequence > Extract")
            ok = until(lambda: end_ticks() != e0)
            d = time.perf_counter() - s
            if not ok:
                misses.append({"loop": label, "i": i, "at": p})
                run("Sequence > Extract")
                if not until(lambda: end_ticks() != e0):
                    raise SystemExit(f"{label}: extract {i} did not land twice")
                continue
            if i == 0:
                first = d
            else:
                t.append(d)
        out[label] = {**stats(t), "first_ms": round(1000 * first, 1)}

    extract_loop("extract menu_command", lambda path: call("menu_command", path=path, sequence=SEQ))
    extract_loop("extract raw post (focus once)", lambda path: menu.invoke(path),
                 first_focus=lambda: call("menu_command", path="Edit > Deselect All", sequence=SEQ))

    def addedit_loop(label, run, first_focus=None):
        pts[:] = [p - 2 * S for p in pts]
        t, first = [], None
        if first_focus:
            first_focus()
        for i, p in enumerate(pts[:N]):
            p = p - 3 * TPF  # off the extract seams
            call("set_playhead", ticks=str(p))
            c0 = a1_count(p)
            s = time.perf_counter()
            run("Sequence > Add Edit to All Tracks")
            ok = until(lambda: a1_count(p) != c0)
            d = time.perf_counter() - s
            if not ok:
                misses.append({"loop": label, "i": i, "at": p, "playhead": call("read_timeline", sequence=SEQ, tracks=["A1"], from_ticks=str(p), to_ticks=str(p + TPF))["playhead_ticks"]})
                call("set_playhead", ticks=str(p)); run("Sequence > Add Edit to All Tracks")
                if not until(lambda: a1_count(p) != c0):
                    raise SystemExit(f"{label}: add edit {i} at {p} did not land twice")
                continue
            if i == 0:
                first = d
            else:
                t.append(d)
        out[label] = {**stats(t), "first_ms": round(1000 * first, 1)}

    SEQ = SEQ + " ae"
    call("duplicate_sequence", sequence_name="Editing", result_name=SEQ)
    call("open_sequence", sequence=SEQ)
    addedit_loop("addedit menu_command", lambda path: call("menu_command", path=path, sequence=SEQ))
    addedit_loop("addedit raw post (focus once)", lambda path: menu.invoke(path),
                 first_focus=lambda: call("menu_command", path="Edit > Deselect All", sequence=SEQ))
    t = []
    for p in pts[:N]:
        s = time.perf_counter(); a1_count(p); t.append(time.perf_counter() - s)
    out["read_timeline A1 10 s window (landing check)"] = stats(t)
    out["misses"] = misses
    (bench.OUT / "roundtrip.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
