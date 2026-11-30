"""The one table of Premiere commands. Every way in (MCP tools, `python -m cutdeck.premiere_cli`,
`Backend().premiere` in a script) runs a command from here through the helper.

The rule every panel command keeps: it runs as one Premiere transaction, or on a copy of the
sequence, and returns what it changed. Nothing here edits the user's original in steps.

A new command is one entry here: its timeout, argument check, MCP hint, MCP description and
parameters. A panel command also needs its handler in `uxp/cutdeck/features/driver.js` (the panel
registers its handler names); a helper command has `run` instead. The helper's dispatch,
the MCP tools, `premiere_cli` and `ai_backend.capabilities` all read this table;
`tests/test_cutdeck_driver_commands.py` fails if the panel drifts from it. A command family that
has moved out (cutdeck/commands/<family>.py, shared code in cutdeck/commands/core.py) keeps its
code and entries there; this table still names every command, in order.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
import uuid
from pathlib import Path

from cutdeck import (keys, menu, mogrt_text, multicam, premiere_ui, prproj_compile, prproj_reader, screenshot,
                     speech_clean, srt_subtitles, timeline_transcript, word_cut)
from cutdeck.commands.core import Command, PIECE_SUFFIX, Premiere, _range_arguments, _ticks
from cutdeck.commands.dialog import COMMANDS as _DIALOG
from cutdeck.commands.hks import COMMANDS as _HKS
from cutdeck.commands.pieces import COMMANDS as _PIECES, CLONE_BATCH, _PASTES_INTO  # noqa: F401 (tests)
from cutdeck.sequence_timing import PPRO_TICKS_PER_SECOND

MAX_MARKERS = 5000


# Every way a command reaches Premiere. A command may take a route only once docs/PREMIERE_FACTS.md
# "Route proof per command" has a LIVE row for it (tests/cutdeck_route_proof.test.cjs).
ROUTES = {
    "uxp": "the CutDeck panel's UXP API",
    "menu": "Premiere's Win32 menu bar, posted as WM_COMMAND",
    "keys": "the user's keyboard shortcuts, sent with SendInput",
    "premiere_ui": "Premiere's own dialogs, mouse and typing, gated on window pixels",
    "pixels": "a capture of Premiere's window",
}


def _seconds_to_ticks(value, name: str) -> str:
    if type(value) not in (int, float) or not 0 <= value < 1e6:
        raise ValueError(f"{name} must be a number of seconds from 0")
    return str(round(value * PPRO_TICKS_PER_SECOND))


def _create_project_arguments(args: dict, jobs) -> dict:
    path = args.get("path")
    if not isinstance(path, str) or not path.lower().endswith(".prproj") or not Path(path).is_absolute():
        raise ValueError("path must be an absolute .prproj path")
    if Path(path).exists():
        raise ValueError(f"{path} already exists; create_project never replaces a project")
    return {"path": path}


def _no_arguments(args: dict, jobs) -> dict:
    return {}


def _apply_cuts_arguments(args: dict, jobs) -> dict:
    job = jobs(args.get("job_id"))
    if job.get("job_type") != "cut" or job["state"] != "ready" or not job.get("cuts"):
        raise ValueError("apply_cuts needs a finished rough cut job with cuts")
    context = job.get("context") or {}
    return {"cuts": job["cuts"], "sequence_id": context.get("sequence_id"),
            "sequence_name": context.get("sequence_name"),
            "result_name": job.get("result_name") or f"CutDeck rough cut {job['job_id'][:8]}"}


def _marker_arguments(args: dict, jobs) -> dict:
    """Validate `add_markers`; the panel gets exact ticks, never float seconds."""
    markers = args.get("markers")
    if not isinstance(markers, list) or not 0 < len(markers) <= MAX_MARKERS:
        raise ValueError(f"markers must be a list of 1 to {MAX_MARKERS} markers")
    result = []
    for marker in markers:
        if not isinstance(marker, dict):
            raise ValueError("Each marker must be an object")
        name, comment = marker.get("name", ""), marker.get("comment", "")
        if not isinstance(name, str) or len(name) > 200 or not isinstance(comment, str) or len(comment) > 2000:
            raise ValueError("Marker name (max 200) and comment (max 2000) must be text")
        result.append({"start_ticks": _seconds_to_ticks(marker.get("start_s"), "start_s"),
                       "duration_ticks": _seconds_to_ticks(marker.get("duration_s", 0), "duration_s"),
                       "name": name, "comment": comment})
    return {"markers": result}


def _run_probe_arguments(args: dict, jobs) -> dict:
    probe = args.get("probe")
    valid = {"timing", "motion", "effect", "transform", "keyframe", "alcreate", "nativecut", "mutestate", "textcanvas", "captiontiming", "transitionitems",
             "hks1a", "hks1b", "hks1c", "hks1d", "hks1e"}  # HKS build plan Phase 1 spike (hksSpikeProbe.js)
    if not isinstance(probe, str) or probe not in valid:
        raise ValueError(f"probe must be one of: {', '.join(sorted(valid))}")
    return {"probe": probe}


MAX_BUILD_ITEMS = 5000


def _build_arguments(args: dict, jobs) -> dict:
    """Validate `build_sequence`: the open project, a base sequence to copy, a new name, the items
    to place, and `save` (opt-in: save the project after the build). The MCP tool sends the
    optional fields inside `options`."""
    args = {**{k: v for k, v in args.items() if k != "options"}, **(args.get("options") or {})}
    project, base, name, items = args.get("project"), args.get("base"), args.get("name"), args.get("items")
    if not isinstance(project, str) or not project.lower().endswith(".prproj") or not Path(project).is_absolute():
        raise ValueError("project must be the absolute path of the open .prproj (the panel refuses any other)")
    save = args.get("save", False)
    if not isinstance(save, bool):
        raise ValueError("save must be true or false")
    if not isinstance(base, str) or not base.strip() or not isinstance(name, str) or not name.strip():
        raise ValueError("base and name must be sequence names")
    # Steps on a copy (into), e.g. a reorder, may place nothing (live 2026-11-22: a reorder after
    # keep_words otherwise needed a filler item placed and removed again).
    only_steps = args.get("into") is True and bool(args.get("steps") or args.get("restyle"))
    if not isinstance(items, list) or not (0 if only_steps else 1) <= len(items) <= MAX_BUILD_ITEMS:
        raise ValueError(f"items must be a list of 1 to {MAX_BUILD_ITEMS} items (0 only with into and steps)")
    for it in items:
        if not isinstance(it, dict) or not (isinstance(it.get("media"), str) or isinstance(it.get("like"), dict)):
            raise ValueError("Each item needs media (a file path) or like ({kind, track, start_ticks})")
        for key in ("in_ticks", "out_ticks", "at_ticks"):
            if not isinstance(it.get(key), str) or not it[key].isdigit():
                raise ValueError(f"{key} must be a tick count as a string")
        if int(it["out_ticks"]) <= int(it["in_ticks"]):
            raise ValueError("out_ticks must be after in_ticks")
        if it.get("v") is None and it.get("a") is None:
            raise ValueError("Each item needs a video track v or an audio track a")
    result = {"project": project, "base": base, "name": name, "items": items, "save": save}
    off = args.get("disable_tracks")
    if off is not None:
        if not isinstance(off, dict) or set(off) - {"video", "audio"} or not all(
                isinstance(v, list) and all(isinstance(i, int) and i >= 0 for i in v) for v in off.values()):
            raise ValueError("disable_tracks must be {video: [track index], audio: [track index]}")
        result["disable_tracks"] = off
    into = args.get("into", False)
    if not isinstance(into, bool):
        raise ValueError("into must be true or false")
    if into:
        if name != base:
            raise ValueError("into edits the base sequence itself: name must equal base")
        result["into"] = True
        settings_from = args.get("settings_from")
        if settings_from is not None:
            if not isinstance(settings_from, str) or not settings_from.strip():
                raise ValueError("settings_from must be a sequence name")
            result["settings_from"] = settings_from
        steps = args.get("steps", [])
        if not isinstance(steps, list) or not all(isinstance(st, dict) and st.get("op") in ("lift", "clone", "move", "trim")
                and all(isinstance(st.get(k), str) and st[k].isdigit() for k in ("from_ticks", "to_ticks"))
                and int(st["to_ticks"]) > int(st["from_ticks"])
                and (st["op"] == "lift"
                     or (st["op"] == "trim" and isinstance(st.get("end_ticks"), str) and st["end_ticks"].isdigit())
                     or (isinstance(st.get("dt_ticks"), str) and st["dt_ticks"].lstrip("-").isdigit()))
                and (st.get("tracks") is None or (isinstance(st["tracks"], dict) and not set(st["tracks"]) - {"video", "audio"}
                     and all(isinstance(v, list) and all(isinstance(i, int) and i >= 0 for i in v) for v in st["tracks"].values())))
                and (st.get("v_offset") is None or (st["op"] == "clone" and type(st["v_offset"]) is int))
                and (st.get("ranges") is None or (st["op"] == "clone" and isinstance(st["ranges"], list) and all(
                     isinstance(r, dict) and all(isinstance(r.get(k), str) and r[k].isdigit() for k in ("from_ticks", "to_ticks"))
                     and int(r["to_ticks"]) > int(r["from_ticks"]) and isinstance(r.get("dt_ticks"), str)
                     and r["dt_ticks"].lstrip("-").isdigit() for r in st["ranges"])))
                for st in steps):
            raise ValueError("steps must be [{op: lift|clone|move|trim, from_ticks, to_ticks, dt_ticks (clone/move), end_ticks (trim), "
                             "tracks? {video: [index], audio: [index]}, v_offset? (clone: video tracks up, negative = down), "
                             "ranges? (clone: more [{from_ticks, to_ticks, dt_ticks}] in the same transaction)}]")
        result["steps"] = steps
        restyle = args.get("restyle", [])
        if not isinstance(restyle, list) or not all(isinstance(r, dict) and r.get("kind") in ("video", "audio")
                and isinstance(r.get("track"), int) and r["track"] >= 0
                and all(isinstance(r.get(k), str) and r[k].isdigit() for k in ("from_ticks", "to_ticks"))
                and isinstance(r.get("enabled", True), bool) and isinstance(r.get("motion", {}), dict) for r in restyle):
            raise ValueError("restyle must be [{kind, track, from_ticks, to_ticks, enabled?, motion?}]")
        result["restyle"] = restyle
    elif any(k in args for k in ("settings_from", "steps", "restyle")):
        raise ValueError("settings_from, steps and restyle need into: true")
    media_from = args.get("media_from", [])
    if not isinstance(media_from, list) or not all(isinstance(n, str) and n.strip() for n in media_from):
        raise ValueError("media_from must be a list of sequence names")
    if media_from:
        result["media_from"] = media_from
    mark_whole = args.get("mark_whole", False)
    if not isinstance(mark_whole, bool):
        raise ValueError("mark_whole must be true or false")
    if mark_whole:
        result["mark_whole"] = True
    return result


def _cut_copy_arguments(args: dict, jobs) -> dict:
    """Validate `cut_copy`: a source sequence name, a new name, and frame cuts at the source's rate."""
    source, result_name, cuts = args.get("sequence_name"), args.get("result_name"), args.get("cuts")
    if not isinstance(source, str) or not source.strip() or not isinstance(result_name, str) or not result_name.strip():
        raise ValueError("sequence_name and result_name must be sequence names")
    if source == result_name:
        raise ValueError("result_name must differ from sequence_name (the source is never edited)")
    if not isinstance(cuts, dict) or not str(cuts.get("ticks_per_frame", "")).isdigit():
        raise ValueError("cuts must be {ticks_per_frame, cuts_frames}")
    frames = cuts.get("cuts_frames")
    if not isinstance(frames, list) or not frames or not all(
            isinstance(c, list) and len(c) == 2 and all(isinstance(x, int) for x in c) and 0 <= c[0] < c[1] for c in frames):
        raise ValueError("cuts_frames must be [[start, end], ...] whole frames, end after start")
    if any(b[0] < a[1] for a, b in zip(frames, frames[1:])):
        raise ValueError("cuts_frames must be sorted and must not overlap")
    return {"sequence_name": source, "result_name": result_name,
            "cuts": {"ticks_per_frame": str(cuts["ticks_per_frame"]), "cuts_frames": frames}}


