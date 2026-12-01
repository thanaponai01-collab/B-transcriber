"""Rough Cut 10x prototype harness (throwaway; built from runs/20261201-143000-apply-engines/scripts/bench.py).

    python scripts/rough_cut_10x/bench.py takeover            save the user's project, copy it to master.prproj,
                                                               worktree helper + UDT manifest (Premiere left running)
    python scripts/rough_cut_10x/bench.py restart NAME         fresh copy NAME.prproj of master, fresh Premiere on it
    python scripts/rough_cut_10x/bench.py run LABEL [JSON]     one cut_copy of the 1,195 list, experiment JSON, traced
    python scripts/rough_cut_10x/bench.py trace LABEL SECONDS  private bytes only (idle / close-reopen tests)
    python scripts/rough_cut_10x/bench.py restore              main helper + main panel + the user's project back

Every row and log line carries the cut count. Memory is Premiere's private bytes (commit), sampled every 1 s.
"""
from __future__ import annotations

import csv
import glob
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

WT = Path(__file__).resolve().parents[2]
MAIN = Path(r"E:\Me\5.Claude\Transcriber_v2")
sys.path.insert(0, str(WT))
from cutdeck import menu, screenshot  # noqa: E402
from cutdeck.helper_protocol import ask  # noqa: E402

OUT = WT / "output" / "rough-cut-10x"
OUT.mkdir(parents=True, exist_ok=True)
STATE = OUT / "state.json"
EXE = r"C:\Program Files\Adobe\Adobe Premiere Pro 2027\Adobe Premiere Pro.exe"
UDT_EXE = r"C:\Program Files\Adobe\Adobe UXP Developer Tools\Adobe UXP Developer Tools.exe"
UDT_WS = Path(os.path.expandvars(r"%APPDATA%\Adobe\Adobe UXP Developer Tool\plugins_workspace.json"))
UXP_LOGS = Path(os.path.expandvars(r"%APPDATA%\Adobe\Premiere Pro\Logs"))
SOURCE = "2026-11-29 22-31-35_Synced"
CUTS = MAIN / "output" / "premiere" / "f223c3497fe54d38a5dfc27c4196f062" / "cuts.json"


def state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(**kw):
    s = state(); s.update(kw); STATE.write_text(json.dumps(s, indent=1))


def call(command: str, **args):
    r = ask({"type": "premiere", "command": command, "args": args})
    if "result" not in r:
        raise RuntimeError(json.dumps(r)[:500])
    return r["result"]


def premiere() -> psutil.Process | None:
    for p in psutil.process_iter(["name"]):
        if p.info["name"] == "Adobe Premiere Pro.exe":
            return p
    return None


def helpers() -> list[psutil.Process]:
    out = []
    for p in psutil.process_iter(["name", "cmdline"]):
        if (p.info["name"] or "").lower() == "python.exe" and "cutdeck.helper" in " ".join(p.info["cmdline"] or []):
            out.append(p)
    return out


def commit_gb(p) -> float:
    return p.memory_info().private / 2**30


class Trace:
    """Premiere private bytes + working set every 1 s into trace-LABEL.csv (epoch seconds, so it lines up with logs)."""

    def __init__(self, label: str, cuts: int):
        self.path = OUT / f"trace-{label}.csv"
        self.cuts, self.rows, self.stop = cuts, [], threading.Event()
        self.t = threading.Thread(target=self.run, daemon=True)

    def run(self):
        while not self.stop.is_set():
            p = premiere()
            if p is None:
                self.rows.append((round(time.time(), 1), None, None, 0))
            else:
                try:
                    m = p.memory_info()
                    self.rows.append((round(time.time(), 1), round(m.private / 2**30, 3), round(m.rss / 2**30, 3), 1))
                except psutil.Error:
                    self.rows.append((round(time.time(), 1), None, None, 0))
            self.stop.wait(1.0)

    def __enter__(self):
        self.t.start(); return self

    def __exit__(self, *_):
        self.stop.set(); self.t.join()
        with open(self.path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["t", "private_gb", "ws_gb", "alive", "cuts"])
            for r in self.rows:
                w.writerow([*r, self.cuts])

    def summary(self) -> dict:
        priv = [r[1] for r in self.rows if r[1] is not None]
        return {"commit_before_gb": priv[0], "commit_after_gb": priv[-1], "commit_peak_gb": max(priv),
                "commit_added_gb": round(priv[-1] - priv[0], 3), "samples": len(self.rows),
                "alive": self.rows[-1][3] == 1}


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
        except Exception:
            pass
        time.sleep(step)
    return False


