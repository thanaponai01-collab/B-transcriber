"""The word commands: timeline_transcript reads what a sequence says from its sources' transcripts;
cut_words, clean_speech, plan_pieces and keep_words cut or plan by those words. cutdeck/driver_commands.py
lists them in the one table."""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

from cutdeck import speech_clean, timeline_transcript, word_cut
from cutdeck.commands.core import Command, Premiere, _sequence, _ticks
from cutdeck.sequence_timing import PPRO_TICKS_PER_SECOND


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


_TRANSCRIPTS_DIR = Path(__file__).resolve().parents[2] / "output" / "timeline_transcripts"


# A transcript is built from audio tracks only, so the commands that build one read no video
# track (speed loop round 3: a 7,859-clip sequence's transcript 1.70 s -> 1.10 s).
def _audio_read(sequence: str | None) -> dict:
    return {"kind": "audio", **({"sequence": sequence} if sequence is not None else {})}


def _build(timeline: dict, track: str | None, limit: int = 1) -> dict:
    return timeline_transcript.build(timeline, track=track, limit=limit, out_dir=_TRANSCRIPTS_DIR, keep_words=True)


_ANY_NAME = object()  # plan_pieces makes no copy, so any source name is fine


async def _words(premiere: Premiere, args: dict, differ_from=_ANY_NAME, limit: int = 1) -> tuple[dict, dict]:
    """The source sequence's audio read and its transcript with words. Refuses a source named
    `differ_from` (a copy never replaces its source) and sources never transcribed."""
    source = await premiere("read_timeline", _audio_read(args.get("sequence")))
    if differ_from is not _ANY_NAME and source["name"] == differ_from:
        raise ValueError("result_name must differ from the source sequence (it is never edited)")
    built = await asyncio.to_thread(_build, source, args.get("track"), limit)
    if built["missing"]:
        raise ValueError(f"transcribe these sources first: {[m['media'] for m in built['missing']]}")
    return source, built


async def _cut_copy(premiere: Premiere, source: dict, name: str, tpf: int, frames: list) -> dict:
    return await premiere("cut_copy", {"sequence_name": source["name"], "result_name": name,
                                       "cuts": {"ticks_per_frame": str(tpf), "cuts_frames": frames}})


async def _words_after(premiere: Premiere, name: str, track: str, limit: int = 1) -> dict:
    return await asyncio.to_thread(_build, await premiere("read_timeline", _audio_read(name)), track, limit)


def _sound_counts(cuts: list) -> dict:
    return {"sound": sum(e.get("severity") != "tail" for e in cuts), "tail": sum(e.get("severity") == "tail" for e in cuts)}


def _new_cuts(before: dict, after: dict) -> list:
    old = {(e["edge_src_s"], e["word"]) for e in before["cuts_in_sound"]}
    return [e for e in after["cuts_in_sound"] if (e["edge_src_s"], e["word"]) not in old]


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
    result["cuts_in_sound_count"] = _sound_counts(cuts)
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
    source, before = await _words(premiere, args, args["result_name"])
    tpf = int(source["ticks_per_frame"])
    planned = word_cut.plan(before["word_objects"], args["remove"], tpf, int(source["end_ticks"]), args["keep_ms"],
                            level_at=before["level_at"])
    copy = await _cut_copy(premiere, source, args["result_name"], tpf, planned["cuts_frames"])
    after = await _words_after(premiere, args["result_name"], before["track"])
    removed, joins = 0, []
    for a, b in planned["cuts_frames"]:
        joins.append({"tc": timeline_transcript.timecode((a - removed) * tpf, tpf),
                      "reads": _join_text(after["word_objects"], (a - removed) * tpf)})
        removed += b - a
    checks = [{"text": r["text"], "said_before": word_cut.count(before["word_objects"], r["text"]),
               "said_after": word_cut.count(after["word_objects"], r["text"])}
              for r in {r["text"]: r for r in args["remove"] if "text" in r}.values()]
    return {"sequence": args["result_name"], "cut_copy": copy, "cuts_frames": planned["cuts_frames"],
            "removals": planned["removals"], "joins": joins, "checks": checks,
            "new_cuts_in_sound": _new_cuts(before, after), **_warnings(before)}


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
    flags = {"cut_restarts": args.get("cut_restarts", False), "source_gaps": args.get("source_gaps", True)}  # WORD_RULER.md 21-22
    if any(not isinstance(v, bool) for v in flags.values()):
        raise ValueError("cut_restarts and source_gaps must be true or false")
    return {**result, "apply": apply, "kinds": kinds, "keep_ms": keep_ms, **flags,
            **({"result_name": name} if apply else {})}


