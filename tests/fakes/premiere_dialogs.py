"""The helper-side fake for the Premiere UI route's dialogs: what `premiere_dialog` sees and touches.

Premiere draws its dialogs itself, so the route reads pixels and OCR and sends clicks and keys. This
fake serves those from a model of each dialog, laid out as measured live (tests/data/dialogs/layouts.json),
with the behaviour measured live (docs/PREMIERE_FACTS.md, rows "Premiere dialogs"):
- the dialog opens with its default number field focused as a Win32 Edit (WM_GETTEXT reads it);
- a number field without focus is blue digits; a click on them focuses it, a click beside them focuses
  nothing editable;
- a popup opens a separate OS_PopupWindow list, one item per 24 px row, the current one ticked;
- a checkbox sits 15 px left of its label and shows its state in the pixels inside its box;
- Enter applies the dialog to the sequence, Escape closes it with nothing applied.
The real `cutdeck.commands.dialog` code, `premiere_ui` helpers and `menu` code run unchanged on top.
OCR here reads every line exactly; live it misses some (a focused field's label at x1, "1" read as "I").
"""
from __future__ import annotations

import ctypes
import json
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PIL import Image, ImageDraw

import premiere_input
from premiere_input import TICKS, FakePremiere

LAYOUTS = json.loads((Path(__file__).resolve().parents[1] / "data" / "dialogs" / "layouts.json").read_text(encoding="utf-8"))
MAIN, DIALOG, POPUP, EDIT, OTHER = 1, 100, 200, 300, 400
ORIGIN = (472, 447)  # where the dialog's top-left sits on screen
POPUP_ORIGIN = (570, 592)
BLUE, TICKED, UNTICKED, BG = (64, 150, 243), 164, 50, (30, 30, 30)
VK_TAB, VK_RETURN, VK_CONTROL, VK_ESCAPE, VK_A = 0x09, 0x0D, 0x11, 0x1B, 0x41


def _line(text: str, box) -> dict:
    parts, (x0, y0, x1, y1) = text.split(), box
    w = (x1 - x0) / max(len(parts), 1)
    return {"text": text, "box": tuple(box),
            "words": [{"text": t, "box": (round(x0 + i * w), y0, round(x0 + (i + 1) * w), y1)} for i, t in enumerate(parts)]}


def _scaled(line: dict, k: int) -> dict:
    return {**line, "box": tuple(v * k for v in line["box"]),
            "words": [{**w, "box": tuple(v * k for v in w["box"])} for w in line["words"]]}


