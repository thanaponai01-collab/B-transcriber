"""Issue 324 B8 live check: multicam_cut repeats the cut list of run 20261203-131817-multicam-srt-focus,
and counts what it does to the user's foreground and how long each cut takes.

With another app in front, on the open fixture copy holding an unswitched multicam edit sequence, it runs
premiere_multicam_cut once (cameras 2 / 1 / 2 at 0 / 3 / 7 s) while a thread polls the foreground window
every 10 ms. It prints the saved camera per segment against that run's, how often Premiere took the
foreground (a change to another app, such as the user's click, is not counted), and the wall time per cut. Run it on the trunk helper first for the baseline (Premiere comes to the front at
the first switch and stays, so a poll sees 1 grab however many follow; the code takes 2 per
switch), then on B8 with the multicam ids proved (target: 0 grabs, native_switches 3).

    python tools/premiere/multicam_scenario.py --sequence "FT mc edit" [--out run.json]

It exits 1 when a segment's camera differs from the reference run. The run saves the project and leaves
the cuts: open a fresh copy afterwards.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# Run 20261203-131817-multicam-srt-focus, call 03: its arguments and the segments read back from its save.
CUTS = [{"at_ticks": "0", "camera": 2}, {"at_ticks": "762048000000", "camera": 1}, {"at_ticks": "1778112000000", "camera": 2}]
SEGMENTS = [["0", "762048000000", 2], ["762048000000", "1778112000000", 1], ["1778112000000", "3048192000000", 2]]
POLL_S = 0.01


def scenario(call, foreground, is_premiere, sequence: str, cuts=CUTS, clock=time.monotonic) -> dict:
    seen, stop = [foreground()], threading.Event()

    def watch():
        while not stop.wait(POLL_S):
            if (now := foreground()) != seen[-1]:
                seen.append(now)
    watcher = threading.Thread(target=watch)
    watcher.start()
    started, out, error = clock(), None, None
    try:
        out = call("multicam_cut", {"sequence": sequence, "cuts": cuts})
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    wall = clock() - started
    stop.set()
    watcher.join()
    if (now := foreground()) != seen[-1]:
        seen.append(now)
    segments = [[s["start_ticks"], s["end_ticks"], s["camera"]] for s in out["segments"]] if out else None
    return {"segments": segments, "same_cut_list": segments == SEGMENTS if cuts == CUTS else None,
            "native_switches": (out or {}).get("native_switches", 0), "premiere_grabs": sum(map(is_premiere, seen[1:])),
            "foreground_kept": seen[-1] == seen[0], "wall_s": round(wall, 3), "wall_per_cut_s": round(wall / len(cuts), 3),
            "error": error}


def main() -> None:
    from cutdeck import menu, screenshot, win_input
    from pp import pp
    from tools.premiere import snapshot

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sequence", default="FT mc edit")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snapshot.guard_fixture(pp.list_project()["path"])
    if len(projects := menu.open_projects()) != 1:
        sys.exit(f"REFUSED  open projects {projects}: only the run's fixture copy may be open")
    premiere_pid = win_input.window_pid(screenshot.premiere_window())
    is_premiere = lambda hwnd: win_input.window_pid(hwnd) == premiere_pid  # noqa: E731
    if is_premiere(win_input.foreground()):
        sys.exit("REFUSED  Premiere is in front, so no theft could be seen: put another window in front")

    r = scenario(lambda command, a: getattr(pp, command)(**a), win_input.foreground, is_premiere, args.sequence)
    print(json.dumps(r, indent=1))
    if args.out:
        args.out.write_text(json.dumps(r, indent=1), encoding="utf-8")
    print(f"INFO  Premiere took the foreground {r['premiere_grabs']} time(s) (kept {r['foreground_kept']}), "
          f"{r['native_switches']} switches through the Bridge, {r['wall_per_cut_s']} s per cut")
    if not r["same_cut_list"]:
        sys.exit(f"FAIL  segments {r['segments']}, reference {SEGMENTS}" + (f": {r['error']}" if r["error"] else ""))
    print("PASS  same camera per segment as run 20261203-131817")


if __name__ == "__main__":
    main()
