"""compiled_routes.py — Phase 3 compiled-route dispatch for heavy sequence commands.

Routes (using duplicate -> save -> offline patch/verify -> close -> atomic replace -> reopen,
avoiding Project.importSequences and its permanent PProHeadless.exe RAM leak):
- ``apply_cuts``: always compiled (``prproj_slice.slice_cuts`` in place + close/reopen).
- ``cut_copy``: auto-routed — live UXP when ``< LIVE_MAX_CUTS`` cuts AND
  ``< LIVE_MAX_CLIPS`` clips on the source sequence; compiled otherwise.
- ``build_sequence``: always compiled for new builds (``into`` is false and items use
  only supported fields); falls back to live UXP when ``into=True``, ``import``/``blur``
  is present, or a prototype clip is missing from the saved ``.prproj``.
"""
from __future__ import annotations

import asyncio
import ntpath
import time
import uuid
from pathlib import Path

from cutdeck import prproj_compile, prproj_reader, prproj_slice
from cutdeck.commands.core import Premiere
from cutdeck.sequence_timing import PPRO_TICKS_PER_SECOND

LIVE_MAX_CUTS = 50
LIVE_MAX_CLIPS = 300
BACKUP_DIR = Path("output/premiere/_backups")


def _norm_win_path(p: str) -> str:
    return ntpath.normcase(ntpath.normpath(p.removeprefix("\\\\?\\").replace("/", "\\")))


async def commit_staged_in_place(premiere: Premiere, src_path: Path, staged_path: Path) -> Path | None:
    """Close the active project, atomically swap ``staged_path`` onto ``src_path`` with a backup,
    and reopen ``src_path`` (even if the swap fails)."""
    await premiere("close_project", {})
    backup: Path | None = None
    try:
        backup = await asyncio.to_thread(
            prproj_slice.backup_and_replace_prproj,
            src_path,
            staged_path,
            backup_dir=BACKUP_DIR,
        )
    finally:
        if staged_path.exists():
            staged_path.unlink(missing_ok=True)
        await premiere("open_project", {"path": str(src_path)})
    return backup


async def _compiled_slice_cuts(
    premiere: Premiere,
    *,
    sequence_name: str | None,
    sequence_id: str | None,
    result_name: str,
    cuts: dict,
) -> dict:
    t0 = time.monotonic()
    timings: dict[str, float] = {}

    t_dup = time.monotonic()
    dup = await premiere("duplicate_sequence", {"sequence_name": sequence_name, "result_name": result_name})
    copy_id = dup["sequence_id"]
    timings["duplicate"] = round(time.monotonic() - t_dup, 3)

    t_save = time.monotonic()
    saved = await premiere("save_project", {})
    src_path = Path((saved.get("path") or "").removeprefix("\\\\?\\"))
    if not str(src_path) or not src_path.is_file():
        raise ValueError("open project is not saved on disk")
    timings["save project"] = round(time.monotonic() - t_save, 3)

    staged_path = src_path.with_name(f".{src_path.name}.{uuid.uuid4().hex}.tmp")
    t_slice = time.monotonic()
    try:
        sliced = await asyncio.to_thread(
            prproj_slice.slice_cuts,
            src_path,
            staged_path,
            sequence_name=result_name,
            sequence_id=copy_id,
            result_name=result_name,
            cuts_frames=cuts["cuts_frames"],
            ticks_per_frame=cuts["ticks_per_frame"],
            verify=True,
            in_place=True,
        )
    except Exception:
        staged_path.unlink(missing_ok=True)
        try:
            await premiere("remove_sequences", {"sequences": [result_name]})
        except Exception:
            pass
        raise
    timings["slice"] = round(time.monotonic() - t_slice, 3)

    t_reload = time.monotonic()
    await commit_staged_in_place(premiere, src_path, staged_path)
    timings["reload"] = round(time.monotonic() - t_reload, 3)

    t_open = time.monotonic()
    await premiere("open_sequence", {"sequence": sliced["name"]})
    timings["open"] = round(time.monotonic() - t_open, 3)

    return {
        "cuts": sliced["cuts"],
        "removed_seconds": sliced["removed_seconds"],
        "splits": sliced["splits"],
        "undo_steps": 0,
        "name": sliced["name"],
        "sequence_id": sliced["sequence_id"],
        "elapsed_seconds": round(time.monotonic() - t0, 3),
        "route": "compiled",
        "timings": timings,
    }


async def _try_apply_cuts(args: dict, premiere: Premiere) -> dict:
    if not args.get("sequence_id"):
        raise ValueError("This cut list has no source sequence identity. Start a new Rough Cut.")
    seq = await premiere("read_sequence", {})
    if seq.get("sequence_id") != args["sequence_id"]:
        raise ValueError(f'Open "{args.get("sequence_name")}" to cut it, then try again.')
    return await _compiled_slice_cuts(
        premiere,
        sequence_name=args.get("sequence_name"),
        sequence_id=args["sequence_id"],
        result_name=args["result_name"],
        cuts=args["cuts"],
    )


async def _try_cut_copy(args: dict, premiere: Premiere) -> dict | None:
    cuts = args["cuts"]
    n_cuts = len(cuts["cuts_frames"])
    if n_cuts < LIVE_MAX_CUTS:
        tl = await premiere("read_timeline", {"sequence": args["sequence_name"]})
        n_clips = sum(len(t.get("clips", [])) for t in tl.get("tracks", []))
        if n_clips < LIVE_MAX_CLIPS:
            return None
    return await _compiled_slice_cuts(
        premiere,
        sequence_name=args["sequence_name"],
        sequence_id=None,
        result_name=args["result_name"],
        cuts=cuts,
    )


