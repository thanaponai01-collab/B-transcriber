"""The helper-side fake: Premiere as the menu route sees it, with the preconditions measured live.

`tests/fakes/premiere.cjs` fakes the panel's UXP side. This fakes the other side of the helper's menu
route, at the Win32 boundary: `menu.items()` lists the catalogue's menu-bar items with their ids
(docs/research/premiere-catalogue.json) and a posted WM_COMMAND runs the command on a model of one
sequence. The real `menu.find`, `menu.invoke`, `keys.run_focused` and the `menu_command` command run
unchanged on top of it.

Each command's rule is the one measured live (docs/research/premiere-coverage-rounds.md, rounds 2-5),
so a command run without its precondition does nothing here too:
- Sequence > Add Edit: cuts the selected clips at the playhead; with none selected, every clip under it.
- Sequence > Apply Video / Audio Transition: every edge of the selected clips of that kind; with none
  selected, the edit nearest the playhead on each track of that kind.
- Sequence > Apply Default Transitions to Selection: every edge of the selected clips; nothing without a
  selection.
- Edit > Label > Green / Blue / LIGHT GREEN: the selected clips' label.
- Clip > Enable: toggles the selected clips' disabled; Edit > Clear and Edit > Cut: remove the selected clips.
- Clip > Video Options > Time Interpolation > *: the selected clips' saved interpolation.
- Edit > Copy / Paste / Paste Insert, Ripple Delete, Clip > Link / Unlink, Sequence > Lift / Extract (In to
  Out, Out being the frame after Mark Out), Add Edit to All Tracks, Add Frame Hold (the right part holds the
  playhead's frame, unlinked), Insert Frame Hold Segment (a 2 s held segment, the rest pushed right), range
  markers, Clear In / Out / Selected Marker, Make Subsequence (round 22 goldens).
- Graphics and Titles > New Layer, Align (to Video Frame, as Group, to Selection) and Distribute on layer
  positions; Edit > Select All with the Program Monitor focused selects every layer (round 24-25 goldens).
- Markers > Add Marker and Add Color Reference Marker (round 29 golden, type ColorGrade): a sequence marker
  at the playhead; Clear Markers: all of them; Mark In: the
  sequence In point, which the save diff does not read (only read_timeline does). Mark Out: the Out point
  one frame after the playhead; Mark Selection: In and Out around the selected clips; Clear In and Out.
- Select Clip at Playhead (`cmd.tlnav.select.clip.at.playhead`, Bridge gap probe 2026-12-03): selects the
  clips under the playhead.
- Show Through Edits, Selection Follows Playhead, Copy Paste Includes Sequence Markers: flip their own
  check mark and change nothing saved (round 31 goldens).
- Edit > Undo: restores the state before the last command that changed it; Edit > Redo puts it back.
A menu item with no measured rule raises: the fake never guesses. Key and Premiere UI routes are not
faked here too: `keys.press` of a command's shortcut runs the command by name.

`installed(bridge=True)` adds the CutDeck Bridge: a `cmd.run` of a `uif.window.*` id focuses that panel,
and any other id runs its menu item only while the timeline has focus, as Add Edit to All Tracks did live.
"""
from __future__ import annotations

import copy
import json
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from tools.premiere.snapshot import menu_change

REPO = Path(__file__).resolve().parents[2]
TICKS = 254016000000  # per second
LABELS = {"RED": 0, "PINK": 1, "Purple": 2, "DEEP PURPLE": 3, "Blue": 4, "LIGHT BLUE": 5, "CYAN": 6, "Teal": 7, "Green": 8,
          "LIGHT GREEN": 9, "Yellow": 10, "ORANGE": 11, "GREY": 12, "R": 13, "G": 14, "B": 15}  # Edit > Label > <name> -> saved index (goldens edit-label-*)
FRAME = TICKS // 30
VIEW_DEFAULTS = {"playback_resolution": 2, "scrubbing_resolution": 2, "paused_resolution": 1}  # fixture copy (round 26)
RESOLUTION = {"Full": 1, "1/2": 2, "1/4": 4, "1/8": 8, "1/16": 16}
TOGGLES = ("Sequence > Show Through Edits", "Sequence > Selection Follows Playhead",
           "Markers > Copy Paste Includes Sequence Markers")  # off on the fixture (round 31)