def _create_sequence_arguments(args: dict, jobs) -> dict:
    """Validate `create_sequence`: a new sequence name and an existing .sqpreset file."""
    name, preset = args.get("name"), args.get("preset_path")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must be a sequence name")
    if not isinstance(preset, str) or not preset.lower().endswith(".sqpreset") or not Path(preset).is_file():
        raise ValueError("preset_path must be an existing .sqpreset file")
    return {"name": name, "preset_path": preset}


def _duplicate_sequence_arguments(args: dict, jobs) -> dict:
    """Validate `duplicate_sequence`: a source name, a different new name, and `empty`."""
    source, result_name, empty = args.get("sequence_name"), args.get("result_name"), args.get("empty", False)
    if not isinstance(source, str) or not source.strip() or not isinstance(result_name, str) or not result_name.strip():
        raise ValueError("sequence_name and result_name must be sequence names")
    if source == result_name:
        raise ValueError("result_name must differ from sequence_name (the source is never edited)")
    if not isinstance(empty, bool):
        raise ValueError("empty must be true or false")
    return {"sequence_name": source, "result_name": result_name, "empty": empty}


def _export_sequence_arguments(args: dict, jobs) -> dict:
    """Export the active sequence with a Media Encoder preset to a new file (never overwrites)."""
    output, preset = args.get("output_file"), args.get("preset_file")
    if not isinstance(output, str) or not Path(output).is_absolute():
        raise ValueError("output_file must be an absolute path")
    if not isinstance(preset, str) or not preset.lower().endswith(".epr") or not Path(preset).is_file():
        raise ValueError("preset_file must be an existing .epr file")
    if not Path(output).parent.is_dir():
        raise ValueError(f"output folder does not exist: {Path(output).parent}")
    if Path(output).exists():
        raise ValueError(f"output_file already exists: {output}")
    queue = args.get("queue", "premiere")
    if queue not in ("premiere", "ame"):
        raise ValueError("queue must be 'premiere' (render now in Premiere) or 'ame' (add to Media Encoder's queue)")
    start = args.get("start", True)
    if not isinstance(start, bool):
        raise ValueError("start must be true or false")
    # start: with queue "ame", also start Media Encoder's queue (false = only add the job)
    result = {"output_file": output, "preset_file": preset, "queue": queue, "start": start}
    name = args.get("sequence_name")
    if name is not None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("sequence_name must be a sequence name")
        result["sequence_name"] = name
    return result


# apply_cuts edits a copy of a long sequence: 1735 cuts took minutes live (ledger 09-24).
COMMANDS: dict[str, Command] = {
    "read_sequence": Command(
        60, _no_arguments, "read",
        """
        Read Premiere's active sequence: name, id, In/Out and end (ticks and seconds),
        ticks_per_frame and track counts. Needs the CutDeck panel open.
        """,
        ()),
    "read_audio_range": Command(
        60, _no_arguments, "read",
        """
        Read the active sequence's marked range and source audio clips, without editing it.
        """,
        ()),
    "apply_cuts": Command(
        1800, _apply_cuts_arguments, "write",
        """
        Apply a finished rough_cut job's cut list in live Premiere, to a COPY of the active
        sequence (the original is never edited). The active sequence must be the one the job
        analysed. The project is SAVED first (Premiere can quit mid-cut). Takes minutes on long sequences. Premiere keeps the memory a cut uses until it
        quits (one 2 h cut: +6.6 GB, not freed by deleting the copy; five in one session: each
        slower), so ask the user to save and restart Premiere before a long-form cut. Delete test
        copies with remove_rough_cuts. Needs the CutDeck panel open.
        """,
        (("job_id", str),),
        cli_target=("job_id", lambda target: {"job_id": target})),
    "add_markers": Command(
        120, _marker_arguments, "write",
        """
        Add markers to the active sequence in one undo step. Each marker:
        {start_s, duration_s (default 0), name, comment}, times in seconds from the sequence
        start. Needs the CutDeck panel open.
        """,
        (("markers", list[dict]),),
        cli_target=("JSON file", lambda target: {
                               "markers": json.loads(Path(target).read_text(encoding="utf-8"))})),
    "run_probe": Command(
        300, _run_probe_arguments, "read",
        """
        Run a diagnostic probe in Premiere (timing, motion, effect, transform,
        keyframe, alcreate, nativecut). Needs the CutDeck panel open.
        """,
        (("probe", str),),
        cli_target=("probe_name", lambda target: {"probe": target})),
    "inspect_selection": Command(
        30, _no_arguments, "read",
        """
        Inspect the selected track item(s) on the active sequence in Premiere:
        name, timing, Motion/Transform parameters, and dimensions. Needs the CutDeck panel open.
        """,
        ()),
    # Builds a new sequence on a cleared copy of `base` (never edits it); minutes for hundreds of items.
    "build_sequence": Command(
        3600, _build_arguments, "write",
        """
        Build a new sequence named `name` on a cleared copy of the sequence `base` (base not
        edited), in the open project, which must be the .prproj at the absolute path `project`
        (else nothing is built). Each item: {id, media (file path) or like {kind, track,
        start_ticks}, in_ticks, out_ticks, at_ticks (tick strings), v, a (track indexes or
        null), motion, level, blur}. `save`: save the project after the build. `options`
        (optional): disable_tracks {video, audio}, mark_whole, media_from [sequence names], and
        into: true, which edits `base` ITSELF instead of a copy (name must equal base; use it on a
        copy you made, e.g. by premiere_keep_words or premiere_cut_copy), with settings_from and
        `steps`: [{op, from_ticks, to_ticks, dt_ticks?, end_ticks?, tracks?}], run in order on
        every clip of every track (or `tracks` {video: [i], audio: [i]}) whose START is in
        [from, to): clone (copy by dt, overwriting; v_offset puts video copies that many tracks up, negative down), lift (remove, leaving a hole), move (shift by
        dt), trim (set end to end_ticks). Steps move whole clips, they do not razor: give block
        boundaries that sit on clip edges (premiere_read_timeline). To swap block A [0, a) and B
        [a, e): clone B by X-a, clone A by X+(e-a) (X past the end), lift [0, e), clone [X, X+e)
        by -X, lift [X, X+e). With into and steps, items may be []. Returns placed counts and
        every item off by more than one frame.
        """,
        (("project", str), ("base", str), ("name", str), ("items", list[dict]), ("save", bool, False), ("options", dict | None, None)),
        cli_target=("JSON file", lambda target: json.loads(Path(target).read_text(encoding="utf-8")))),
    "reload_panel": Command(
        30, _no_arguments, "write",
        """
        Reload the CutDeck panel in Premiere so it loads changed panel code. It reconnects
        to the helper by itself within a few seconds. Needs the CutDeck panel open.
        """,
        ()),
    # Renders inside Premiere (ExportType.IMMEDIATELY); a long form can take many minutes.
    "cut_copy": Command(
        1800, _cut_copy_arguments, "write",
        """
        Copy the sequence `sequence_name` (never edited) as `result_name` and cut frame ranges
        out of the copy with the Rough Cut engine, keeping every synced layer, effect and disabled
        state. cuts: {ticks_per_frame (the sequence's), cuts_frames [[start, end], ...] sorted
        whole frames}. The copy opens when done. The project is SAVED first (Premiere can quit
        mid-cut). Premiere keeps the memory a long cut uses until
        it quits: before a long-form cut, ask the user to save and restart Premiere. Needs the
        CutDeck panel open.
        """,
        (("sequence_name", str), ("result_name", str), ("cuts", dict))),
    "create_sequence": Command(
        30, _create_sequence_arguments, "write",
        """
        Create a new empty sequence `name` in the open project from the sequence preset file
        `preset_path` (.sqpreset, e.g. Premiere's Settings/SequencePresets/Social/Social Media
        Portrait 9x16 30 fps.sqpreset). Refuses a name already in use. Returns the frame size,
        ticks per frame and track counts. Needs the CutDeck panel open.
        """,
        (("name", str), ("preset_path", str))),
    "duplicate_sequence": Command(
        60, _duplicate_sequence_arguments, "write",
        """
        Copy the sequence `sequence_name` (never edited) as `result_name`, with every track,
        clip and effect; the copy is not opened. Of several sequences sharing the name, the one
        with content is copied; with `empty` true, the first empty one (a day template's blank
        reel). Refuses a name already in use. Returns the copy's frame size, track and clip
        counts. Needs the CutDeck panel open.
        """,
        (("sequence_name", str), ("result_name", str), ("empty", bool, False))),
    "export_sequence": Command(
        3600, _export_sequence_arguments, "write",
        """
        Export a Premiere sequence (the ACTIVE one, or the one sequence named sequence_name that
        has content) with a Media Encoder preset (.epr) to output_file (absolute path, must not
        exist yet). Its In/Out range is used. queue "premiere" renders now inside Premiere;
        "ame" queues it in Adobe Media Encoder and, unless start is false, starts the queue
        (queue several with start=false, then start on the last). Check the file itself before
        relying on it. Needs the CutDeck panel open.
        """,
        (("output_file", str), ("preset_file", str), ("queue", str, "premiere"), ("sequence_name", str | None, None), ("start", bool, True)),
        cli_target=("JSON file", lambda target: json.loads(Path(target).read_text(encoding="utf-8")))),
}


# General control (uxp/cutdeck/timeline/control.js; route map docs/PREMIERE_CONTROL_MAP.md).
# Times are tick strings; a clip is "V<n>@<start_ticks>" / "A<n>@<start_ticks>" as read_timeline
# prints it; a track is "V<n>" / "A<n>" (1-based, as Premiere shows them).
_CLIP_ID = re.compile(r"[VA][1-9]\d*@\d+")
_TRACK_ID = re.compile(r"[VA][1-9]\d*")
EDIT_OPS = {"move": "dt_ticks", "trim_in": "in_ticks", "trim_out": "out_ticks", "rename": "name",
            "enable": None, "disable": None, "remove": None}
MAX_CONTROL_ITEMS = 5000


def _sequence(args: dict) -> dict:
    name = args.get("sequence")
    if name is None:
        return {}
    if not isinstance(name, str) or not name.strip():
        raise ValueError("sequence must be a sequence name (omit it for the active sequence)")
    return {"sequence": name}


def _clip_ids(value, name: str = "clips", allow_empty: bool = False) -> list:
    if not isinstance(value, list) or not (allow_empty or value) or len(value) > MAX_CONTROL_ITEMS \
            or not all(isinstance(c, str) and _CLIP_ID.fullmatch(c) for c in value):
        raise ValueError(f"{name} must be a list of clip ids like V1@0 (from premiere_read_timeline)")
    return value


def _read_timeline_arguments(args: dict, jobs) -> dict:
    effects = args.get("effects", False)
    if effects not in (False, "names", "params"):
        raise ValueError('effects must be false, "names" or "params"')
    result = {**_sequence(args), "effects": effects}
    tracks = args.get("tracks")
    if tracks is not None:
        if not isinstance(tracks, list) or not tracks or not all(isinstance(t, str) and _TRACK_ID.fullmatch(t) for t in tracks):
            raise ValueError('tracks must be a list like ["V1", "A2"]')
        result["tracks"] = tracks
    kind = args.get("kind")
    if kind is not None:
        if kind not in ("video", "audio"):
            raise ValueError('kind must be "video" or "audio"')
        result["kind"] = kind
    for key in ("from_ticks", "to_ticks"):
        if args.get(key) is not None:
            result[key] = _ticks(args[key], key)
    if "from_ticks" in result and "to_ticks" in result and int(result["to_ticks"]) <= int(result["from_ticks"]):
        raise ValueError("to_ticks must be after from_ticks")
    return result


def _list_project_arguments(args: dict, jobs) -> dict:
    depth = args.get("depth", 8)
    if type(depth) is not int or not 1 <= depth <= 32:
        raise ValueError("depth must be 1 to 32")
    return {"depth": depth}


