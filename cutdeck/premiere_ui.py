"""Drive Premiere's own UI as a person does, for what no API reaches: the Clip Speed/Duration
and Paste Attributes dialogs, and typing into a text layer in the Program Monitor. The user approved driving
dialogs and typing (2026-11-21). Live-proven on Premiere 27.0.0 (PREMIERE_FACTS "Premiere UI
route"):

- The Speed dialog is a real Win32 dialog (class #32770, title "Clip speed / duration") whose
  first field is a real Edit control, focused with its text selected.
  Everything else in them is drawn by Premiere, so the checkboxes are reached with Tab and read
  from pixels: the focus ring is RGB (64, 150, 243), and a ticked box is bright inside.
- With the Selection tool picked (clicked in the Tools panel), double-clicking a text layer in the
  Program Monitor enters text editing (red outline); Ctrl+A and typed text replace the layer's
  text, and clicking the Selection tool again leaves editing (Escape does not). One Edit > Undo
  reverts it.

Every key batch is gated: Premiere's dialog (or window) must be in front, or nothing is pressed.
Any failure closes a dialog this module opened with Escape. `premiere(command, args)` runs a
panel command (cutdeck/driver_commands.py `Premiere`).
"""
from __future__ import annotations

import asyncio
import ctypes
import functools
import json
import re
import time
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path

import numpy as np
from PIL import Image, ImageGrab, ImageOps

from cutdeck import keys, menu, screenshot
from cutdeck.win_input import _class, _thread_info, send_input  # noqa: F401  (also used by keys.focus_settled)

SPEED_TITLE, PASTE_TITLE = "Clip speed / duration", "Paste Attributes"
SPEED_SIZE = (488, 437)  # the dialog the offsets below were measured on (96 DPI)
REVERSE_BOX, RIPPLE_BOX = (313, 91), (277, 351)  # checkbox centres inside the dialog window
PASTE_SIZE = (402, 811)  # Paste Attributes at 96 DPI; its boxes are drawn by Premiere, read from pixels
PASTE_BOXES = {"Motion": (44, 125), "Opacity": (44, 173), "Effects": (44, 249)}  # box centres in the dialog
RING = (64, 150, 243)
TICKED_MEAN = 110  # mean grey inside a 9x9 box: ticked ~164, unticked ~50
VK_TAB, VK_SPACE, VK_RETURN, VK_ESCAPE, VK_CONTROL, VK_A = 0x09, 0x20, 0x0D, 0x1B, 0x11, 0x41


def _user32():
    return ctypes.windll.user32


# --- input ---------------------------------------------------------------------------------------

class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", keys._KEYBDINPUT), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _send(events: list[_INPUT]) -> None:
    send_input((_INPUT * len(events))(*events), len(events), ctypes.sizeof(_INPUT))


def type_text(text: str) -> None:
    """Type `text` as Unicode characters (any language, no keyboard layout involved)."""
    events = []
    for ch in text:
        for up in (0, 0x0002):
            event = _INPUT(type=1)
            event.ki = keys._KEYBDINPUT(0, ord(ch), 0x0004 | up, 0, 0)  # KEYEVENTF_UNICODE
            events.append(event)
    _send(events)


def press(*vks: int) -> None:
    keys._send(list(vks))


def _mouse(x: int, y: int, flags: int) -> _INPUT:
    user32 = _user32()
    vx, vy, vw, vh = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))  # virtual desktop
    event = _INPUT(type=0)
    event.mi = _MOUSEINPUT(int((x - vx) * 65535 / (vw - 1)), int((y - vy) * 65535 / (vh - 1)), 0,
                           flags | 0x0001 | 0x8000 | 0x4000, 0, 0)  # move | absolute | virtual desk
    return event


def double_click(x: int, y: int) -> None:
    for dx in (-6, -3, 0):
        _send([_mouse(x + dx, y, 0)])
        time.sleep(0.04)
    for _ in range(2):
        _send([_mouse(x, y, 0x0002)])  # left down
        time.sleep(0.05)
        _send([_mouse(x, y, 0x0004)])  # left up
        time.sleep(0.06)


# --- windows and pixels --------------------------------------------------------------------------

def _rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    _user32().GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    _user32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def dialog_in_front(title: str) -> int | None:
    """The foreground window if it is Premiere's #32770 dialog called `title`."""
    hwnd = _user32().GetForegroundWindow()
    if (hwnd and _class(hwnd) == "#32770" and keys.window_title(hwnd) == title
            and _pid(hwnd) == _pid(screenshot.premiere_window())):
        return hwnd
    return None


def require_front(hwnd: int, title: str) -> None:
    if dialog_in_front(title) != hwnd:
        raise RuntimeError(f'"{title}" is no longer in front; nothing more was pressed')


def grab(hwnd: int) -> Image.Image:
    """What the screen shows of `hwnd` now (PrintWindow can return a stale picture of a dialog)."""
    return ImageGrab.grab(bbox=_rect(hwnd), all_screens=True).convert("RGB")


def window_image() -> Image.Image:
    """Premiere's main window as drawn (PrintWindow: works even when something covers it)."""
    return screenshot.window_pixels()


def window_when(ready: Callable[[Image.Image, Image.Image], bool], timeout_s: float = 3.0) -> Image.Image:
    """Grab the window until `ready(previous grab, this grab)` holds and return that grab. After
    `timeout_s` it returns the last grab anyway: the check that reads it says what is wrong."""
    previous, end = window_image(), time.monotonic() + timeout_s
    while True:
        current = window_image()
        if ready(previous, current) or time.monotonic() > end:
            return current
        previous = current


def _moved(a: Image.Image, b: Image.Image) -> int:
    """Pixels whose grey level differs by more than 24 between two window grabs."""
    return int(_changed(a, b, 24).sum())


def _steady(a: Image.Image, b: Image.Image) -> bool:
    return _moved(a, b) <= 50


def ring_at(image: Image.Image, x: int, y: int, r: int = 13) -> int:
    a = np.asarray(image).astype(int)[y - r:y + r, x - r:x + r]
    return int(((abs(a[..., 0] - RING[0]) < 10) & (abs(a[..., 1] - RING[1]) < 10) & (abs(a[..., 2] - RING[2]) < 10)).sum())


def ticked(image: Image.Image, x: int, y: int) -> bool:
    return float(np.asarray(image.convert("L")).astype(int)[y - 4:y + 5, x - 4:x + 5].mean()) > TICKED_MEAN


