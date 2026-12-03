"""Multicam in Premiere, through routes proven live on 27.0.0 (2026-11-30, PREMIERE_FACTS "Multicam"):

- create_multicam: import the camera files (an import selects the new items in the Project panel,
  the only route found that sets that selection), check the selection, fill Premiere's own
  Clip > Create Multi-Camera Source Sequence... dialog with Audio sync (premiere_ui.multicam_dialog),
  name the result (finish_multicam) and optionally make an edit sequence from it. Read back from
  the save: each camera's track and where Premiere's audio sync placed it.
- multicam_cut: on an edit sequence holding a multicam clip, Sequence > Add Edit to All Tracks at
  each cut, then camera N on the video segment. Read back from the save: each segment's active camera
  (Clip/SelectedTrackIndex; UXP cannot read it). Camera N goes through the CutDeck Bridge
  (`cmd.multicam.choosenocut.camera<N>`, Premiere stays in the background) once that id has a live
  proof in cutdeck/native_registry.py (issue 324 B8), checked first against the save (the clip is
  multicam and its source has camera N); until then, and when the Bridge is not loaded, it posts
  Clip > Multi-Camera > [N], which takes the foreground.

`premiere(command, args)` runs any CutDeck command (cutdeck/driver_commands.py `Premiere`).
"""
from __future__ import annotations

import asyncio
import time

from cutdeck import keys, menu, native_bridge, native_registry, native_routes, premiere_ui, prproj_reader
from cutdeck.sequence_timing import PPRO_TICKS_PER_SECOND


def _norm(path: str) -> str:
    return str(path).replace("/", "\\").removeprefix("\\\\?\\").lower()


def _flat(items: list[dict]) -> list[dict]:
    out = []
    for it in items:
        out.append(it)
        out.extend(_flat(it.get("items", [])))
    return out


async def _saved_project(premiere) -> dict:
    return prproj_reader.read_project((await premiere("save_project", {}))["path"])


def _one(project: dict, name: str) -> dict:
    found = [s for s in project["sequences"] if s["name"] == name]
    if len(found) != 1:
        raise RuntimeError(f"the saved project holds {len(found)} sequences named {name!r}")
    return found[0]


async def _saved_sequence(premiere, name: str) -> dict:
    return _one(await _saved_project(premiere), name)


def _ticks(seconds: float) -> str:
    return str(round(seconds * PPRO_TICKS_PER_SECOND))


async def create_multicam(premiere, args: dict) -> dict:
    name, media = args["name"], args["media"]
    before = await premiere("list_project", {})
    taken = {it["name"] for it in _flat(before["items"])} | {s["name"] for s in before["sequences"]}
    for wanted in filter(None, (name, args.get("edit_sequence"))):
        if wanted in taken:
            raise ValueError(f"the project already has an item named {wanted!r}; pick a new name")
    await premiere("import_files", {"paths": media})
    now = await premiere("list_project", {})
    selected = [it for it in _flat(now["items"]) if it.get("selected")]
    if sorted(_norm(it.get("media", "")) for it in selected) != sorted(_norm(m) for m in media):
        raise RuntimeError(f"after the import the Project panel selection is {[it['name'] for it in selected]}, "
                           "not exactly the camera files; nothing was made (the imported items stay)")
    names = {it["name"] for it in _flat(now["items"])}
    await asyncio.to_thread(keys.focus_panel, "project")
    await asyncio.to_thread(premiere_ui.multicam_dialog, name)
    created = []
    end = time.monotonic() + 120  # Premiere analyses the audio after the dialog closes
    while not created and time.monotonic() < end:
        await asyncio.sleep(1)
        items = _flat((await premiere("list_project", {}))["items"])
        created = [it["name"] for it in items if it["name"] not in names and it["name"].endswith(name)]
    if len(created) != 1:
        raise RuntimeError(f"the multicam dialog closed but {len(created)} new items end with {name!r}: {created}")
    finished = await premiere("finish_multicam", {"created": created[0], "name": name,
                                                  **({"edit_sequence": args["edit_sequence"]} if args.get("edit_sequence") else {})})
    saved = await _saved_sequence(premiere, name)
    cameras = []
    for i, track in enumerate(saved["video_tracks"]):
        for clip in track["clips"]:
            cameras.append({"camera": i + 1, "media": clip.get("media_path"), "start_ticks": _ticks(clip["start"]),
                            "end_ticks": _ticks(clip["end"]), "source_in_ticks": _ticks(clip["source_in"])})
    missing = [m for m in media if _norm(m) not in {_norm(c["media"] or "") for c in cameras}]
    if missing:
        raise RuntimeError(f"the saved multicam {name!r} has no track holding {missing}")
    return {**finished, "cameras": cameras, "sync": "audio",
            "note": "Cameras read back from the saved project (the project was saved); start_ticks is where Premiere's "
                    "audio sync placed each one. The camera files were imported again for the dialog: the project "
                    "holds one more item per file."}


def _clips(timeline: dict, track: str | None = None) -> list[dict]:
    return [c for t in timeline["tracks"] if track is None or t["id"] == track for c in t["clips"]]


def _switch_route(camera: int) -> native_registry.Route | None:
    return native_registry.ROUTED.get(f"cmd.multicam.choosenocut.camera{camera}")