class FakeDialogPremiere(FakePremiere):
    """FakePremiere plus the dialogs in layouts.json, reached through their menu items."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.dialog = None  # {"title", "layout", "values", "focus"} while open
        self.popup = None  # the field name whose list is open
        self.select_all = False
        self.remembered = {"Ripple edit (shift trailing clips)": False}  # Premiere keeps Ripple between uses

    # --- the sequence change each dialog makes on OK ---------------------------------------------
    def _items(self, kind: str) -> list[str]:
        tracks = [t for t in self.tracks if t[0] == kind]
        name = {"V": "Video", "A": "Audio"}[kind]
        return ["Before First Track", *[f"After {name} {t[1:]}" for t in tracks]]

    def _add_tracks(self, kind: str, count: int, placement: str) -> None:
        tracks = [(t, self.tracks[t], self.transitions[t]) for t in self.tracks if t[0] == kind]
        at = self._items(kind).index(placement)  # 0: before the first track, n: after track n
        tracks[at:at] = [(None, [], set())] * int(count)
        other = [(t, self.tracks[t], self.transitions[t]) for t in self.tracks if t[0] != kind]
        ordered = (tracks + other) if kind == "V" else (other + tracks)
        renamed = [(f"{t[0] if t else kind}{i}", c, tr) for i, (t, c, tr) in
                   ((sum(1 for x, *_ in ordered[:j + 1] if (x or kind)[0] == (t or kind)[0]), (t, c, tr))
                    for j, (t, c, tr) in enumerate(ordered))]
        self.tracks = {n: c for n, c, _ in renamed}
        self.transitions = {n: tr for n, _, tr in renamed}

    def _apply(self, title: str, v: dict) -> None:
        if title == "Add Tracks":
            self._add_tracks("V", v["Add video tracks > Amount"], v["Add video tracks > Placement"])
            self._add_tracks("A", v["Add audio tracks > Amount"], v["Add audio tracks > Placement"])
        elif title == "Clip speed / duration":
            for _, c in self._selected_clips():
                c["end"] = c["start"] + round((c["end"] - c["start"]) * 100 / float(v["Speed"]))
                c["reversed"] = v["Reverse speed"]
            self.remembered["Ripple edit (shift trailing clips)"] = v["Ripple edit (shift trailing clips)"]

    def run(self, path: str) -> None:
        if path.startswith("Window > Timelines > "):
            return  # focuses the timeline; changes nothing
        title = next((t for t, lay in LAYOUTS.items() if t != "about" and lay["path"] == path), None)
        if title is None:
            return super().run(path)
        if title == "Clip speed / duration" and not self.selected:
            return  # the item does nothing with no clip selected (open_dialog then times out)
        lay = LAYOUTS[title]
        values = {}
        for name, f in lay["fields"].items():
            if f["type"] == "number":
                values[name] = f["value"]
            elif f["type"] == "popup":
                values[name] = self._items("V" if "video" in f["items"] else "A")[-1]
            elif name in self.remembered:
                values[name] = self.remembered[name]
            else:
                values[name] = any(c.get("reversed") for _, c in self._selected_clips())
        focus = next(n for n, f in lay["fields"].items() if f.get("focus"))
        self.dialog = {"title": title, "layout": lay, "values": values, "focus": focus, "text": None}
        self.select_all = True  # the default field opens with its text selected

    # --- pixels and OCR ----------------------------------------------------------------------------
    def _render(self) -> Image.Image:
        lay, d = self.dialog["layout"], self.dialog
        im = Image.new("RGB", tuple(lay["size"]), BG)
        draw = ImageDraw.Draw(im)
        for name, f in lay["fields"].items():
            if f["type"] == "number" and name != d["focus"]:
                draw.rectangle(f["digit"], fill=BLUE)
            elif f["type"] == "checkbox":
                x, y = f["box"]
                draw.rectangle((x - 4, y - 4, x + 4, y + 4), fill=(TICKED,) * 3 if d["values"][name] else (UNTICKED,) * 3)
        im.info["fake"] = "dialog"
        return im

    def _lines(self, window: str) -> list[dict]:
        if window == "popup":
            f = self.dialog["layout"]["fields"][self.popup]
            pop = self.dialog["layout"]["popup"]
            x0, y0, x1, y1 = pop["first"]
            items = self._items("V" if "video" in f["items"] else "A")
            return [_line(("s/ " if it == self.dialog["values"][self.popup] else "") + it,
                          (x0 - (17 if it == self.dialog["values"][self.popup] else 0), y0 + i * pop["row"], x1, y1 + i * pop["row"]))
                    for i, it in enumerate(items)]
        lay, d = self.dialog["layout"], self.dialog
        out = [_line(self.dialog["title"], (16, 10, 74, 20))] + [_line(h, b) for h, b in lay["headers"].items()]
        for name, f in lay["fields"].items():
            out.append(_line(name.rpartition(" > ")[2], f["label"]))
            if f["type"] == "popup":
                out.append(_line(d["values"][name], f["value_box"]))
        return out

    def ocr_read(self, image: Image.Image) -> list[dict]:
        for window, size in (("dialog", self.dialog["layout"]["size"]), ("popup", self.dialog["layout"].get("popup", {}).get("size"))):
            if size and image.width % size[0] == 0 and image.width // size[0] in (1, 2, 3, 4) and image.height == size[1] * (image.width // size[0]):
                if window == "popup" and self.popup is None:
                    continue
                return [_scaled(l, image.width // size[0]) for l in self._lines(window)]
        raise AssertionError(f"the fake OCR got an image it did not draw: {image.size}")

    def grab(self, hwnd: int) -> Image.Image:
        if hwnd == POPUP:
            im = Image.new("RGB", tuple(self.dialog["layout"]["popup"]["size"]), BG)
            return im
        assert hwnd == DIALOG and self.dialog, hwnd
        return self._render()

    # --- clicks and keys ---------------------------------------------------------------------------
    def click(self, x: int, y: int) -> None:
        if self.popup is not None:
            px, py = x - POPUP_ORIGIN[0], y - POPUP_ORIGIN[1]
            for line in self._lines("popup"):
                b = line["box"]
                if b[0] <= px <= b[2] + 60 and b[1] - 6 <= py <= b[3] + 6:
                    self.dialog["values"][self.popup] = line["text"].removeprefix("s/ ")
            self.popup = None
            return
        x, y = x - ORIGIN[0], y - ORIGIN[1]
        d = self.dialog
        for name, f in d["layout"]["fields"].items():
            hit = lambda b, pad=0: b[0] - pad <= x <= b[2] + pad and b[1] - pad <= y <= b[3] + pad  # noqa: E731
            if f["type"] == "number" and (hit(f["edit"]) if name == d["focus"] else hit(f["digit"], 2)):
                d["focus"], self.select_all = name, True
                return
            if f["type"] == "popup" and hit(f["value_box"]):
                self.popup = name
                return
            if f["type"] == "checkbox" and abs(x - f["box"][0]) <= 6 and abs(y - f["box"][1]) <= 6:
                d["values"][name] = not d["values"][name]
                return
        d["focus"] = None  # a click on nothing editable takes focus off the field (live: DroverLord)

    def press(self, *vks: int) -> None:
        if self.popup is not None and VK_ESCAPE in vks:
            self.popup = None
        elif VK_ESCAPE in vks:
            self.dialog = None
        elif VK_RETURN in vks:
            self._apply_and_close()
        elif vks == (VK_CONTROL, VK_A):
            self.select_all = True
        elif VK_TAB in vks:
            self.dialog["focus"] = None  # live: Tab left focus on a popup no click took back

    def _apply_and_close(self) -> None:
        before = premiere_input.copy.deepcopy((self.tracks, self.transitions))
        values = {k: (float(v) if isinstance(v, str) and k in self.dialog["layout"]["fields"]
                      and self.dialog["layout"]["fields"][k]["type"] == "number" else v)
                  for k, v in self.dialog["values"].items()}
        self._apply(self.dialog["title"], values)
        self.dialog = None
        if (self.tracks, self.transitions) != before:
            self.history.append(before)

    def type_text(self, text: str) -> None:
        name = self.dialog["focus"]
        assert name, "typed with no field focused"
        old = str(self.dialog["values"][name])
        self.dialog["values"][name] = text if self.select_all else old + text
        self.select_all = False

    # --- the Win32 surface -------------------------------------------------------------------------
    def GetForegroundWindow(self):
        return POPUP if self.popup is not None else DIALOG if self.dialog else MAIN

    def IsWindow(self, h):
        return int(h == DIALOG and self.dialog is not None or h == POPUP and self.popup is not None or h == MAIN)

    IsWindowVisible = IsWindow

    def SendMessageW(self, h, msg, n, buf):
        assert h == EDIT and msg == 0x000D
        ctypes.memmove(buf, ctypes.create_unicode_buffer(self._edit_text()), min(n, len(self._edit_text()) + 1) * 2)
        return len(self._edit_text())

    def _edit_text(self) -> str:
        v = self.dialog["values"][self.dialog["focus"]]
        return f"{v:g}" if isinstance(v, (int, float)) else str(v)

    def _class(self, h) -> str:
        return {MAIN: "Premiere Pro", DIALOG: "#32770", POPUP: "DroverLord - Window Class", EDIT: "Edit",
                OTHER: "DroverLord - Window Class"}[h]

    def _title(self, h) -> str:
        return {MAIN: "Adobe Premiere", DIALOG: self.dialog["title"] if self.dialog else "", POPUP: "OS_PopupWindow"}.get(h, "")

    def _rect(self, h):
        if h == POPUP:
            w, hh = self.dialog["layout"]["popup"]["size"]
            return (*POPUP_ORIGIN, POPUP_ORIGIN[0] + w, POPUP_ORIGIN[1] + hh)
        w, hh = self.dialog["layout"]["size"] if self.dialog else (10, 10)
        return (*ORIGIN, ORIGIN[0] + w, ORIGIN[1] + hh)

    def _thread_info(self, h):
        return SimpleNamespace(hwndFocus=EDIT if self.dialog and self.dialog["focus"] else OTHER, flags=0)

    @contextmanager
    def installed(self):
        from cutdeck import keys, menu, ocr, premiere_ui as ui, screenshot
        from cutdeck.commands import dialog
        items = premiere_input._menu_items() + [{"path": f"Window > Timelines > {self.name}", "keys": None, "id": 999001, "enabled_hint": True}]
        self.by_id = {it["id"]: it["path"] for it in items}
        patches = [
            (menu, "items", lambda window=None: items), (menu, "_user32", lambda: self), (menu, "_bring_to_front", lambda h: None),
            (screenshot, "premiere_window", lambda: MAIN), (ui, "_user32", lambda: self),
            (ui, "_class", self._class), (ui, "_pid", lambda h: 7), (ui, "_rect", self._rect), (ui, "_thread_info", self._thread_info),
            (ui, "grab", self.grab), (ui, "click", self.click), (ui, "press", self.press), (ui, "type_text", self.type_text),
            (keys, "window_title", self._title), (keys, "focus_settled", lambda: None), (ocr, "read", self.ocr_read),
            (dialog.time, "sleep", lambda s: None),
        ]
        with ExitStack() as stack:
            for target, name, value in patches:
                stack.enter_context(mock.patch.object(target, name, value))
            yield self


FAKED = premiere_input.FAKED | {"dialog"}


def replayable(case: dict) -> bool:
    steps = case.get("setup", []) + [case["drive"]]
    return case["drive"]["command"] == "dialog" and all(s["command"] in FAKED for s in steps)


async def replay(case: dict) -> tuple[set, set]:
    return await premiere_input.replay(case, FakeDialogPremiere())