def _in_menu_mode(hwnd: int) -> bool:
    info = _thread_info(hwnd)
    return bool(info and info.flags & (0x0004 | 0x0010))  # GUI_INMENUMODE | GUI_POPUPMENUMODE


def _focused_class(hwnd: int) -> str:
    info = _thread_info(hwnd)
    return _class(info.hwndFocus) if info and info.hwndFocus else ""


def open_dialog(path: str, title: str, timeout_s: float = 5.0) -> int:
    """Post a dialog menu item (menu.find refuses "..." items for menu_command, so the id is
    looked up here) and wait for its dialog to come to the front."""
    item = next((it for it in menu.items() if it["path"] == path), None)
    if item is None:
        raise RuntimeError(f"Premiere has no menu item {path}")
    if not _user32().PostMessageW(screenshot.premiere_window(), menu.WM_COMMAND, item["id"], 0):
        raise RuntimeError("PostMessage to Premiere failed")
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        hwnd = dialog_in_front(title)
        if hwnd:
            time.sleep(0.3)
            return hwnd
        time.sleep(0.1)
    raise RuntimeError(f'"{title}" did not open (is a clip selected and the item enabled?)')


def close_dialog(hwnd: int, title: str) -> None:
    """Escape, only if the dialog is still in front."""
    if dialog_in_front(title) == hwnd:
        press(VK_ESCAPE)
        time.sleep(0.4)


def _confirm(hwnd: int, title: str) -> None:
    require_front(hwnd, title)
    press(VK_RETURN)
    end = time.monotonic() + 5
    while time.monotonic() < end:
        if not _user32().IsWindow(hwnd) or not _user32().IsWindowVisible(hwnd):
            return
        time.sleep(0.1)
    raise RuntimeError(f'"{title}" did not close after Enter')


def _replace_field(hwnd: int, title: str, text: str) -> None:
    require_front(hwnd, title)
    if _focused_class(hwnd) != "Edit":
        raise RuntimeError(f'"{title}" opened without its text field focused; nothing was typed')
    press(VK_CONTROL, VK_A)
    type_text(text)
    time.sleep(0.2)


# --- Speed / Duration ----------------------------------------------------------------------------

def _set_checkbox(hwnd: int, box: tuple[int, int], want: bool, name: str) -> None:
    for _ in range(16):
        require_front(hwnd, SPEED_TITLE)
        press(VK_TAB)
        time.sleep(0.3)
        image = grab(hwnd)
        if ring_at(image, *box) > 30:
            if ticked(image, *box) != want:
                press(VK_SPACE)
                time.sleep(0.3)
                if ticked(grab(hwnd), *box) != want:
                    raise RuntimeError(f"{name} did not change when pressed")
            return
    raise RuntimeError(f"Tab never reached {name}")


def speed_dialog(speed: float, reverse: bool, ripple: bool) -> None:
    """Fill Clip > Speed/Duration... for the selected clips and press OK (blocking)."""
    hwnd = open_dialog("Clip > Speed/Duration...", SPEED_TITLE)
    try:
        left, top, right, bottom = _rect(hwnd)
        if (right - left, bottom - top) != SPEED_SIZE or _user32().GetDpiForWindow(hwnd) != 96:
            raise RuntimeError(f"the Speed/Duration dialog is {right - left}x{bottom - top} at "
                               f"{_user32().GetDpiForWindow(hwnd)} DPI, not the measured {SPEED_SIZE} at 96")
        _replace_field(hwnd, SPEED_TITLE, f"{speed:g}")
        _set_checkbox(hwnd, REVERSE_BOX, reverse, "Reverse speed")  # Tab order: Reverse comes before Ripple
        _set_checkbox(hwnd, RIPPLE_BOX, ripple, "Ripple edit")
        _confirm(hwnd, SPEED_TITLE)
    except Exception:
        close_dialog(hwnd, SPEED_TITLE)
        raise


async def set_speed(premiere, args: dict) -> dict:
    sequence = args.get("sequence")
    await premiere("select_clips", {"sequence": sequence, "clips": args["clips"]})
    result = await keys.run_focused(premiere, "timeline", sequence,
                                    lambda: speed_dialog(args["speed"], args["reverse"], args["ripple"]) or {})
    after = await premiere("read_timeline", {"sequence": result["sequence"]})
    clips = [c for t in after.get("tracks", []) for c in t.get("clips", []) if c.get("selected")]
    return {"sequence": result["sequence"], "speed_percent": args["speed"], "reverse": args["reverse"],
            "ripple": args["ripple"], "selected_after": clips,
            "note": "Clip ids change when a clip's length changes; read_timeline has the new ones. One Edit > Undo reverts it."}


# --- Create Multi-Camera Source Sequence ---------------------------------------------------------

MULTICAM_TITLE = "Create Multi-Camera Source Sequence"
MULTICAM_SIZE = (406, 799)  # at 96 DPI, live 2026-11-30
MULTICAM_AUDIO_RADIO = (44, 335)  # "Audio track channel": a chosen radio's centre reads ~104, others ~15
MULTICAM_PROCESSED_BOX = (44, 481)  # "Move source clips to Processed Clips bin"


def radio_chosen(image: Image.Image, x: int, y: int) -> bool:
    """A Premiere radio button's centre: ~104 grey when chosen, ~15 when not (multicam dialog)."""
    return float(np.asarray(image.convert("L"), dtype=float)[y - 2:y + 3, x - 2:x + 3].mean()) > 60


def multicam_dialog(name: str) -> None:
    """Open Clip > Create Multi-Camera Source Sequence... on the Project panel's selection, check from
    pixels that the sync point is Audio and source clips are not moved (Premiere remembers the last
    choice), type the name and press OK. Premiere names the result <first clip's name><name>."""
    hwnd = open_dialog("Clip > Create Multi-Camera Source Sequence...", MULTICAM_TITLE)
    try:
        left, top, right, bottom = _rect(hwnd)
        if (right - left, bottom - top) != MULTICAM_SIZE or _user32().GetDpiForWindow(hwnd) != 96:
            raise RuntimeError(f"the multicam dialog is {right - left}x{bottom - top} at "
                               f"{_user32().GetDpiForWindow(hwnd)} DPI, not the measured {MULTICAM_SIZE} at 96")
        if not radio_chosen(grab(hwnd), *MULTICAM_AUDIO_RADIO):
            raise RuntimeError('the multicam dialog\'s Synchronize Point is not "Audio track channel"; choose it once '
                               "in the dialog by hand (Premiere remembers) and run again. Nothing was made")
        if ticked(grab(hwnd), *MULTICAM_PROCESSED_BOX):
            raise RuntimeError('"Move source clips to Processed Clips bin" is ticked; untick it once by hand and run again. '
                               "Nothing was made")
        _replace_field(hwnd, MULTICAM_TITLE, name)
        _confirm(hwnd, MULTICAM_TITLE)
    except Exception:
        close_dialog(hwnd, MULTICAM_TITLE)
        raise


