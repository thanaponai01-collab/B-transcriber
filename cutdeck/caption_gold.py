"""caption_gold.py: the user's timeline captions in a saved .prproj, mapped back to source audio as gold.

A caption track hangs off its sequence like any other track: ``Sequence/TrackGroups/TrackGroup/Second``
points at a ``DataTrackGroup`` whose ``Tracks/Track@ObjectURef`` are ``CaptionDataClipTrack``s; their
``ClipItems`` are ``CaptionDataClipTrackItem``s with sequence-tick ``Start``/``End`` and one ``Block``
whose ``FormattedTextData`` is a Source Text blob (CFD99 save, 2026-11-27: 89 items on "Shorts").
The separate ``Caption``/``CaptionCollection`` store is not read.

A cue becomes gold only where exactly one audio source under it plays at speed 1; every other cue is
dropped with a counted reason. A source is the day's footage, or a render in the day's ``5. EXPORTS``:
some days caption a re-imported render after the camera files are deleted (20260521 - canada, 20261011 - 3).
A render is the final mix, so its clips are marked ``source="render"``. Read only: never writes a project.
"""

from __future__ import annotations

import gzip
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree as ET

from cutdeck.prproj_reader import _b64, _Objects, _text, parse_source_text, read_project
from cutdeck.sequence_timing import PPRO_TICKS_PER_SECOND
from transcribe.contracts import detect_script
from transcribe.subtitles import read_subtitles

HALF_FRAME = 0.02  # seconds: two sources, or a cue and a clip edge, closer than this are the same
MAX_GAP = 1.0  # seconds of silence between cues that still keeps them in one clip
FOOTAGE = "1. FOOTAGE"
EXPORTS = "5. EXPORTS"
AGENT_SRT = Path("4. PROJECTS") / "1. PREMIERE PRO" / "CutDeck"


@dataclass(frozen=True)
class Cue:
    sequence: str
    track: int
    start: float  # seconds on the sequence timeline
    end: float
    text: str


@dataclass(frozen=True)
class GoldClip:
    media: str  # absolute path of the source file on disk
    source_in: float  # seconds in the media
    source_out: float
    sequence: str
    source: str  # "footage", or "render" for a file in the day's 5. EXPORTS
    cues: tuple[dict, ...]  # text, start_ms, end_ms (from source_in), script, in_agent_srt


@dataclass(frozen=True)
class _Source:
    start: float
    end: float
    offset: float  # media seconds = sequence seconds + offset
    name: str  # media file name, lower case
    plain: bool  # speed 1 and the source span equals the timeline span
    saved_day: str  # lower-case folder name above the saved path's "1. FOOTAGE", or ""


class _Mapped(NamedTuple):
    guid: str  # the cue's sequence
    cue: Cue
    media: Path
    offset: float


def _flat(text: str) -> str:
    """Caption lines are split by ``\\r``, SRT lines are joined by a space: both become one spaced line."""
    return " ".join(text.split())


def _root(path: str | Path) -> ET.Element | None:
    """The project's XML, or None when it has no caption items (skips parsing most projects)."""
    data = Path(path).read_bytes()
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return ET.fromstring(data) if b"CaptionDataClipTrackItem" in data else None


def _block_text(data: ET.Element, blobs: dict[str, str]) -> str:
    encoded = data.text if data.text and data.text.strip() else blobs[data.get("BinaryHash")]
    return parse_source_text(_b64(encoded.strip()))["text"]