def settle(p, quiet=0.05, window=5, cap=300):
    """The same rule before every measured step: private bytes move under `quiet` GB over `window` s."""
    last = commit_gb(p)
    t0 = time.time()
    while time.time() - t0 < cap:
        time.sleep(window)
        now = commit_gb(p)
        if abs(now - last) < quiet:
            return round(time.time() - t0, 1)
        last = now
    return None


def udt_load():
    subprocess.run([sys.executable, str(Path(__file__).with_name("udt.py")), "click", "1540", "254"])


def start_helper(root: Path):
    log = open(OUT / f"helper-{root.name}.log", "a")
    subprocess.Popen([sys.executable, "-m", "cutdeck.helper", "--port", "7891", "--jobs-dir", str(root / "output" / "premiere")],
                     cwd=str(root), stdout=log, stderr=subprocess.STDOUT, creationflags=0x00000008)  # DETACHED_PROCESS
    if not wait(lambda: ask({"type": "premiere_status"}) is not None, 30, 1):
        sys.exit("helper did not start")


def set_udt(manifest: Path):
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower().startswith("adobe uxp developer"):
            try:
                p.kill()
            except psutil.Error:
                pass
    time.sleep(3)
    ws = json.loads(UDT_WS.read_text())
    ws["plugins"][0]["manifestPath"] = str(manifest)
    UDT_WS.write_text(json.dumps(ws, indent=1))
    subprocess.Popen([UDT_EXE])
    time.sleep(25)


def takeover():
    proj = call("list_project")["path"].replace("\\\\?\\", "")
    saved = call("save_project")
    master = OUT / "master.prproj"
    shutil.copyfile(proj, master)
    if not (OUT / "plugins_workspace.json.bak").exists():
        shutil.copyfile(UDT_WS, OUT / "plugins_workspace.json.bak")
    save_state(user_project=proj, user_saved=saved, master=str(master), took_over=time.time())
    for h in helpers():
        h.kill()
    time.sleep(2)
    start_helper(WT)
    set_udt(WT / "uxp" / "cutdeck" / "manifest.json")
    print(json.dumps(state()))


def newest_uxp_log() -> Path:
    return Path(max(glob.glob(str(UXP_LOGS / "UXPLogs_*.log")), key=os.path.getmtime))


def restart(name: str) -> dict:
    proj = OUT / f"{name}.prproj"
    shutil.copyfile(OUT / "master.prproj", proj)
    p = premiere()
    if p:
        p.kill(); p.wait(60); time.sleep(3)
    t0 = time.time()
    subprocess.Popen([EXE, str(proj)])
    if not wait(lambda: screenshot.premiere_window() and any(i["path"].startswith("Window > UXP Plugins") for i in menu.items()), 400):
        sys.exit("Premiere did not come up with its menu (a dialog may be open)")
    time.sleep(15)
    for _ in range(3):
        if connected():
            break
        udt_load()
        wait(connected, 30)
    if not connected():
        sys.exit("panel did not connect")
    got = call("list_project")["path"]
    if Path(got.replace("\\\\?\\", "")).resolve() != proj.resolve():
        sys.exit(f"open project is {got}, not {proj}")
    settled = settle(premiere())
    out = {"project": str(proj), "up_s": round(time.time() - t0, 1), "settle_s": settled,
           "commit_gb": round(commit_gb(premiere()), 2), "uxp_log": str(newest_uxp_log())}
    save_state(current=str(proj))
    return out


def guard_copy():
    proj = call("list_project")["path"]
    if "rough-cut-10x" not in proj:
        sys.exit(f"refusing: open project {proj} is not a rough-cut-10x copy")


def uxp_lines(since: float, until: float) -> list[str]:
    log = newest_uxp_log()
    keep = []
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if "CutDeck" not in line:
            continue
        try:
            t = time.mktime(time.strptime(line[1:20], "%Y-%m-%d_%H-%M-%S"))
        except ValueError:
            continue
        if since - 1 <= t <= until + 1:
            keep.append(line)
    return keep