FRAME_LEFT, FRAME_TOP = 0.1388888955116272, 0.052083343267440796  # a new shape's Position after Align Left / Top (round 24)
INTERPOLATION = {"Frame Sampling": None, "Frame Blending": 1, "Optical Flow": 2}  # saved TimeInterpolationType; Sampling is the default, saved as nothing (round 20)
WM_COMMAND = 0x0111
FOREGROUND_START, PREMIERE_HWND = 7, 1
BRIDGE_FOCUS = {"program.monitor": "uif.window.Program Monitors"}
NUDGE_DB = {"up": 1, "down": -1, "up3": 3, "down3": -3}


def no_bridge() -> tuple:
    """The patch every helper-side fake installs: the CutDeck Bridge answers `unavailable`, so
    menu_command and key_command fall back to the faked menu and key routes (cutdeck/native_routes.py)
    and never reach a live Premiere through the real pipe. They did on 2026-12-03: `cdv.py replay`'s
    offline tier set no CUTDECK_NATIVE_PIPE, and its Add Edit and Undo cases changed an open fixture copy."""
    from cutdeck import native_bridge

    def call(verb, timeout=2.0, **args):
        raise native_bridge.NativeBridgeError("unavailable", None, "the helper-side fake has no CutDeck Bridge")
    return (native_bridge, "call", call)


def _menu_items() -> list[dict]:
    cat = json.loads((REPO / "docs/research/premiere-catalogue.json").read_text(encoding="utf-8"))["commands"]
    return [{"path": m["path"], "keys": m.get("live_keys"), "id": m["id"], "enabled_hint": True}
            for c in cat.values() for m in c.get("menu_bar", []) if m.get("id") is not None]


