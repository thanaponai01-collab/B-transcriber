"""UXP Developer Tool window: show (capture to output/apply-engines/udt.png) or click at window-relative x,y.

    python scripts/apply_engines/udt.py show
    python scripts/apply_engines/udt.py click X Y
"""
import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

import psutil
from PIL import ImageGrab

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cutdeck import premiere_ui  # noqa: E402

u = ctypes.windll.user32


def udt_window() -> int:
    pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower().startswith("adobe uxp developer")}
    found = []

    def cb(h, _):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids and u.IsWindowVisible(h) or (pid.value in pids and u.IsIconic(h)):
            r = wintypes.RECT()
            u.GetWindowRect(h, ctypes.byref(r))
            found.append(((r.right - r.left) * (r.bottom - r.top), h))
        return True
    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    if not found:
        sys.exit("no UDT window")
    return max(found)[1]


def front(h):
    u.ShowWindow(h, 6)
    u.ShowWindow(h, 9)
    premiere_ui.press(0x12)  # Alt tap lets SetForegroundWindow through
    u.SetForegroundWindow(h)
    time.sleep(1.0)


def rect(h):
    r = wintypes.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


if __name__ == "__main__":
    h = udt_window()
    front(h)
    l, t, r, b = rect(h)
    if sys.argv[1] == "click":
        x, y = int(sys.argv[2]), int(sys.argv[3])
        premiere_ui.double_click  # noqa: B018  (module loaded)
        u.SetCursorPos(l + x, t + y)
        u.mouse_event(2, 0, 0, 0, 0)
        u.mouse_event(4, 0, 0, 0, 0)
        time.sleep(1.5)
    ImageGrab.grab(bbox=(l, t, r, b), all_screens=True).save(ROOT / "output" / "rough-cut-10x" / "udt.png")
    print(l, t, r, b)