def _retake_markers() -> tuple[str, ...]:
    import yaml
    config = yaml.safe_load((Path(__file__).resolve().parents[2] / "transcribe/config.yaml").read_text(encoding="utf-8"))
    return tuple((config.get("cut") or {}).get("retake_markers") or ())


def _context(words, segs: list, at: int) -> str:
    """The line before, the finding's line (in [brackets]) and the line after."""
    k = next(n for n, (a, b) in enumerate(segs) if a <= at <= b)
    show = lambda n: timeline_transcript.join_words(w.text for w in words[segs[n][0]:segs[n][1] + 1])  # noqa: E731
    return " / ".join(f"[{show(n)}]" if n == k else show(n) for n in range(max(k - 1, 0), min(k + 2, len(segs))))


async def _clean_speech(args: dict, premiere: Premiere) -> dict:
    source, before = await _words(premiere, args, args.get("result_name"))
    words, tpf = before["word_objects"], int(source["ticks_per_frame"])
    found = speech_clean.find(words, _retake_markers(), tuple(args["kinds"]), args["cut_restarts"], args["source_gaps"])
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
    copy = await _cut_copy(premiere, source, args["result_name"], tpf, planned["cuts_frames"])
    await premiere("open_sequence", {"sequence": args["result_name"]})
    marks = speech_clean.markers(planned["marked"], planned["cuts_frames"], tpf)
    if marks:
        await premiere("add_markers", {"markers": marks})
    after = await _words_after(premiere, args["result_name"], before["track"])
    return {"sequence": args["result_name"], "cut_copy": copy, "cuts_frames": planned["cuts_frames"], **report,
            "markers_added": len(marks), "new_cuts_in_sound": _new_cuts(before, after), **_warnings(before)}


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
    source, built = await _words(premiere, args)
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
    source, before = await _words(premiere, args, args["result_name"], limit=200)
    tpf = int(source["ticks_per_frame"])
    planned = word_cut.keep_ranges(before["word_objects"], args["keep"], tpf, before["clip_objects"],
                                   before["source_words"], before["source_level"], args["pad_ms"],
                                   int(source["end_ticks"]), args["wordless_ms"], args["pad_in_ms"])
    if not planned["cuts_frames"]:
        raise ValueError("the phrases cover the whole sequence; nothing to cut")
    copy = await _cut_copy(premiere, source, args["result_name"], tpf, planned["cuts_frames"])
    after = await _words_after(premiere, args["result_name"], before["track"], limit=200)
    cuts = after["cuts_in_sound"]
    return {"sequence": args["result_name"], "cut_copy": copy, "kept": planned["kept"],
            "lines": [ln["text"] for ln in after["lines"]][:200],
            "cuts_in_sound": cuts[:_MAX_CUTS_LISTED],
            "cuts_in_sound_count": _sound_counts(cuts),
            **_warnings(before)}


COMMANDS: dict[str, Command] = {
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
        the engine left without words (read it as talk, not a pause). `holes`: sound (louder than
        breath or room tone) 100 ms or longer that no word covers. Each line has start_err_ms /
        end_err_ms: the 90% error bar of its first word's start and last word's end against the
        sound (sequence ms; 20-45 ms where the edge sits on a clear sound edge, 300+ where only
        the engine placed it); each cut edge with a word has cut_err_ms. A source with `timing`
        "tightened" has engine word times: its note gives the retime command that fixes it.
        from_ticks/to_ticks narrow lines, cuts_in_sound, untranscribed and holes alike. `query` finds
        a phrase (matches, also across a cut; spaces and punctuation ignored; numbers as the engine
        wrote them, e.g. "20" not "ยี่สิบ"). `missing` lists source files never transcribed: run
        `Backend().transcribe` on each, poll its status, then call this again. Works the same on a copy or re-cut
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
        becomes the open sequence. Needs the CutDeck panel open and the sources transcribed. Line gaps are
        measured in the source (source_gaps, default true), so a pause a Rough Cut removed makes no false CHECK.
        """,
        (("result_name", str | None, None), ("apply", bool, True), ("kinds", list[str] | None, None),
         ("cut_restarts", bool, False), ("source_gaps", bool, True), ("sequence", str | None, None), ("track", str | None, None),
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
}
