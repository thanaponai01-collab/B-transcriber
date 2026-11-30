"""Does GetLastInputInfo count the agent's own key presses as user input? (Round 1 experiment.)

Run only when the user is away (idle > 5 min at the start). Five rounds: read the idle clock, wait
2 s with no key (control: idle must grow by ~2 s), send F24 (unbound) with keybd_event, read again
at once. Writes output/coverage/idle-clock.json.
"""
import ctypes
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, ".claude/skills/verify-cutdeck/scripts")
from cdv import user_idle_s  # noqa: E402

VK_F24 = 0x87
start = user_idle_s()
if start < 300:
    sys.exit(f"user active {start:.0f} s ago: run when idle > 300 s")
rows = []
for n in range(5):
    a = user_idle_s()
    time.sleep(2)
    b = user_idle_s()
    ctypes.windll.user32.keybd_event(VK_F24, 0, 0, 0)
    ctypes.windll.user32.keybd_event(VK_F24, 0, 2, 0)
    time.sleep(0.05)
    c = user_idle_s()
    rows.append({"before": round(a, 2), "after_2s_no_key": round(b, 2), "after_f24": round(c, 2)})
    time.sleep(1)
out = {"start_idle_s": round(start, 1), "rounds": rows,
       "control_grew": all(r["after_2s_no_key"] - r["before"] > 1.5 for r in rows),
       "f24_resets": all(r["after_f24"] < 0.5 for r in rows)}
Path("output/coverage").mkdir(parents=True, exist_ok=True)
Path("output/coverage/idle-clock.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps(out, indent=1))