class FakePremiere:
    """One sequence ("fixture simple" as built: a 6 s clip on V1 and A1, tracks V1-V3 and A1-A4)."""

    def __init__(self, name: str = "fixture simple"):
        clip = {"start": 0, "end": 6 * TICKS, "in": 0, "out": 6 * TICKS, "label": 14, "link": 1}
        self.name = name
        self.tracks = {t: [] for t in ("V1", "V2", "V3", "A1", "A2", "A3", "A4")}
        self.tracks["V1"], self.tracks["A1"] = [dict(clip)], [dict(clip)]
        self.transitions = {t: set() for t in self.tracks}  # (ticks, "both" | "start" | "end")
        self.markers: list[float] = []
        self.in_point = self.out_point = None
        self.clipboard: list = []
        self.subsequences = 0
        self.next_link = 2
        self.selected: set[tuple[str, int]] = set()
        self.layers: set[int] = set()  # the selected layers of the selected Graphic
        self.focus: str | None = None
        self.foreground, self.fronts = FOREGROUND_START, 0
        self.focus_ids: list[str] = []
        self.bridge_sent: list[str] = []
        self.view = dict(VIEW_DEFAULTS)  # View-menu state saved on the sequence; no undo step holds it
        self.toggles: set[str] = set()  # the TOGGLES checked: not saved, no undo step
        self.playhead = 0
        self.history: list = []
        self.redo: list = []  # what Undo took back, for Edit > Redo
        self.unmodelled: list[str] = []
        self.by_id = {it["id"]: it["path"] for it in _menu_items()}

    # --- the panel commands the helper calls on the way ------------------------------------------
    async def premiere(self, command: str, args: dict | None = None):
        args = args or {}
        if command == "open_sequence":
            self.focus = "timeline"  # it focuses the sequence's own timeline (PREMIERE_FACTS, 2026-12-03)
            return {"name": self.name}
        if command == "read_sequence":
            return {"name": self.name}
        if command == "select_clips":
            self.selected = {(c.split("@")[0], int(c.split("@")[1])) for c in args["clips"]}
            return {"selected": len(self.selected)}
        if command == "set_playhead":
            self.playhead = int(args["ticks"])
            return {"ticks": args["ticks"]}
        from cutdeck.driver_commands import COMMANDS
        cmd = COMMANDS[command]
        if cmd.run is None:
            raise NotImplementedError(f"the fake has no panel command {command}")
        return await cmd.run(cmd.prepare(args, lambda _: {}), self.premiere)

    # --- what the measured rules change ----------------------------------------------------------
    def state(self) -> dict:
        return {"tracks": self.tracks, "transitions": self.transitions, "markers": self.markers, "subsequences": self.subsequences,
                "view": self.view, "toggles": sorted(self.toggles)}

    def _link(self) -> int:
        self.next_link += 1
        return self.next_link

    def _split(self, t: str, c: dict, at: int, links: dict) -> dict | None:
        """Cut clip `c` on track `t` at `at`: the right part shares a new link per old link (`links`)."""
        if not c["start"] < at < c["end"]:
            return None
        if c.get("link") is not None and c["link"] not in links:
            links[c["link"]] = self._link()
        right = {**c, "start": at, "in": c["in"] + at - c["start"], "link": links.get(c.get("link"))}
        c["out"] -= c["end"] - at
        c["end"] = at
        self.tracks[t].append(right)
        self.tracks[t].sort(key=lambda x: x["start"])
        return right

    def _cut_all(self, at: int, pairs=None) -> None:
        links: dict = {}
        for t, c in list(pairs if pairs is not None else [(t, c) for t, cs in self.tracks.items() for c in cs]):
            self._split(t, c, at, links)

    def _shift(self, tracks, after: int, delta: int) -> None:
        for t in tracks:
            for c in self.tracks[t]:
                if c["start"] >= after:
                    c["start"] += delta
                    c["end"] += delta

    def _linked_selected(self) -> bool:
        links = [c.get("link") for cs in self.tracks.values() for c in cs]
        return any(c.get("link") is not None and links.count(c["link"]) > 1 for _, c in self._selected_clips())

    def items(self, window=None) -> list[dict]:
        """The menu as Premiere shows it now: Clip > Link reads Clip > Unlink while a linked clip is selected."""
        unlink = self._linked_selected()
        return [{**it, "path": "Clip > Unlink"} if it["path"] == "Clip > Link" and unlink else it for it in _menu_items()]

    def press_key(self, shortcut) -> None:
        self.run(shortcut.command)

    def _graphic(self) -> dict:
        return next(c for _, c in self._selected_clips("V") if "fx" in c)

    def _graphics(self, item: str) -> None:
        """Graphics and Titles items on layer positions [kind, x, y] (round 24-25 goldens). A New Layer adds a 5 s
        Graphic at the playhead on the first empty video track above V1, or a layer to the selected Graphic; only
        the new layer is then selected. Align to Video Frame aligns each selected layer; as Group, the selected
        layers' box; to Selection, to the selected layers' extreme; Distribute spreads the middle ones (3 or more).
        The positions decide only whether a layer moves, which is all the golden effect compares: frame edges are
        live values, but shapes have no size here, so Distribute's 0.5 stands for live 0.491 / 0.513."""
        group, _, leaf = item.partition(" > ")
        axis = 1 if leaf in ("Top", "Bottom", "Center Vertically") or leaf.endswith("Vertically") else 0
        frame = {"Left": FRAME_LEFT, "Right": 1 - FRAME_LEFT, "Top": FRAME_TOP, "Bottom": 1 - FRAME_TOP}
        if group == "New Layer":
            selected = [c for _, c in self._selected_clips("V") if "fx" in c]
            if selected:
                selected[0]["fx"].append([leaf, 0.5, 0.5])
            else:
                t = next(t for t in self.tracks if t[0] == "V" and t != "V1" and not self.tracks[t])
                self.tracks[t].append({"start": self.playhead, "end": self.playhead + 5 * TICKS, "in": 0, "out": 5 * TICKS,
                                       "label": 13, "link": None, "fx": [[leaf, 0.5, 0.5]]})
                self.selected = {(t, self.playhead)}
            self.layers = {len(self._graphic()["fx"]) - 1}
            return
        layers = [self._graphic()["fx"][i] for i in sorted(self.layers)]
        vals = [l[1 + axis] for l in layers]
        if group == "Align to Video Frame":
            for l in layers:
                l[1 + axis] = frame.get(leaf, 0.5)
        elif group == "Align to Video Frame as Group":
            target = frame.get(leaf, 0.5)
            edge = min(vals) if leaf in ("Left", "Top") else max(vals) if leaf in ("Right", "Bottom") else (min(vals) + max(vals)) / 2
            for l in layers:
                l[1 + axis] += target - edge
        elif group == "Align to Selection":
            target = min(vals) if leaf in ("Left", "Top") else max(vals) if leaf in ("Right", "Bottom") else (min(vals) + max(vals)) / 2
            for l in layers:
                l[1 + axis] = target
        elif group == "Distribute" and len(layers) >= 3:
            order = sorted(layers, key=lambda l: l[1 + axis])
            lo, hi = order[0][1 + axis], order[-1][1 + axis]
            for k, l in enumerate(order):
                l[1 + axis] = lo + (hi - lo) * k / (len(order) - 1)
        elif group != "Distribute":
            raise NotImplementedError(f"no measured rule for Graphics and Titles > {item} in the helper-side fake")

    def _used(self) -> list[str]:
        return [t for t, cs in self.tracks.items() if cs]

    def _selected_clips(self, kind: str | None = None):
        return [(t, c) for t, clips in self.tracks.items() for c in clips
                if (t, c["start"]) in self.selected and (kind is None or t[0] == kind)]

    def _edges(self, pairs) -> dict[str, set]:
        out: dict[str, set] = {}
        for t, c in pairs:
            out.setdefault(t, set()).update({c["start"], c["end"]})
        return out

    def _nearest_edit(self, kind: str) -> dict[str, set]:
        out = {}
        for t, clips in self.tracks.items():
            edits = {c["end"] for c in clips} & {c["start"] for c in clips}
            if t[0] == kind and edits:
                out[t] = {min(edits, key=lambda x: abs(x - self.playhead))}
        return out

    def snapshot(self):
        """What one Undo restores; a subclass that models more adds it here and in restore()."""
        return copy.deepcopy((self.tracks, self.transitions, self.markers, (self.in_point, self.out_point, self.subsequences)))

    def restore(self, snap) -> None:
        self.tracks, self.transitions, self.markers, (self.in_point, self.out_point, self.subsequences) = snap[:4]

    def changed(self, before) -> None:
        """Record an undo step when the model changed since `before` (a snapshot())."""
        if self.snapshot() != before:
            self.history.append(before)
            self.redo.clear()

    def run(self, path: str) -> None:
        if path.startswith("uif.window."):
            self.focus = path
            self.focus_ids.append(path)
            return
        before = self.snapshot()
        if path == "Edit > Undo":
            if self.history:
                self.redo.append(self.snapshot())
                self.restore(self.history.pop())
            return
        if path == "Edit > Redo":  # round 31 golden: re-applies the step the last Undo took back
            if self.redo:
                self.history.append(self.snapshot())
                self.restore(self.redo.pop())
            return
        if path in ("Sequence > Add Edit", "Sequence > Add Edit to All Tracks"):
            self._cut_all(self.playhead, (self._selected_clips() or None) if path == "Sequence > Add Edit" else None)
        elif path in ("Sequence > Apply Video Transition", "Sequence > Apply Audio Transition"):
            kind = path.split()[-2][0]  # "V" or "A"
            sel = self._selected_clips(kind)
            for t, at in (self._edges(sel) if self.selected else self._nearest_edit(kind)).items():
                self.transitions[t] |= at
        elif path == "Sequence > Apply Default Transitions to Selection":
            for t, at in self._edges(self._selected_clips()).items():
                self.transitions[t] |= at
        elif path.startswith("Edit > Label > ") and path.removeprefix("Edit > Label > ") in LABELS:
            for _, c in self._selected_clips():
                c["label"] = LABELS[path.removeprefix("Edit > Label > ")]
        elif path == "Clip > Enable":
            for _, c in self._selected_clips():
                c["disabled"] = not c.get("disabled", False)
        elif path in ("Edit > Clear", "Edit > Cut"):
            for t, c in self._selected_clips():
                self.tracks[t].remove(c)
        elif path == "Edit > Copy":
            sel = self._selected_clips()
            first = min((c["start"] for _, c in sel), default=0)
            self.clipboard = [(t, {**copy.deepcopy(c), "start": c["start"] - first, "end": c["end"] - first}) for t, c in sel]
        elif path in ("Edit > Paste", "Edit > Paste Insert"):
            if path == "Edit > Paste Insert":
                length = max(c["end"] for _, c in self.clipboard)
                tracks = {t for t, _ in self.clipboard}
                self._cut_all(self.playhead, [(t, c) for t in tracks for c in self.tracks[t]])
                self._shift(tracks, self.playhead, length)
            link = self._link()
            for t, c in self.clipboard:
                self.tracks[t].append({**c, "start": c["start"] + self.playhead, "end": c["end"] + self.playhead, "link": link})
                self.tracks[t].sort(key=lambda x: x["start"])
        elif path == "Edit > Ripple Delete":
            sel = self._selected_clips()
            start, end = min(c["start"] for _, c in sel), max(c["end"] for _, c in sel)
            for t, c in sel:
                self.tracks[t].remove(c)
            self._shift({t for t, _ in sel}, end, start - end)
        elif path == "Clip > Link":  # one item, id 11517, labelled Unlink while a linked clip is selected (FACTS)
            linked = self._linked_selected()
            link = None if linked else self._link()
            for _, c in self._selected_clips():
                c["link"] = link
        elif path in ("Sequence > Lift", "Sequence > Extract"):
            used = self._used()
            self._cut_all(self.in_point, [(t, c) for t in used for c in self.tracks[t]])
            self._cut_all(self.out_point, [(t, c) for t in used for c in self.tracks[t]])
            for t in used:
                self.tracks[t] = [c for c in self.tracks[t] if not (self.in_point <= c["start"] < self.out_point)]
            if path == "Sequence > Extract":
                self._shift(used, self.out_point, self.in_point - self.out_point)
        elif path in ("Clip > Video Options > Add Frame Hold", "Clip > Video Options > Insert Frame Hold Segment"):
            hold = 2 * TICKS  # Insert Frame Hold Segment's length here (golden: 2 s)
            for t, c in self._selected_clips():
                at = self.playhead
                if path.endswith("Add Frame Hold"):
                    right = self._split(t, c, at, {})
                    right.update(link=None, frame_hold=at / TICKS)
                else:
                    self._cut_all(at, [(u, x) for u in self._used() for x in self.tracks[u]])
                    self._shift(self._used(), at, hold)
                    self.tracks[t].append({**c, "start": at, "end": at + hold, "in": c["out"], "out": c["out"] + hold,
                                           "link": None, "frame_hold": at / TICKS})
                    self.tracks[t].sort(key=lambda x: x["start"])
        elif path in ("Markers > Add Range Marker", "Markers > Add Range Marker to In and Out"):
            at = self.in_point if path.endswith("In and Out") else self.playhead
            self.markers.append(at / TICKS)
        elif path == "Markers > Clear Selected Marker":
            self.markers = [m for m in self.markers if m != self.playhead / TICKS]
        elif path == "Markers > Clear In":
            self.in_point = None
        elif path == "Markers > Clear Out":
            self.out_point = None
        elif path == "Sequence > Make Subsequence":
            self.subsequences += 1
        elif path.startswith("Graphics and Titles > "):
            self._graphics(path.removeprefix("Graphics and Titles > "))
        elif path.startswith("View > Playback Resolution > "):  # writes Playback and Scrubbing; 1/8 and 1/16 give 1/4 (round 26-27)
            self.view["playback_resolution"] = self.view["scrubbing_resolution"] = min(RESOLUTION[path.rpartition(" > ")[2]], 4)
        elif path.startswith("View > Paused Resolution > "):  # 1/8 and 1/16 saved and checked as 1/4 on the fixture's media (round 26-27)
            self.view["paused_resolution"] = min(RESOLUTION[path.rpartition(" > ")[2]], 4)
        elif path.startswith("View > Display Mode > "):  # not saved; only the check mark shows it (round 26)
            self.view["display_mode"] = path.rpartition(" > ")[2]
        elif path in TOGGLES:
            self.toggles ^= {path}
        elif path == "Edit > Select All":
            if self.focus == "uif.window.Program Monitors":  # every layer of the graphic under the playhead (round 25)
                self.layers = set(range(len(self._graphic()["fx"])))
            else:
                self.selected = {(t, c["start"]) for t, cs in self.tracks.items() for c in cs}
        elif path == "cmd.tlnav.select.clip.at.playhead":
            self.selected = {(t, c["start"]) for t, cs in self.tracks.items() for c in cs if c["start"] <= self.playhead < c["end"]}
        elif path == "Markers > Mark Clip":
            under = [c for cs in self.tracks.values() for c in cs if c["start"] <= self.playhead < c["end"]]
            self.in_point, self.out_point = min(c["start"] for c in under), max(c["end"] for c in under)
        elif path == "cmd.sequence.increaseclipvolume" or path == "cmd.sequence.decreaseclipvolume":
            for _, c in self._selected_clips("A"):
                c["volume"] = c.get("volume", 0) + (1 if "increase" in path else -1)  # one step: Level 0.178 -> 0.200 / 0.158
        elif path.startswith("cmd.clip.audiooptions.nudgevolume"):
            for _, c in self._selected_clips("A"):
                c["volume"] = c.get("volume", 0) + NUDGE_DB[path.removeprefix("cmd.clip.audiooptions.nudgevolume")]
        elif path in ("cmd.timeline.slide.right.one", "cmd.timeline.slide.left.one"):
            step = FRAME if path.endswith("right.one") else -FRAME
            for t, c in self._selected_clips():
                prev = next((x for x in self.tracks[t] if x["end"] == c["start"]), None)
                nxt = next((x for x in self.tracks[t] if x["start"] == c["end"]), None)
                c["start"] += step
                c["end"] += step
                if prev:
                    prev["end"] += step
                    prev["out"] += step
                if nxt:
                    nxt["start"] += step
                    nxt["in"] += step
        elif path in ("cmd.timeline.slip.left.one", "cmd.timeline.slip.right.one"):
            step = FRAME if path.endswith("left.one") else -FRAME  # slip left shows later source (live)
            for _, c in self._selected_clips():
                c["in"] += step
                c["out"] += step
        elif path == "cmd.sequence.rippletrimnextedittoplayhead":
            for t in self._used():
                for c in self.tracks[t]:
                    if c["start"] < self.playhead < c["end"]:
                        delta = self.playhead - c["end"]
                        c["out"] += delta
                        c["end"] = self.playhead
                        self._shift([t], c["end"] - delta, delta)
        elif path.startswith("Clip > Video Options > Time Interpolation > "):
            value = INTERPOLATION[path.rpartition(" > ")[2]]
            for _, c in self._selected_clips():
                c.pop("time_interpolation", None) if value is None else c.update(time_interpolation=value)
        elif path in ("Markers > Add Marker", "Markers > Add Color Reference Marker"):
            if self.playhead / TICKS not in self.markers:
                self.markers.append(self.playhead / TICKS)
        elif path == "Markers > Clear Markers":
            self.markers = []
        elif path == "Markers > Mark In":
            self.in_point = self.playhead
        elif path == "Markers > Mark Out":
            self.out_point = self.playhead + FRAME
        elif path == "Markers > Mark Selection":
            sel = self._selected_clips()
            self.in_point, self.out_point = min(c["start"] for _, c in sel), max(c["end"] for _, c in sel)
        elif path == "Markers > Clear In and Out":
            self.in_point = self.out_point = None
        else:
            self.unmodelled.append(path)
            raise NotImplementedError(f"no measured rule for {path} in the helper-side fake")
        self.changed(before)

    # --- the Win32 surface the menu route touches ------------------------------------------------
    def bring_to_front(self, hwnd) -> bool:
        self.fronts += 1
        self.foreground = hwnd
        return True

    def bridge_acts(self, context: str, command: str) -> bool:
        return command.startswith("uif.window.") or self.focus == BRIDGE_FOCUS.get(context, "timeline")

    def bridge(self, verb, timeout, args) -> dict:
        assert verb == "cmd.run", verb
        command = args["command"]
        self.bridge_sent.append(command)
        if self.bridge_acts(args["context"], command):
            from cutdeck.native_registry import SPECS
            self.run(next((s.menu_path for s in SPECS if s.id == command and s.menu_path), command))
        return {"status": "dispatched", **args}

    def PostMessageW(self, hwnd, msg, wparam, lparam):
        assert msg == WM_COMMAND, msg
        self.run(self.by_id[wparam])
        return 1

    @contextmanager
    def installed(self, bridge: bool = False):
        """The menu route (menu.items, a posted WM_COMMAND) and the key route (keys.press of a command's
        shortcut, dispatched here by command name) on this fake, with no CutDeck Bridge (no_bridge)
        unless `bridge`."""
        from types import SimpleNamespace
        from cutdeck import keys, menu, native_bridge, screenshot
        shortcut = lambda table, command: SimpleNamespace(command=command, keys=lambda: command, context="global")  # noqa: E731
        patches = [(native_bridge, "_send", self.bridge) if bridge else no_bridge(),
                   (menu, "items", self.items), (menu, "_user32", lambda: self), (menu, "_bring_to_front", self.bring_to_front),
                   (screenshot, "premiere_window", lambda: PREMIERE_HWND), (keys, "load", lambda: {}), (keys, "pick", shortcut),
                   (keys, "press", self.press_key), (keys, "_bring_to_front", self.bring_to_front),
                   (keys, "foreground", lambda: self.foreground),
                   (keys, "window_title", lambda h: "fake"), (keys, "active_kys", lambda: Path("fake.kys")),
                   (keys.time, "sleep", lambda s: None)]
        from contextlib import ExitStack
        with ExitStack() as stack:
            for target, attr, value in patches:
                stack.enter_context(mock.patch.object(target, attr, value))
            yield self