def _open_sequence_arguments(args: dict, jobs) -> dict:
    if not isinstance(args.get("sequence"), str) or not args["sequence"].strip():
        raise ValueError("sequence must be a sequence name")
    return {"sequence": args["sequence"]}


def _remove_rough_cuts_arguments(args: dict, jobs) -> dict:
    names = args.get("sequences")
    if not isinstance(names, list) or not names or not all(isinstance(n, str) and n.strip() for n in names):
        raise ValueError("sequences must be a non-empty list of sequence names")
    if len(set(names)) != len(names):
        raise ValueError("sequences lists a name twice")
    return {"sequences": names}


def _set_playhead_arguments(args: dict, jobs) -> dict:
    return {**_sequence(args), "ticks": _ticks(args.get("ticks"), "ticks")}


def _set_in_out_arguments(args: dict, jobs) -> dict:
    result = _sequence(args)
    for key in ("in_ticks", "out_ticks"):
        if args.get(key) is not None:
            result[key] = _ticks(args[key], key)
    if "in_ticks" not in result and "out_ticks" not in result:
        raise ValueError("give in_ticks, out_ticks or both")
    if "in_ticks" in result and "out_ticks" in result and int(result["out_ticks"]) <= int(result["in_ticks"]):
        raise ValueError("out_ticks must be after in_ticks")
    return result


def _make_subsequence_arguments(args: dict, jobs) -> dict:
    result = {**_sequence(args), **_range_arguments(args)}
    name = args.get("result_name")
    if name is not None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("result_name must be a sequence name (omit it for Premiere's <name>_Sub_NN)")
        result["result_name"] = name
    return result


def _remove_piece_arguments(args: dict, jobs) -> dict:
    name = args.get("name")
    if not isinstance(name, str) or not name.endswith(PIECE_SUFFIX):
        raise ValueError(f"name must be a sequence paste_from made (ends with {PIECE_SUFFIX!r})")
    return {"name": name}


def _select_clips_arguments(args: dict, jobs) -> dict:
    return {**_sequence(args), "clips": _clip_ids(args.get("clips"), allow_empty=True)}


def _edit_clips_arguments(args: dict, jobs) -> dict:
    edits = args.get("edits")
    if not isinstance(edits, list) or not 0 < len(edits) <= MAX_CONTROL_ITEMS:
        raise ValueError(f"edits must be a list of 1 to {MAX_CONTROL_ITEMS} edits")
    out = []
    for e in edits:
        if not isinstance(e, dict) or e.get("op") not in EDIT_OPS:
            raise ValueError(f"each edit is {{clip, op}} with op one of: {', '.join(EDIT_OPS)}")
        _clip_ids([e.get("clip")], "clip")
        edit = {"clip": e["clip"], "op": e["op"]}
        field = EDIT_OPS[e["op"]]
        if field == "name":
            if not isinstance(e.get("name"), str) or not e["name"]:
                raise ValueError("rename needs a name")
            edit["name"] = e["name"]
        elif field:
            edit[field] = _ticks(e.get(field), field, signed=field == "dt_ticks")
        if e["op"] == "remove":
            if not isinstance(e.get("ripple", False), bool):
                raise ValueError("ripple must be true or false")
            edit["ripple"] = e.get("ripple", False)
        out.append(edit)
    removed = [e["clip"] for e in out if e["op"] == "remove"]
    if len(set(removed)) != len(removed):
        raise ValueError("each clip may be removed once per edit_clips call")
    if any(e["clip"] in removed and e["op"] != "remove" for e in out):
        raise ValueError("a removed clip takes no other edit in the same call (removes run after every other op)")
    return {**_sequence(args), "edits": out}


def _place_media_arguments(args: dict, jobs) -> dict:
    media, nest = args.get("media"), args.get("nest")
    if (media is None) == (nest is None):
        raise ValueError("give exactly one of media (a file path) or nest (a sequence name)")
    if media is not None and (not isinstance(media, str) or not Path(media).is_absolute() or not Path(media).is_file()):
        raise ValueError("media must be an existing file, absolute path")
    if nest is not None and (not isinstance(nest, str) or not nest.strip()):
        raise ValueError("nest must be a sequence name")
    for key in ("v", "a"):
        if type(args.get(key)) is not int or args[key] < 0:
            raise ValueError(f"{key} must be a 0-based track index (the track count creates a new track)")
    mode = args.get("mode", "overwrite")
    if mode not in ("overwrite", "insert"):
        raise ValueError("mode must be overwrite or insert")
    return {**_sequence(args), **({"media": media} if media is not None else {"nest": nest}),
            "at_ticks": _ticks(args.get("at_ticks"), "at_ticks"), "v": args["v"], "a": args["a"], "mode": mode}


def _place_text_arguments(args: dict, jobs) -> dict:
    """Bake the texts into a copy of the template here in the helper; the panel inserts the copy."""
    template, texts = args.get("template"), args.get("texts")
    if not isinstance(template, str) or not template.lower().endswith(".mogrt") or not Path(template).is_file():
        raise ValueError("template must be the path of an existing .mogrt")
    if not isinstance(texts, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in texts.items()):
        raise ValueError('texts must map a text name or index to its text, e.g. {"0": "สวัสดี"}')
    styles = args.get("styles") or {}
    if not isinstance(styles, dict) or not all(isinstance(k, str) and isinstance(v, dict) for k, v in styles.items()):
        raise ValueError('styles must map a text name or index to its changes, e.g. {"0": {"fill": "#FF0000"}}')
    v, a = args.get("v"), args.get("a", 0)
    if type(v) is not int or v < 0 or type(a) is not int or a < 0:
        raise ValueError("v and a must be 0-based track indexes")
    return {**_sequence(args), "mogrt": str(mogrt_text.bake(template, texts, styles)),
            "at_ticks": _ticks(args.get("at_ticks"), "at_ticks"), "v": v, "a": a}


def _add_effect_arguments(args: dict, jobs) -> dict:
    if not isinstance(args.get("effect"), str) or not args["effect"].strip():
        raise ValueError("effect must be a video match name or audio display name (premiere_list_effects)")
    return {**_sequence(args), "clips": _clip_ids(args.get("clips")), "effect": args["effect"]}


def _param_value(value):
    if type(value) in (int, float, bool, str):
        return value
    if isinstance(value, list) and len(value) == 2 and all(type(v) in (int, float) for v in value):
        return value
    if isinstance(value, list) and len(value) == 4 and all(type(v) in (int, float) and 0 <= v <= 1 for v in value):
        return value  # a colour: [red, green, blue, alpha], each 0-1 (ppro.Color)
    raise ValueError("value must be a number, boolean, string, [x, y] or a colour [red, green, blue, alpha] (0-1)")


def _set_param_arguments(args: dict, jobs) -> dict:
    component = args.get("component")
    if not ((type(component) is int and component >= 0) or (isinstance(component, str) and component.strip())):
        raise ValueError("component must be a chain index (0 Opacity, 1 Motion) or a match name")
    if type(args.get("param")) is not int or args["param"] < 0:
        raise ValueError("param must be a 0-based parameter index")
    _clip_ids([args.get("clip")], "clip")
    result = {**_sequence(args), "clip": args["clip"], "component": component, "param": args["param"],
              "value": _param_value(args.get("value"))}
    if args.get("at_ticks") is not None:
        result["at_ticks"] = _ticks(args["at_ticks"], "at_ticks")
    return result


def _add_transition_arguments(args: dict, jobs) -> dict:
    if not isinstance(args.get("transition"), str) or not args["transition"].strip():
        raise ValueError("transition must be a video transition match name (premiere_list_effects)")
    if not isinstance(args.get("at_start", False), bool):
        raise ValueError("at_start must be true or false")
    if not isinstance(args.get("single_sided", False), bool):
        raise ValueError("single_sided must be true or false")
    alignment = args.get("alignment")
    if alignment is not None and (type(alignment) is not int or alignment < 0):
        raise ValueError("alignment must be a whole number (AddTransitionOptions.setTransitionAlignment)")
    result = {**_sequence(args), "clips": _clip_ids(args.get("clips")), "transition": args["transition"],
              "at_start": args.get("at_start", False), "single_sided": args.get("single_sided", False)}
    if alignment is None and result["single_sided"] and result["at_start"]:
        alignment = 0  # without it Premiere puts a head transition on the previous clip's end (PREMIERE_FACTS setForceSingleSided row)
    if alignment is not None:
        result["alignment"] = alignment
    if args.get("duration_ticks") is not None:
        result["duration_ticks"] = _ticks(args["duration_ticks"], "duration_ticks")
    return result


def _remove_markers_arguments(args: dict, jobs) -> dict:
    starts = args.get("starts_ticks")
    if not isinstance(starts, list) or not 0 < len(starts) <= MAX_MARKERS:
        raise ValueError("starts_ticks must be a list of marker start tick strings")
    return {**_sequence(args), "starts_ticks": [_ticks(t, "starts_ticks") for t in starts]}


def _import_files_arguments(args: dict, jobs) -> dict:
    paths = args.get("paths")
    if not isinstance(paths, list) or not 0 < len(paths) <= 500 or not all(
            isinstance(p, str) and Path(p).is_absolute() and Path(p).is_file() for p in paths):
        raise ValueError("paths must be 1 to 500 existing files, absolute paths")
    return {"paths": paths}


def _make_subclip_arguments(args: dict, jobs) -> dict:
    media, name = args.get("media"), args.get("name")
    if not isinstance(media, str) or not Path(media).is_absolute():
        raise ValueError("media must be the absolute path of a file in the project")
    if not isinstance(name, str) or not name.strip() or len(name) > 200 or "\n" in name:
        raise ValueError("name must be a one-line subclip name")
    start, end = _ticks(args.get("start_ticks"), "start_ticks"), _ticks(args.get("end_ticks"), "end_ticks")
    if int(end) <= int(start):
        raise ValueError("end_ticks must be after start_ticks")
    flags = {k: args.get(k, d) for k, d in (("hard_boundaries", False), ("video", True), ("audio", True))}
    if not all(isinstance(v, bool) for v in flags.values()):
        raise ValueError("hard_boundaries, video and audio must be true or false")
    if not (flags["video"] or flags["audio"]):
        raise ValueError("a subclip takes video, audio or both")
    return {"media": media, "name": name, "start_ticks": start, "end_ticks": end, **flags}


def _finish_multicam_arguments(args: dict, jobs) -> dict:
    out = {}
    for key in ("created", "name", "edit_sequence"):
        value = args.get(key)
        if value is None and key == "edit_sequence":
            continue
        if not isinstance(value, str) or not value.strip() or len(value) > 200 or "\n" in value:
            raise ValueError(f"{key} must be a one-line name")
        out[key] = value
    return out


async def _make_subclip(premiere: Premiere, args: dict) -> dict:
    made = await premiere("add_subclip", args)
    path = (await premiere("save_project", {}))["path"].removeprefix("\\?\\")
    got = prproj_reader.subclips(path).get(args["name"])
    want = {"start_ticks": args["start_ticks"], "end_ticks": args["end_ticks"], "hard": args["hard_boundaries"],
            "video": args["video"], "audio": args["audio"]}
    if got != want:
        raise RuntimeError(f"the saved project holds subclip {args['name']!r} as {got}, not {want}; one Edit > Undo removes it")
    return {**made, **got, "saved": path,
            "note": "Read back from the saved project (the project was saved). One Edit > Undo removes the subclip."}


_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _import_sequences_arguments(args: dict, jobs) -> dict:
    path, ids = args.get("path"), args.get("sequence_ids")
    if not (isinstance(path, str) and Path(path).is_absolute() and Path(path).suffix.lower() == ".prproj"
            and Path(path).is_file()):
        raise ValueError("path must be an existing .prproj, absolute path")
    if not isinstance(ids, list) or not 0 < len(ids) <= 50 or not all(isinstance(i, str) and _GUID.fullmatch(i) for i in ids):
        raise ValueError("sequence_ids must be 1 to 50 sequence GUIDs (the ObjectUID of each <Sequence> in the .prproj)")
    return {"path": path, "sequence_ids": ids}


