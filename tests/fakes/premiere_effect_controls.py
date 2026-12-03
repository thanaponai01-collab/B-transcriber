"""The helper-side fake for Effect Controls: what `set_transition_setting` sees and touches.

The route zooms the timeline, finds the playhead and the selected clip's track in window pixels,
clicks the transition, then reads and sets one Effect Controls row. This fake models the timeline's
transitions as the save stores them (name, start, end, cut_at, params or settings) and runs the real
`set_transition_setting` orchestration and row writers (`_show_row`, `_number_row`, `_timecode`,
`_checkbox`, `_dropdown`, `_read_back`, `_label_line`, `shows`) unchanged. It replaces only the pixel
readers, which have their own tests on real screen strips (tests/test_premiere_ui_transition_setting.py):
`window_when`, `playhead_column`, `track_band`, `number_row`, `timecode_row`, `checkbox_at`,
`box_ticked`, and whole-window OCR. The layout (x and y of rows) is the fake's own, not measured.

Rules, each measured live (docs/PREMIERE_FACTS.md Effect Controls rows, rounds 6-12):
- `\\` toggles the timeline between fitted and not; a click selects the transition under it only.
- Cross Dissolve rows: Duration, Alignment, Type (Cross / Film / Natural / Shadow Dissolve, saved as the
  index), Ease In / Ease Out (34), Invert Focus, and Start / End inside the closed group Transition Timing.
- Constant Power rows: Duration, Alignment, Fade Shape (Linear, Cosine), Fade Value (19); either fade
  change saves FadeShapeType / FadeShapeValue and renames it Custom Fade.
- Duration keeps the cut's place in the transition (a 1 s dissolve ending at 6 s typed 15 frames
  saved 5.5-6.0); Alignment Start at Cut puts the start on the cut.
- `add_transition` puts a 1 s dissolve on a clip's end, centred on the cut when a clip follows;
  Apply Audio Transition puts a 2-frame Constant Power centred on the edit.
"""
from __future__ import annotations

import copy
from contextlib import ExitStack, contextmanager
from unittest import mock

from PIL import Image

import premiere_input
from premiere_input import TICKS, FakePremiere

FPS = 30
MAIN, POPUP = 1, 200
LEFT, WIDTH = 100, 650  # the timeline's x for 0 s and its width when fitted
TOP, ROW = 800, 20  # the first track row's y and each row's height (below the Effect Controls rows)
LABEL_X, VALUE_X, ROW_Y, ROW_H = 330, 520, 150, 24
VIDEO_TYPES = ["Cross Dissolve", "Film Dissolve", "Natural Dissolve", "Shadow Dissolve"]
FADE_SHAPES = ["Linear", "Cosine"]
ALIGNMENTS = ["Center at Cut", "Start at Cut", "End at Cut", "Custom Start"]
VK_RETURN, VK_CONTROL, VK_ESCAPE, VK_A, VK_BACKSLASH = 0x0D, 0x11, 0x1B, 0x41, 0xDC


def _cross_dissolve(start, end, cut_at, outgoing, incoming):
    return {"name": "Cross Dissolve", "match_name": "AE.AE_Impact_Dissolve", "start": start, "end": end, "cut_at": cut_at,
            "outgoing": outgoing, "incoming": incoming,
            "params": {"Start": {"value": 0.0}, "End": {"value": 100.0}, "Ease In": {"value": 34.0}, "Ease Out": {"value": 34.0},
                       "Type": {"value": 0.0}, "Invert Focus": {"value": False}}}


def _constant_power(start, end, cut_at):
    return {"name": "Constant Power", "match_name": "Constant Power", "start": start, "end": end, "cut_at": cut_at,
            "outgoing": True, "incoming": True, "settings": {}, "_fade_shape": "Cosine", "_fade_value": 19.0}


def _line(text: str, box) -> dict:
    parts, (x0, y0, x1, y1) = text.split(), box
    w = (x1 - x0) / max(len(parts), 1)
    return {"text": text, "box": tuple(box),
            "words": [{"text": t, "box": (round(x0 + i * w), y0, round(x0 + (i + 1) * w), y1)} for i, t in enumerate(parts)]}


def _shown(name: str) -> str:
    return name if len(name) <= 12 else name[:9] + "..."  # long option names show cut short


