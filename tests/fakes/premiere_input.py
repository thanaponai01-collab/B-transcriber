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
- Markers > Add Marker: a sequence marker at the playhead; Clear Markers: all of them; Mark In: the
  sequence In point, which the save diff does not read (only read_timeline does). Mark Out: the Out point
  one frame after the playhead; Mark Selection: In and Out around the selected clips; Clear In and Out.
- Edit > Undo: restores the state before the last command that changed it.
A menu item with no measured rule raises: the fake never guesses. Key and Premiere UI routes are not
faked yet.
"""
from __future__ import annotations

import copy
import json
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
TICKS = 254016000000  # per second
LABELS = {"RED": 0, "PINK": 1, "Purple": 2, "DEEP PURPLE": 3, "Blue": 4, "LIGHT BLUE": 5, "CYAN": 6, "Teal": 7, "Green": 8,
          "LIGHT GREEN": 9, "Yellow": 10, "ORANGE": 11, "GREY": 12, "R": 13, "G": 14, "B": 15}  # Edit > Label > <name> -> saved index (goldens edit-label-*)
FRAME = TICKS // 30
INTERPOLATION = {"Frame Sampling": None, "Frame Blending": 1, "Optical Flow": 2}  # saved TimeInterpolationType; Sampling is the default, saved as nothing (round 20)
WM_COMMAND = 0x0111


def _menu_items() -> list[dict]:
    cat = json.loads((REPO / "docs/research/premiere-catalogue.json").read_text(encoding="utf-8"))["commands"]
    return [{"path": m["path"], "keys": m.get("live_keys"), "id": m["id"], "enabled_hint": True}
            for c in cat.values() for m in c.get("menu_bar", []) if m.get("id") is not None]


class FakePremiere:
    """One sequence ("fixture simple" as built: a 6 s clip on V1 and A1, tracks V1-V3 and A1-A4)."""

    def __init__(self, name: str = "fixture simple"):
        clip = {"start": 0, "end": 6 * TICKS, "in": 0, "out": 6 * TICKS, "label": 14}
        self.name = name
        self.tracks = {t: [] for t in ("V1", "V2", "V3", "A1", "A2", "A3", "A4")}
        self.tracks["V1"], self.tracks["A1"] = [dict(clip)], [dict(clip)]
        self.transitions = {t: set() for t in self.tracks}  # (ticks, "both" | "start" | "end")
        self.markers: list[float] = []
        self.in_point = self.out_point = None
        self.selected: set[tuple[str, int]] = set()
        self.playhead = 0
        self.history: list = []
        self.unmodelled: list[str] = []
        self.by_id = {it["id"]: it["path"] for it in _menu_items()}

    # --- the panel commands the helper calls on the way ------------------------------------------
    async def premiere(self, command: str, args: dict | None = None):
        args = args or {}
        if command in ("open_sequence", "read_sequence"):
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
        return {"tracks": self.tracks, "transitions": self.transitions, "markers": self.markers}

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
        return copy.deepcopy((self.tracks, self.transitions, self.markers, (self.in_point, self.out_point)))

    def restore(self, snap) -> None:
        self.tracks, self.transitions, self.markers, (self.in_point, self.out_point) = snap[:4]

    def changed(self, before) -> None:
        """Record an undo step when the model changed since `before` (a snapshot())."""
        if self.snapshot() != before:
            self.history.append(before)

    def run(self, path: str) -> None:
        before = self.snapshot()
        if path == "Edit > Undo":
            if self.history:
                self.restore(self.history.pop())
            return
        if path == "Sequence > Add Edit":
            cut = self._selected_clips() or [(t, c) for t, cs in self.tracks.items() for c in cs]
            for t, c in cut:
                if c["start"] < self.playhead < c["end"]:
                    right = {**c, "start": self.playhead, "in": c["in"] + self.playhead - c["start"]}
                    c["out"] -= c["end"] - self.playhead
                    c["end"] = self.playhead
                    self.tracks[t].append(right)
                    self.tracks[t].sort(key=lambda x: x["start"])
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
        elif path.startswith("Clip > Video Options > Time Interpolation > "):
            value = INTERPOLATION[path.rpartition(" > ")[2]]
            for _, c in self._selected_clips():
                c.pop("time_interpolation", None) if value is None else c.update(time_interpolation=value)
        elif path == "Markers > Add Marker":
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
    def PostMessageW(self, hwnd, msg, wparam, lparam):
        assert msg == WM_COMMAND, msg
        self.run(self.by_id[wparam])
        return 1

    @contextmanager
    def installed(self):
        from cutdeck import menu, screenshot
        with mock.patch.object(menu, "items", lambda window=None: _menu_items()), \
             mock.patch.object(menu, "_user32", lambda: self), \
             mock.patch.object(screenshot, "premiere_window", lambda: 1):
            yield self


def effect(before: dict, after: dict) -> set[tuple]:
    """A fake state change in the golden's terms (snapshot.effect): one entry per clip added, removed
    or changed (start and end in seconds; a changed clip's end is the later of before and after), per
    track added or removed, and per track whose transitions changed."""
    out = set()
    for t in after["tracks"].keys() - before["tracks"].keys():
        out.add(("track", t, None, None, ("added",)))
    for t in before["tracks"].keys() - after["tracks"].keys():
        out.add(("track", t, None, None, ("removed",)))
    for t in after["tracks"].keys() & before["tracks"].keys():
        b = {c["start"]: c for c in before["tracks"][t]}
        a = {c["start"]: c for c in after["tracks"][t]}
        for s in b.keys() - a.keys():
            out.add(("removed", t, s / TICKS, b[s]["end"] / TICKS, ()))
        for s in a.keys() - b.keys():
            out.add(("added", t, s / TICKS, a[s]["end"] / TICKS, ()))
        for s in a.keys() & b.keys():
            fields = tuple(sorted(f for f, k in (("end", "end"), ("source_out", "out"), ("label", "label"), ("disabled", "disabled"),
                                                 ("time_interpolation", "time_interpolation")) if a[s].get(k) != b[s].get(k)))
            if fields:  # the save diff names a changed clip by the span it covered before or after
                out.add(("changed", t, s / TICKS, max(a[s]["end"], b[s]["end"]) / TICKS, fields))
        if after["transitions"].get(t) != before["transitions"].get(t):
            out.add(("track", t, None, None, ("transitions",)))
    return out | _markers(before, after)


def _markers(before: dict, after: dict) -> set[tuple]:
    return {("sequence", None, None, None, ("markers",))} if before.get("markers") != after.get("markers") else set()


def golden_effect(golden: dict) -> set[tuple]:
    return {(e["kind"], e["track"], e["start"], e["end"], tuple(sorted(e["fields"]))) for e in golden["effect"]}


FAKED = {"open_sequence", "select_clips", "set_playhead", "menu_command"}


def replayable(case: dict) -> bool:
    """A replay case whose every step the fake runs: the menu route on the panel's state commands."""
    steps = case.get("setup", []) + [case["drive"]]
    return case["drive"]["command"] == "menu_command" and all(s["command"] in FAKED for s in steps)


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
        await fake.premiere("menu_command", {"path": "Edit > Undo", "focus": None})
        return measure(before, after), measure(before, copy.deepcopy(fake.state()))
