"""Three apply engines behind one function (throwaway prototype; PASS_LINE.md).

    apply(engine, source, cuts, result) -> report
      clone    today's cut_copy (the control)
      extract  duplicate the source, then per cut from last to first: set In/Out (UXP), Sequence > Extract (menu)
      addedit  duplicate the source, Add Edit to All Tracks at every cut edge (menu), then one batched
               remove + move: cut_copy of the razored copy, whose clone razor then finds no edge inside a clip

A journal (output/apply-engines/journal-<result>.json) keyed by the list's hash records progress, so a killed
run resumes from the same list:  python scripts/apply_engines/engines.py resume <result>
"""
from __future__ import annotations

import hashlib
import json, os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
import bench  # noqa: E402
from cutdeck import menu  # noqa: E402

call = bench.call
JOURNALS = bench.OUT


def list_hash(cuts: dict) -> str:
    return hashlib.sha256(json.dumps(cuts, sort_keys=True).encode()).hexdigest()[:16]


def until(test, cap=5.0) -> bool:
    t = time.perf_counter()
    while time.perf_counter() - t < cap:
        if test():
            return True
    return False


class Journal:
    def __init__(self, result: str, engine: str, source: str, cuts: dict):
        self.path = JOURNALS / f"journal-{result}.json"
        self.data = {"engine": engine, "source": source, "result": result, "list": list_hash(cuts), "done": 0, "stage": "start"}
        if self.path.exists():
            old = json.loads(self.path.read_text())
            if old["list"] != self.data["list"] or old["engine"] != engine:
                raise SystemExit(f"journal {self.path.name} is for another list or engine")
            self.data = old

    def save(self, **kw):
        self.data.update(kw)
        self.path.write_text(json.dumps(self.data))


def end_of(seq: str) -> int:
    return int(call("read_timeline", sequence=seq, tracks=["A1"], from_ticks="0", to_ticks="1")["end_ticks"])


def focus_once(seq: str):
    call("open_sequence", sequence=seq)
    call("menu_command", path="Edit > Deselect All", sequence=seq)


def ensure_copy(j: Journal, source: str, result: str):
    names = {s["name"] for s in call("list_project")["sequences"]}
    if result not in names:
        if j.data["done"]:
            raise SystemExit(f"journal says {j.data['done']} done but {result} is gone")
        call("duplicate_sequence", sequence_name=source, result_name=result)
    j.save(stage="copied")


def apply_extract(source: str, cuts: dict, result: str, j: Journal) -> dict:
    tpf = int(cuts["ticks_per_frame"])
    spans = sorted(cuts["cuts_frames"], reverse=True)  # back to front
    ensure_copy(j, source, result)
    if not os.environ.get("NOPREFLIGHT") and j.data["done"] == 0:
        import preflight  # before focus_once: its Edit > Deselect All would clear a planted selection
        preflight.check(result)
    focus_once(result)
    end0 = end_of(source)
    # Resume: the copy's end says how many cuts (taken from the back) are already out.
    removed, done = 0, 0
    end_now = end_of(result)
    while done < len(spans) and end0 - removed > end_now:
        a, b = spans[done]
        removed += (b - a) * tpf
        done += 1
    if end0 - removed != end_now:
        raise SystemExit(f"copy end {end_now} matches no prefix of the list (journal {j.data['done']})")
    j.save(done=done, stage="extract")
    t_edit = time.perf_counter()
    retries = 0

    def active_end():  # read_sequence (7 ms) instead of a ranged read_timeline (94 ms): the copy is the open sequence
        return int(call("read_sequence")["end_ticks"])
    for i in range(done, len(spans)):
        a, b = spans[i]
        # A UXP Out mark is exclusive here: Extract removed [In, Out) in the one-cut probe (Out = b-1 removed 7 of 8 frames).
        call("set_in_out", sequence=result, in_ticks=str(a * tpf), out_ticks=str(b * tpf))
        e0 = end_now
        menu.invoke("Sequence > Extract")
        for wait_s in (5, 15, 30):  # a Premiere auto-save swallowed one post (live 15:18:28)
            if until(lambda: active_end() != e0, wait_s):
                break
            retries += 1
            menu.invoke("Sequence > Extract")
        else:
            raise SystemExit(f"extract {i} ({a}-{b}) did not land in 4 posts")
        end_now = active_end()
        if e0 - end_now != (b - a) * tpf:
            raise SystemExit(f"extract {i} ({a}-{b}) removed {(e0 - end_now) / tpf} frames, want {b - a}")
        j.save(done=i + 1)
    j.save(stage="done")
    return {"edit_s": round(time.perf_counter() - t_edit, 2), "retries": retries, "resumed_at": done}