FRAME_KEEP = 30
CUTDECK_FRAME_RE = re.compile(r"^cutdeck-frame-(\d+)\.(?:png|jpg)$", re.IGNORECASE)


def prune_frames(current: Path, keep: int = FRAME_KEEP) -> int:
    """Keep only the newest `keep` cutdeck-frame-*.{png,jpg} check frames in `current.parent`.

    Never deletes `current`, subdirectories, frame holds (`CutDeck_Hold_*`), or any other file.
    """
    if keep < 1 or not current.parent.is_dir():
        return 0
    matches: list[tuple[int, str, Path]] = []
    try:
        with os.scandir(current.parent) as it:
            for entry in it:
                m = CUTDECK_FRAME_RE.match(entry.name)
                if m and entry.is_file(follow_symlinks=False):
                    matches.append((int(m.group(1)), entry.name, Path(entry.path)))
    except OSError:
        return 0
    if len(matches) <= keep:
        return 0
    matches.sort(key=lambda item: (item[0], item[1]))
    current_resolved = current.resolve()
    removed = 0
    for _, _, path in matches[:-keep]:
        try:
            if path.resolve() == current_resolved:
                continue
            path.unlink(missing_ok=True)
            removed += 1
        except OSError:
            continue
    return removed


def _export_frame_arguments(args: dict, jobs) -> dict:
    result = _sequence(args)
    if args.get("ticks") is not None:
        result["ticks"] = _ticks(args["ticks"], "ticks")
    fmt = args.get("format")
    if fmt is None:
        result["format"] = "jpg"
    elif fmt in ("jpg", "png"):
        result["format"] = fmt
    else:
        raise ValueError("format must be 'jpg' or 'png'")
    scale = args.get("scale")
    if scale is not None:
        if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not 0.1 <= float(scale) <= 1.0:
            raise ValueError("scale must be a number between 0.1 and 1.0")
        result["scale"] = float(scale)
    return result


CONTROL_COMMANDS: dict[str, Command] = {
    "read_timeline": Command(
        300, _read_timeline_arguments, "read",
        """
        Read a sequence the way the timeline shows it: every V/A track (name, muted) and clip
        (id, name, start/end/in/out ticks, disabled, selected, speed, media file), how many
        transitions a track holds (UXP gives no more: their times and settings are in the
        saved .prproj, cutdeck/prproj_reader.py), plus size, In/Out, end, playhead and markers.
        effects "names" adds each clip's effect chain, "params" every parameter's value too. On long sequences read a piece at a time: tracks
        (["V1", "A2"]), kind ("video" or "audio" tracks only) and from_ticks / to_ticks (clips
        overlapping that span). Needs the CutDeck panel open.
        """,
        (("sequence", str | None, None), ("effects", bool | str, False), ("tracks", list[str] | None, None), ("from_ticks", str | None, None), ("to_ticks", str | None, None), ("kind", str | None, None))),
    "list_project": Command(
        120, _list_project_arguments, "read",
        """
        List the open project: its path, every sequence (which is active), and the bin tree
        with each clip's media file. Needs the CutDeck panel open.
        """,
        (("depth", int, 8),)),
    "open_sequence": Command(
        60, _open_sequence_arguments, "write",
        """
        Open the sequence named `sequence` in the timeline and make it active.
        """,
        (("sequence", str),),
        cli_target=("sequence name", lambda target: {"sequence": target})),
    "remove_rough_cuts": Command(
        120, _remove_rough_cuts_arguments, "destructive",
        """
        Delete rough-cut copies from the project: only sequences in the CutDeck > Rough Cuts bin
        (where apply_cuts, cut_copy and keep_words file their copies), by exact name, never the
        active one. One undo step. Refuses the whole list if any name is not one such sequence.
        Ask the user before deleting a copy you did not make for a test.
        """,
        (("sequences", list[str]),)),
    "remove_sequences": Command(
        120, _remove_rough_cuts_arguments, "destructive",
        """
        Delete sequences by exact name from any bin (temporary sequences an agent made: grabs,
        donors, imported copies), never the active one. One undo step. Refuses the whole list if
        any name is not exactly one sequence. Delete only what the user asked for or what you
        made yourself; anything else, ask first.
        """,
        (("sequences", list[str]),)),
    "set_playhead": Command(
        30, _set_playhead_arguments, "write",
        """
        Move the playhead to `ticks` (a tick string). Returns where it landed.
        """,
        (("ticks", str), ("sequence", str | None, None)),
        cli_target=("ticks", lambda target: {"ticks": target})),
    "set_in_out": Command(
        30, _set_in_out_arguments, "write",
        """
        Set the sequence In and/or Out mark (tick strings), one undo step.
        """,
        (("in_ticks", str | None, None), ("out_ticks", str | None, None), ("sequence", str | None, None))),
    "make_subsequence": Command(
        60, _make_subsequence_arguments, "write",
        """
        Premiere's Make Subsequence: the range [in_ticks, out_ticks) of `sequence` (default the
        active one) becomes a new sequence with every track, clip and effect, frame-exact. The
        source's clips are not edited and its own In/Out marks are put back. A range that starts in
        a gap loses the gap: the new sequence starts on its first clip. Undo takes three
        steps (four with result_name), last first: the rename, the marks put back, the subsequence,
        the range marks.
        result_name names it (default Premiere's "<name>_Sub_NN"). Returns its name and clip count.
        """,
        (("in_ticks", str), ("out_ticks", str), ("sequence", str | None, None), ("result_name", str | None, None))),
    "remove_piece": Command(
        60, _remove_piece_arguments, "destructive",
        """
        Delete a piece sequence that premiere_paste_from made and kept (its name ends with
        " (CutDeck piece)"). Refuses any other name and the active sequence. One undo step.
        """,
        (("name", str),)),
    "select_clips": Command(
        60, _select_clips_arguments, "write",
        """
        Replace the timeline selection with these clip ids ([] clears it). Selecting is what
        inspect_selection acts on.
        """,
        (("clips", list[str]), ("sequence", str | None, None))),
    "edit_clips": Command(
        600, _edit_clips_arguments, "destructive",
        """
        Edit clips in ONE undo step. Each edit: {clip, op} with op move {dt_ticks, relative,
        may be negative}, trim_in {in_ticks}, trim_out {out_ticks} (media time, as in_ticks/
        out_ticks read), enable, disable, rename {name}, remove {ripple: false}. Linked audio does
        NOT follow a video move or trim: edit the A clips too. Moving a block backward past other
        clips can render black (PREMIERE_FACTS); prefer edits on a copy. A clip may take several
        ops, applied in list order (shrink before you extend), but every remove runs after all
        the other ops, and a removed clip takes no other op: slip, slide, roll, ripple trim, and
        lift or extract of a range that only crosses edits, are each one call (recipes in
        docs/research/timeline-verb-matrix-2026-11-27.md). An extract with a whole clip inside
        the range is two calls: remove that clip first, then trim and move (else the moves land
        on it before it goes).
        No razor, link or track-move here (see docs/PREMIERE_CONTROL_MAP.md). Returns the touched
        tracks after.
        """,
        (("edits", list[dict]), ("sequence", str | None, None))),
    "place_media": Command(
        300, _place_media_arguments, "write",
        """
        Place a media file (absolute path; imported first if the project lacks it) or nest a
        sequence (by name; of several sharing it, the one with content) at `at_ticks`. v / a:
        0-based video / audio track (the track count makes a new track). mode overwrite (splits
        and covers what is there) or insert (ripples later clips). Media without audio still needs an `a`; use the audio track count so it
        cannot overwrite A1.
        """,
        (("at_ticks", str), ("v", int), ("a", int), ("media", str | None, None), ("nest", str | None, None), ("mode", str, "overwrite"), ("sequence", str | None, None))),
    "place_text": Command(
        120, _place_text_arguments, "write",
        """
        Place a text Graphic with your own text (any language, Thai included): a Motion Graphics
        Template (.mogrt, Premiere- or After Effects-made, e.g. Premiere's own "Essential
        Graphics/Basic Title.mogrt") with `texts` set, at `at_ticks` on video track `v` (0-based;
        `a` is the audio track for templates with sound). Premiere inserts it, so the track must
        be empty from `at_ticks` on (else refused; use a new track = the track count). One
        Edit > Undo removes it. texts maps a text's name or index to
        its new text; a wrong key lists the template's texts. Returns the placed clip and the
        texts read back (After Effects templates only; Premiere-made text can't be read from the
        panel, so check it with premiere_export_frame). To change the text of a placed Graphic,
        place a new one and remove the old: editing text in place is broken in Premiere 27.0.
        styles (Premiere-made templates only) maps a text's name or index to style changes:
        size, fill, fill_on, stroke, stroke_on, stroke_width, stroke_type (centre/inner/outer),
        tracking, tsume, baseline_shift, caps (normal/small/all), baseline
        (normal/superscript/subscript), bold, italic, underline (every run); alignment
        (left/right/centre), vertical_alignment (top/centre/bottom), leading, tab_width, shadow,
        shadow_on, shadow_opacity, shadow_angle, shadow_distance, shadow_size, shadow_blur,
        background, background_on, background_opacity, background_size, background_corner,
        mask_with_text, mask_invert, rtl (the layer). Colours "#RRGGBB", switches true/false;
        texts may then be {}. Font, gradients and extra strokes/shadows can't be set.
        """,
        (("template", str), ("texts", dict), ("at_ticks", str), ("v", int), ("a", int, 0),
         ("styles", dict | None, None), ("sequence", str | None, None))),
    "list_effects": Command(
        60, _no_arguments, "read",
        """
        Every video effect (match name + display name), audio effect (display name) and video
        transition (match name) this Premiere has, for add_effect / add_transition.
        """,
        ()),
    "add_effect": Command(
        120, _add_effect_arguments, "write",
        """
        Append an effect to clips: a video match name for V clips, an audio display name for A
        clips (premiere_list_effects). Then set its parameters with premiere_set_param, using the
        component index this returns.
        """,
        (("clips", list[str]), ("effect", str), ("sequence", str | None, None))),
    "set_param": Command(
        60, _set_param_arguments, "write",
        """
        Set any effect parameter on one clip, as in Effect Controls. component: chain index
        (video 0 Opacity, 1 Motion; added effects follow) or a match name; param: index (read
        both with read_timeline effects="params"). value: number, boolean, string, [x, y]
        (Position is a fraction of the sequence frame) or a colour [red, green, blue, alpha], 0-1. at_ticks (MEDIA time, like in_ticks):
        add a keyframe there instead. Motion: 0 Position, 1 Scale, 2 Scale Width, 3 Uniform,
        4 Rotation, 5 Anchor, 6 Anti-flicker, 7-10 Crop L/T/R/B. Audio Volume Level is linear
        (dB = 20*log10(v) + 15).
        """,
        (("clip", str), ("component", int | str), ("param", int), ("value", float | bool | str | list[float]), ("at_ticks", str | None, None), ("sequence", str | None, None))),
    "add_transition": Command(
        120, _add_transition_arguments, "write",
        """
        Add a video transition (match name, premiere_list_effects) to the end (default) or
        start of video clips. single_sided: keep it on this clip only when another clip touches
        that edge (else Premiere makes one transition shared by both clips); two touching clips
        can each have their own, the first's end and the second's start (live 2026-11-30). alignment: on a cut
        between two clips, 0 = Start at Cut, 1 = End at Cut for a 1 s transition; larger numbers
        end it at the cut and stretch it (measured live, PREMIERE_FACTS "Start at Cut" row).
        Omitted: Center at Cut.
        """,
        (("clips", list[str]), ("transition", str), ("duration_ticks", str | None, None), ("at_start", bool, False), ("single_sided", bool, False), ("alignment", int | None, None), ("sequence", str | None, None))),
    "set_transition": Command(
        120, _add_transition_arguments, "write",
        """
        Change the video transition already at the end (default) or start of video clips, as
        Effect Controls does: it is replaced in one undo step by the transition you name with the
        duration_ticks, single_sided and alignment you give (the same options as
        premiere_add_transition). The transition's own settings go back to their defaults. Read
        what is there first from a saved project (prproj_reader transitions: start, end, cut_at).
        """,
        (("clips", list[str]), ("transition", str), ("duration_ticks", str | None, None), ("at_start", bool, False), ("single_sided", bool, False), ("alignment", int | None, None), ("sequence", str | None, None))),
    "remove_markers": Command(
        60, _remove_markers_arguments, "write",
        """
        Remove the sequence markers that start at these tick times (read_timeline lists them).
        """,
        (("starts_ticks", list[str]), ("sequence", str | None, None))),
    "import_files": Command(
        600, _import_files_arguments, "write",
        """
        Import files (absolute paths) into the project root, without dialogs.
        """,
        (("paths", list[str]),)),
    "add_subclip": Command(
        60, _make_subclip_arguments, "write",
        """
        The panel step of premiere_make_subclip, without its read-back: use make_subclip.
        """,
        (("media", str), ("name", str), ("start_ticks", str), ("end_ticks", str),
         ("hard_boundaries", bool, False), ("video", bool, True), ("audio", bool, True))),
    "finish_multicam": Command(
        60, _finish_multicam_arguments, "write",
        """
        The panel step of premiere_create_multicam after its dialog: use create_multicam.
        """,
        (("created", str), ("name", str), ("edit_sequence", str | None, None))),
    "make_subclip": Command(
        120, _make_subclip_arguments, "write",
        """
        Make a subclip of a media file's master clip in the project: `name` (new in the project),
        start_ticks / end_ticks in the file's own time, hard_boundaries (no trimming past them),
        video / audio (which sides it takes). Saves the project and reads the subclip's range,
        sides and boundaries back from the save (UXP cannot read them). One Edit > Undo removes it.
        """,
        (("media", str), ("name", str), ("start_ticks", str), ("end_ticks", str),
         ("hard_boundaries", bool, False), ("video", bool, True), ("audio", bool, True)),
        run=lambda args, premiere: _make_subclip(premiere, args)),
    "import_sequences": Command(
        600, _import_sequences_arguments, "write",
        """
        Import sequences (by GUID) from a saved .prproj into the open project, with what they
        use. Returns the sequences that are new in the project.
        """,
        (("path", str), ("sequence_ids", list[str]))),
    "create_project": Command(
        120, _create_project_arguments, "write",
        """
        Create a new, empty Premiere project at `path` (an absolute path ending .prproj that does
        not exist yet) for scratch work, and say which project is active afterwards. Use only when
        the user asked for a project to be made; never on a path that holds one.
        """,
        (("path", str),)),
    "save_project": Command(
        120, _no_arguments, "write",
        """
        Save the open project (File > Save).
        """,
        ()),
    "export_frame": Command(
        60, _export_frame_arguments, "read",
        """
        Render one sequence frame (default: at the playhead) to `CutDeck\\Frames` beside the
        .prproj and return its path; open it to see the picture. Defaults to JPEG (`format: "jpg"`)
        and auto-prunes `CutDeck\\Frames` to the newest 30 check frames. Pass `format: "png"` for
        lossless RGBA (transparency or pixel diffs), and `scale` (0.1 to 1.0, e.g. 0.5) for compact
        scan frames. Not an export of the video.
        """,
        (("ticks", str | None, None), ("sequence", str | None, None), ("format", str | None, None), ("scale", float | None, None))),
}
COMMANDS.update(CONTROL_COMMANDS)


