"""The rough_cut command: an agent's whole Rough Cut in one call (read the marked range, analyse
its silence in a helper job, cut a copy), and the preset list (cutdeck/rough_cut_presets.yaml)
the helper, this command and the panel share. cutdeck/driver_commands.py lists it in the one table."""
from __future__ import annotations

import asyncio
from pathlib import Path

from cutdeck.commands.core import Command, Premiere, _ticks
from cutdeck.sequence_timing import PPRO_TICKS_PER_SECOND

ROOT = Path(__file__).resolve().parents[2]
PRESETS = ROOT / "cutdeck" / "rough_cut_presets.yaml"
DEFAULT_PRESET = "aggressive"


def presets() -> dict[str, dict]:
    """{name: {overlay, description, use_when, evidence}}, read from the file each time, so a
    new or tuned preset cuts with no helper restart (the command's help text is built once)."""
    import yaml
    return yaml.safe_load(PRESETS.read_text(encoding="utf-8"))


def check_preset(name) -> str:
    known = presets()
    if name not in known:
        raise ValueError(f"preset must be one of: {', '.join(known)}")
    return name


def _rough_cut_arguments(args: dict, jobs) -> dict:
    result = {"preset": check_preset(args.get("preset", DEFAULT_PRESET))}
    for key, default in (("speech_protection", True), ("apply", True)):
        result[key] = args.get(key, default)
        if not isinstance(result[key], bool):
            raise ValueError(f"{key} must be true or false")
    track = args.get("audio_track")
    if track is not None and (type(track) is not int or track < 0):
        raise ValueError("audio_track must be a 0-based audio track index (A1 is 0)")
    result["audio_track"] = track
    sequence = args.get("sequence")
    if sequence is not None:
        if not isinstance(sequence, str) or not sequence.strip():
            raise ValueError("sequence must be a sequence name (omit it for the active sequence)")
        result["sequence"] = sequence
    marks = {key: _ticks(args[key], key) for key in ("in_ticks", "out_ticks") if args.get(key) is not None}
    if len(marks) == 2 and int(marks["out_ticks"]) <= int(marks["in_ticks"]):
        raise ValueError("out_ticks must be after in_ticks")
    return {**result, "marks": marks}


async def _rough_cut(args: dict, premiere: Premiere, ask) -> dict:
    """`ask` is the helper's own dispatch: the job requests the panel's Rough Cut button sends."""
    if "sequence" in args:
        await premiere("open_sequence", {"sequence": args["sequence"]})
    if args["marks"]:
        await premiere("set_in_out", args["marks"])
    capture = await premiere("read_audio_range", {})
    job = await ask({"type": "prepare", **capture["context"], "audio_track": args["audio_track"],
                     "asr": args["speech_protection"], "preset": args["preset"], "sequence": capture["sequence"]})
    job = await ask({"type": "start", "job_id": job["job_id"]})
    while job["state"] == "running":
        await asyncio.sleep(0.5)
        job = await ask({"type": "status", "job_id": job["job_id"]})
    if job["state"] not in ("ready", "no_cuts"):
        raise ValueError(job.get("message") or f"The rough cut job ended as {job['state']}")
    cuts = job.get("cuts") or {}
    frames = cuts.get("cuts_frames", [])
    result = {"job_id": job["job_id"], "source": capture["context"]["sequence_name"], "preset": args["preset"],
              "speech_protection": args["speech_protection"], "reference": job.get("reference"),
              "total_cuts": len(frames),
              "removed_seconds": round(sum(b - a for a, b in frames) * int(cuts.get("ticks_per_frame", 0))
                                       / PPRO_TICKS_PER_SECOND, 1),
              "log_path": job.get("log_path")}
    if not frames:
        return {**result, "state": "no_cuts"}
    if not args["apply"]:
        return {**result, "state": "planned"}
    applied = await premiere("apply_cuts", {"job_id": job["job_id"]})
    return {**result, "state": "applied", "sequence": applied["name"], "applied": applied}


def _doc() -> str:
    lines = "\n".join(f"          {name}: {p['description']} Use when: {p['use_when']}" for name, p in presets().items())
    return f"""
        Rough Cut in one call: remove the silence of a sequence's marked In/Out range on a COPY
        (the source is never edited), as the panel's Rough Cut button does. It reads the range,
        analyses the reference audio in a helper job, then cuts the copy (CutDeck > Rough Cuts
        bin; it becomes the open sequence) and checks it clip by clip. Silence only: fillers and
        repeats are clean_speech, content choices keep_words.
        preset (default {DEFAULT_PRESET}; the list is cutdeck/rough_cut_presets.yaml):
{lines}
        speech_protection (default true) keeps short words the silence detector would drop,
        from the sources' stored transcripts (a source never transcribed is transcribed once,
        which takes about a third of its length). audio_track: 0-based reference track (default
        the first un-muted track with clips). sequence: open this sequence first (default the
        active one). in_ticks/out_ticks: set the In/Out marks first (one undo step on the
        source; default the marks already there, which must exist). apply false analyses only:
        state "planned" with a job_id that apply_cuts takes later.
        Returns state (applied, planned or no_cuts), total_cuts, removed_seconds, job_id, the
        copy's name in `sequence`, and `applied` (undo_steps, timings). Judge the copy with
        timeline_transcript sequence=<copy> (cuts_in_sound_count; lines for what it now says).
        Applying SAVES the project first and takes minutes on long sequences; Premiere keeps
        the memory a cut uses until it quits, so for a long-form cut ask the user to save and
        restart Premiere first. Delete test copies with remove_rough_cuts. Refused while another
        job runs. Needs the CutDeck panel open.
        """


COMMANDS: dict[str, Command] = {
    "rough_cut": Command(
        5400, _rough_cut_arguments, "write", _doc(),
        (("preset", str, DEFAULT_PRESET), ("speech_protection", bool, True), ("apply", bool, True),
         ("audio_track", int | None, None), ("sequence", str | None, None),
         ("in_ticks", str | None, None), ("out_ticks", str | None, None)),
        run=_rough_cut, jobs=True),
}
