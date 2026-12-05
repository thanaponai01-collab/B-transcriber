"""premiere_dialog: fill any Premiere dialog its template describes (method 5 of the coverage loop).

Premiere's dialog templates (`Settings/EveScripts/*Dialog*.adam.eve`, read into
docs/research/premiere-dialogs.json by tools/premiere/eve_dialogs.py) give each dialog's title and its
controls: type, label, group, range, popup items. The dialog itself is drawn by Premiere, so a field
is found by its label in OCR (within its group when labels repeat: "Add video tracks > Amount"), set
by a click on its number and typing, and read back from the focused Edit control (WM_GETTEXT) before OK.
A popup is picked from the list window it opens; a checkbox is clicked and read back from pixels. Any mismatch presses Escape: nothing applies.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import TYPE_CHECKING

from cutdeck.commands.core import Command

if TYPE_CHECKING:
    from PIL import Image

TEMPLATES = Path(__file__).resolve().parents[2] / "docs" / "research" / "premiere-dialogs.json"
NUMBER = ("inline_edit_number", "edit_number")


def templates() -> dict[str, dict]:
    """Dialog title -> its template."""
    data = json.loads(TEMPLATES.read_text(encoding="utf-8"))["dialogs"]
    return {d["title"]: d for d in data.values()}


def _bare(text: str | None) -> str:
    return (text or "").strip().rstrip(":").strip().casefold()


def control_for(template: dict, field: str) -> dict:
    """The template control a field names: "Label" or "Group > Label" when the label repeats."""
    group, _, label = field.rpartition(" > ")
    hits = [c for c in template["controls"] if _bare(c["label"]) == _bare(label)
            and (not group or _bare(c["group"]) == _bare(group))]
    if len(hits) != 1:
        names = sorted({(f'{c["group"]} > ' if c["group"] else "") + c["label"] for c in template["controls"] if c["label"]})
        raise ValueError(f"{field!r} names {len(hits)} controls in {template['title']!r}; fields: {names}")
    return hits[0]


def check(template: dict, fields: dict) -> list[tuple[str, dict, object]]:
    """Every field resolved to its control, with its value checked against the control's type and range."""
    out = []
    for field, value in fields.items():
        c = control_for(template, field)
        if c["type"] in NUMBER:
            if type(value) not in (int, float):
                raise ValueError(f"{field!r} is a number field")
            if not c.get("min_value", -1e18) <= value <= c.get("max_value", 1e18):
                raise ValueError(f"{field!r} takes {c.get('min_value')}-{c.get('max_value')}")
        elif c["type"] == "checkbox":
            if type(value) is not bool:
                raise ValueError(f"{field!r} is a checkbox: true or false")
        elif c["type"] == "popup":
            if not isinstance(value, str) or (c["items"] and _bare(value) not in map(_bare, c["items"])):
                raise ValueError(f"{field!r} is a popup: one of {c['items'] or 'its listed options'}")
        else:
            raise ValueError(f"{field!r} is a {c['type']}, which premiere_dialog does not fill yet")
        out.append((field, c, value))
    return out