# Routes the UXP panel cannot take (docs/PREMIERE_CONTROL_MAP.md), run by the helper itself.
def _query_arguments(args: dict, jobs) -> dict:
    query = args.get("query", "")
    if not isinstance(query, str):
        raise ValueError("query must be text")
    return {"query": query}


def _focus_arguments(args: dict) -> dict:
    focus = args.get("focus", "timeline")
    if focus is not None and focus not in keys.FOCUS:
        raise ValueError(f"focus must be one of {', '.join(keys.FOCUS)}, or null")
    return {"focus": focus, "sequence": _sequence(args).get("sequence")}


def _key_command_arguments(args: dict, jobs) -> dict:
    if not isinstance(args.get("command"), str) or not args["command"].strip():
        raise ValueError("command must be a shortcut command name (premiere_list_key_commands)")
    return {"command": args["command"], **_focus_arguments(args)}


def _menu_command_arguments(args: dict, jobs) -> dict:
    if not isinstance(args.get("path"), str) or not args["path"].strip():
        raise ValueError('path must be a menu path like "Edit > Undo" (premiere_list_menu)')
    return {"path": args["path"], **_focus_arguments(args)}


def _set_transition_setting_arguments(args: dict, jobs) -> dict:
    if not (isinstance(args.get("track"), str) and re.fullmatch(r"[VA][1-9]\d*", args["track"])):
        raise ValueError('track must be a track id like "V1" or "A1"')
    if not isinstance(args.get("setting"), str) or not args["setting"].strip():
        raise ValueError("setting must be the row's label as Effect Controls shows it (e.g. \"Ease In\")")
    value = args.get("value")
    if type(value) in (int, float):
        value = float(value)
    elif not (type(value) is bool or isinstance(value, str) and value.strip()):
        raise ValueError("value must be a number, a dropdown option's name as Effect Controls lists it, or true/false for a checkbox")
    return {**_sequence(args), "track": args["track"], "at_ticks": _ticks(args.get("at_ticks"), "at_ticks"),
            "setting": args["setting"].strip(), "value": value}


def _set_speed_arguments(args: dict, jobs) -> dict:
    speed, reverse, ripple = args.get("speed"), args.get("reverse", False), args.get("ripple", False)
    if type(speed) not in (int, float) or not 0 < speed <= 10000:
        raise ValueError("speed must be a percent above 0 (100 = normal, 200 = twice as fast)")
    if not isinstance(reverse, bool) or not isinstance(ripple, bool):
        raise ValueError("reverse and ripple must be true or false")
    return {**_sequence(args), "clips": _clip_ids(args.get("clips")), "speed": speed, "reverse": reverse, "ripple": ripple}


