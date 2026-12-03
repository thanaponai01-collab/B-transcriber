"""Issue 324 B4 live check: a Bridge command and its panel focus leave the user's foreground alone.

With another app in front, on the open fixture copy, it runs premiere_native_command Add Edit to All
Tracks four times, with focus program, timeline, effect_controls and timeline, at 1, 2, 3 and 4 s
(probe b2's scenario, through the product route). It passes when only the timeline steps cut and the
foreground window is the same before and after every step. A step that moved the foreground gets it
back before the next, so each step is judged alone. It also prints the plan's perf number: foreground
changes per native_command focus=timeline (trunk 1, target 0).

    python tools/premiere/focus_scenario.py [--sequence "fixture simple"] [--out run.json]

native_command focus=program or effect_controls is refused (a FAIL row) until `cdv.py prove-native
"uif.window.Program Monitors" "uif.window.Effect Controls"` has written their proofs and the helper has
restarted. A step whose start finds the foreground not given back is a FAIL row too, so a theft is
never missed. The run leaves cuts: open a fresh copy afterwards.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

TICKS = 254016000000  # per second
STEPS = ("program", "timeline", "effect_controls", "timeline")
ADD_EDIT_ALL = "cmd.sequence.razorateditline.all"
SETTLE_S, POLL_S = 2.0, 0.05


def video_clips(call, sequence: str) -> int:
    timeline = call("read_timeline", {"sequence": sequence})
    return sum(len(t["clips"]) for t in timeline["tracks"] if t["kind"] == "video")


def scenario(call, foreground, front, sequence: str, clock=time.monotonic, sleep=time.sleep) -> list[dict]:
    """`call(command, args)` runs a helper command; `foreground()` is the foreground window and
    `front(window)` puts it back."""
    home, rows = foreground(), []
    for i, focus in enumerate(STEPS):
        if foreground() != home:
            front(home)
        call("set_playhead", {"sequence": sequence, "ticks": str((i + 1) * TICKS)})
        before, opened, error = video_clips(call, sequence), foreground(), None
        try:
            if opened != home:
                raise RuntimeError("the foreground was not given back before this step, so no theft could be seen")
            call("native_command", {"command": ADD_EDIT_ALL, "focus": focus, "sequence": sequence})
        except Exception as e:  # a refused or failed step is a FAIL row, and the next step still runs
            error = f"{type(e).__name__}: {e}"
        after, deadline = video_clips(call, sequence), clock() + SETTLE_S
        while after == before and clock() < deadline:
            sleep(POLL_S)
            after = video_clips(call, sequence)
        closed = foreground()
        cut, kept = after > before, closed == opened
        rows.append({"focus": focus, "at_s": i + 1, "clips_before": before, "clips_after": after, "cut": cut,
                     "foreground_kept": kept, "error": error,
                     "pass": error is None and kept and cut == (focus == "timeline")})
    return rows


def timeline_foreground_changes(rows: list[dict]) -> str:
    steps = [r for r in rows if r["focus"] == "timeline"]
    return f"{sum(not r['foreground_kept'] for r in steps)} of {len(steps)}"


def main() -> None:
    from cutdeck import menu, screenshot, win_input
    from pp import pp
    from tools.premiere import snapshot

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sequence", default="fixture simple")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snapshot.guard_fixture(pp.list_project()["path"])
    if len(projects := menu.open_projects()) != 1:
        sys.exit(f"REFUSED  open projects {projects}: only the run's fixture copy may be open")
    premiere_pid = win_input.window_pid(screenshot.premiere_window())
    if win_input.window_pid(win_input.foreground()) == premiere_pid:
        sys.exit("REFUSED  Premiere is in front, so no theft could be seen: put another window in front")

    rows = scenario(lambda command, a: getattr(pp, command)(**a), win_input.foreground, win_input._bring_to_front,
                    args.sequence)
    for r in rows:
        print(f"{'PASS' if r['pass'] else 'FAIL':5s} focus {r['focus']:16s} cut {r['cut']!s:5s} "
              f"foreground kept {r['foreground_kept']!s:5s} clips {r['clips_before']}->{r['clips_after']}"
              + (f"  {r['error']}" if r["error"] else ""))
    print(f"INFO  foreground changes per native_command focus=timeline: {timeline_foreground_changes(rows)}")
    if args.out:
        args.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    if not all(r["pass"] for r in rows):
        sys.exit("FAIL  B4 focus scenario")
    print("PASS  B4 focus scenario: cut only after timeline focus, foreground kept at every step")


if __name__ == "__main__":
    main()