def _captions(root: ET.Element) -> list[tuple[str, Cue]]:
    """(sequence guid, cue) for every caption item; names repeat (CFD99 has three "Editing")."""
    objs = _Objects(root)
    # Premiere writes an identical blob once; later copies are empty, keyed by BinaryHash.
    blobs = {el.get("BinaryHash"): el.text for el in root.iter("FormattedTextData") if el.text and el.text.strip()}
    out = []
    for seq in root.findall("Sequence"):
        for group_ref in seq.findall("TrackGroups/TrackGroup/Second"):
            group = objs.ref(group_ref)
            if group is None or group.tag != "DataTrackGroup":
                continue
            for track_ref in group.findall("TrackGroup/Tracks/Track"):
                track = objs.ref(track_ref)
                if track is None or track.tag != "CaptionDataClipTrack":
                    continue
                for item_ref in track.findall("DataClipTrack/ClipTrack/ClipItems/TrackItems/TrackItem"):
                    item = objs.ref(item_ref)
                    if item is None or item.tag != "CaptionDataClipTrackItem":
                        continue
                    ti = item.find(".//TrackItem")
                    blocks = (objs.ref(b).find("FormattedTextData") for b in item.findall("BlockVector/BlockVectorItem"))
                    text = "".join(_block_text(d, blobs) for d in blocks if d is not None)
                    out.append((seq.get("ObjectUID"), Cue(
                        sequence=seq.findtext("Name"), track=int(track_ref.get("Index")),
                        start=int(ti.findtext("Start") or 0) / PPRO_TICKS_PER_SECOND,
                        end=int(ti.findtext("End")) / PPRO_TICKS_PER_SECOND, text=_flat(text))))
    return out


def read_captions(path: str | Path) -> list[Cue]:
    root = _root(path)
    return [cue for _, cue in _captions(root)] if root is not None else []


def _speeds(objs: _Objects, seq: ET.Element) -> list[list[float]]:
    """Clip > Speed/Duration per audio clip, in ``read_project``'s track and clip order (absent = 1)."""
    out = []
    for group_ref in seq.findall("TrackGroups/TrackGroup/Second"):
        group = objs.ref(group_ref)
        if group is None or group.tag != "AudioTrackGroup":
            continue
        tracks = [objs.ref(t) for t in group.findall("TrackGroup/Tracks/Track")]
        for track in (t for t in tracks if t is not None):
            items = [objs.ref(r) for r in track.findall("ClipTrack/ClipItems/TrackItems/TrackItem")]
            subs = [objs.ref(i.find("ClipTrackItem/SubClip")) for i in items if i is not None]
            clips = [objs.ref(s.find("Clip")) if s is not None else None for s in subs]
            out.append([float(_text(c, "Clip/PlaybackSpeed") or 1) for c in clips])
    return out


def _sources(root: ET.Element, path: str | Path) -> dict[str, list[_Source]]:
    """sequence guid -> its enabled media audio on unmuted tracks; a through edit (same media,
    same offset, back to back) is one source, so a cue across it still maps."""
    objs = _Objects(root)
    speeds = {seq.get("ObjectUID"): _speeds(objs, seq) for seq in root.findall("Sequence")}
    out = {}
    for seq in read_project(path)["sequences"]:
        found = []
        for track, track_speeds in zip(seq["audio_tracks"], speeds[seq["guid"]]):
            if track["muted"]:
                continue
            merged: list[_Source] = []
            for clip, speed in sorted(zip(track["clips"], track_speeds), key=lambda cs: cs[0]["start"]):
                if clip["disabled"] or not clip.get("media_path"):
                    continue
                # Speed 1 with a longer source span occurs (CFD99 "Editing"): a conform or remap, not 1:1.
                plain = speed == 1 and clip["source_out"] is not None and abs(
                    (clip["source_out"] - clip["source_in"]) - (clip["end"] - clip["start"])) <= HALF_FRAME
                saved = Path(clip["media_path"].replace("\\", "/"))
                parts = [part.lower() for part in saved.parts]
                saved_day = parts[parts.index(FOOTAGE.lower()) - 1] if FOOTAGE.lower() in parts[1:] else ""
                src = _Source(clip["start"], clip["end"], clip["source_in"] - clip["start"], saved.name.lower(), plain, saved_day)
                prev = merged[-1] if merged else None
                if (prev and prev.plain and src.plain and prev.name == src.name and abs(prev.offset - src.offset) <= HALF_FRAME
                        and src.start - prev.end <= HALF_FRAME):
                    merged[-1] = replace(prev, end=src.end)
                else:
                    merged.append(src)
            found += merged
        out[seq["guid"]] = found
    return out


