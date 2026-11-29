"""premiere_dialog: fill any Premiere dialog its template describes (method 5 of the coverage loop).

Premiere's dialog templates (`Settings/EveScripts/*Dialog*.adam.eve`, read into
docs/research/premiere-dialogs.json by tools/premiere/eve_dialogs.py) give each dialog's title and its
controls: type, label, group, range, popup items. The dialog itself is drawn by Premiere, so a field
is found by its label in OCR (within its group when labels repeat: "Add video tracks > Amount"), set
by a click on its number and typing, and read back from the focused Edit control (WM_GETTEXT) before OK. Any mismatch presses Escape: nothing applies.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from PIL import Image

from cutdeck import keys, menu, ocr, premiere_ui as ui, screenshot
from cutdeck.commands.core import Command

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
    hits = [l for l in lines if top < l["box"][1] < bottom
            and [_bare(w["text"]) for w in l["words"][:len(want)]] == want]
    if len(hits) != 1:
        raise RuntimeError(f"the dialog shows {len(hits)} '{control['label']}' labels there; nothing was typed")
    words = hits[0]["words"][:len(want)]
    return words[0]["box"][0], min(w["box"][1] for w in words), words[-1]["box"][2], max(w["box"][3] for w in words)


def focused_text(hwnd: int) -> str:
    """The text of the dialog's focused Win32 Edit control (WM_GETTEXT): exact, no OCR. A focused
    number field is a real Edit (cutdeck.premiere_ui._replace_field; live 2026-11-30)."""
    import ctypes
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


def fill(path: str, fields: dict) -> dict:
    """Open the dialog behind menu item `path`, fill `fields`, read each back, press OK (blocking)."""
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
            label = find_label(read_lines(image), template, control)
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
                raise RuntimeError("checkbox fields are not proven yet")
            else:
                raise RuntimeError("popup fields are not proven yet")
            done[field] = {"before": before, "after": after}
            if not ok:
                raise RuntimeError(f"{field!r} reads {after!r} after typing {value!r}")
        ui._confirm(hwnd, title)
    except Exception:
        ui.close_dialog(hwnd, title)
        raise
    return {"dialog": title, "fields": done, "note": "Each field was read back before OK. One Edit > Undo reverts what the dialog did."}


async def dialog(premiere, args: dict) -> dict:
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
        group: "Add video tracks > Amount". Number fields only so far. Any mismatch presses Escape and nothing applies. One
        Edit > Undo reverts the dialog's change. Takes over the mouse and keyboard briefly.
        """,
        (("path", str), ("fields", dict), ("sequence", str | None, None)),
        run=lambda args, premiere: dialog(premiere, args), routes=("premiere_ui", "menu", "uxp")),
}
