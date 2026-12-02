"""Apply-engine bakeoff harness (throwaway prototype; see PASS_LINE.md).

    python scripts/apply_engines/bench.py restart <project.prproj>   fresh Premiere on a project copy, panel open
    python scripts/apply_engines/bench.py fresh-copy <name>            copy editing-master.prproj to <name>.prproj
    python scripts/apply_engines/bench.py baseline <label>            one cut_copy of the 1,407 list, memory sampled
"""
from __future__ import annotations

import json, os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cutdeck import menu, screenshot  # noqa: E402
from cutdeck.helper_protocol import ask  # noqa: E402,F401

OUT = ROOT / "output" / "apply-engines"
EXE = r"C:\Program Files\Adobe\Adobe Premiere Pro 2027\Adobe Premiere Pro.exe"
PANEL = "Window > UXP Plugins > CutDeck"


def call(command: str, **args):
    return ask({"type": "premiere", "command": command, "args": args})["result"]


def premiere() -> psutil.Process | None:
    for p in psutil.process_iter(["name"]):
        if p.info["name"] == "Adobe Premiere Pro.exe":
            return p
    return None


def commit_gb(p: psutil.Process) -> float:
    return p.memory_info().private / 2**30


class Sampler:
    """Premiere's private bytes (commit) and working set every 0.5 s."""

    def __init__(self, p: psutil.Process):
        self.p, self.rows, self.stop = p, [], threading.Event()
        self.t = threading.Thread(target=self.run, daemon=True)

    def run(self):
        while not self.stop.is_set():
            m = self.p.memory_info()
            self.rows.append((time.time(), m.private / 2**30, m.rss / 2**30))
            time.sleep(0.5)

    def __enter__(self):
        self.t.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.t.join()

    def summary(self) -> dict:
        priv = [r[1] for r in self.rows]
        return {"commit_before_gb": round(priv[0], 2), "commit_after_gb": round(priv[-1], 2),
                "commit_peak_gb": round(max(priv), 2), "commit_added_gb": round(priv[-1] - priv[0], 2),
                "samples": len(priv)}


def connected() -> bool:
    try:
        return bool(ask({"type": "premiere_status"}).get("connected"))
    except Exception:
        return False


def wait(test, seconds: float, step: float = 2) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            if test():
                return True
        except RuntimeError:
            pass
        time.sleep(step)
    return False


def restart(project: str) -> dict:
    p = premiere()
    if p:
        p.kill()
        p.wait(60)
        time.sleep(3)
    t0 = time.time()
    subprocess.Popen([EXE, project])
    if not wait(lambda: screenshot.premiere_window() and any(i["path"].startswith("Window > UXP Plugins") for i in menu.items()), 400):
        sys.exit("Premiere did not come up with its menu (a dialog may be open)")
    time.sleep(15)
    # CutDeck is loaded from UXP Developer Tool, not installed: click its Load.
    for _ in range(3):
        if connected():
            break
        subprocess.run([sys.executable, str(Path(__file__).with_name("udt.py")), "click", "1540", "254"])
        wait(connected, 30)
    if not connected():
        sys.exit("panel did not connect")
    proj = call("list_project")["path"]
    if Path(proj.replace("\\\\?\\", "")).resolve() != Path(project).resolve():
        sys.exit(f"open project is {proj}, not {project}")
    # let Premiere finish loading media before measuring
    p = premiere()
    last = commit_gb(p)
    for _ in range(60):
        time.sleep(5)
        now = commit_gb(p)
        if abs(now - last) < 0.05:
            break
        last = now
    return {"project": proj, "up_s": round(time.time() - t0, 1), "commit_gb": round(commit_gb(p), 2)}


def fresh_copy(name: str) -> Path:
    dst = OUT / f"{name}.prproj"
    shutil.copyfile(OUT / os.environ.get("MASTER", "editing-master.prproj"), dst)
    return dst


def guard_copy():
    proj = call("list_project")["path"]
    if "apply-engines" not in proj:
        sys.exit(f"refusing: open project {proj} is not a bakeoff copy")


def baseline(label: str) -> dict:
    guard_copy()
    cuts = json.loads((OUT / os.environ.get("CUTS", "cuts-1407.json")).read_text())
    p = premiere()
    t0 = time.time()
    with Sampler(p) as s:
        r = call("cut_copy", sequence_name=os.environ.get("SOURCE", "Editing"), cuts=cuts, result_name=f"bake {label}")
    out = {"label": label, "wall_s": round(time.time() - t0, 2), **s.summary(),
           **{k: r.get(k) for k in ("cuts", "removed_seconds", "splits", "undo_steps", "elapsed_seconds", "timings")}}
    with open(OUT / "baseline.jsonl", "a") as f:
        f.write(json.dumps(out) + "\n")
    return out


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:]
    if cmd == "restart":
        print(json.dumps(restart(rest[0])))
    elif cmd == "fresh-copy":
        print(fresh_copy(rest[0]))
    elif cmd == "baseline":
        print(json.dumps(baseline(rest[0])))