def _one_line(value, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 200 or "\n" in value:
        raise ValueError(f"{name} must be a one-line name")
    return value


def _compile_sequence_arguments(args: dict, jobs) -> dict:
    seed = _one_line(args.get("seed_sequence"), "seed_sequence")
    name = _one_line(args.get("name"), "name")
    if name == seed:
        raise ValueError("name must differ from seed_sequence")
    items = args.get("items")
    if not isinstance(items, list) or not all(isinstance(it, dict) for it in items):
        raise ValueError("items must be a list of item objects")
    save = args.get("save", False)
    open_seq = args.get("open", False)
    if not isinstance(save, bool) or not isinstance(open_seq, bool):
        raise ValueError("save and open must be true or false")
    out = {"seed_sequence": seed, "name": name, "items": items, "save": save, "open": open_seq}
    src = args.get("src")
    if src is not None:
        if not (isinstance(src, str) and Path(src).is_absolute() and src.lower().endswith(".prproj") and Path(src).is_file()):
            raise ValueError("src must be an existing .prproj, absolute path")
        out["src"] = src
    return out


async def _compile_sequence(premiere: Premiere, args: dict) -> dict:
    if args.get("src"):
        src_path = args["src"]
    elif args["save"]:
        src_path = (await premiere("save_project", {}))["path"].removeprefix("\\\\?\\")
    else:
        proj = await premiere("list_project", {"depth": 1})
        src_path = (proj.get("path") or "").removeprefix("\\\\?\\")
        if not src_path or not Path(src_path).is_file():
            raise RuntimeError("open project is not saved on disk; save it or pass save=True")

    spec = {"seed_sequence": args["seed_sequence"], "name": args["name"], "items": args["items"]}
    with tempfile.TemporaryDirectory(prefix="cutdeck-compile-") as tmpdir:
        dst_path = Path(tmpdir) / f"{uuid.uuid4().hex}.prproj"
        compiled = prproj_compile.compile_sequence(src_path, dst_path, spec, verify=True)
        imported = await premiere("import_sequences", {"path": str(dst_path), "sequence_ids": [compiled["sequence_id"]]})

    if args["open"]:
        await premiere("open_sequence", {"sequence": compiled["name"]})

    return {
        **compiled,
        "src": str(src_path),
        "imported": imported,
        "opened": args["open"],
        "note": "Compiled offline and imported in one Project.importSequences call (one Edit > Undo removes it).",
    }


def _create_multicam_arguments(args: dict, jobs) -> dict:
    media = args.get("media")
    if not isinstance(media, list) or not 2 <= len(media) <= 16 or not all(
            isinstance(p, str) and Path(p).is_absolute() and Path(p).is_file() for p in media):
        raise ValueError("media must be 2 to 16 existing camera files, absolute paths")
    if len({p.lower() for p in media}) != len(media):
        raise ValueError("media lists a file twice")
    out = {"media": media, "name": _one_line(args.get("name"), "name")}
    if args.get("edit_sequence") is not None:
        out["edit_sequence"] = _one_line(args["edit_sequence"], "edit_sequence")
    return out


def _multicam_cut_arguments(args: dict, jobs) -> dict:
    track, cuts = args.get("track", "V1"), args.get("cuts")
    if not isinstance(track, str) or not re.fullmatch(r"V[1-9]\d?", track):
        raise ValueError('track must be a video track like "V1"')
    if not isinstance(cuts, list) or not 1 <= len(cuts) <= 500:
        raise ValueError("cuts must be 1 to 500 {at_ticks, camera}")
    out = []
    for cut in cuts:
        camera = cut.get("camera") if isinstance(cut, dict) else None
        if type(camera) is not int or not 1 <= camera <= 16:
            raise ValueError("each cut needs camera, a number from 1 (as Clip > Multi-Camera numbers them)")
        out.append({"at_ticks": _ticks(cut.get("at_ticks"), "at_ticks"), "camera": camera})
    if len({c["at_ticks"] for c in out}) != len(out):
        raise ValueError("two cuts at the same time")
    return {"sequence": _one_line(args.get("sequence"), "sequence"), "track": track, "cuts": out}


def _paste_attributes_arguments(args: dict, jobs) -> dict:
    source = _clip_ids([args.get("source")], "source")[0]
    clips = [c for c in _clip_ids(args.get("clips")) if c != source]
    if not clips:
        raise ValueError("clips must name at least one clip other than source")
    return {**_sequence(args), "source": source, "clips": clips}


def _srt_subtitles_arguments(args: dict, jobs) -> dict:
    seq, srt = args.get("sequence"), args.get("srt")
    if not isinstance(seq, str) or not seq.strip():
        raise ValueError("sequence must be a sequence name (premiere_list_project)")
    if not isinstance(srt, str) or not srt.lower().endswith(".srt") or not Path(srt).is_absolute() or not Path(srt).is_file():
        raise ValueError("srt must be an existing .srt file, absolute path")
    track, style, position = args.get("track"), args.get("style", 1), args.get("position")
    if track is not None and (type(track) is not int or track < 1):
        raise ValueError("track must be a 1-based video track number (5 = V5)")
    if type(style) is not int or style < 0:
        raise ValueError("style must be the saved Style's place in the dialog list (1 = first, 0 = none)")
    if position is not None and not (isinstance(position, list) and len(position) == 2
                                     and all(type(v) in (int, float) and -1 <= v <= 2 for v in position)):
        raise ValueError("position must be [x, y], Motion Position as fractions of the frame")
    scale = args.get("scale")
    if scale is not None and not (type(scale) in (int, float) and 0 < scale <= 1000):
        raise ValueError("scale must be the Motion Scale in percent (100 = as styled)")
    upgrade = args.get("upgrade", True)
    if type(upgrade) is not bool:
        raise ValueError("upgrade must be true (Graphics) or false (keep captions)")
    return {"sequence": seq, "srt": srt, "track": track, "style": style, "position": position, "scale": scale,
            "upgrade": upgrade}


def _edit_text_arguments(args: dict, jobs) -> dict:
    clip, text = args.get("clip"), args.get("text")
    if not isinstance(clip, str) or not _CLIP_ID.fullmatch(clip) or not clip.startswith("V"):
        raise ValueError("clip must be a video clip id like V2@0 (from premiere_read_timeline)")
    if not isinstance(text, str) or not text or "\n" in text or "\r" in text:
        raise ValueError("text must be one line of text (new lines are not supported yet)")
    at = args.get("at_ticks")
    return {**_sequence(args), "clip": clip, "text": text, **({"at_ticks": _ticks(at, "at_ticks")} if at is not None else {})}


async def _list_key_commands(args: dict, premiere: Premiere) -> dict:
    found = await asyncio.to_thread(keys.list_commands, args["query"])
    return {"shortcuts_file": str(keys.active_kys()), "count": len(found), "commands": found[:300]}


async def _list_menu(args: dict, premiere: Premiere) -> dict:
    found = await asyncio.to_thread(menu.list_items, args["query"])
    return {"count": len(found), "items": found[:400]}


def _timeline_transcript_arguments(args: dict, jobs) -> dict:
    result = _sequence(args)
    track = args.get("track")
    if track is not None:
        if not isinstance(track, str) or not re.fullmatch(r"A\d+", track):
            raise ValueError('track must be an audio track id like "A1"')
        result["track"] = track
    query = args.get("query")
    if query is not None:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be the words to find")
        result["query"] = query
    for key in ("from_ticks", "to_ticks"):
        if args.get(key) is not None:
            result[key] = int(_ticks(args[key], key))
    offset, limit = args.get("offset", 0), args.get("limit", 200)
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("offset must be 0 or more and limit 1 to 1000")
    return {**result, "offset": offset, "limit": limit}


_TRANSCRIPTS_DIR = Path(__file__).resolve().parent.parent / "output" / "timeline_transcripts"


# A transcript is built from audio tracks only, so the commands that build one read no video
# track (speed loop round 3: a 7,859-clip sequence's transcript 1.70 s -> 1.10 s).
def _audio_read(sequence: str | None) -> dict:
    return {"kind": "audio", **({"sequence": sequence} if sequence is not None else {})}


async def _timeline_transcript(args: dict, premiere: Premiere) -> dict:
    read = _audio_read(args.get("sequence"))
    if "track" in args:
        # The lower audio tracks too: a later stream of a file is told by its copy below.
        read["tracks"] = [f"A{i}" for i in range(1, int(args["track"][1:]) + 1)]
    timeline = await premiere("read_timeline", read)
    options = {k: args[k] for k in ("track", "query", "from_ticks", "to_ticks", "offset", "limit") if k in args}
    result = await asyncio.to_thread(timeline_transcript.build, timeline, out_dir=_TRANSCRIPTS_DIR, **options)
    # A long rough cut has hundreds; the reply carries counts and the first ones (full_path has all).
    cuts = result["cuts_in_sound"]
    result["cuts_in_sound_count"] = {"sound": sum(e.get("severity") != "tail" for e in cuts),
                                     "tail": sum(e.get("severity") == "tail" for e in cuts)}
    if len(cuts) > _MAX_CUTS_LISTED:
        result["cuts_in_sound"] = sorted(cuts, key=lambda e: e.get("severity") == "tail")[:_MAX_CUTS_LISTED]
    return result


_MAX_CUTS_LISTED = 100


def _cut_words_arguments(args: dict, jobs) -> dict:
    result = _timeline_transcript_arguments({k: args[k] for k in ("sequence", "track") if k in args}, jobs)
    name = args.get("result_name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("result_name must name the new sequence")
    removes = args.get("remove")
    if not isinstance(removes, list) or not 0 < len(removes) <= 200:
        raise ValueError("remove must be a list of 1 to 200 removals")
    checked = []
    for r in removes:
        if isinstance(r, dict) and isinstance(r.get("text"), str) and r["text"].strip():
            n = r.get("occurrence")
            if n is not None and (type(n) is not int or n < 1):
                raise ValueError("occurrence must be 1 or more")
            checked.append({"text": r["text"], **({"occurrence": n} if n else {})})
        elif isinstance(r, dict) and r.get("from_ticks") is not None and r.get("to_ticks") is not None:
            lo, hi = int(_ticks(r["from_ticks"], "from_ticks")), int(_ticks(r["to_ticks"], "to_ticks"))
            if hi <= lo:
                raise ValueError("to_ticks must be after from_ticks")
            checked.append({"from_ticks": lo, "to_ticks": hi})
        else:
            raise ValueError('each removal is {"text", "occurrence"?} or {"from_ticks", "to_ticks"}')
    keep_ms = args.get("keep_ms", word_cut.KEEP_MS)
    if type(keep_ms) is not int or not 0 <= keep_ms <= 2000:
        raise ValueError("keep_ms must be 0 to 2000")
    return {**result, "result_name": name, "remove": checked, "keep_ms": keep_ms}


def _join_text(words, at: int, n: int = 6) -> str:
    before = [w.text for w in words if w.end <= at][-n:]
    after = [w.text for w in words if w.start >= at][:n]
    return f"{timeline_transcript.join_words(before)} | {timeline_transcript.join_words(after)}"


async def _cut_words(args: dict, premiere: Premiere) -> dict:
    source = await premiere("read_timeline", _audio_read(args.get("sequence")))
    if source["name"] == args["result_name"]:
        raise ValueError("result_name must differ from the source sequence (it is never edited)")
    build = lambda tl, track: timeline_transcript.build(  # noqa: E731
        tl, track=track, limit=1, out_dir=_TRANSCRIPTS_DIR, keep_words=True)
    before = await asyncio.to_thread(build, source, args.get("track"))
    if before["missing"]:
        raise ValueError(f"transcribe these sources first: {[m['media'] for m in before['missing']]}")
    tpf = int(source["ticks_per_frame"])
    planned = word_cut.plan(before["word_objects"], args["remove"], tpf, int(source["end_ticks"]), args["keep_ms"],
                            level_at=before["level_at"])
    copy = await premiere("cut_copy", {"sequence_name": source["name"], "result_name": args["result_name"],
                                       "cuts": {"ticks_per_frame": str(tpf), "cuts_frames": planned["cuts_frames"]}})
    result_tl = await premiere("read_timeline", _audio_read(args["result_name"]))
    after = await asyncio.to_thread(build, result_tl, before["track"])
    removed, joins = 0, []
    for a, b in planned["cuts_frames"]:
        joins.append({"tc": timeline_transcript.timecode((a - removed) * tpf, tpf),
                      "reads": _join_text(after["word_objects"], (a - removed) * tpf)})
        removed += b - a
    checks = [{"text": r["text"], "said_before": word_cut.count(before["word_objects"], r["text"]),
               "said_after": word_cut.count(after["word_objects"], r["text"])}
              for r in {r["text"]: r for r in args["remove"] if "text" in r}.values()]
    old_edges = {(e["edge_src_s"], e["word"]) for e in before["cuts_in_sound"]}
    return {"sequence": args["result_name"], "cut_copy": copy, "cuts_frames": planned["cuts_frames"],
            "removals": planned["removals"], "joins": joins, "checks": checks,
            "new_cuts_in_sound": [e for e in after["cuts_in_sound"]
                                   if (e["edge_src_s"], e["word"]) not in old_edges], **_warnings(before)}


def _clean_speech_arguments(args: dict, jobs) -> dict:
    result = _timeline_transcript_arguments({k: args[k] for k in ("sequence", "track") if k in args}, jobs)
    apply = args.get("apply", True)
    if not isinstance(apply, bool):
        raise ValueError("apply must be true (make the cleaned copy) or false (only list what it would do)")
    name = args.get("result_name")
    if apply and (not isinstance(name, str) or not name.strip()):
        raise ValueError("result_name must name the new sequence")
    kinds = args.get("kinds", list(speech_clean.KINDS))
    if not isinstance(kinds, list) or not kinds or any(k not in speech_clean.KINDS for k in kinds):
        raise ValueError(f"kinds must be a list of: {', '.join(speech_clean.KINDS)}")
    keep_ms = args.get("keep_ms", word_cut.KEEP_MS)
    if type(keep_ms) is not int or not 0 <= keep_ms <= 2000:
        raise ValueError("keep_ms must be 0 to 2000")
    cut_restarts = args.get("cut_restarts", False)
    if not isinstance(cut_restarts, bool):
        raise ValueError("cut_restarts must be true or false")
    return {**result, "apply": apply, "kinds": kinds, "keep_ms": keep_ms, "cut_restarts": cut_restarts,
            **({"result_name": name} if apply else {})}


def _retake_markers() -> tuple[str, ...]:
    import yaml
    config = yaml.safe_load((Path(__file__).resolve().parent.parent / "transcribe/config.yaml").read_text(encoding="utf-8"))
    return tuple((config.get("cut") or {}).get("retake_markers") or ())


def _context(words, segs: list, at: int) -> str:
    """The line before, the finding's line (in [brackets]) and the line after."""
    k = next(n for n, (a, b) in enumerate(segs) if a <= at <= b)
    show = lambda n: timeline_transcript.join_words(w.text for w in words[segs[n][0]:segs[n][1] + 1])  # noqa: E731
    return " / ".join(f"[{show(n)}]" if n == k else show(n) for n in range(max(k - 1, 0), min(k + 2, len(segs))))


async def _clean_speech(args: dict, premiere: Premiere) -> dict:
    source = await premiere("read_timeline", _audio_read(args.get("sequence")))
    if args.get("result_name") == source["name"]:
        raise ValueError("result_name must differ from the source sequence (it is never edited)")
    build = lambda tl, track: timeline_transcript.build(  # noqa: E731
        tl, track=track, limit=1, out_dir=_TRANSCRIPTS_DIR, keep_words=True)
    before = await asyncio.to_thread(build, source, args.get("track"))
    if before["missing"]:
        raise ValueError(f"transcribe these sources first: {[m['media'] for m in before['missing']]}")
    words, tpf = before["word_objects"], int(source["ticks_per_frame"])
    found = speech_clean.find(words, _retake_markers(), tuple(args["kinds"]), args["cut_restarts"])
    planned = await asyncio.to_thread(speech_clean.plan, words, found, tpf, int(source["end_ticks"]),
                                      args["keep_ms"], before["level_at"])
    segs = speech_clean.segments(words)
    show = lambda f, at: {"kind": f["kind"], "text": f["text"], "why": f["why"], **at,  # noqa: E731
                          "context": _context(words, segs, f["word_range"][0])}
    counts = {kind: sum(f["kind"] == kind for f in planned["cut"]) for kind in speech_clean.KINDS}
    report = {"cut_count": counts, "marked_count": len(planned["marked"]), "skipped_count": len(planned["skipped"]),
              "marked": [show(f, {"at_s": f["at_s"]}) for f in planned["marked"]][:_MAX_CUTS_LISTED],
              "skipped": [show(f, {"at_s": f["at_s"]}) for f in planned["skipped"]][:_MAX_CUTS_LISTED]}
    if not args["apply"]:
        return {"sequence": source["name"], **report,
                "cut": [show(f, {"removed_s": f["removed_s"]}) for f in planned["cut"]][:_MAX_CUTS_LISTED],
                **_warnings(before)}
    if not planned["cuts_frames"] and not planned["marked"]:
        raise ValueError("nothing to clean on this timeline")
    copy = await premiere("cut_copy", {"sequence_name": source["name"], "result_name": args["result_name"],
                                       "cuts": {"ticks_per_frame": str(tpf), "cuts_frames": planned["cuts_frames"]}})
    await premiere("open_sequence", {"sequence": args["result_name"]})
    marks = speech_clean.markers(planned["marked"], planned["cuts_frames"], tpf)
    if marks:
        await premiere("add_markers", {"markers": marks})
    after = await asyncio.to_thread(build, await premiere("read_timeline", _audio_read(args["result_name"])),
                                    before["track"])
    old_edges = {(e["edge_src_s"], e["word"]) for e in before["cuts_in_sound"]}
    return {"sequence": args["result_name"], "cut_copy": copy, "cuts_frames": planned["cuts_frames"], **report,
            "markers_added": len(marks),
            "new_cuts_in_sound": [e for e in after["cuts_in_sound"] if (e["edge_src_s"], e["word"]) not in old_edges],
            **_warnings(before)}


def _warnings(built: dict) -> dict:
    """The transcript's warnings (a transcript in another language, a later audio stream), for
    the tools that act on it, so an agent sees them before trusting the words."""
    return {"warnings": built["warnings"]} if built.get("warnings") else {}


def _plan_pieces_arguments(args: dict, jobs) -> dict:
    checked = _cut_words_arguments({**{k: args[k] for k in ("sequence", "track") if k in args},
                                    "result_name": "-", "remove": args.get("keep"), "keep_ms": 0}, jobs)
    pad_ms, wordless_ms = args.get("pad_ms", word_cut.PAD_MS), args.get("wordless_ms", word_cut.WORDLESS_MS)
    pad_in_ms = args.get("pad_in_ms", word_cut.PAD_IN_MS)
    for name, value in (("pad_ms", pad_ms), ("pad_in_ms", pad_in_ms)):
        if type(value) is not int or not 0 <= value <= 2000:
            raise ValueError(f"{name} must be 0 to 2000")
    if type(wordless_ms) is not int or not 0 <= wordless_ms <= 2000:
        raise ValueError("wordless_ms must be 0 to 2000")
    return {**{k: checked[k] for k in ("sequence", "track") if k in checked}, "keep": checked["remove"],
            "pad_ms": pad_ms, "pad_in_ms": pad_in_ms, "wordless_ms": wordless_ms}


async def _plan_pieces(args: dict, premiere: Premiere) -> dict:
    source = await premiere("read_timeline", _audio_read(args.get("sequence")))
    built = await asyncio.to_thread(lambda: timeline_transcript.build(
        source, track=args.get("track"), limit=1, out_dir=_TRANSCRIPTS_DIR, keep_words=True))
    if built["missing"]:
        raise ValueError(f"transcribe these sources first: {[m['media'] for m in built['missing']]}")
    tpf = int(source["ticks_per_frame"])
    pieces = word_cut.plan_pieces(built["word_objects"], args["keep"], tpf, built["source_words"],
                                  built["source_level"], args["pad_ms"], args["wordless_ms"], args["pad_in_ms"])
    at, items = 0, []
    for n, p in enumerate(pieces):
        items.append({"id": f"piece{n + 1}", "media": p["media"], "in_ticks": p["in_ticks"],
                      "out_ticks": p["out_ticks"], "at_ticks": str(at), "v": 0, "a": 0})
        at += int(p["out_ticks"]) - int(p["in_ticks"])
    return {"sequence": source["name"], "pieces": pieces, "items": items,
            "duration_s": round(at / PPRO_TICKS_PER_SECOND, 3), **_warnings(built)}


def _keep_words_arguments(args: dict, jobs) -> dict:
    checked = _plan_pieces_arguments(args, jobs)
    name = args.get("result_name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("result_name must name the new sequence")
    return {**checked, "result_name": name}


async def _keep_words(args: dict, premiere: Premiere) -> dict:
    source = await premiere("read_timeline", _audio_read(args.get("sequence")))
    if source["name"] == args["result_name"]:
        raise ValueError("result_name must differ from the source sequence (it is never edited)")
    build = lambda tl, track: timeline_transcript.build(  # noqa: E731
        tl, track=track, limit=200, out_dir=_TRANSCRIPTS_DIR, keep_words=True)
    before = await asyncio.to_thread(build, source, args.get("track"))
    if before["missing"]:
        raise ValueError(f"transcribe these sources first: {[m['media'] for m in before['missing']]}")
    tpf = int(source["ticks_per_frame"])
    planned = word_cut.keep_ranges(before["word_objects"], args["keep"], tpf, before["clip_objects"],
                                   before["source_words"], before["source_level"], args["pad_ms"],
                                   int(source["end_ticks"]), args["wordless_ms"], args["pad_in_ms"])
    if not planned["cuts_frames"]:
        raise ValueError("the phrases cover the whole sequence; nothing to cut")
    copy = await premiere("cut_copy", {"sequence_name": source["name"], "result_name": args["result_name"],
                                       "cuts": {"ticks_per_frame": str(tpf), "cuts_frames": planned["cuts_frames"]}})
    after = await asyncio.to_thread(build, await premiere("read_timeline", _audio_read(args["result_name"])),
                                    before["track"])
    cuts = after["cuts_in_sound"]
    return {"sequence": args["result_name"], "cut_copy": copy, "kept": planned["kept"],
            "lines": [ln["text"] for ln in after["lines"]][:200],
            "cuts_in_sound": cuts[:_MAX_CUTS_LISTED],
            "cuts_in_sound_count": {"sound": sum(e.get("severity") != "tail" for e in cuts),
                                    "tail": sum(e.get("severity") == "tail" for e in cuts)},
            **_warnings(before)}


HELPER_COMMANDS: dict[str, Command] = {
    "timeline_transcript": Command(
        300, _timeline_transcript_arguments, "read",
        """
        What the sequence says, where, without transcribing it again: each source file's transcript
        (made once by transcribe(media_path), reused from the store) mapped through the clips of one
        audio track (track "A1", a string; default the first un-muted one with clips) onto the
        timeline in exact Premiere ticks (tick strings, 254016000000 per second). Returns lines (tc, start_s/end_s, start_ticks/end_ticks, text, clip id, src_s), and
        `cuts_in_sound`: every clip In/Out of that track with audible sound at the cut ({clip, side
        in|out, tc, at_ticks, word or null, cut_ms, nearest_quiet_ms, severity "sound" (a bad cut)
        or "tail" (the faint end of a fade, usually fine)}). This transcript plus that sound check is
        how the system "listens" to a result; nothing plays audio. `untranscribed`: speech
        the engine left without words (read it as talk, not a pause). from_ticks/to_ticks narrow
        lines, cuts_in_sound and untranscribed alike. `query` finds
        a phrase (matches, also across a cut; spaces and punctuation ignored; numbers as the engine
        wrote them, e.g. "20" not "ยี่สิบ"). `missing` lists source files never transcribed: run
        transcribe on each, poll get_job, then call this again. Works the same on a copy or re-cut
        of the timeline. Page with offset/limit; full_path holds every line and word. `warnings`, when present, are the transcript's (the file also has a transcript in the other
        language, with the transcribe call that switches; a later audio stream): read them first.
        Needs the CutDeck panel open.
        """,
        (("sequence", str | None, None), ("track", str | None, None), ("query", str | None, None),
         ("from_ticks", str | None, None), ("to_ticks", str | None, None), ("offset", int, 0),
         ("limit", int, 200)),
        run=_timeline_transcript),
    "cut_words": Command(
        1800, _cut_words_arguments, "write",
        """
        Remove words from a COPY of a sequence (default the active one; never edited), each cut
        placed in the pauses around the words, from the timeline transcript
        (premiere_timeline_transcript). remove: [{"text": "...", "occurrence": n}] (a phrase as
        said; occurrence when it is said more than once) or [{"from_ticks", "to_ticks"}]. A
        join keeps keep_ms of pause (default 250, never more than was there). Makes result_name
        with cut_copy, then reads it back: `checks` (how often each phrase is said before and
        after), `joins` (the words either side of each join), and `new_cuts_in_sound` (any new cut
        with audible sound at it; empty is the goal). Each cut sits on the quiet frame in the
        pause nearest its target; `no_quiet` on a removal gives, per side with no quiet frame (words touching), the dB over the sound threshold at the word boundary it was cut on. `warnings`, when present, are the transcript's (the file also has a transcript in the other
        language, with the transcribe call that switches; a later audio stream): read them first.
        Needs the CutDeck panel open and the sources transcribed.
        """,
        (("result_name", str), ("remove", list[dict]), ("sequence", str | None, None),
         ("track", str | None, None), ("keep_ms", int, 250)),
        run=_cut_words),
    "clean_speech": Command(
        1800, _clean_speech_arguments, "write",
        """
        Clean the speech of a sequence (default the active one; never edited) on a COPY: cut
        hesitation fillers (เอ่อ, อืม, อ่า...) and a line said twice in a row, each cut in the pause
        around it. What needs an editor's call is not cut but marked on the copy (markers named
        "CHECK <kind>"): a restart (a short line, then the same words said again in full; cut too
        with cut_restarts true), a short word said twice (stutter or on purpose?), a near restart
        (which take makes the whole sentence?), a retake phrase, and any cut with no quiet frame to
        land on. Words said three
        times or more, and Thai doubling (ช้าช้า), are left alone. apply false makes nothing and
        lists every cut and marker with its context (the line before and after), so an agent can
        judge the marked ones and remove them with premiere_cut_words. kinds narrows it to some of
        filler, repeat, restart, near_restart, retake. Returns counts, the marked and skipped
        findings, and `new_cuts_in_sound` read back from the copy (empty is the goal). The copy
        becomes the open sequence. Needs the CutDeck panel open and the sources transcribed.
        """,
        (("result_name", str | None, None), ("apply", bool, True), ("kinds", list[str] | None, None),
         ("cut_restarts", bool, False), ("sequence", str | None, None), ("track", str | None, None),
         ("keep_ms", int, 250)),
        run=_clean_speech),
    "plan_pieces": Command(
        300, _plan_pieces_arguments, "read",
        """
        Plan a Short (or any re-ordered cut) by its words: `keep` lists phrases in the order they
        should play ([{"text", "occurrence"?}] or [{"from_ticks", "to_ticks"}] on this sequence,
        default the active one, e.g. a rough cut). Each piece's edges are placed in the SOURCE
        file's own pauses around its words, so they are clean even where the rough cut removed the
        pause (pad_in_ms of pause before the first word, pad_ms after the last, then the nearest
        quiet frame; with no pause, the word boundary;
        wordless_ms > 0 also takes along wordless sound touching the words, e.g. a laugh;
        `no_quiet` says so). Returns `items` ready for
        premiere_build_sequence (source media, in/out ticks, at_ticks back to back on V1/A1; set
        v/a and add layers as needed) and `pieces` with each one's text and source. Edits
        nothing. Read the built Short back with premiere_timeline_transcript. `warnings`, when present, are the transcript's (the file also has a transcript in the other
        language, with the transcribe call that switches; a later audio stream): read them first.
        """,
        (("keep", list[dict]), ("sequence", str | None, None), ("track", str | None, None), ("pad_ms", int, 60),
         ("pad_in_ms", int, 30), ("wordless_ms", int, 0)),
        run=_plan_pieces),
    "paste_from": _PIECES["paste_from"],
    "paste_pieces": _PIECES["paste_pieces"],
    "arrange": _PIECES["arrange"],
    "keep_words": Command(
        1800, _keep_words_arguments, "write",
        """
        Keep only these phrases of a sequence, in its own order, on a COPY that keeps every track
        and layer (cut_copy; the source is never edited): the way to cut a Short from a synced rough
        cut. keep: [{"text", "occurrence"?}] or [{"from_ticks", "to_ticks"}] (tick strings).
        occurrence is 1-based over the whole sequence, needed only when the phrase is said more than
        once (the error lists where). track "A1" (a string) is the voice track whose words and
        sound decide the cuts; every other track is cut at the same frames. Each kept span starts
        and ends in the source file's pauses around its words (as premiere_plan_pieces), never past
        the clip that holds the edge word. Reads the copy back: `lines` and `cuts_in_sound` (the goal
        is no "sound" entry). The copy becomes the open sequence. Reorder afterwards with
        premiere_build_sequence (into: true on the copy, items [], steps; its description has the
        swap recipe), then read the result back with premiere_timeline_transcript. `warnings`, when present, are the transcript's (the file also has a transcript in the other
        language, with the transcribe call that switches; a later audio stream): read them first.
        """,
        (("result_name", str), ("keep", list[dict]), ("sequence", str | None, None), ("track", str | None, None),
         ("pad_ms", int, 60), ("pad_in_ms", int, 30), ("wordless_ms", int, 0)),
        run=_keep_words),
    "screenshot": Command(
        30, _no_arguments, "read",
        """
        Capture Premiere's whole main window (panels, timeline, Effect Controls, Program
        Monitor as drawn) to a PNG and return its path; open it to look. Needs the CutDeck
        helper running, not the panel; Premiere must not be minimised.
        """,
        (),
        run=lambda args, premiere: asyncio.to_thread(screenshot.capture), routes=("pixels",)),
    "list_key_commands": Command(
        30, _query_arguments, "read",
        """
        Premiere commands that have a keyboard shortcut in the user's active shortcut file, filtered
        by `query` (e.g. "razor", "ripple", "link", "undo", "target"). `pressable` false: blocked
        (quit, close, open, export, save-as) or bound only to keys CutDeck cannot press.
        """,
        (("query", str, ""),),
        cli_target=("query", lambda target: {"query": target}),
        run=_list_key_commands, routes=("keys",)),
    "key_command": Command(
        60, _key_command_arguments, "destructive",
        """
        Run a Premiere command by pressing its keyboard shortcut, e.g. cmd.sequence.razorateditline.all
        (Add Edit to All Tracks at the playhead), cmd.edit.rippledelete, cmd.clip.linkaudioandvideo.
        Names come from premiere_list_key_commands. For anything with a menu item, use
        premiere_menu_command instead: Undo/Redo sent as keys did nothing (live 2026-11-21). Premiere comes to
        the front and `focus` gets keyboard focus (timeline, program, source, project,
        effect_controls, or null). With focus timeline it opens `sequence` (default: the active one)
        and checks it is still active before pressing. Commands act on the playhead, selection and
        targeted tracks as a person's key press would: set them first (premiere_set_playhead,
        premiere_select_clips). A key press is not proof: read the result back. Takes over the
        keyboard for about a second.
        """,
        (("command", str), ("focus", str | None, "timeline"), ("sequence", str | None, None)),
        cli_target=("command", lambda target: {"command": target}),
        run=lambda args, premiere: keys.run_command(premiere, args["command"], args["focus"], args["sequence"]),
        routes=("keys", "menu", "uxp")),
    "list_menu": Command(
        30, _query_arguments, "read",
        """
        Every item of Premiere's menu bar (File, Edit, Clip, Sequence, Markers, Graphics and
        Titles, View, Window, Help) whose path contains `query`, with its shortcut and an enabled
        hint (can be stale). `runnable` false: opens a dialog ("...") or is quit/close/open/import/
        export/save-as/help.
        """,
        (("query", str, ""),),
        cli_target=("query", lambda target: {"query": target}),
        run=_list_menu, routes=("menu",)),
    "set_speed": Command(
        90, _set_speed_arguments, "destructive",
        """
        Change clips' speed as Clip > Speed/Duration... does, by filling that dialog (Premiere UI
        route; the user approved driving dialogs). speed is a percent (100 normal, 50 half speed,
        200 double), reverse plays backwards, ripple shifts later clips (else a slower clip stops
        at the next one). Selects `clips` first (give V and A of a linked clip). Returns the
        clips after; their ids change when their length does. One Edit > Undo reverts it. Takes
        over the keyboard for a few seconds.
        """,
        (("clips", list[str]), ("speed", float), ("reverse", bool, False), ("ripple", bool, False), ("sequence", str | None, None)),
        run=lambda args, premiere: premiere_ui.set_speed(premiere, args), routes=("premiere_ui", "menu", "uxp")),
    "set_transition_setting": Command(
        90, _set_transition_setting_arguments, "destructive",
        """
        Set one of a transition's own settings in Effect Controls, in place, as a person does
        (Premiere UI route), e.g. on a Cross Dissolve "Ease In" 50, "Type" by an option name or
        "Invert Focus" true: selects the transition on `track` that covers `at_ticks` (sequence
        time; the saved .prproj has transition times), then types a number or a timecode
        ("Duration" "00:00:00:20"), picks a dropdown option by its name ("Alignment" "Start at
        Cut"), or ticks/unticks a checkbox, and reads the row back. Audio transitions too (a
        Constant Power's "Fade Shape", "Fade Value"). The row must be
        visible in Effect Controls. One Edit > Undo reverts it. Takes over the mouse and keyboard
        for a few seconds.
        """,
        (("track", str), ("at_ticks", str), ("setting", str), ("value", float | bool | str), ("sequence", str | None, None)),
        run=lambda args, premiere: premiere_ui.set_transition_setting(premiere, args), routes=("premiere_ui", "uxp")),
    "create_multicam": Command(
        240, _create_multicam_arguments, "write",
        """
        Make a multicam source sequence `name` from 2 to 16 camera files (absolute paths), synced
        by their audio, with Premiere's own Clip > Create Multi-Camera Source Sequence... dialog
        (Premiere UI route: the files are imported, which selects them in the Project panel, and
        the dialog is filled; takes the keyboard briefly). With `edit_sequence`, also makes a
        sequence of that name holding the multicam clip, ready for premiere_multicam_cut. Saves
        the project and returns each camera's track and synced start, read from the save.
        """,
        (("media", list[str]), ("name", str), ("edit_sequence", str | None, None)),
        run=lambda args, premiere: multicam.create_multicam(premiere, args), routes=("premiere_ui", "keys", "menu", "uxp")),
    "multicam_cut": Command(
        300, _multicam_cut_arguments, "destructive",
        """
        Cut a multicam clip between angles on `sequence`: each cut {at_ticks, camera} makes the
        video on `track` (default V1) show camera N (numbered as Clip > Multi-Camera lists them)
        from at_ticks on; a cut at the clip's start sets its first angle. Uses Sequence > Add Edit
        to All Tracks, so it refuses a cut that would cross any clip other than the multicam one.
        Saves the project and returns every segment's camera, read from the save.
        """,
        (("sequence", str), ("cuts", list[dict]), ("track", str, "V1")),
        run=lambda args, premiere: multicam.multicam_cut(premiere, args), routes=("menu", "uxp")),
    "paste_attributes": Command(
        300, _paste_attributes_arguments, "destructive",
        """
        Give `clips` the effects of `source`, as Edit > Copy then Edit > Paste Attributes... do
        (Premiere UI route): Motion (crop included), Opacity (blend mode included) and every
        effect, with their values. One Premiere action however many clips, so prefer it to
        set_param on each clip (hundreds of set_param calls in a row crashed Premiere). Paste onto
        clips without those effects: a clip that already has one gets a second copy. Refused,
        with nothing pasted, if the dialog has Motion, Opacity or Effects unticked. Reads every
        clip back: `differ` lists clips whose effects do not equal the source's. One Edit > Undo
        reverts it. Takes over the keyboard briefly.
        """,
        (("source", str), ("clips", list[str]), ("sequence", str | None, None)),
        run=lambda args, premiere: premiere_ui.paste_attributes(premiere, args),
        routes=("premiere_ui", "menu", "uxp")),
    "edit_text": Command(
        120, _edit_text_arguments, "destructive",
        """
        Replace the text of a Premiere-made text Graphic already on the timeline (one text layer,
        one or more lines; any language, Thai included), the way a person does: it finds the text
        in the Program Monitor, double-clicks it, selects all and types. The Program Monitor must
        be open with the sequence in view. at_ticks: a time where the text shows (default: the
        clip's middle). Refuses a Graphic with several text layers, and an After Effects template
        (use premiere_place_text). The new text takes the first character's style. It picks the
        Selection tool and moves the playhead and selection. Briefly disables and re-enables the
        clip to find the text, and any clips on higher video tracks showing then (titles,
        full-frame stills take the click; listed in covering_clips), and checks the rendered frame
        changed. One Edit > Undo reverts the text when nothing covered it (see the reply's note).
        Takes the mouse and keyboard for a few seconds.
        """,
        (("clip", str), ("text", str), ("at_ticks", str | None, None), ("sequence", str | None, None)),
        run=lambda args, premiere: premiere_ui.edit_text(premiere, args), routes=("premiere_ui", "uxp")),
    "srt_subtitles": Command(
        300, _srt_subtitles_arguments, "destructive",
        """
        Turn an .srt (already timed) into styled, editable subtitle Graphics on `sequence`
        (Premiere UI route, live-proven 27.0). Cue times are sequence time from 00:00:00 (no
        offset), rounded to the nearest frame. The SRT is snapped and imported, dragged from the
        Project panel onto the timeline (Project panel in list view and the timeline must be
        visible), placed as captions with the `style`-th saved Style of the "New caption track"
        dialog (1 = first in its list, picked by place not name; make one once per project with
        Create Style from a styled subtitle; 0 = none), then Select All + Graphics and Titles >
        Upgrade Caption to Graphic. The Graphics are moved to `track` (1-based video track,
        empty over the subtitles' span; default: where Upgrade put them) and given Motion
        `position` [x, y] (fractions of the frame) and `scale` (percent). 1RaceClub Shorts:
        position [0.5, -0.0423], scale 112.5 (the user's subtitle size and place, rendered y
        819-913 on 1080x1920). Refuses a sequence that already has captions (a failed run can
        leave some: Select All + Upgrade Caption to Graphic turns them into Graphics to delete).
        Reads every Graphic back against the snapped cues (`off_cues`). Each run leaves an empty
        caption track, may leave an empty top video track, and clears the selection. Takes the
        mouse and keyboard for several seconds. Undo is several Edit > Undo steps (not tested).
        upgrade false: stop after the captions (one caption track in that style, e.g. to recolour
        per speaker); captions already on the sequence are left alone and the new ones go on a
        track of their own; track, position and scale are then unused.
        """,
        (("sequence", str), ("srt", str), ("track", int | None, None), ("style", int, 1),
         ("position", list[float] | None, None), ("scale", float | None, None), ("upgrade", bool, True)),
        run=lambda args, premiere: srt_subtitles.run(premiere, args), routes=("premiere_ui", "menu", "uxp")),
    "menu_command": Command(
        60, _menu_command_arguments, "destructive",
        """
        Run a Premiere menu item as a click would, by its path from premiere_list_menu, e.g.
        "Edit > Undo", "Edit > Redo", "Sequence > Add Edit to All Tracks", "Clip > Unlink",
        "Clip > Link", "Sequence > Lift", "Sequence > Extract" (Clip > Nest opens a dialog, so it is
        refused). Preferred over
        premiere_key_command: it presses no shortcut for the command itself. Timeline commands
        act on the focused panel, so with focus timeline (default) `sequence` (default: the active
        one) is opened, the timeline focused and checked, then the item runs. Edit > Undo/Redo need
        no focus (focus null). Commands use the playhead, selection and targeted tracks: set them
        first. A posted command is not proof: read the result back.
        """,
        (("path", str), ("focus", str | None, "timeline"), ("sequence", str | None, None)),
        cli_target=("menu path", lambda target: {"path": target}),
        run=lambda args, premiere: keys.run_focused(premiere, args["focus"], args["sequence"],
                                                    lambda: menu.invoke(args["path"])),
        routes=("menu", "keys", "uxp")),
    "hks_handover": _HKS["hks_handover"],
    "hks_status": _HKS["hks_status"],
    "dialog": _DIALOG["dialog"],
    "compile_sequence": Command(
        600, _compile_sequence_arguments, "write",
        """
        Compile a declarative sequence spec offline onto `seed_sequence` and import the result
        into the open Premiere project in one `import_sequences` call (one Edit > Undo removes it;
        never calls live build_sequence / UI steps). Each item: {media (or like {sequence?,
        track, clip}), in_ticks, out_ticks, at_ticks, v, a (0-based track index or null),
        name?, disabled?, motion?, effects?, level? (linear clip Volume Level on the audio half,
        copied from a clip of that media that already has one)}. Reads the saved project on disk (pass `save: true`
        to save first, or `src` for a separate donor template .prproj). `open: true` makes the
        imported sequence active.
        """,
        (("seed_sequence", str), ("name", str), ("items", list[dict]), ("src", str | None, None),
         ("save", bool, False), ("open", bool, False)),
        cli_target=("JSON file", lambda target: json.loads(Path(target).read_text(encoding="utf-8"))),
        run=lambda args, premiere: _compile_sequence(premiere, args),
        routes=("uxp",)),
}
COMMANDS.update(HELPER_COMMANDS)
PANEL_COMMANDS = [name for name, command in COMMANDS.items() if command.run is None]