# --- Paste Attributes ----------------------------------------------------------------------------

def paste_dialog() -> None:
    """Open Edit > Paste Attributes... on the selected clips and press OK, after checking from
    pixels that Motion, Opacity and Effects are ticked (Premiere remembers the last choice)."""
    hwnd = open_dialog("Edit > Paste Attributes...", PASTE_TITLE)
    try:
        left, top, right, bottom = _rect(hwnd)
        if (right - left, bottom - top) != PASTE_SIZE or _user32().GetDpiForWindow(hwnd) != 96:
            raise RuntimeError(f"the Paste Attributes dialog is {right - left}x{bottom - top} at "
                               f"{_user32().GetDpiForWindow(hwnd)} DPI, not the measured {PASTE_SIZE} at 96")
        image = grab(hwnd)
        off = [name for name, box in PASTE_BOXES.items() if not ticked(image, *box)]
        if off:
            raise RuntimeError(f"Paste Attributes has {', '.join(off)} unticked; tick them once in the "
                               "dialog by hand (Premiere remembers) and run again. Nothing was pasted")
        _confirm(hwnd, PASTE_TITLE)
    except Exception:
        close_dialog(hwnd, PASTE_TITLE)
        raise


def _chain(clip: dict) -> list:
    return [(e["match_name"], [(p["index"], p["value"]) for p in e.get("params", [])]) for e in clip.get("effects", [])]


async def paste_attributes(premiere, args: dict) -> dict:
    """Copy `source`, select `clips`, Paste Attributes, then read every clip back: each one's
    effect chain and values must equal the source's."""
    sequence, source, clips = args.get("sequence"), args["source"], args["clips"]
    await premiere("select_clips", {"sequence": sequence, "clips": [source]})
    await keys.run_focused(premiere, "timeline", sequence, lambda: menu.invoke("Edit > Copy", True))
    await asyncio.sleep(0.5)
    await premiere("select_clips", {"sequence": sequence, "clips": clips})
    result = await keys.run_focused(premiere, "timeline", sequence, lambda: paste_dialog() or {})
    tracks = sorted({c.split("@")[0] for c in [source, *clips]})
    after = await premiere("read_timeline", {"sequence": result["sequence"], "tracks": tracks, "effects": "params"})
    by_id = {c["id"]: c for t in after.get("tracks", []) for c in t.get("clips", [])}
    if source not in by_id:
        raise RuntimeError(f"{source} is not on the timeline after the paste; read it back")
    want = _chain(by_id[source])
    differ = [c for c in clips if c not in by_id or _chain(by_id[c]) != want]
    return {"sequence": result["sequence"], "source": source, "effects": [name for name, _ in want],
            "matching": len(clips) - len(differ), "differ": differ,
            "note": "Each clip's effects and values were read back against the source. One Edit > Undo reverts the paste."}


# --- text in the Program Monitor -----------------------------------------------------------------

def _changed(a: Image.Image, b: Image.Image, threshold: int) -> np.ndarray:
    return np.abs(np.asarray(a.convert("L")).astype(int) - np.asarray(b.convert("L")).astype(int)) > threshold


def _bbox(mask: np.ndarray) -> tuple[int, int, int, int] | None:
    ys, xs = np.nonzero(mask)
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1) if len(xs) else None


def _stacked(boxes: list, gap: int = 30) -> set:
    """Boxes (y0, x0, y1, x1) stacked within `gap` window px of each other, as one box per stack:
    the lines of multi-line text, whose rows never overlap (live 2026-11-30)."""
    out, stack, n = set(), None, 0
    for b in sorted(boxes):
        if stack and b[0] <= stack[2] + gap:
            stack, n = (min(stack[0], b[0]), min(stack[1], b[1]), max(stack[2], b[2]), max(stack[3], b[3])), n + 1
            continue
        if n > 1:
            out.add(stack)
        stack, n = b, 1
    if n > 1:
        out.add(stack)
    return out


def locate_in_window(frame_on: Image.Image, frame_off: Image.Image, win_on: Image.Image,
                     win_off: Image.Image) -> dict:
    """Where the Program Monitor draws the text: the frame-space text box (frames with the clip on
    and off) matched to one changed blob of the window, accepted only if the window there shows
    the frame itself at that scale. No panel layout is assumed."""
    from scipy import ndimage
    text = _bbox(_changed(frame_on, frame_off, 16))
    if text is None:
        raise RuntimeError("The clip draws nothing at this time; pick a time where its text shows")
    tw, th = text[2] - text[0], text[3] - text[1]
    mask = ndimage.binary_dilation(_changed(win_on, win_off, 24), iterations=4)
    labels, count = ndimage.label(mask)
    best = None
    gray_on = np.asarray(win_on.convert("L")).astype(int)
    boxes = [(b[0].start + 4, b[1].start + 4, b[0].stop - 4, b[1].stop - 4) for b in ndimage.find_objects(labels)]  # undo dilation
    # A word gap wider than the dilation splits one line of text into blobs ("RUS ชนกำแพง", live
    # 2026-11-22): also try each group of blobs whose rows overlap, as one box.
    groups = [[b] for b in boxes]
    for b in boxes:
        hit = [g for g in groups if b not in g and any(b[0] < o[2] and o[0] < b[2] for o in g)]
        for g in hit:
            g.append(b)
    unions = {(min(b[0] for b in g), min(b[1] for b in g), max(b[2] for b in g), max(b[3] for b in g)) for g in groups if len(g) > 1}
    unions |= _stacked(boxes)
    for y0, x0, y1, x1 in boxes + sorted(unions):
        if x1 <= x0 or y1 <= y0:
            continue
        sx, sy = (x1 - x0) / tw, (y1 - y0) / th
        scale = (sx + sy) / 2
        if scale <= 0 or abs(sx - sy) / scale > 0.4:
            continue
        ox, oy = x0 - scale * text[0], y0 - scale * text[1]
        w, h = round(scale * frame_on.width), round(scale * frame_on.height)
        X, Y = round(ox), round(oy)
        if w < 40 or h < 40 or X < 0 or Y < 0 or X + w > win_on.width or Y + h > win_on.height:
            continue
        shown = gray_on[Y:Y + h, X:X + w]
        expected = np.asarray(frame_on.convert("L").resize((w, h))).astype(int)
        score = float(np.abs(shown - expected).mean())
        if score < 30 and (best is None or score < best["score"]):
            best = {"score": score, "scale": scale, "origin": (ox, oy)}
    if best is None:
        raise RuntimeError("Could not find the text in the Program Monitor: show the Program Monitor "
                           "with the sequence in view (Fit), and nothing covering it")
    # Click a drawn letter nearest the centre: with two lines the centre is the gap between them,
    # where a double-click does not open the text (live 2026-11-30).
    ys, xs = np.nonzero(_changed(frame_on, frame_off, 16))
    k = int(np.argmin((xs - (text[0] + text[2]) / 2) ** 2 + (ys - (text[1] + text[3]) / 2) ** 2))
    cx, cy = float(xs[k]), float(ys[k])
    return {"text_box": text, "scale": best["scale"], "match": best["score"],
            "point": (round(best["origin"][0] + best["scale"] * cx), round(best["origin"][1] + best["scale"] * cy))}