def run(label: str, exp: dict) -> dict:
    guard_copy()
    cuts = json.loads(CUTS.read_text(encoding="utf-8"))
    n = len(cuts["cuts_frames"])
    p = premiere()
    settled = settle(p)
    t0 = time.time()
    err = None
    with Trace(label, n) as tr:
        try:
            r = call("cut_copy", sequence_name=SOURCE, cuts={"ticks_per_frame": cuts["ticks_per_frame"], "cuts_frames": cuts["cuts_frames"]},
                     result_name=f"10x {label}", experiment=exp)
        except Exception as e:  # never re-issued: the panel may still be working
            r, err = {}, str(e)[:500]
        time.sleep(3)
    t1 = time.time()
    lines = uxp_lines(t0, t1)
    (OUT / f"uxp-{label}.log").write_text("\n".join(lines), encoding="utf-8")
    out = {"label": label, "cuts": n, "experiment": exp, "settle_s": settled, "wall_s": round(t1 - t0 - 3, 2), **tr.summary(),
           "error": err, **{k: r.get(k) for k in ("removed_seconds", "splits", "undo_steps", "elapsed_seconds", "timings")},
           "slow_tx": [l.split("[console] ")[-1] for l in lines if "slow transaction" in l]}
    if not err:
        out["saved"] = bool(call("save_project"))
        shutil.copyfile(state()["current"], OUT / f"saved-{label}.prproj")
    with open(OUT / "results.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(out) + "\n")
    return out


def import_run(label: str, donor: str, seq_id: str) -> dict:
    """The conform prototype's live half: one import_sequences of an offline-compiled cut, traced like `run`."""
    guard_copy()
    before = call("list_project", depth=32)
    p = premiere()
    settled = settle(p)
    t0 = time.time()
    err = None
    with Trace(label, 1195) as tr:
        try:
            r = call("import_sequences", path=str(Path(donor).resolve()), sequence_ids=[seq_id])
        except Exception as e:
            r, err = {}, str(e)[:500]
        time.sleep(3)
    t1 = time.time()
    after = call("list_project", depth=32)
    out = {"label": label, "cuts": 1195, "route": "import", "settle_s": settled, "wall_s": round(t1 - t0 - 3, 2),
           **tr.summary(), "error": err, "result": r,
           "items_before": json.dumps(before).count('"name"'), "items_after": json.dumps(after).count('"name"')}
    (OUT / f"list-{label}.json").write_text(json.dumps({"before": before, "after": after}, indent=1), encoding="utf-8")
    if not err:
        out["saved"] = bool(call("save_project"))
        shutil.copyfile(state()["current"], OUT / f"saved-{label}.prproj")
    with open(OUT / "results.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(out) + "\n")
    return out


def trace(label: str, seconds: float) -> dict:
    with Trace(label, 0) as tr:
        time.sleep(seconds)
    return tr.summary()


def restore():
    s = state()
    for h in helpers():
        h.kill()
    time.sleep(2)
    p = premiere()
    if p:
        p.kill(); p.wait(60); time.sleep(3)
    shutil.copyfile(OUT / "plugins_workspace.json.bak", OUT / "ws-restore.json")
    set_udt(Path(json.loads((OUT / "plugins_workspace.json.bak").read_text())["plugins"][0]["manifestPath"]))
    start_helper(MAIN)
    subprocess.Popen([EXE, s["user_project"]])
    ok = wait(lambda: screenshot.premiere_window() and any(i["path"].startswith("Window > UXP Plugins") for i in menu.items()), 400)
    time.sleep(15)
    for _ in range(3):
        if connected():
            break
        udt_load()
        wait(connected, 30)
    print(json.dumps({"premiere_up": ok, "connected": connected(), "project": s["user_project"]}))


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:]
    if cmd == "takeover":
        takeover()
    elif cmd == "restart":
        print(json.dumps(restart(rest[0])))
    elif cmd == "run":
        print(json.dumps(run(rest[0], json.loads(rest[1]) if len(rest) > 1 else {})))
    elif cmd == "import":
        print(json.dumps(import_run(*rest[:3])))
    elif cmd == "trace":
        print(json.dumps(trace(rest[0], float(rest[1]))))
    elif cmd == "restore":
        restore()