def apply_addedit(source: str, cuts: dict, result: str, j: Journal) -> dict:
    tpf = int(cuts["ticks_per_frame"])
    razored = result + " razored"
    end0 = end_of(source)
    edges = sorted({e for a, b in cuts["cuts_frames"] for e in (a * tpf, b * tpf) if 0 < e < end0})
    ensure_copy(j, source, razored)
    focus_once(razored)
    t_edit = time.perf_counter()
    retries = 0
    have = {int(c["start_ticks"]) for c in call("read_timeline", sequence=razored, tracks=["A1"])["tracks"][0]["clips"]}
    todo = [e for e in edges if e not in have]  # resume: edges already cut on A1 are skipped
    if j.data["stage"] in ("start", "copied", "razor"):
        j.save(stage="razor", done=len(edges) - len(todo))

        def spans(e):  # clips that strictly contain e, on any track
            r = call("read_timeline", sequence=razored, from_ticks=str(e - tpf), to_ticks=str(e + tpf))
            return [c for t in r["tracks"] for c in t["clips"] if int(c["start_ticks"]) < e < int(c["end_ticks"])]
        for k, e in enumerate(todo):
            if not spans(e):  # nothing to cut here (a gap, or already cut on every track)
                j.save(done=len(edges) - len(todo) + k + 1)
                continue
            call("set_playhead", sequence=razored, ticks=str(e))
            menu.invoke("Sequence > Add Edit to All Tracks")
            for wait_s in (5, 15, 30):  # a Premiere auto-save swallowed one post (live 15:18:28)
                if until(lambda: not spans(e), wait_s):
                    break
                retries += 1
                call("set_playhead", sequence=razored, ticks=str(e))
                menu.invoke("Sequence > Add Edit to All Tracks")
            else:
                raise SystemExit(f"add edit at {e} did not land in 4 posts")
            j.save(done=len(edges) - len(todo) + k + 1)
        j.save(stage="batch")
    razor_s = time.perf_counter() - t_edit
    names = {s["name"] for s in call("list_project")["sequences"]}
    r = {}
    if result not in names:
        r = call("cut_copy", sequence_name=razored, cuts=cuts, result_name=result)
    j.save(stage="done")
    return {"razor_s": round(razor_s, 2), "edges": len(edges), "edges_todo_at_start": len(todo), "had_on_a1": len(have), "retries": retries, "batch": {k: r.get(k) for k in ("splits", "undo_steps", "elapsed_seconds", "timings")}}


def apply(engine: str, source: str, cuts: dict, result: str) -> dict:
    bench.guard_copy()
    p = bench.premiere()
    t0 = time.perf_counter()
    with bench.Sampler(p) as s:
        if engine == "clone":
            r = call("cut_copy", sequence_name=source, cuts=cuts, result_name=result)
            detail = {k: r.get(k) for k in ("splits", "undo_steps", "elapsed_seconds", "timings")}
        else:
            j = Journal(result, engine, source, cuts)
            detail = (apply_extract if engine == "extract" else apply_addedit)(source, cuts, result, j)
    wall = time.perf_counter() - t0
    n = len(cuts["cuts_frames"])
    return {"engine": engine, "result": result, "cuts": n, "wall_s": round(wall, 2), "s_per_cut": round(wall / n, 4),
            **s.summary(), "mb_per_cut": round(1024 * (s.rows[-1][1] - s.rows[0][1]) / n, 2), "detail": detail}


def subset(cuts: dict, n: int) -> dict:
    return {"ticks_per_frame": cuts["ticks_per_frame"], "cuts_frames": cuts["cuts_frames"][:n]}


if __name__ == "__main__":
    full = json.loads((bench.OUT / os.environ.get("CUTS", "cuts-1407.json")).read_text())
    cmd = sys.argv[1]
    if cmd == "run":  # run ENGINE N RESULT [SOURCE]
        engine, n, result = sys.argv[2], int(sys.argv[3]), sys.argv[4]
        source = sys.argv[5] if len(sys.argv) > 5 else os.environ.get("SOURCE", "Editing")
        out = apply(engine, source, subset(full, n), result)
        with open(bench.OUT / "ladder.jsonl", "a") as f:
            f.write(json.dumps(out) + "\n")
        print(json.dumps(out))
    elif cmd == "resume":  # resume RESULT
        jd = json.loads((JOURNALS / f"journal-{sys.argv[2]}.json").read_text())
        n = None
        for k in (10, 100, 1000, 1407):
            if list_hash(subset(full, k)) == jd["list"]:
                n = k
        out = apply(jd["engine"], jd["source"], subset(full, n), jd["result"])
        out["resumed"] = True
        with open(bench.OUT / "ladder.jsonl", "a") as f:
            f.write(json.dumps(out) + "\n")
        print(json.dumps(out))
