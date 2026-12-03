"""Win32 keyboard input, bringing Premiere to the front and reading its keyboard focus: the
pieces the key route (keys.py), the menu route (menu.py) and premiere_ui.py share, kept below
them so none imports another."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import tempfile
import time
from pathlib import Path

# Windows counts the agent's own SendInput as input (GetLastInputInfo, live 2026-11-29: PREMIERE_FACTS
# "GetLastInputInfo ... after the agent's own keybd_event"). Every send goes through send_input, which
# records its tick window here, so user_idle_s can tell the user's input from the agent's.
AGENT_SENDS = Path(tempfile.gettempdir()) / "cutdeck-agent-input.json"
SEND_SLACK_MS = 250  # an input Windows stamps this long after a send is still that send


def _tick() -> int:
    return ctypes.windll.kernel32.GetTickCount()


def send_input(array, count: int, size: int) -> None:
    """The one SendInput call: sends, then records the send's tick window for user_idle_s."""
    start = _tick()
    if ctypes.windll.user32.SendInput(count, array, size) != count:
        raise RuntimeError("SendInput was blocked")
    _write(AGENT_SENDS, {"start": start, "end": _tick()})


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def _last_input_tick() -> int:
    info = _LASTINPUTINFO(ctypes.sizeof(_LASTINPUTINFO))
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return info.dwTime


USER_INPUT = Path(tempfile.gettempdir()) / "cutdeck-user-input.json"


def user_idle_s() -> float:
    """Seconds since the user (not the agent) last gave keyboard or mouse input. The last input is
    the agent's when it falls inside the latest send window; then the user's last input is the one
    an earlier call saw (stored), or unknown (0 s: treat the user as present). Call it before every
    send: user input in the gap between this call and the next send is the only input it can miss."""
    last, now = _last_input_tick(), _tick()
    send = _read(AGENT_SENDS)
    agents = bool(send) and send["start"] <= last <= send["end"] + SEND_SLACK_MS
    if not agents:
        _write(USER_INPUT, {"tick": last})
        return (now - last) / 1000
    seen = _read(USER_INPUT).get("tick")
    return (now - seen) / 1000 if seen is not None and seen <= send["start"] else 0.0


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E}


def _send(vks_down: list[int]) -> None:
    user32 = ctypes.windll.user32
    events = []
    for vk in vks_down + vks_down[::-1]:
        up = len(events) >= len(vks_down)
        flags = (0x0002 if up else 0) | (0x0001 if vk in _EXTENDED else 0)
        events.append(_INPUT(type=1, ki=_KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), flags, 0, 0)))
    send_input((_INPUT * len(events))(*events), len(events), ctypes.sizeof(_INPUT))


def _class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]


def _thread_info(hwnd: int) -> _GUITHREADINFO | None:
    info = _GUITHREADINFO(cbSize=ctypes.sizeof(_GUITHREADINFO))
    user32 = ctypes.windll.user32
    thread = user32.GetWindowThreadProcessId(hwnd, None)
    return info if user32.GetGUIThreadInfo(thread, ctypes.byref(info)) else None


def foreground() -> int:
    """The foreground window: read at both ends of a bracket, a change in between means something
    took the foreground (cdv.py prove-native)."""
    return ctypes.windll.user32.GetForegroundWindow()


def window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _bring_to_front(hwnd: int) -> bool:
    user32 = ctypes.windll.user32
    if user32.GetForegroundWindow() == hwnd:
        return True
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    _send([0x12])  # a lone Alt press lets this process set the foreground window
    user32.SetForegroundWindow(hwnd)
    for _ in range(20):
        if user32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.05)
    return False