def _with_unlinked(state: dict) -> dict:
    """The state with each clip in no link (or alone in its link) marked `unlinked`, as prproj_reader reads it."""
    state = copy.deepcopy(state)
    counts: dict = {}
    for cs in state["tracks"].values():
        for c in cs:
            counts[c.get("link")] = counts.get(c.get("link"), 0) + 1
    for cs in state["tracks"].values():
        for c in cs:
            if c.get("link") is None or counts[c["link"]] < 2:
                c["unlinked"] = True
    return state


def _record(c: dict) -> dict:
    """A fake clip as prproj_reader reads it (only the keys the fake models)."""
    r = {"name": "clip", "start": c["start"] / TICKS, "end": c["end"] / TICKS, "source_in": c["in"] / TICKS,
         "source_out": c["out"] / TICKS, "label": c.get("label"), "disabled": c.get("disabled", False),
         "effects": [c.get("volume", 0), c.get("fx")]}
    for key in ("time_interpolation", "frame_hold", "unlinked"):
        if key in c:
            r[key] = c[key]
    return r


def _clip_changes(track: str, before: list[dict], after: list[dict]) -> set[tuple]:
    """cutdeck.save_diff._clip_changes on fake clips: equal clips cancel; a removed clip pairs with the
    added clip of the same name nearest its start as one changed clip, spanning both."""
    canon = lambda c: json.dumps(c, sort_keys=True)  # noqa: E731
    pool: dict = {}
    for c in after:
        pool.setdefault(canon(c), []).append(c)
    removed = []
    for c in before:
        if pool.get(canon(c)):
            pool[canon(c)].pop()
        else:
            removed.append(c)
    added = [c for group in pool.values() for c in group]
    out = set()
    for old in removed:
        twins = [c for c in added if c["name"] == old["name"]]
        new = min(twins, key=lambda c: abs(c["start"] - old["start"])) if twins else None
        if new is not None:
            added.remove(new)
            fields = tuple(sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k)))
            out.add(("changed", track, min(old["start"], new["start"]), max(old["end"], new["end"]), fields))
        else:
            out.add(("removed", track, old["start"], old["end"], ()))
    out |= {("added", track, c["start"], c["end"], ()) for c in added}
    return out