def _red(image: Image.Image) -> np.ndarray:
    a = np.asarray(image).astype(int)
    return (a[..., 0] > 180) & (a[..., 1] < 90) & (a[..., 2] < 90)


def click(x: int, y: int) -> None:
    _send([_mouse(x, y, 0)])
    time.sleep(0.05)
    _send([_mouse(x, y, 0x0002)])
    time.sleep(0.06)
    _send([_mouse(x, y, 0x0004)])
    time.sleep(0.4)


def _click_main(x: int, y: int) -> None:
    """Click a spot of Premiere's main window, refusing when another window covers it. A CutDeck panel
    loaded by UXP Developer Tool floats over Effect Controls; clicks there landed on it while OCR read
    the main window beneath (live 2026-11-30)."""
    main = screenshot.premiere_window()
    under = _user32().GetAncestor(_user32().WindowFromPoint(wintypes.POINT(x, y)), 2)  # GA_ROOT
    if under != main:
        raise RuntimeError(f"another window covers ({x}, {y}) over Premiere's main window (a floating panel?); "
                           "nothing was clicked: move it off Effect Controls and the timeline")
    click(x, y)


def find_selection_tool(window: Image.Image) -> tuple[int, int]:
    """Centre of the Tools panel's Selection tool (the arrow), in window pixels, found by its
    glyph (ui_templates/selection_tool.png; scores 0.905 selected or not, nothing else above 0.85)."""
    from scipy.signal import fftconvolve
    template = Image.open(Path(__file__).with_name("ui_templates") / "selection_tool.png").convert("L")
    t = np.where(np.asarray(template) > 170, 1.0, -1.0)
    w = np.where(np.asarray(window.convert("L")) > 170, 1.0, -1.0)
    score = fftconvolve(w, t[::-1, ::-1], mode="valid") / t.size
    y, x = np.unravel_index(int(score.argmax()), score.shape)
    if score[y, x] < 0.85:
        raise RuntimeError("The Tools panel's Selection tool is not visible; open Window > Tools")
    return int(x + t.shape[1] // 2), int(y + t.shape[0] // 2)


def type_into_text(point: tuple[int, int], text: str) -> dict:
    """Double-click the text at `point` (window pixels) and replace it with `text` (blocking).
    The Selection tool is clicked first: its V shortcut can switch on Object Selection instead,
    and then a double-click selects the clip rather than its text (live 2026-11-21). Escape does
    not leave text editing; clicking the Selection tool again does."""
    hwnd = screenshot.premiere_window()
    if not keys._bring_to_front(hwnd):
        raise RuntimeError("Premiere could not be brought to the front; nothing was pressed")
    time.sleep(0.2)
    if _in_menu_mode(hwnd):  # _bring_to_front taps Alt, which can leave the menu bar active
        press(VK_ESCAPE)
        time.sleep(0.2)
    left, top, _, _ = _rect(hwnd)
    tool = find_selection_tool(window_image())
    click(left + tool[0], top + tool[1])
    before = window_image()
    x, y, r = point[0], point[1], 120
    near = (slice(max(0, y - r), y + r), slice(max(0, x - r), x + r))
    new_red = lambda image: _red(image)[near] & ~_red(before)[near]  # noqa: E731
    double_click(left + point[0], top + point[1])
    box = new_red(window_when(lambda _, now: int(new_red(now).sum()) >= 20, 2.0))
    outline = int(box.sum())
    if outline < 20:
        click(left + tool[0], top + tool[1])
        raise RuntimeError("Double-clicking did not open the text for editing (no red text box); nothing was typed")
    if _user32().GetForegroundWindow() != hwnd:
        raise RuntimeError("Premiere lost the front while editing text; nothing was typed")
    press(VK_CONTROL, VK_A)
    time.sleep(0.2)
    type_text(text)
    time.sleep(0.4)
    click(left + tool[0], top + tool[1])  # leaves text editing
    # Most of the box gone, not all: the new text's selection box moves, and footage that the old one
    # covered can be red (a red couch behind Thai text, live 2026-11-23).
    on_box = lambda image: int((_red(image)[near] & box).sum())  # noqa: E731
    still = on_box(window_when(lambda _, now: on_box(now) * 2 < outline, 1.5))
    return {"edit_outline_px": outline, "left_editing": still * 2 < outline}


async def _frame(premiere, sequence: str, ticks: str) -> Image.Image:
    shot = await premiere("export_frame", {"sequence": sequence, "ticks": ticks, "format": "png"})
    path = Path(shot["path"])
    try:
        with Image.open(path) as im:
            return im.convert("RGB")
    finally:
        path.unlink(missing_ok=True)


async def edit_text(premiere, args: dict) -> dict:
    sequence, clip_id, text = args.get("sequence"), args["clip"], args["text"]
    seq = (await premiere("open_sequence", {"sequence": sequence}))["name"] if sequence else (await premiere("read_sequence"))["name"]
    track = clip_id.split("@")[0]
    found = [c for t in (await premiere("read_timeline", {"sequence": seq, "tracks": [track], "effects": "names"}))["tracks"]
             for c in t.get("clips", []) if c["id"] == clip_id]
    if not found:
        raise ValueError(f"No clip {clip_id} in {seq} (see premiere_read_timeline)")
    clip = found[0]
    if clip.get("disabled"):
        raise ValueError(f"{clip_id} is disabled; enable it first so its text shows")
    # The click lands on the centre of everything the clip draws, so only a one-text-layer Graphic
    # is safe; an After Effects template keeps its text in AE.ADBE Capsule, not editable here.
    layers = sum(1 for e in clip.get("effects", []) if e.get("match_name") == "AE.ADBE Text")
    if layers == 0:
        raise ValueError(f"{clip_id} has no Premiere text layer (an After Effects template or not a Graphic); "
                         "change its text with premiere_place_text instead")
    if layers > 1:
        raise ValueError(f"{clip_id} has {layers} text layers; edit_text handles a Graphic with one text layer")
    at = args.get("at_ticks") or str((int(clip["start_ticks"]) + int(clip["end_ticks"])) // 2)
    if not int(clip["start_ticks"]) <= int(at) < int(clip["end_ticks"]):
        raise ValueError(f"at_ticks {at} is outside {clip_id}")
    await premiere("set_playhead", {"sequence": seq, "ticks": at})
    # A clip on a higher video track showing at `at` (a title Graphic, a full-frame still) takes the
    # double-click (live 2026-11-30): off while the text is found and typed, then back on.
    level = int(track[1:])
    shown = await premiere("read_timeline", {"sequence": seq, "kind": "video", "from_ticks": at, "to_ticks": str(int(at) + 1)})
    above = [c["id"] for t in shown["tracks"] if t["id"].startswith("V") and int(t["id"][1:]) > level
             for c in t.get("clips", []) if int(c["start_ticks"]) <= int(at) < int(c["end_ticks"]) and not c.get("disabled")]
    if above:
        await premiere("edit_clips", {"sequence": seq, "edits": [{"clip": c, "op": "disable"} for c in above]})
    try:
        frame_on = await _frame(premiere, seq, at)
        win_on = await asyncio.to_thread(window_when, _steady)
        await premiere("edit_clips", {"sequence": seq, "edits": [{"clip": clip_id, "op": "disable"}]})
        try:
            frame_off = await _frame(premiere, seq, at)
            win_off = await asyncio.to_thread(window_when, lambda a, b: _steady(a, b) and _moved(win_on, b) > 50)
        finally:
            await premiere("edit_clips", {"sequence": seq, "edits": [{"clip": clip_id, "op": "enable"}]})
        await asyncio.to_thread(window_when, lambda _, now: _moved(win_on, now) <= 50)
        where = locate_in_window(frame_on, frame_off, win_on, win_off)
        typed = await asyncio.to_thread(type_into_text, where["point"], text)
        frame_after = await _frame(premiere, seq, at)
    finally:
        if above:
            await premiere("edit_clips", {"sequence": seq, "edits": [{"clip": c, "op": "enable"} for c in above]})
    changed = _changed(frame_on, frame_after, 16)
    x0, y0, x1, y1 = where["text_box"]
    pad = max(x1 - x0, y1 - y0)  # new text can be wider than the old
    inside = np.zeros_like(changed)
    inside[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad] = True
    if not changed[inside].any():
        raise RuntimeError("The frame did not change after typing; the text was not replaced (check premiere_export_frame)")
    return {"sequence": seq, "clip": clip_id, "text": text, "at_ticks": at, "monitor_scale": round(where["scale"], 4),
            "changed_px_near_text": int(changed[inside].sum()), "changed_px_elsewhere": int(changed[~inside].sum()),
            **typed, "covering_clips": above,
            "note": ("History: Disable, Enable, then the text edit. One Edit > Undo reverts the text." if not above else
                     "History: Disable covering clips, Disable, Enable, the text edit, Enable covering clips. "
                     "Undo walks back one step at a time: five Edit > Undo restore the old text with every clip on.")}


# --- A selected transition's own settings in Effect Controls -------------------------------------
# UXP has no handle to a transition (PREMIERE_FACTS "getTrackItems(TRANSITION) entries"), so its own
# settings are set as a person does: select it on the timeline, click the value in Effect Controls,
# type, Enter (PREMIERE_FACTS "Effect Controls, transition selected, own setting"). The transition is
# found from pixels: the playhead parked inside it gives its column, the clip under it, selected by
# UXP, gives its track row. Effect Controls rows are found by their labels with Windows OCR.

PLAYHEAD_RGB = (64, 150, 243)  # the timeline playhead line (also a focused panel's border: hence the diff)


def _blue(image: Image.Image) -> np.ndarray:
    a = np.asarray(image.convert("RGB")).astype(int)
    return (np.abs(a - np.array(PLAYHEAD_RGB)).max(axis=2) <= 3)


def playhead_column(away: Image.Image, inside: Image.Image) -> tuple[int, int, int]:
    """The timeline playhead's x and its line's top and bottom y, from two window images taken with
    the playhead elsewhere and then inside the transition: the column that gained the most blue."""
    gained = _blue(inside) & ~_blue(away)
    counts = gained.sum(axis=0)
    x = int(counts.argmax())
    if counts[x] < 100:
        raise RuntimeError("could not see the timeline playhead move (is the timeline panel in view?); nothing was clicked")
    rows = np.flatnonzero(gained[:, x])
    return x, int(rows.min()), int(rows.max())


def track_band(before: Image.Image, selected: Image.Image, x: int, top: int, bottom: int) -> tuple[int, int]:
    """The y span of the clip that turned selected: the rows between the playhead line's top and
    bottom that changed most across the window (the transition drawn over the clip near the
    playhead does not change when the clip is selected, so its own columns tell nothing)."""
    a = np.asarray(before.convert("RGB")).astype(int)[top:bottom]
    b = np.asarray(selected.convert("RGB")).astype(int)[top:bottom]
    changed = (np.abs(a - b).max(axis=2) > 24)
    changed[:, max(0, x - 2):x + 3] = False  # the playhead line itself
    rows = np.flatnonzero(changed.sum(axis=1) >= 20)
    if not len(rows):
        raise RuntimeError("selecting the clip under the transition changed nothing in the timeline; nothing was clicked")
    runs = np.split(rows, np.flatnonzero(np.diff(rows) > 2) + 1)
    run = max(runs, key=len)
    return top + int(run.min()), top + int(run.max())


def _number(text: str) -> float | None:
    """A number Effect Controls shows; OCR reads its "%" as "%" or " 96" (live 2026-11-30)."""
    try:
        return float(re.sub(r"(\s*%|\s96)$", "", text.replace(",", "").strip()))
    except ValueError:
        return None


def _strip_glyphs(words: list[str]) -> list[str]:
    """OCR reads a checkbox as "O" and a dropdown's chevron as "v": one-character words at a line's end."""
    while words and len(words[-1]) == 1:
        words = words[:-1]
    return words


def _span(words: list[dict]) -> tuple:
    boxes = [w["box"] for w in words]
    return boxes[0][0], min(b[1] for b in boxes), boxes[-1][2], max(b[3] for b in boxes)


def _label_line(lines: list[dict], label: str) -> dict:
    """The OCR line that ends with `label` (glyphs after it ignored), its box cut to the label's words.
    A label OCR joins with its value ("Alignment: Center at...", "Duration 00:00:00:02": a transition's
    own rows, live 2026-11-30) matches at the line's start, a colon after it ignored; `rest` is the
    value's words."""
    want = label.casefold().split()
    n = len(want)
    hits = []
    for l in lines:
        kept = _strip_glyphs([w["text"] for w in l["words"]])
        said = [w.casefold().rstrip(":") for w in kept]
        if said[-n:] == want:
            hits.append({**l, "box": _span(l["words"][len(kept) - n:len(kept)]), "rest": []})
        elif said[:n] == want:
            hits.append({**l, "box": _span(l["words"][:n]), "rest": l["words"][n:]})
    if len(hits) != 1:
        raise RuntimeError(f"Effect Controls shows {len(hits)} rows labelled {label!r} (open its group and scroll it "
                           "into view); nothing was typed")
    return hits[0]


def _right_of(lines: list[dict], row: dict) -> list[dict]:
    """The value right of a label: the rest of its own OCR line, then the lines beside it."""
    cy = (row["box"][1] + row["box"][3]) / 2
    own = [{"text": " ".join(w["text"] for w in row["rest"]), "box": _span(row["rest"])}] if row["rest"] else []
    return own + sorted((l for l in lines if l["box"][0] > row["box"][2] and abs((l["box"][1] + l["box"][3]) / 2 - cy) <= 5),
                        key=lambda l: l["box"][0])


GLYPHS = Path(__file__).with_name("timecode_glyphs.json")  # built by tools/premiere/timecode_glyphs.py
TIMECODE = re.compile(r"\d{2}:\d{2}:\d{2}:\d{2}")
GLYPH_SLOTS = (0, 6, 15, 21, 30, 36, 45, 51)  # x of each digit from the first ink column: 6 px digits, 3 px colons
GLYPH_W = 6


def timecode_strip(image: Image.Image, label_box) -> Image.Image:
    """The strip right of a timecode row's label (Duration), where its blue digits are drawn."""
    return image.crop((label_box[2], label_box[1] - 4, label_box[2] + 72, label_box[3] + 4))


def timecode_glyphs(strip: Image.Image) -> list[np.ndarray]:
    """The 8 digit cells of a `dd:dd:dd:dd` strip, as blue ink (blue minus red, 0-255)."""
    a = np.asarray(strip.convert("RGB")).astype(int)[:, :72]
    ink = np.clip(a[:, :, 2] - a[:, :, 0], 0, 255)
    cols = np.where((ink > 40).any(axis=0))[0]
    if not len(cols) or cols[0] + GLYPH_SLOTS[-1] + GLYPH_W > ink.shape[1]:
        raise RuntimeError("no timecode drawn right of the label; nothing was typed")
    return [ink[:, cols[0] + x:cols[0] + x + GLYPH_W] for x in GLYPH_SLOTS]


@functools.cache
def _glyphs() -> tuple[dict[str, np.ndarray], float]:
    data = json.loads(GLYPHS.read_text(encoding="utf-8"))
    return {d: np.array(g) for d, g in data["digits"].items()}, data["worst_in_class"]


def read_timecode(strip: Image.Image) -> str:
    """The timecode Effect Controls draws in `strip`, digit by digit against Premiere's own glyphs.
    Windows OCR drops every dd:dd:dd:dd string (live 2026-11-30), so this reads pixels."""
    means, worst = _glyphs()
    digits = ""
    for cell in timecode_glyphs(strip):
        far = {d: float(((cell - m) ** 2).sum()) if cell.shape == m.shape else float("inf") for d, m in means.items()}
        best = min(far, key=far.get)
        if far[best] > 4 * worst:
            raise RuntimeError("the strip right of the label does not hold Premiere's timecode digits")
        digits += best
    return ":".join(digits[i:i + 2] for i in range(0, 8, 2))


def timecode_row(label_box) -> dict:
    """A timecode row read from the window now: its value and the box to click."""
    strip = timecode_strip(window_image(), label_box)
    a = np.asarray(strip.convert("RGB")).astype(int)
    x0 = label_box[2] + int(np.where((np.clip(a[:, :, 2] - a[:, :, 0], 0, 255) > 40).any(axis=0))[0][0])
    return {"value": read_timecode(strip), "value_box": (x0, label_box[1], x0 + GLYPH_SLOTS[-1] + GLYPH_W, label_box[3])}

def setting_row(lines: list[dict], label: str) -> dict:
    """The Effect Controls row whose label is `label`: its label box and the number shown right of it."""
    row = _label_line(lines, label)
    beside = _right_of(lines, row)
    values = [l for l in beside if _number(l["text"]) is not None]
    if not values:
        raise RuntimeError(f"no number right of {label!r} in Effect Controls (read {[l['text'] for l in beside]}; a dropdown "
                           "takes the option's name, a checkbox true or false); nothing was typed")
    return {"label": row["box"], "value": _number(values[0]["text"]), "value_box": values[0]["box"]}


def dropdown_row(lines: list[dict], label: str) -> dict:
    """The Effect Controls row `label` as a dropdown: the text it shows (often cut short with "...")."""
    row = _label_line(lines, label)
    shown = [l for l in _right_of(lines, row) if _number(l["text"]) is None]
    if not shown:
        raise RuntimeError(f"no dropdown text right of {label!r} in Effect Controls; nothing was clicked")
    return {"label": row["box"], "value": shown[0]["text"], "value_box": shown[0]["box"]}


def shows(shown: str, option: str) -> bool:
    """Whether a dropdown showing `shown` holds `option`. Premiere cuts long names short ("Cross Dis...",
    which OCR may read as "Cross Dis— v", the chevron as "v"). Spaces are ignored: OCR read "Center at
    Cut" as "Centerat Cut" (live 2026-11-30)."""
    option = re.sub(r"\s+", "", option).casefold()
    for text in {shown, " ".join(_strip_glyphs(shown.split()))}:
        text = re.sub(r"\s+", "", text).casefold()
        head = re.sub(r"(\.{1,3}|…|—|–)$", "", text)
        if (option == text) if head == text else (bool(head) and option.startswith(head)):
            return True
    return False


FITTED_MOVE = 300  # px the playhead moves across a whole sequence fitted to the timeline, at least (~650 at 1294 px wide)
CHECKBOX = 12 # an Effect Controls checkbox: a 12x12 light outline right of its label (live 2026-11-29)


def checkbox_at(image: Image.Image, label_box) -> tuple[int, int]:
    """The centre of the checkbox right of the label `label_box`: the first pair of light vertical
    edges CHECKBOX - 1 apart within 80 px of the label's right end."""
    g = np.asarray(image.convert("L")).astype(int)
    cy = (label_box[1] + label_box[3]) // 2
    band = g[cy - 7:cy + 8, label_box[2] + 2:label_box[2] + 82] > 150
    edge = band.sum(axis=0) >= 8
    for x in range(len(edge) - CHECKBOX + 1):
        if edge[x] and edge[x + CHECKBOX - 1]:
            return label_box[2] + 2 + x + CHECKBOX // 2, cy
    raise RuntimeError("no checkbox right of the label in Effect Controls; nothing was clicked")


def box_ticked(image: Image.Image, centre: tuple[int, int]) -> bool:
    """A checkbox's state from its inside (the 8x8 inside the outline)."""
    x, y = centre
    return float(np.asarray(image.convert("L")).astype(int)[y - 4:y + 4, x - 4:x + 4].mean()) > TICKED_MEAN


def _centre(box) -> tuple[int, int]:
    return (box[0] + box[2]) // 2, (box[1] + box[3]) // 2


def _ocr_window() -> tuple[list[dict], tuple[int, int]]:
    from cutdeck import ocr
    left, top, _, _ = _rect(screenshot.premiere_window())
    return ocr.read(window_image()), (left, top)


def _ocr_near(label_box) -> list[dict]:
    """OCR of the panel around a row, in window pixels. Windows OCR missed a row's short number in
    the whole window ("50") and read it in a crop of Effect Controls (live 2026-11-30)."""
    from cutdeck import ocr
    x0, y0, _, y1 = label_box
    box = (max(0, x0 - 20), max(0, y0 - 130), x0 + 400, y1 + 10)
    return ocr.read(window_image().crop(box), (box[0], box[1]))


def collapsed_groups(lines: list[dict]) -> list[dict]:
    """Effect Controls groups below the transition's Alignment row that are closed: OCR reads the
    twirl as ">" ("> Transition Timing"; "v ..." once open). A ">" before a stopwatch ("> t) Ease In")
    opens a value graph, not a group (live 2026-11-30)."""
    anchor = next((l for l in lines if l["text"].startswith("Alignment")), None)
    if anchor is None:  # was a bare StopIteration, which asyncio turns into an unrelated error (helper fake, 2026-11-30)
        raise RuntimeError("Effect Controls no longer shows the transition (no Alignment row); nothing was typed")
    anchor = anchor["box"]
    return [l for l in lines if l["words"][0]["text"] == ">" and len(l["words"]) > 1 and len(l["words"][1]["text"]) > 2
            and l["box"][1] > anchor[3] and anchor[0] - 150 < l["box"][0] < anchor[2] + 150]


def _show_row(lines: list[dict], origin: tuple[int, int], label: str) -> list[dict]:
    """The window's OCR lines with the row `label` in view, opening closed groups one by one until it
    shows. Opening a group is view state: the save does not change (live 2026-11-30)."""
    for _ in range(6):
        if _shows_label(lines, label):
            return lines
        closed = collapsed_groups(lines)
        if not closed:
            return lines
        twirl = closed[0]["words"][0]["box"]
        _click_main(origin[0] + (twirl[0] + twirl[2]) // 2, origin[1] + (twirl[1] + twirl[3]) // 2)
        time.sleep(0.6)
        lines = _ocr_window()[0]
    return lines


def _shows_label(lines: list[dict], label: str) -> bool:
    """Whether a row `label` shows; two rows with it still refuse (in _label_line)."""
    try:
        _label_line(lines, label)
    except RuntimeError as e:
        if " 0 rows" not in str(e):
            raise
        return False
    return True


def number_row(label_box) -> dict:
    """The number right of a row's label, read from a crop of just that strip at three scales; a value
    counts only when two reads agree. Whole-window OCR missed "50" and "0.0 %" and read "100.0 %" as
    "1000 96"; each scale alone misread one of the three, two agreeing never did (live 2026-11-30)."""
    from cutdeck import ocr
    x0, y0, y1 = label_box[2] + 8, label_box[1] - 6, label_box[3] + 6
    strip = window_image().crop((x0, y0, x0 + 260, y1)).convert("RGB")  # an audio transition's value sits ~175 px right of its label
    reads = []
    for k in (2, 3, 4):
        pad = ImageOps.expand(strip.resize((strip.width * k, strip.height * k), Image.LANCZOS), border=30, fill=(0, 0, 0))
        line = next((l for l in sorted(ocr.read(pad), key=lambda l: l["box"][0]) if _number(l["text"]) is not None), None)
        if line:
            b = [(v - 30) // k for v in line["box"]]
            reads.append((_number(line["text"]), (x0 + b[0], y0 + b[1], x0 + b[2], y0 + b[3])))
    agreed = [r for r in reads if sum(o[0] == r[0] for o in reads) >= 2]
    if not agreed:
        raise RuntimeError(f"no number right of the label in Effect Controls (reads {[r[0] for r in reads]}; a dropdown "
                           "takes the option's name, a checkbox true or false); nothing was typed")
    return {"value": agreed[0][0], "value_box": agreed[0][1]}


def _number_row(lines: list[dict], origin: tuple[int, int], label: str, value: float) -> dict:
    box = _label_line(lines, label)["box"]
    before = number_row(box)
    cx, cy = _centre(before["value_box"])
    _click_main(origin[0] + cx, origin[1] + cy)
    press(VK_CONTROL, VK_A)
    type_text(f"{value:g}")
    press(VK_RETURN)
    after = _read_back(lambda: number_row(box)["value"], label)
    return {"before": before["value"], "after": after, "ok": abs(after - value) <= 0.05}


def _read_back(read, label: str, wait_s: float = 3.0):
    """The row's value once Effect Controls shows it again: a change can redraw the panel (Fade Value
    renames a Constant Power to Custom Fade, live 2026-11-30), and a read too soon sees no value."""
    end = time.monotonic() + wait_s
    while True:
        time.sleep(0.4)
        try:
            return read()
        except RuntimeError:
            if time.monotonic() > end:
                raise RuntimeError(f"{label!r} was typed but Effect Controls shows no value to read back; "
                                   "check it, and Edit > Undo if it is wrong") from None


def _timecode(lines: list[dict], origin: tuple[int, int], label: str, value: str) -> dict:
    box = _label_line(lines, label)["box"]
    before = timecode_row(box)
    cx, cy = _centre(before["value_box"])
    _click_main(origin[0] + cx, origin[1] + cy)
    press(VK_CONTROL, VK_A)
    type_text(value)
    press(VK_RETURN)
    after = _read_back(lambda: timecode_row(_label_line(_ocr_near(box), label)["box"])["value"], label)
    return {"before": before["value"], "after": after, "ok": after == value}


def _checkbox(lines: list[dict], origin: tuple[int, int], label: str, value: bool) -> dict:
    centre = checkbox_at(window_image(), _label_line(lines, label)["box"])
    before = box_ticked(window_image(), centre)
    if before != value:
        _click_main(origin[0] + centre[0], origin[1] + centre[1])
        time.sleep(0.3)
    after = box_ticked(window_image(), centre)
    return {"before": before, "after": after, "ok": after == value}


def _dropdown(lines: list[dict], origin: tuple[int, int], label: str, value: str) -> dict:
    from cutdeck import ocr
    before = dropdown_row(lines, label)
    if shows(before["value"], value):
        return {"before": before["value"], "after": before["value"], "ok": True}
    main = screenshot.premiere_window()
    cx, cy = _centre(before["value_box"])
    _click_main(origin[0] + cx, origin[1] + cy)
    popup = _user32().GetForegroundWindow()
    if popup == main or _pid(popup) != _pid(main):
        raise RuntimeError(f"clicking {label!r} opened no list; nothing was picked")
    options = ocr.read(grab(popup))  # a popup is its own window: PrintWindow of the main one misses it
    hit = [o for o in options if o["text"].strip().casefold() == value.strip().casefold()]
    if len(hit) != 1:
        press(VK_ESCAPE)
        time.sleep(0.3)
        raise RuntimeError(f"{label!r} lists {[o['text'] for o in options]}, not {value!r}; nothing was picked")
    px, py, _, _ = _rect(popup)
    click(px + _centre(hit[0]["box"])[0], py + _centre(hit[0]["box"])[1])
    time.sleep(0.4)
    after = dropdown_row(_ocr_window()[0], label)["value"]
    return {"before": before["value"], "after": after, "ok": shows(after, value)}


async def set_transition_setting(premiere, args: dict) -> dict:
    """Select the transition on `track` that covers `at_ticks`, then set its Effect Controls row
    `setting` to `value` (a number, a dropdown option's name, or true/false for a checkbox), and
    read the row back."""
    seq, track, at, label, value = args.get("sequence"), args["track"], args["at_ticks"], args["setting"], args["value"]
    tl = await premiere("read_timeline", {"sequence": seq, "tracks": [track]})
    seq = tl["name"]
    row = next(t for t in tl["tracks"] if t["id"] == track)
    if not row.get("transitions"):
        raise ValueError(f"{track} has no transition (read_timeline counts them; the saved .prproj has their times)")
    clip = next((c for c in row["clips"] if int(c["start_ticks"]) <= int(at) <= int(c["end_ticks"])), None)
    if clip is None:
        raise ValueError(f"no clip on {track} at {at} ticks: a transition sits on a clip's edge")
    away = "0" if int(at) > int(tl["end_ticks"]) // 2 else tl["end_ticks"]

    def fit() -> dict:
        press(0xDC)  # \ : zoom the timeline to the whole sequence
        time.sleep(0.4)
        return {}
    await premiere("select_clips", {"sequence": seq, "clips": []})
    for _ in range(2):  # `\` toggles: on a timeline already fitted it zooms back out (live 2026-11-29)
        await keys.run_focused(premiere, "timeline", seq, fit)
        await premiere("set_playhead", {"sequence": seq, "ticks": away})
        img_away = await asyncio.to_thread(window_when, _steady)
        await premiere("set_playhead", {"sequence": seq, "ticks": at})
        img_at = await asyncio.to_thread(window_when, _steady)
        x, top, bottom = playhead_column(img_away, img_at)
        if abs(x - playhead_column(img_at, img_away)[0]) >= FITTED_MOVE * abs(int(at) - int(away)) / int(tl["end_ticks"]):
            break
    else:
        raise RuntimeError("the timeline would not zoom to the whole sequence (\\); nothing was clicked")
    await premiere("select_clips", {"sequence": seq, "clips": [clip["id"]]})
    img_sel = await asyncio.to_thread(window_when, _steady)
    try:
        y0, y1 = track_band(img_at, img_sel, x, top, bottom)
    except RuntimeError:
        import tempfile
        for tag, im in (("away", img_away), ("at", img_at), ("selected", img_sel)):
            im.save(Path(tempfile.gettempdir()) / f"cutdeck-transition-{tag}.png")
        raise
    left, top_w, _, _ = _rect(screenshot.premiere_window())
    point = (left + x + 3, top_w + y0 + round(0.7 * (y1 - y0)))

    def select_and_set() -> dict:
        _click_main(*point)
        lines, origin = _ocr_window()
        if not any(l["text"].startswith("Alignment") for l in lines):
            raise RuntimeError("the click did not select a transition (Effect Controls shows no Alignment row); nothing was typed")
        lines = _show_row(lines, origin, label)
        kind = (_checkbox if isinstance(value, bool) else _number_row if not isinstance(value, str)
                else _timecode if TIMECODE.fullmatch(value) else _dropdown)
        return kind(lines, origin, label, value)
    result = await keys.run_focused(premiere, None, seq, select_and_set)
    if not result["ok"]:
        raise RuntimeError(f"{label} reads {result['after']!r} after setting {value!r}; check Effect Controls")
    return {"sequence": seq, "track": track, "at_ticks": at, "setting": label, "before": result["before"],
            "after": result["after"], "clicked": point,
            "note": "Effect Controls shows numbers to one decimal and long option names cut short; the saved .prproj holds the value. One Edit > Undo reverts it."}