def _map(cue: Cue, sources: list[_Source], footage: dict[str, list[Path]], day: str) -> tuple[Path, float] | str:
    """(media on disk, offset) for a cue, or why it has none."""
    eligible = [s for s in sources if s.name in footage or s.saved_day == day.lower()]
    covering = [s for s in eligible if s.start <= cue.start + HALF_FRAME and s.end >= cue.end - HALF_FRAME]
    if not covering:
        return "straddles_cut" if any(s.start < cue.end and s.end > cue.start for s in eligible) else "no_footage_audio"
    plain = [s for s in covering if s.plain]
    if not plain:
        return "speed"
    first = plain[0]
    if any(s.name != first.name or abs(s.offset - first.offset) > HALF_FRAME for s in plain[1:]):
        return "ambiguous"
    files = footage.get(first.name, [])
    if len(files) != 1:
        return "ambiguous" if files else "media_missing"  # two footage files share the name, or none is left
    return files[0], first.offset


def _agent_texts(day: Path) -> set[str] | None:
    srts = sorted((day / AGENT_SRT).rglob("*.srt")) if (day / AGENT_SRT).is_dir() else []
    if not srts:
        return None
    return {_flat(t["text"]) for p in srts for t in read_subtitles(p.read_text(encoding="utf-8-sig", errors="replace"))}


def gold_clips(path: str | Path, day: Path) -> tuple[list[GoldClip], Counter]:
    """Gold clips from the project's captions, and the dropped cues by reason. A project with no
    captions gives ([], Counter())."""
    root = _root(path)
    if root is None:
        return [], Counter()
    captions = _captions(root)
    if not captions:
        return [], Counter()
    sources = _sources(root, path)
    footage: dict[str, list[Path]] = {}
    for sub in (FOOTAGE, EXPORTS):
        for f in (day / sub).rglob("*") if (day / sub).is_dir() else []:
            if f.is_file():
                footage.setdefault(f.name.lower(), []).append(f.resolve())
    exports = (day / EXPORTS).resolve()
    agent = _agent_texts(day)
    dropped: Counter = Counter()
    groups: list[list[_Mapped]] = []
    for guid, cue in sorted(captions, key=lambda gc: (gc[1].sequence, gc[0], gc[1].track, gc[1].start)):
        hit = _map(cue, sources.get(guid, []), footage, day.name)
        if isinstance(hit, str):
            dropped[hit] += 1
            continue
        m = _Mapped(guid, cue, *hit)
        head, prev = (groups[-1][0], groups[-1][-1]) if groups else (None, None)
        if (prev and (prev.guid, prev.cue.track, prev.media) == (m.guid, cue.track, m.media)
                and abs(head.offset - m.offset) <= HALF_FRAME and 0 <= cue.start - prev.cue.end <= MAX_GAP):
            groups[-1].append(m)
        else:
            groups.append([m])
    clips = []
    for g in groups:
        offset, base = g[0].offset, g[0].cue.start
        clips.append(GoldClip(
            media=str(g[0].media), source_in=round(base + offset, 6), source_out=round(g[-1].cue.end + offset, 6),
            sequence=g[0].cue.sequence, source="render" if exports in g[0].media.parents else "footage",
            cues=tuple({"text": m.cue.text, "start_ms": round((m.cue.start - base) * 1000),
                        "end_ms": round((m.cue.end - base) * 1000), "script": detect_script(m.cue.text),
                        "in_agent_srt": None if agent is None else m.cue.text in agent} for m in g)))
    return clips, dropped