def effect(before: dict, after: dict) -> set[tuple]:
    """A fake state change in the golden's terms (snapshot.effect / save_diff): clips added, removed or
    changed, tracks added or removed, tracks whose transitions changed, markers, and new sequences."""
    before, after = _with_unlinked(before), _with_unlinked(after)
    out = set()
    if after.get("subsequences", 0) != before.get("subsequences", 0):
        out.add(("sequence", None, None, None, ("added",)))
    for t in after["tracks"].keys() - before["tracks"].keys():
        out.add(("track", t, None, None, ("added",)))
    for t in before["tracks"].keys() - after["tracks"].keys():
        out.add(("track", t, None, None, ("removed",)))
    for t in after["tracks"].keys() & before["tracks"].keys():
        out |= _clip_changes(t, [_record(c) for c in before["tracks"][t]], [_record(c) for c in after["tracks"][t]])
        if after["transitions"].get(t) != before["transitions"].get(t):
            out.add(("track", t, None, None, ("transitions",)))
    return out | _markers(before, after)


def _markers(before: dict, after: dict) -> set[tuple]:
    """The sequence's own fields save_diff compares: markers and the View resolutions."""
    fields = (["markers"] if before.get("markers") != after.get("markers") else []) + [
        k for k in VIEW_DEFAULTS if before.get("view", {}).get(k) != after.get("view", {}).get(k)]
    out = {("sequence", None, None, None, tuple(sorted(fields)))} if fields else set()
    return out | {("menu", None, None, None, (m,)) for m in menu_change(_checks(before), _checks(after))}