def _check_multicam(project: dict, seq: str, index: int, cuts: list[dict]) -> None:
    """What the menu's camera items told the menu path, read from a save instead: the clip under each
    cut is multicam (Clip/IsMulticam, read as `camera`) and its source sequence has camera N."""
    clips = _one(project, seq)["video_tracks"][index]["clips"]
    for cut in cuts:
        t = int(cut["at_ticks"])
        under = [c for c in clips if int(_ticks(c["start"])) <= t < int(_ticks(c["end"]))]
        if len(under) != 1 or under[0].get("camera") is None or not under[0].get("nested_sequence"):
            raise RuntimeError(f"the save shows no multicam clip at {cut['at_ticks']} (is it a multicam clip with "
                               "Multi-Camera enabled?); nothing was cut")
        cameras = len(_one(project, under[0]["nested_sequence"])["video_tracks"])
        if cut["camera"] > cameras:
            raise RuntimeError(f"Premiere offers no camera {cut['camera']}: the multicam source "
                               f"{under[0]['nested_sequence']!r} has {cameras}; nothing was cut")


async def _bridge_switch(premiere, seq: str, route: native_registry.Route) -> bool:
    """Camera N through the Bridge after open_sequence focus, Premiere left in the background. The reply
    is only "dispatched": the save loop reads the angle back. False when the Bridge is not loaded."""
    try:
        await keys.run_focused(premiere, "timeline", seq, lambda: native_bridge.call(
            "cmd.run", context=route.spec.context, command=route.spec.id), front=False)
    except native_bridge.NativeBridgeError as error:
        if error.code not in native_routes.FALLBACK:
            raise
        return False
    return True


async def _menu_switch(premiere, seq: str, cut: dict, clip: str, steps: int) -> None:
    """Clip > Multi-Camera > [N] on the selected segment: the item is listed only while its timeline has
    focus (live 2026-11-30), and that focus takes the foreground."""
    await keys.run_focused(premiere, "timeline", seq, dict)
    await asyncio.sleep(0.4)
    prefix = f"clip > multi-camera > [{cut['camera']}] "
    paths = [it["path"] for it in await asyncio.to_thread(menu.items) if it["path"].lower().startswith(prefix)]
    if len(paths) != 1:
        raise RuntimeError(f"Premiere offers no camera {cut['camera']} for {clip} (is it a multicam clip "
                           f"with Multi-Camera enabled?); {steps} Edit > Undo steps revert what was done")
    await premiere("menu_command", {"path": paths[0], "sequence": seq})


async def multicam_cut(premiere, args: dict) -> dict:
    seq, track, cuts = args["sequence"], args["track"], args["cuts"]
    timeline = await premiere("read_timeline", {"sequence": seq})
    on_track = _clips(timeline, track)
    if not on_track:
        raise ValueError(f"{seq!r} has no clip on {track}")
    names = {c["name"] for c in on_track}
    for cut in cuts:
        t = int(cut["at_ticks"])
        if not any(int(c["start_ticks"]) <= t < int(c["end_ticks"]) for c in on_track):
            raise ValueError(f"no clip on {track} at {cut['at_ticks']}")
        crossing = [c for c in _clips(timeline) if int(c["start_ticks"]) < t < int(c["end_ticks"]) and c["name"] not in names]
        if crossing:
            raise ValueError(f"Add Edit to All Tracks at {cut['at_ticks']} would cut {[c['id'] for c in crossing]}, "
                             "which are not the multicam clip; nothing was cut")
    index = int(track[1:]) - 1
    routes = {cut["camera"]: _switch_route(cut["camera"]) for cut in cuts}
    if any(routes.values()):
        _check_multicam(await _saved_project(premiere), seq, index, [c for c in cuts if routes[c["camera"]]])
    steps = 0
    for t in sorted({int(c["at_ticks"]) for c in cuts}):
        if any(int(c["start_ticks"]) == t for c in _clips(await premiere("read_timeline", {"sequence": seq, "tracks": [track]}))):
            continue
        await premiere("set_playhead", {"sequence": seq, "ticks": str(t)})
        await premiere("menu_command", {"path": "Sequence > Add Edit to All Tracks", "sequence": seq})
        steps += 1
    native = 0
    for cut in cuts:
        segment = [c for c in _clips(await premiere("read_timeline", {"sequence": seq, "tracks": [track]}))
                   if int(c["start_ticks"]) == int(cut["at_ticks"])]
        if len(segment) != 1:
            raise RuntimeError(f"after the cuts no single clip on {track} starts at {cut['at_ticks']}; {steps} Edit > Undo "
                               "steps revert what was done")
        await premiere("select_clips", {"sequence": seq, "clips": [segment[0]["id"]]})
        route = routes[cut["camera"]]
        if route is not None and await _bridge_switch(premiere, seq, route):
            native += 1
        else:
            await _menu_switch(premiere, seq, cut, segment[0]["id"], steps)
        steps += 1
    # A menu command is only posted: a save straight after the last switch held the angle before it
    # (live 2026-11-30), so the read-back saves again until the switches show, up to 5 s.
    for attempt in range(5):
        await asyncio.sleep(1)
        saved = await _saved_sequence(premiere, seq)
        segments = [{"start_ticks": _ticks(c["start"]), "end_ticks": _ticks(c["end"]), "camera": c.get("camera")}
                    for c in saved["video_tracks"][index]["clips"]]
        wrong = [cut for cut in cuts
                 if not any(abs(int(s["start_ticks"]) - int(cut["at_ticks"])) < PPRO_TICKS_PER_SECOND // 1000
                            and s["camera"] == cut["camera"] for s in segments)]
        if not wrong:
            break
    if wrong:
        raise RuntimeError(f"the saved project shows {segments}; these cuts did not take: {wrong}. "
                           f"{steps} Edit > Undo steps revert the run")
    return {"sequence": seq, "track": track, "segments": segments, "undo_steps": steps,
            **({"native_switches": native} if native else {}),
            "note": f"Cameras read back from the saved project (the project was saved). {steps} Edit > Undo steps revert it."}