class FakeEffectControlsPremiere(FakePremiere):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.ec = {t: [] for t in self.tracks}  # structured transitions per track, as the save stores them
        self.fitted = False
        self.selected_transition = None  # (track, index)
        self.open_groups: set[str] = set()
        self.editing = None  # the row label whose value field has focus
        self.typed = None
        self.popup = None  # (label, options)

    def snapshot(self):
        return super().snapshot() + (copy.deepcopy(self.ec),)

    def restore(self, snap) -> None:
        super().restore(snap)
        self.ec = snap[4]

    def state(self) -> dict:
        return {**super().state(), "ec": self.ec}

    # --- panel commands --------------------------------------------------------------------------
    def _end(self) -> int:
        return max((c["end"] for cs in self.tracks.values() for c in cs), default=0)

    async def premiere(self, command: str, args: dict | None = None):
        args = args or {}
        if command == "read_timeline":
            tracks = [{"id": t, "transitions": len(self.ec[t]),
                       "clips": [{"id": f"{t}@{c['start']}", "start_ticks": str(c["start"]), "end_ticks": str(c["end"])} for c in cs]}
                      for t, cs in self.tracks.items() if not args.get("tracks") or t in args["tracks"]]
            return {"name": self.name, "end_ticks": str(self._end()), "tracks": tracks}
        if command == "add_transition":
            before = self.snapshot()
            d = int(args.get("duration_ticks", TICKS)) / TICKS
            for cid in args["clips"]:
                t, s = cid.split("@")[0], int(cid.split("@")[1])
                clip = next(c for c in self.tracks[t] if c["start"] == s)
                cut = clip["end"] / TICKS
                follows = any(c["start"] == clip["end"] for c in self.tracks[t])
                start = cut - d / 2 if follows else cut - d
                self.ec[t].append(_cross_dissolve(start, start + d, cut - start, True, follows))
                self.transitions[t].add(clip["end"])
            self.changed(before)
            return {"added": len(args["clips"])}
        return await super().premiere(command, args)

    def run(self, path: str) -> None:
        if path.startswith("Window > Timelines > "):
            return
        before = {t: set(v) for t, v in self.transitions.items()}
        super().run(path)  # its undo step is this class's snapshot(), taken before ec changes below
        if path == "Sequence > Apply Audio Transition":
            for t, points in self.transitions.items():
                for at in points - before.get(t, set()):
                    cut, d = at / TICKS, 2 / FPS
                    self.ec[t].append(_constant_power(cut - d / 2, cut + d / 2, d / 2))

    # --- the timeline in pixels ------------------------------------------------------------------
    def _x(self, ticks: int) -> int:
        return LEFT + round((WIDTH if self.fitted else 150) * ticks / self._end())

    def _band(self, track: str) -> tuple[int, int]:
        i = list(self.tracks).index(track)
        return TOP + i * ROW, TOP + (i + 1) * ROW

    def window_when(self, ready, timeout_s: float = 3.0) -> Image.Image:
        im = Image.new("RGB", (8, 8))
        im.info.update(playhead=self.playhead, fitted=self.fitted, selected=set(self.selected))
        return im

    def playhead_column(self, away: Image.Image, inside: Image.Image) -> tuple[int, int, int]:
        fitted = self.fitted
        self.fitted = inside.info["fitted"]
        x = self._x(inside.info["playhead"])
        self.fitted = fitted
        return x, TOP, TOP + ROW * len(self.tracks)

    def track_band(self, before: Image.Image, selected: Image.Image, x: int, top: int, bottom: int) -> tuple[int, int]:
        newly = selected.info["selected"] - before.info["selected"]
        if len(newly) != 1:
            raise RuntimeError("no clip turned selected in the window")
        return self._band(next(iter(newly))[0])

    # --- Effect Controls rows --------------------------------------------------------------------
    def _transition(self):
        if self.selected_transition is None:
            return None
        t, i = self.selected_transition
        return self.ec[t][i]

    def _rows(self) -> list[tuple[str, str, object]]:
        """(label, kind, shown value) of each row showing, top down; a closed group shows as its header."""
        tr = self._transition()
        if tr is None:
            return []
        frames = round((tr["end"] - tr["start"]) * FPS)
        cut = tr["cut_at"] / (tr["end"] - tr["start"])
        align = "Start at Cut" if abs(cut) < 1e-6 else "End at Cut" if abs(cut - 1) < 1e-6 else "Center at Cut"
        rows = [("Duration", "timecode", f"00:00:{frames // FPS:02d}:{frames % FPS:02d}"), ("Alignment", "dropdown", align)]
        if "params" in tr:
            p = tr["params"]
            rows += [("Type", "dropdown", VIDEO_TYPES[int(p["Type"]["value"])]), ("Ease In", "number", p["Ease In"]["value"]),
                     ("Ease Out", "number", p["Ease Out"]["value"]), ("Invert Focus", "checkbox", p["Invert Focus"]["value"])]
            rows.append(("Transition Timing", "group", None))
            if "Transition Timing" in self.open_groups:
                rows += [("Start", "number", p["Start"]["value"]), ("End", "number", p["End"]["value"])]
        else:
            rows += [("Fade Shape", "dropdown", tr["_fade_shape"]), ("Fade Value", "number", tr["_fade_value"])]
        return rows

    def _row_y(self, label: str) -> int:
        return ROW_Y + [r[0] for r in self._rows()].index(label) * ROW_H

    def lines(self) -> list[dict]:
        out = [_line("Effect Controls", (LABEL_X, 100, LABEL_X + 90, 112))]
        for label, kind, value in self._rows():
            y = self._row_y(label)
            if kind == "group":
                out.append(_line(("v " if label in self.open_groups else "> ") + label, (LABEL_X - 16, y, LABEL_X + 110, y + 12)))
                continue
            out.append(_line(label, (LABEL_X, y, LABEL_X + 8 * len(label), y + 12)))
            if kind == "dropdown":
                out.append(_line(_shown(value), (VALUE_X, y, VALUE_X + 90, y + 12)))
        return out

    def ocr_window(self):
        return self.lines(), (0, 0)

    def ocr_near(self, label_box) -> list[dict]:
        return self.lines()

    def _label_at(self, label_box) -> str:
        return next(l for l, _, _ in self._rows() if self._row_y(l) == label_box[1])

    def number_row(self, label_box) -> dict:
        label = self._label_at(label_box)
        value = dict((l, v) for l, _, v in self._rows())[label]
        return {"value": float(value), "value_box": (VALUE_X, label_box[1], VALUE_X + 40, label_box[3])}

    def timecode_row(self, label_box) -> dict:
        value = dict((l, v) for l, _, v in self._rows())[self._label_at(label_box)]
        return {"value": value, "value_box": (VALUE_X, label_box[1], VALUE_X + 60, label_box[3])}

    def checkbox_at(self, image, label_box) -> tuple[int, int]:
        return VALUE_X + 6, label_box[1] + 6

    def box_ticked(self, image, centre) -> bool:
        label = next(l for l, _, _ in self._rows() if self._row_y(l) + 6 == centre[1])
        return bool(dict((l, v) for l, _, v in self._rows())[label])

    # --- what a person's input changes -----------------------------------------------------------
    def _set(self, label: str, value) -> None:
        before = self.snapshot()
        tr = self._transition()
        d = tr["end"] - tr["start"]
        if label == "Duration":
            hh, mm, ss, ff = (int(x) for x in value.split(":"))
            new = ((hh * 60 + mm) * 60 + ss) + ff / FPS
            cut = tr["start"] + tr["cut_at"]
            tr["cut_at"] = tr["cut_at"] * new / d
            tr["start"], tr["end"] = cut - tr["cut_at"], cut - tr["cut_at"] + new
        elif label == "Alignment":
            cut = tr["start"] + tr["cut_at"]
            tr["cut_at"] = {"Start at Cut": 0.0, "End at Cut": d, "Center at Cut": d / 2}[value]
            tr["start"], tr["end"] = cut - tr["cut_at"], cut - tr["cut_at"] + d
        elif label == "Type":
            tr["params"]["Type"]["value"] = float(VIDEO_TYPES.index(value))
        elif label in ("Fade Shape", "Fade Value"):
            tr["name"] = tr["match_name"] = "Custom Fade"
            if label == "Fade Shape":
                tr["_fade_shape"], tr["settings"]["FadeShapeType"] = value, str(FADE_SHAPES.index(value))
            else:
                tr["_fade_value"], tr["settings"]["FadeShapeValue"] = float(value), f"{float(value):g}"
        else:
            tr["params"][label]["value"] = value if isinstance(value, bool) else float(value)
        self.changed(before)

    def click_main(self, x: int, y: int) -> None:
        if TOP <= y < TOP + ROW * len(self.tracks) and x >= LEFT:
            t = list(self.tracks)[(y - TOP) // ROW]
            at = (x - LEFT) / (WIDTH if self.fitted else 150) * self._end() / TICKS
            hits = [i for i, tr in enumerate(self.ec[t]) if tr["start"] <= at <= tr["end"]]
            self.selected_transition = (t, hits[0]) if hits else None
            return
        for label, kind, value in self._rows():
            y0 = self._row_y(label)
            if not y0 - 4 <= y <= y0 + 16:
                continue
            if kind == "group":
                self.open_groups ^= {label}  # view state only: the save does not change
            elif kind in ("number", "timecode") and x >= VALUE_X:
                self.editing, self.typed = label, None
            elif kind == "checkbox" and abs(x - (VALUE_X + 6)) <= 6:
                self._set(label, not value)
            elif kind == "dropdown" and x >= VALUE_X:
                options = ALIGNMENTS if label == "Alignment" else VIDEO_TYPES if label == "Type" else FADE_SHAPES
                self.popup = (label, options)
            return

    def click(self, x: int, y: int) -> None:
        label, options = self.popup
        i = (y - 600 - 8) // ROW_H
        if 0 <= i < len(options):
            self._set(label, options[i])
        self.popup = None

    def press(self, *vks: int) -> None:
        if vks == (VK_BACKSLASH,):
            self.fitted = not self.fitted
        elif VK_ESCAPE in vks:
            self.popup = None
        elif VK_RETURN in vks and self.editing:
            self._set(self.editing, self.typed)
            self.editing = None

    def type_text(self, text: str) -> None:
        assert self.editing, "typed with no value field in edit"
        self.typed = text

    def ocr_read(self, image, offset=(0, 0)) -> list[dict]:
        assert self.popup and image.info.get("popup"), "the fake OCR reads only the dropdown list here"
        return [_line(o, (10, 8 + i * ROW_H, 150, 20 + i * ROW_H)) for i, o in enumerate(self.popup[1])]

    def grab(self, hwnd: int) -> Image.Image:
        im = Image.new("RGB", (8, 8))
        im.info["popup"] = hwnd == POPUP
        return im

    def GetForegroundWindow(self):
        return POPUP if self.popup else MAIN

    @contextmanager
    def installed(self):
        from cutdeck import keys, menu, ocr, premiere_ui as ui, screenshot
        items = premiere_input._menu_items() + [{"path": f"Window > Timelines > {self.name}", "keys": None, "id": 999001, "enabled_hint": True}]
        self.by_id = {it["id"]: it["path"] for it in items}
        patches = [premiere_input.no_bridge(),
            (menu, "items", lambda window=None: items), (menu, "_user32", lambda: self), (menu, "_bring_to_front", lambda h: None),
            (screenshot, "premiere_window", lambda: MAIN), (ui, "_user32", lambda: self), (ui, "_pid", lambda h: 7),
            (ui, "_rect", lambda h: (10, 600, 200, 700) if h == POPUP else (0, 0, 1280, 1400)),
            (ui, "window_when", self.window_when), (ui, "playhead_column", self.playhead_column), (ui, "track_band", self.track_band),
            (ui, "_ocr_window", self.ocr_window), (ui, "_ocr_near", self.ocr_near), (ui, "window_image", lambda: Image.new("RGB", (8, 8))),
            (ui, "number_row", self.number_row), (ui, "timecode_row", self.timecode_row),
            (ui, "checkbox_at", self.checkbox_at), (ui, "box_ticked", self.box_ticked),
            (ui, "_click_main", self.click_main), (ui, "click", self.click), (ui, "press", self.press), (ui, "type_text", self.type_text),
            (ui, "grab", self.grab), (ocr, "read", self.ocr_read),
            (keys, "focus_settled", lambda: None), (ui.time, "sleep", lambda s: None),
        ]
        with ExitStack() as stack:
            for target, name, value in patches:
                stack.enter_context(mock.patch.object(target, name, value))
            yield self



# --- comparing with the goldens ----------------------------------------------------------------------

def _flat(d, path=""):
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            if not k.startswith("_"):
                out.update(_flat(v, f"{path}.{k}"))
    elif isinstance(d, list):
        for i, v in enumerate(d):
            out.update(_flat(v, f"{path}[{i}]"))
    else:
        out[path] = round(d, 4) if isinstance(d, float) else d
    return out


def _detail(track: str, before: list, after: list) -> set:
    b, a = _flat(sorted(before, key=lambda t: t["start"])), _flat(sorted(after, key=lambda t: t["start"]))
    return {("transition", track, k, b.get(k), a.get(k)) for k in b.keys() | a.keys() if b.get(k) != a.get(k)}


def effect(before: dict, after: dict) -> set:
    """The menu fake's effect, with each track's transition change spelled out key by key."""
    out = {e for e in premiere_input.effect(before, after) if e[4] != ("transitions",)}
    for t in after["ec"]:
        out |= _detail(t, before["ec"].get(t, []), after["ec"][t])
    return out


def golden_effect(golden: dict) -> set:
    out = set()
    for e in golden["effect"]:
        if e["kind"] == "track" and e["fields"] == ["transitions"]:
            out |= _detail(e["track"], e["before"]["transitions"], e["after"]["transitions"])
        else:
            out.add((e["kind"], e["track"], e["start"], e["end"], tuple(sorted(e["fields"]))))
    return out


FAKED = premiere_input.FAKED | {"add_transition", "set_transition_setting"}


def replayable(case: dict) -> bool:
    steps = case.get("setup", []) + [case["drive"]]
    return case["drive"]["command"] == "set_transition_setting" and all(s["command"] in FAKED for s in steps)


async def replay(case: dict) -> tuple[set, set]:
    return await premiere_input.replay(case, FakeEffectControlsPremiere(), effect)