def _translate_build_items(args: dict, src_path: str) -> list[dict] | None:
    """Convert ``build_sequence`` items into ``prproj_compile.compile_sequence`` items, or
    return ``None`` when any item requires live UXP features (``import``, ``blur``, audio ``like``)."""
    disable_tracks = args.get("disable_tracks") or {}
    dis_v = set(disable_tracks.get("video") or ())
    dis_a = set(disable_tracks.get("audio") or ())
    base_seq_data: dict | None = None

    def _base_seq() -> dict:
        nonlocal base_seq_data
        if base_seq_data is None:
            proj = prproj_reader.read_project(src_path)
            matches = [s for s in proj["sequences"] if s["name"] == args["base"]]
            if len(matches) != 1:
                raise ValueError(f"expected one base sequence {args['base']!r}, found {len(matches)}")
            base_seq_data = matches[0]
        return base_seq_data

    compiled_items: list[dict] = []
    for it in args["items"]:
        if it.get("import") or it.get("blur") is not None:
            return None
        out_it: dict = {
            "in_ticks": it["in_ticks"],
            "out_ticks": it["out_ticks"],
            "at_ticks": it["at_ticks"],
            "v": it.get("v"),
            "a": it.get("a"),
        }
        if it.get("media") is not None:
            out_it["media"] = it["media"]
        if it.get("like") is not None:
            like = it["like"]
            if like.get("kind") != "video" or out_it["v"] is None:
                return None
            t_idx = like["track"]
            target_s = int(like["start_ticks"]) / PPRO_TICKS_PER_SECOND
            tracks = _base_seq()["video_tracks"]
            if not 0 <= t_idx < len(tracks):
                return None
            match_idx = next(
                (i + 1 for i, c in enumerate(tracks[t_idx]["clips"]) if abs(c["start"] - target_s) <= 0.025),
                None,
            )
            if match_idx is None:
                return None
            out_it["like"] = {"sequence": args["base"], "track": t_idx + 1, "clip": match_idx}
        if it.get("motion") is not None:
            out_it["motion"] = it["motion"]
        if it.get("level") is not None:
            out_it["level"] = it["level"]
        disabled = bool(it.get("disabled", False))
        if (out_it["v"] is not None and out_it["v"] in dis_v) or (out_it["a"] is not None and out_it["a"] in dis_a):
            disabled = True
        if disabled:
            out_it["disabled"] = True
        compiled_items.append(out_it)
    return compiled_items


_FALLBACK_ERRORS = (
    "no v prototype clip found",
    "no a prototype clip found",
    "no static AE.ADBE Motion component template",
    "has no Volume Level to set",
    "ambiguous ",
)


async def _try_build_sequence(args: dict, premiere: Premiere) -> dict | None:
    if args.get("into"):
        return None
    for it in args["items"]:
        if it.get("import") or it.get("blur") is not None:
            return None

    saved = await premiere("save_project", {})
    src_path = (saved.get("path") or "").removeprefix("\\\\?\\")
    if not src_path or _norm_win_path(src_path) != _norm_win_path(args["project"]):
        raise ValueError(f"Open project {src_path!r} does not match {args['project']!r}")

    items = await asyncio.to_thread(_translate_build_items, args, src_path)
    if items is None:
        return None

    await premiere("duplicate_sequence", {"sequence_name": args["base"], "result_name": args["name"]})
    await premiere("save_project", {})
    spec = {"seed_sequence": args["name"], "name": args["name"], "items": items}
    src = Path(src_path)
    staged_path = src.with_name(f".{src.name}.{uuid.uuid4().hex}.tmp")
    try:
        compiled = await asyncio.to_thread(
            prproj_compile.compile_sequence, src, staged_path, spec, verify=True, in_place=True
        )
    except ValueError as exc:
        staged_path.unlink(missing_ok=True)
        try:
            await premiere("remove_sequences", {"sequences": [args["name"]]})
        except Exception:
            pass
        if any(msg in str(exc) for msg in _FALLBACK_ERRORS):
            return None
        raise
    except Exception:
        staged_path.unlink(missing_ok=True)
        try:
            await premiere("remove_sequences", {"sequences": [args["name"]]})
        except Exception:
            pass
        raise
    await commit_staged_in_place(premiere, src, staged_path)

    if args.get("mark_whole"):
        await premiere("open_sequence", {"sequence": compiled["name"]})
        if compiled["duration_ticks"] > 0:
            await premiere("set_in_out", {"in_ticks": "0", "out_ticks": str(compiled["duration_ticks"])})
    if args.get("save"):
        await premiere("save_project", {})

    return {
        "name": compiled["name"],
        "sequence_id": compiled["sequence_id"],
        "video_clips": compiled["video_clips"],
        "audio_clips": compiled["audio_clips"],
        "links": compiled["links"],
        "off": [],
        "route": "compiled",
    }


async def try_compiled_route(command: str, prepared_args: dict, premiere: Premiere) -> dict | None:
    """Execute ``command`` via the offline compiled route when eligible; else return ``None``."""
    if command == "apply_cuts":
        return await _try_apply_cuts(prepared_args, premiere)
    if command == "cut_copy":
        return await _try_cut_copy(prepared_args, premiere)
    if command == "build_sequence":
        return await _try_build_sequence(prepared_args, premiere)
    return None
