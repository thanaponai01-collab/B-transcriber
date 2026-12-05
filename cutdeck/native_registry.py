"""The commands menu_command, key_command and the track commands send through the CutDeck Bridge
instead of the menu item or key (docs/PREMIERE_CONTROL_MAP.md), each with its own live proof.

SPECS is written by hand: what each command is and how agents name it. Its proofs are in
docs/research/native-proofs.json, keyed by (context, id). `cdv.py prove-native` (issue 324 B3) is
that file's only writer; its first rows were imported from the 2026-12-03 runs named in each row
(gap probe `native_replay.json` and `native_extra_part1.json`, and `20261203-122500-bridge-copy`).
A command routes only with a proof whose effect routes and whose panel the helper can focus before
the call. Delete a proof row and its command goes back to the menu or key route. The proofs file is
loaded once at import, so a changed file needs a helper restart.

Kept off the Bridge on purpose: Undo (the menu's Edit > Undo; native Undo runs only as native_undo with
a receipt, cutdeck/native_bridge.py),
and Ripple Delete and Make Subsequence, whose Undo after a Bridge run left the timeline changed
(gap probe UNDO-INCOMPLETE, replayed CHANGED in gap-batch3, PREMIERE_FACTS "Replay family
`gap-batch3` through the Bridge seam"). Redo, paused resolution 1/8 and 1/16 and the comparison view
did nothing through the Bridge, so they have no spec.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, get_args

PROOFS = Path(__file__).resolve().parents[1] / "docs" / "research" / "native-proofs.json"

Effect = Literal["SAME_AS_MENU", "EFFECT_READ", "DID_NOTHING", "DIFFERS", "INCONCLUSIVE"]
Undo = Literal["restores", "incomplete", "unmeasured"]
Foreground = Literal["kept", "moved"]
ROUTING_EFFECTS = ("SAME_AS_MENU", "EFFECT_READ")
FOCUSABLE = ("timeline", "program")


@dataclass(frozen=True)
class CommandSpec:
    id: str
    context: str
    menu_path: str | None = None


@dataclass(frozen=True)
class Proof:
    context: str
    id: str
    effect: Effect
    undo: Undo
    foreground: Foreground
    panel: str
    table_hash: str | None
    premiere: str
    run: str
    evidence: str
    at: str
    readback: str | None = None
    latency_s: float | None = None
    wall_s: float | None = None


@dataclass(frozen=True)
class Route:
    spec: CommandSpec
    proof: Proof

    def __post_init__(self):
        if not routes(self.proof) or (self.spec.context, self.spec.id) != (self.proof.context, self.proof.id):
            raise ValueError(f"{self.proof.context} {self.proof.id}: this proof does not route {self.spec.id}")


@dataclass(frozen=True)
class ProofSession:
    """Leave to run an id outside SPECS through the Bridge, for its proof run only
    (native_bridge.run_unregistered), and only an id no cutdeck/deny.json class names. `cdv.py
    prove-native` (issue 324 B3) mints one after its scratch checks; no agent command can."""
    project: str
    run: str


def _spec(id: str, menu_path: str | None = None, context: str = "global") -> CommandSpec:
    return CommandSpec(id, context, menu_path)


SPECS: tuple[CommandSpec, ...] = (
    _spec("cmd.edit.clear", "Edit > Clear"),
    _spec("cmd.edit.cut", "Edit > Cut"),
    _spec("cmd.edit.copy", "Edit > Copy"),
    _spec("cmd.edit.paste", "Edit > Paste"),
    _spec("cmd.edit.pasteinsert", "Edit > Paste Insert"),
    _spec("cmd.clip.enable", "Clip > Enable"),
    _spec("cmd.clip.linkaudioandvideo", "Clip > Link"),
    _spec("cmd.clip.videooptions.addframehold", "Clip > Video Options > Add Frame Hold"),
    _spec("cmd.clip.videooptions.insertframeholdsegment", "Clip > Video Options > Insert Frame Hold Segment"),
    _spec("cmd.clip.frameblend", "Clip > Video Options > Time Interpolation > Frame Blending"),
    _spec("cmd.clip.opticalflow", "Clip > Video Options > Time Interpolation > Optical Flow"),
    _spec("cmd.clip.framesample", "Clip > Video Options > Time Interpolation > Frame Sampling"),
    _spec("cmd.sequence.razorateditline", "Sequence > Add Edit"),
    _spec("cmd.sequence.razorateditline.all", "Sequence > Add Edit to All Tracks"),
    _spec("cmd.sequence.applydefaultaudiotransition", "Sequence > Apply Audio Transition"),
    _spec("cmd.sequence.applydefaultvideotransition", "Sequence > Apply Video Transition"),
    _spec("cmd.sequence.applydefaulttransitions", "Sequence > Apply Default Transitions to Selection"),
    _spec("cmd.sequence.lift", "Sequence > Lift"),
    _spec("cmd.sequence.extract", "Sequence > Extract"),
    _spec("cmd.sequence.showthroughedits", "Sequence > Show Through Edits"),
    _spec("cmd.sequence.selectionfollowsplayhead", "Sequence > Selection Follows Playhead"),
    _spec("cmd.set.marker", "Markers > Add Marker"),
    _spec("cmd.marker.clearmarker.all", "Markers > Clear Markers"),
    _spec("cmd.common.setin", "Markers > Mark In"),
    _spec("cmd.common.setout", "Markers > Mark Out"),
    _spec("cmd.marker.setsequenceinoutmarkeraroundselection.out", "Markers > Mark Selection"),
    _spec("cmd.marker.setsequenceinoutmarkeraroundtargetclip", "Markers > Mark Clip"),
    _spec("cmd.clear.inandout", "Markers > Clear In and Out"),
    _spec("cmd.clear.in", "Markers > Clear In"),
    _spec("cmd.clear.out", "Markers > Clear Out"),
    _spec("cmd.marker.clearmarker.current", "Markers > Clear Selected Marker"),
    _spec("cmd.set.rangedmarker", "Markers > Add Range Marker"),
    _spec("cmd.set.rangedmarker.inandout", "Markers > Add Range Marker to In and Out"),
    _spec("cmd.set.colorgrade.marker", "Markers > Add Color Reference Marker"),
    _spec("cmd.marker.copypaste.includessequencemarkers", "Markers > Copy Paste Includes Sequence Markers"),
    _spec("cmd.graphics.add.text", "Graphics and Titles > New Layer > Text"),
    _spec("cmd.graphics.add.text.vertical", "Graphics and Titles > New Layer > Vertical Text"),
    _spec("cmd.graphics.add.shape.rectangle", "Graphics and Titles > New Layer > Rectangle"),
    _spec("cmd.graphics.add.shape.ellipse", "Graphics and Titles > New Layer > Ellipse"),
    _spec("cmd.graphics.add.shape.polygon", "Graphics and Titles > New Layer > Polygon"),
    _spec("cmd.graphics.alignment.horizontal.left", "Graphics and Titles > Align to Video Frame > Left"),
    _spec("cmd.graphics.alignment.horizontal.center", "Graphics and Titles > Align to Video Frame > Center Horizontally"),
    _spec("cmd.graphics.alignment.horizontal.right", "Graphics and Titles > Align to Video Frame > Right"),
    _spec("cmd.graphics.alignment.vertical.top", "Graphics and Titles > Align to Video Frame > Top"),
    _spec("cmd.graphics.alignment.vertical.center", "Graphics and Titles > Align to Video Frame > Center Vertically"),
    _spec("cmd.graphics.alignment.vertical.bottom", "Graphics and Titles > Align to Video Frame > Bottom"),
    _spec("cmd.monitor.playback.resolution.full", "View > Playback Resolution > Full"),
    _spec("cmd.monitor.playback.resolution.quarter", "View > Playback Resolution > 1/4"),
    _spec("cmd.monitor.playback.resolution.eighth", "View > Playback Resolution > 1/8"),
    _spec("cmd.monitor.playback.resolution.sixteenth", "View > Playback Resolution > 1/16"),
    _spec("cmd.monitor.paused.resolution.half", "View > Paused Resolution > 1/2"),
    _spec("cmd.monitor.paused.resolution.quarter", "View > Paused Resolution > 1/4"),
    _spec("cmd.monitor.output.alpha", "View > Display Mode > Alpha"),
    _spec("cmd.monitor.output.red", "View > Display Mode > Red"),
    _spec("cmd.monitor.output.green", "View > Display Mode > Green"),
    _spec("cmd.monitor.output.blue", "View > Display Mode > Blue"),
    _spec("cmd.sequence.increaseclipvolume"),
    _spec("cmd.sequence.decreaseclipvolume"),
    _spec("cmd.timeline.slide.right.one", context="timeline"),
    _spec("cmd.timeline.slip.left.one", context="timeline"),
    _spec("cmd.sequence.rippletrimnextedittoplayhead"),
    _spec("cmd.sequence.addvideotrack"),
    _spec("cmd.sequence.deletetracks.empty"),
    _spec("cmd.clip.audiooptions.nudgevolumeup"),
    _spec("cmd.clip.audiooptions.nudgevolumedown"),
    _spec("cmd.clip.audiooptions.nudgevolumeup3"),
    _spec("cmd.clip.audiooptions.nudgevolumedown3"),
    _spec("cmd.monitor.output.composite", "View > Display Mode > Composite Video", context="program.monitor"),
    _spec("cmd.timeline.nudge.right.one", context="timeline"),
    _spec("cmd.timeline.nudge.up", context="timeline"),
    _spec("cmd.sequence.rippletrimpreviousedittoplayhead"),
    _spec("cmd.tlnav.select.clip.at.playhead"),
    _spec("cmd.tlnav.select.next.clip"),
    _spec("cmd.timeline.paste.to.same.track", context="timeline"),
    _spec("cmd.edit.label.7"),  # label index 7 (Teal on the Edit > Label menu); the table names it Mango
    _spec("cmd.timeline.togglelockvideotracks", context="timeline"),
    # No menu path: the menu names each camera after its clip (Clip > Multi-Camera > [2] camB.mp4).
    _spec("cmd.multicam.choosenocut.camera1"),
    _spec("cmd.multicam.choosenocut.camera2"),
    _spec("cmd.multicam.choose.camera.2"),
    _spec("cmd.multicam.next.camera"),
    _spec("cmd.multicam.previous.camera"),
    _spec("cmd.clip.multicam.toggle"),
)


def _one_of(row: dict, field: str, kind) -> None:
    if row[field] not in get_args(kind):
        raise ValueError(f"{row['context']} {row['id']}: {field} {row[field]!r} is not one of {', '.join(get_args(kind))}")


def load_proofs(path: Path = PROOFS) -> dict[tuple[str, str], Proof]:
    return _load_file(path)[0]


def imported_unstamped(proof: Proof) -> bool:
    return proof.table_hash is None


def routes(proof: Proof) -> bool:
    return (proof.effect in ROUTING_EFFECTS and proof.panel in FOCUSABLE and proof.foreground == "kept"
            and imported_unstamped(proof))


def _route(spec: CommandSpec, proofs: dict[tuple[str, str], Proof]) -> Route | None:
    proof = proofs.get((spec.context, spec.id))
    return Route(spec, proof) if proof is not None and routes(proof) else None


def routed(proofs: dict[tuple[str, str], Proof]) -> dict[str, Route]:
    return {s.id: r for s in SPECS if (r := _route(s, proofs)) is not None}


# The timeline has no id here: bare Timelines sent to a focused timeline switched to the next sequence.
# Timelines.0.0 and Program Monitors.0.0 did not move focus, and Color Controls.0.0 opened a floating window.
FOCUS_SPECS: dict[str, CommandSpec] = {
    "program": _spec("uif.window.Program Monitors"),
    "effect_controls": _spec("uif.window.Effect Controls"),
}

DEFAULT_TRANSPORT_ACTIONS: tuple[str, ...] = ("play", "stop", "goto_start", "jog")
DEFAULT_MIXER_SETS: tuple[str, ...] = ("mute", "solo", "record", "fader", "select", "clip_mixer_mode")

_PROOFS_MTIME_NS: int | None = None
_CAPABILITIES: dict[str, tuple[str, ...]] = {}
_PROOFS: dict[tuple[str, str], Proof] = {}
ROUTED: dict[str, Route] = {}
FOCUS_ROUTED: dict[str, Route] = {}
_INITIAL_ROUTED: dict[str, Route] = ROUTED
_INITIAL_FOCUS_ROUTED: dict[str, Route] = FOCUS_ROUTED
MENU = {s.menu_path: s.id for s in SPECS if s.menu_path is not None}


def _load_file(path: Path = PROOFS) -> tuple[dict[tuple[str, str], Proof], dict[str, tuple[str, ...]]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    proofs: dict[tuple[str, str], Proof] = {}
    for row in data["proofs"]:
        for field, kind in (("effect", Effect), ("undo", Undo), ("foreground", Foreground)):
            _one_of(row, field, kind)
        date.fromisoformat(row["at"])
        proof = Proof(**row)
        if (proof.context, proof.id) in proofs:
            raise ValueError(f"{proof.context} {proof.id}: two proofs")
        proofs[(proof.context, proof.id)] = proof
    raw_caps = data.get("capabilities") or {}
    caps = {k: tuple(v) for k, v in raw_caps.items() if isinstance(v, list)}
    return proofs, caps


def reload_if_changed(path: Path | None = None) -> bool:
    """Reload proofs and capabilities when `path` mtime changes; preserve test monkeypatches on ROUTED."""
    global _PROOFS_MTIME_NS, _CAPABILITIES, _PROOFS, ROUTED, FOCUS_ROUTED, _INITIAL_ROUTED, _INITIAL_FOCUS_ROUTED
    target = PROOFS if path is None else path
    try:
        mtime_ns = target.stat().st_mtime_ns
    except OSError:
        return False
    if mtime_ns == _PROOFS_MTIME_NS:
        return False
    proofs, caps = _load_file(target)
    _PROOFS_MTIME_NS = mtime_ns
    _PROOFS = proofs
    _CAPABILITIES = caps
    if ROUTED is _INITIAL_ROUTED:
        ROUTED = routed(proofs)
        _INITIAL_ROUTED = ROUTED
    if FOCUS_ROUTED is _INITIAL_FOCUS_ROUTED:
        FOCUS_ROUTED = {panel: r for panel, s in FOCUS_SPECS.items() if (r := _route(s, proofs)) is not None}
        _INITIAL_FOCUS_ROUTED = FOCUS_ROUTED
    return True


def get_routed() -> dict[str, Route]:
    reload_if_changed()
    return ROUTED


def get_focus_routed() -> dict[str, Route]:
    reload_if_changed()
    return FOCUS_ROUTED


def transport_actions() -> tuple[str, ...]:
    reload_if_changed()
    return _CAPABILITIES.get("transport_actions", DEFAULT_TRANSPORT_ACTIONS)


def mixer_sets() -> tuple[str, ...]:
    reload_if_changed()
    return _CAPABILITIES.get("mixer_sets", DEFAULT_MIXER_SETS)


reload_if_changed()


def command_for(menu_path: str | None = None, key_command: str | None = None, focus: str | None = None) -> Route | None:
    route = get_routed().get(MENU.get(menu_path) if menu_path is not None else key_command)
    return route if route is not None and focus in (route.proof.panel, None) else None


def describe() -> str:
    lines = []
    for id, r in get_routed().items():
        p = r.proof
        lines.append(f"- {id} ({p.context}{', ' + r.spec.menu_path if r.spec.menu_path else ''}): {p.effect}, "
                     f"panel {p.panel}, foreground {p.foreground}, run {p.run}, {p.at}, Premiere {p.premiere}")
    return "\n".join(lines)