def read_lines(image: Image.Image) -> list[dict]:
    """OCR lines of a dialog at x1 and x2: a focused field's label was read only at x2 (live 2026-11-30)."""
    from PIL import Image
    from cutdeck import ocr
    lines = ocr.read(image)
    for l in ocr.read(image.resize((image.width * 2, image.height * 2), Image.LANCZOS)):
        box = tuple(v // 2 for v in l["box"])
        if not any(abs(box[0] - m["box"][0]) < 6 and abs(box[1] - m["box"][1]) < 6 for m in lines):
            lines.append({**l, "box": box, "words": [{**w, "box": tuple(v // 2 for v in w["box"])} for w in l["words"]]})
    return lines


def find_label(lines: list[dict], template: dict, control: dict) -> tuple:
    """The label's box: the line starting with the label, below the control's group header and above
    the next group header."""
    top, bottom = -1, 10 ** 6
    if control["group"]:
        head = [l for l in lines if _bare(l["text"]) == _bare(control["group"])]
        if len(head) != 1:
            raise RuntimeError(f"the dialog shows {len(head)} '{control['group']}' groups; nothing was typed")
        top = head[0]["box"][3]
        groups = {_bare(c["group"]) for c in template["controls"] if c["group"]} - {_bare(control["group"])}
        below = [l["box"][1] for l in lines if _bare(l["text"]) in groups and l["box"][1] > top]
        bottom = min(below, default=bottom)
    want = _bare(control["label"]).split()

    def label_words(line):
        words = line["words"]
        if len(words) > len(want) and len(words[0]["text"]) == 1:  # a checkbox OCR reads as "O" before its label
            words = words[1:]
        return words[:len(want)] if [_bare(w["text"]) for w in words[:len(want)]] == want else None
    hits = []
    for l in lines:
        w = label_words(l) if top < l["box"][1] < bottom else None
        if w and not any(abs(w[0]["box"][0] - h[0]["box"][0]) < 8 and abs(w[0]["box"][1] - h[0]["box"][1]) < 8 for h in hits):
            hits.append(w)  # the x1 and x2 reads of one label (one with the checkbox glyph, one without) count once
    if len(hits) != 1:
        raise RuntimeError(f"the dialog shows {len(hits)} '{control['label']}' labels there; nothing was typed")
    words = hits[0]
    return words[0]["box"][0], min(w["box"][1] for w in words), words[-1]["box"][2], max(w["box"][3] for w in words)


def focused_text(hwnd: int) -> str:
    """The text of the dialog's focused Win32 Edit control (WM_GETTEXT): exact, no OCR. A focused
    number field is a real Edit (cutdeck.premiere_ui._replace_field; live 2026-11-30)."""
    import ctypes
    from cutdeck import premiere_ui as ui
    info = ui._thread_info(hwnd)
    if not (info and info.hwndFocus and ui._class(info.hwndFocus) == "Edit"):
        got = ui._class(info.hwndFocus) if info and info.hwndFocus else None
        raise RuntimeError(f"the click did not focus a text field (focus: {got!r}); nothing was typed")
    buf = ctypes.create_unicode_buffer(256)
    ui._user32().SendMessageW(info.hwndFocus, 0x000D, 256, buf)  # WM_GETTEXT
    return buf.value


def hot_text_x(image: Image.Image, label) -> int | None:
    """The middle of the blue number drawn right of `label`. A number field that does not have focus is
    bare blue text; a click beside it misses, a click on it opens its edit box (live 2026-11-30). None
    when the field already shows its edit box (white text)."""
    import numpy as np
    a = np.asarray(image.convert("RGB")).astype(int)[label[1] - 2:label[3] + 3, label[2] + 2:label[2] + 90]
    cols = np.where(((a[:, :, 2] > 150) & (a[:, :, 2] - a[:, :, 0] > 60)).any(axis=0))[0]
    if not len(cols):
        return None
    run = cols[cols <= cols[0] + 40]
    return label[2] + 2 + int((run[0] + run[-1]) // 2)


def same_text(shown: str, want: str) -> bool:
    """Whether OCR text `shown` is the item `want`: case, spaces and punctuation ignored, I/l/| read as 1
    and O as 0 ("After Video I"), and a tick mark OCR reads before the current item ("s/ After Video 3")."""
    def norm(t):
        t = "".join(ch for ch in t.casefold() if ch.isalnum())
        return t.translate(str.maketrans("il|o", "1110"))
    shown, want = norm(shown), norm(want)
    return shown == want or (shown.endswith(want) and len(shown) - len(want) <= 3)


def value_right_of(lines: list[dict], label) -> dict | None:
    """The OCR line on the label's row that starts right of it (a popup's shown item)."""
    row = [l for l in lines if l["box"][0] > label[2] and l["box"][1] < label[3] and l["box"][3] > label[1]]
    return min(row, key=lambda l: l["box"][0], default=None)


def popup_window(owner: int, timeout_s: float = 2.0) -> int:
    """The popup list Premiere opens over a dialog: its own window (`DroverLord - Window Class`,
    title OS_PopupWindow) in front (live 2026-11-30)."""
    from cutdeck import keys, premiere_ui as ui
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        h = ui._user32().GetForegroundWindow()
        if h != owner and ui._pid(h) == ui._pid(owner) and keys.window_title(h) == "OS_PopupWindow":
            time.sleep(0.3)
            return h
        time.sleep(0.1)
    raise RuntimeError("the popup list did not open")


def set_popup(hwnd: int, title: str, lines: list[dict], label, value: str) -> tuple[str, str]:
    from cutdeck import premiere_ui as ui
    left, top, _, _ = ui._rect(hwnd)
    shown = value_right_of(lines, label)
    before = shown["text"] if shown else ""
    x = (shown["box"][0] + shown["box"][2]) // 2 if shown else label[2] + 40
    ui.click(left + x, top + (label[1] + label[3]) // 2)
    popup = popup_window(hwnd)
    items = [l for l in read_lines(ui.grab(popup)) if same_text(l["text"], value)]
    if len(items) != 1:
        ui.press(ui.VK_ESCAPE)
        time.sleep(0.3)
        raise RuntimeError(f"the popup list shows {len(items)} items reading {value!r}")
    pl, pt, _, _ = ui._rect(popup)
    box = items[0]["box"]
    ui.click(pl + (box[0] + box[2]) // 2, pt + (box[1] + box[3]) // 2)
    time.sleep(0.4)
    ui.require_front(hwnd, title)
    after = value_right_of(read_lines(ui.grab(hwnd)), label)
    return before, after["text"] if after else ""


def set_checkbox(hwnd: int, title: str, label, value: bool) -> tuple[bool, bool]:
    """Click the box left of the label when its state differs, and read the state back from pixels.
    The box's centre is 15 px left of the label: Reverse speed's label starts at 328 and its box
    (premiere_ui.REVERSE_BOX) is at 313, Ripple edit's at 292 and 277."""
    from cutdeck import premiere_ui as ui
    left, top, _, _ = ui._rect(hwnd)
    x, y = label[0] - 15, (label[1] + label[3]) // 2
    before = ui.ticked(ui.grab(hwnd), x, y)
    if before != value:
        ui.click(left + x, top + y)
        time.sleep(0.3)
        ui.require_front(hwnd, title)
    return before, ui.ticked(ui.grab(hwnd), x, y)


def fill(path: str, fields: dict) -> dict:
    """Open the dialog behind menu item `path`, fill `fields`, read each back, press OK (blocking)."""
    from cutdeck import keys, menu, premiere_ui as ui, screenshot
    item = next((it for it in menu.items() if it["path"] == path), None)
    if item is None:
        raise RuntimeError(f"Premiere has no menu item {path}")
    if not ui._user32().PostMessageW(screenshot.premiere_window(), menu.WM_COMMAND, item["id"], 0):
        raise RuntimeError("PostMessage to Premiere failed")
    hwnd, end = None, time.monotonic() + 5
    while time.monotonic() < end and not hwnd:
        h = ui._user32().GetForegroundWindow()
        hwnd = h if ui._class(h) == "#32770" and ui._pid(h) == ui._pid(screenshot.premiere_window()) else None
        time.sleep(0.1)
    if not hwnd:
        raise RuntimeError(f"{path} opened no dialog (is the item enabled here?)")
    title = keys.window_title(hwnd)
    time.sleep(0.3)
    try:
        template = templates().get(title)
        if template is None:
            raise RuntimeError(f"no template for the dialog {title!r} (docs/research/premiere-dialogs.json)")
        plan = check(template, fields)
        left, top, _, _ = ui._rect(hwnd)
        done = {}
        for field, control, value in plan:
            ui.require_front(hwnd, title)
            image = ui.grab(hwnd)
            lines = read_lines(image)
            label = find_label(lines, template, control)
            if control["type"] in NUMBER:
                x = hot_text_x(image, label)
                point = (left + (x if x is not None else label[2] + 20), top + (label[1] + label[3]) // 2)
                ui.click(*point)
                time.sleep(0.2)
                try:
                    before = focused_text(hwnd)
                except RuntimeError as e:
                    raise RuntimeError(f"{field!r} at {point}: {e}") from None
                ui.press(ui.VK_CONTROL, ui.VK_A)
                ui.type_text(f"{value:g}")
                time.sleep(0.2)
                after = focused_text(hwnd)
                ok = ui._number(after) == value  # no Tab: it moved focus to a popup that the next field's click could not take back (live 2026-11-30)
            elif control["type"] == "checkbox":
                before, after = set_checkbox(hwnd, title, label, value)
                ok = after == value
            else:
                before, after = set_popup(hwnd, title, lines, label, value)
                ok = same_text(after, value)
            done[field] = {"before": before, "after": after}
            if not ok:
                raise RuntimeError(f"{field!r} reads {after!r} after setting {value!r}")
        ui._confirm(hwnd, title)
    except Exception:
        ui.close_dialog(hwnd, title)
        raise
    return {"dialog": title, "fields": done, "note": "Each field was read back before OK. One Edit > Undo reverts what the dialog did."}


async def dialog(premiere, args: dict) -> dict:
    from cutdeck import keys
    return await keys.run_focused(premiere, "timeline" if args.get("sequence") else None, args.get("sequence"),
                                  lambda: fill(args["path"], args["fields"]))


def _dialog_arguments(args: dict, jobs) -> dict:
    if not isinstance(args.get("path"), str) or " > " not in args["path"] or not args["path"].endswith("..."):
        raise ValueError('path must be a menu item that opens a dialog, e.g. "Sequence > Add Tracks..."')
    fields = args.get("fields")
    if not isinstance(fields, dict) or not fields:
        raise ValueError('fields must map a label ("Group > Label" when it repeats) to a value')
    out = {"path": args["path"], "fields": fields}
    if args.get("sequence") is not None:
        out["sequence"] = args["sequence"]
    return out


COMMANDS = {
    "dialog": Command(
        60, _dialog_arguments, "destructive",
        """
        Fill a Premiere dialog and press OK, as a person does (Premiere UI route): opens the menu
        item `path` (e.g. "Sequence > Add Tracks..."), checks `fields` against the dialog's own
        template (docs/research/premiere-dialogs.json: labels, types, ranges), types each number,
        reads it back from the field itself, then OK. A label that repeats is named with its
        group: "Add video tracks > Amount". Number, checkbox and popup fields. Any mismatch presses Escape and nothing applies. One
        Edit > Undo reverts the dialog's change. Takes over the mouse and keyboard briefly.
        """,
        (("path", str), ("fields", dict), ("sequence", str | None, None)),
        run=lambda args, premiere: dialog(premiere, args), routes=("premiere_ui", "menu", "uxp")),
}