def _checks(state: dict) -> list[str]:
    """The menu items the fake shows checked (snapshot.checked on the live menu)."""
    names = {v: k for k, v in RESOLUTION.items()}
    view = state.get("view") or VIEW_DEFAULTS
    mode = view.get("display_mode", "Composite Video")
    return sorted([f"View > Playback Resolution > {names[view['playback_resolution']]}",
                   f"View > Paused Resolution > {names[view['paused_resolution']]}"]
                  + ([] if mode == "Comparison View" else [f"View > Display Mode > {mode}"])  # its item never shows checked (round 27)
                  + state.get("toggles", []))


def golden_effect(golden: dict) -> set[tuple]:
    return ({(e["kind"], e["track"], e["start"], e["end"], tuple(sorted(e["fields"]))) for e in golden["effect"]}
            | {("menu", None, None, None, (m,)) for m in golden.get("menu_effect", [])})


FAKED = {"open_sequence", "select_clips", "set_playhead", "menu_command", "key_command"}


def replayable(case: dict) -> bool:
    """A replay case whose every step the fake runs: the menu route on the panel's state commands."""
    steps = case.get("setup", []) + [case["drive"]] + case.get("restore", [])
    return case["drive"]["command"] in ("menu_command", "key_command") and all(s["command"] in FAKED for s in steps)


async def replay(case: dict, fake: FakePremiere | None = None, measure=None) -> tuple[set, set]:
    """Run a replay case's setup and drive through the real helper code on the fake: (effect, Undo
    effect), each as `measure(before state, after state)` (default `effect`)."""
    fake, measure = fake or FakePremiere(), measure or effect
    with fake.installed():
        for step in case.get("setup", []):
            await fake.premiere(step["command"], step["args"])
        before = copy.deepcopy(fake.state())
        await fake.premiere(case["drive"]["command"], case["drive"]["args"])
        after = copy.deepcopy(fake.state())
        for step in case.get("restore") or [{"command": "menu_command", "args": {"path": "Edit > Undo", "focus": None}}]:
            await fake.premiere(step["command"], step["args"])
        return measure(before, after), measure(before, copy.deepcopy(fake.state()))
