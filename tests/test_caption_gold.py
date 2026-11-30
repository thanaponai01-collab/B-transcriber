"""caption_gold reads a save's caption track and maps each cue back to the footage audio under it.

The fixture is the CFD99 save (2026-11-27) trimmed to one "Shorts" sequence: its real caption
blobs, one empty FormattedTextData deduplicated by BinaryHash, and a media path saved on F: while
the day now sits elsewhere.
"""

import gzip
import os
import time

import numpy as np
import soundfile as sf

from cutdeck.caption_gold import Cue, gold_clips, read_captions

T = 254016000000  # Premiere ticks per second
DAY = "20261127 - CFD99"

BLOB = {
    "h1": "xAEAAAAAAABEMyIRDAAAAAAABgAKAAQABgAAAGQAAAAAAF4APAAUABAAAAAAADgANAAwAAAAAAAAACwAAAAoAAAAJAAgABwAAAAAAAAAAAAAAAAAAAAAAAAAGgAAAAAAAAAAAAAAAAAMAAAAAAAAAAAAAAAAAAgAAAAAABsABwBeAAAAAAAAATQAAABAAAAAUAAAAGwAAAAAAAEAAABAQQAAwEAAAEBAAADIQiwAAAAAAGDBAgAAAAIAAAAQ////AAAKAAgAAAAAAAQACgAAAGZmfr4M////Iv///wAAAAABAAAABAAAABIAAABEQkhlbHZldGhhaWNhWC1NZWQAAAEAAAAMAAAACAAMAAQACAAIAAAACAAAAHAAAAAwAAAA4LmB4Lil4LmJ4Lin4Lic4Li54LmJ4Lir4LiN4Li04LiH4LiE4LiZ4LiZ4Li14LmJAAA2ACAAAAAcAAAAAAAYABcAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADAAAAAgABAA2AAAAAgAAABgAAAAcAAAAAADAQAAAAAEgAAAAAAC0QuD///8EAAYABAAAAAAACgAIAAUABgAHAAoAAAAAAAAABAAEAAQAAAA=",
    "h2": "0AEAAAAAAABEMyIRDAAAAAAABgAKAAQABgAAAGQAAAAAAF4APAAUABAAAAAAADgANAAwAAAAAAAAACwAAAAoAAAAJAAgABwAAAAAAAAAAAAAAAAAAAAAAAAAGgAAAAAAAAAAAAAAAAAMAAAAAAAAAAAAAAAAAAgAAAAAABsABwBeAAAAAAAAATQAAABAAAAAUAAAAGwAAAAAAAEAAABAQQAAwEAAAEBAAADIQiwAAAAAAGDBAgAAAAIAAAAE////AAAKAAgAAAAAAAQACgAAAGZmfr4A////Fv///wAAAAABAAAABAAAABIAAABEQkhlbHZldGhhaWNhWC1NZWQAAAEAAAAMAAAACAAMAAQACAAIAAAACAAAAHwAAAA8AAAA4LiB4LmH4LiI4Liw4Liq4Lix4LmI4LiH4LiB4Lix4Lia4LiC4LmJ4Liy4Lin4Lia4LmI4Lit4Lii4LmGAAA2ACAAAAAcAAAAAAAYABcAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADAAAAAgABAA2AAAAAgAAABgAAAAcAAAAAADAQAAAAAEgAAAAAAC0QuD///8EAAYABAAAAAAACgAIAAUABgAHAAoAAAAAAAAABAAEAAQAAAA=",
    "h3": "vAEAAAAAAABEMyIRDAAAAAAABgAKAAQABgAAAGQAAAAAAF4APAAUABAAAAAAADgANAAwAAAAAAAAACwAAAAoAAAAJAAgABwAAAAAAAAAAAAAAAAAAAAAAAAAGgAAAAAAAAAAAAAAAAAMAAAAAAAAAAAAAAAAAAgAAAAAABsABwBeAAAAAAAAATQAAABAAAAAUAAAAGwAAAAAAAEAAABAQQAAwEAAAEBAAADIQiwAAAAAAGDBAgAAAAIAAAAY////AAAKAAgAAAAAAAQACgAAAGZmfr4U////Kv///wAAAAABAAAABAAAABIAAABEQkhlbHZldGhhaWNhWC1NZWQAAAEAAAAMAAAACAAMAAQACAAIAAAACAAAAGgAAAAnAAAA4LmC4LiU4Lii4LiX4Li14LmI4Lij4Liw4Lia4Li44Lin4LmI4LiyAAAANgAgAAAAHAAAAAAAGAAXABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAwAAAAIAAQANgAAAAIAAAAYAAAAHAAAAAAAwEAAAAABIAAAAAAAtELg////BAAGAAQAAAAAAAoACAAFAAYABwAKAAAAAAAAAAQABAAEAAAA",
    "h4": "xAEAAAAAAABEMyIRDAAAAAAABgAKAAQABgAAAGQAAAAAAF4APAAUABAAAAAAADgANAAwAAAAAAAAACwAAAAoAAAAJAAgABwAAAAAAAAAAAAAAAAAAAAAAAAAGgAAAAAAAAAAAAAAAAAMAAAAAAAAAAAAAAAAAAgAAAAAABsABwBeAAAAAAAAATQAAABAAAAAUAAAAGwAAAAAAAEAAABAQQAAwEAAAEBAAADIQiwAAAAAAGDBAgAAAAIAAAAQ////AAAKAAgAAAAAAAQACgAAAGZmfr4M////Iv///wAAAAABAAAABAAAABIAAABEQkhlbHZldGhhaWNhWC1NZWQAAAEAAAAMAAAACAAMAAQACAAIAAAACAAAAHAAAAAwAAAA4LmD4Lir4LmJ4LmB4Lif4LiZ4LmA4Lij4Liy4LmE4Lib4Liq4LmI4LiH4LiZ4LiwAAA2ACAAAAAcAAAAAAAYABcAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADAAAAAgABAA2AAAAAgAAABgAAAAcAAAAAADAQAAAAAEgAAAAAAC0QuD///8EAAYABAAAAAAACgAIAAUABgAHAAoAAAAAAAAABAAEAAQAAAA=",
}
TEXT = {"h1": "แล้วผู้หญิงคนนี้", "h2": "ก็จะสั่งกับข้าวบ่อยๆ", "h3": "โดยที่ระบุว่า", "h4": "ให้แฟนเราไปส่งนะ"}


def _ticks(seconds):
    return round(seconds * T)


def _audio_item(oid, start, end, source_in):
    span = end - start
    return f"""
  <AudioClipTrackItem ObjectID="{oid}"><ClipTrackItem>
    <TrackItem>{f"<Start>{_ticks(start)}</Start>" if start else ""}<End>{_ticks(end)}</End></TrackItem>
    <SubClip ObjectRef="{oid + 1}"/></ClipTrackItem></AudioClipTrackItem>
  <SubClip ObjectID="{oid + 1}"><Clip ObjectRef="{oid + 2}"/><Name>talk</Name></SubClip>
  <AudioClip ObjectID="{oid + 2}"><Clip><Source ObjectRef="{oid + 3}"/><InPoint>{_ticks(source_in)}</InPoint>
    <OutPoint>{_ticks(source_in + span)}</OutPoint></Clip></AudioClip>
  <AudioMediaSource ObjectID="{oid + 3}"><MediaSource><Media ObjectURef="m1"/></MediaSource></AudioMediaSource>"""


def _caption_item(oid, start, end, blob, empty=False):
    data = "" if empty else BLOB[blob]
    return f"""
  <CaptionDataClipTrackItem ObjectID="{oid}"><DataClipTrackItem><ClipTrackItem>
    <TrackItem>{f"<Start>{_ticks(start)}</Start>" if start else ""}<End>{_ticks(end)}</End></TrackItem>
    </ClipTrackItem></DataClipTrackItem>
    <BlockVector><BlockVectorItem Index="0" ObjectRef="{oid + 1}"/></BlockVector></CaptionDataClipTrackItem>
  <Block ObjectID="{oid + 1}"><FormattedTextData Encoding="base64" BinaryHash="{blob}">{data}</FormattedTextData></Block>"""


def project_xml(last_cue=(5.0, 6.0)):
    """Shorts: footage audio 0-4 s from source 10 s, then 4-8 s from source 30 s (a cut at 4 s).
    Captions: two cues inside the first piece, one across the cut, one inside the second piece."""
    cues = [(0.0, 1.44, "h1", False), (1.44, 3.28, "h2", True), (3.28, 4.32, "h3", False), (*last_cue, "h4", False)]
    return f"""<?xml version="1.0" encoding="UTF-8" ?>
<PremiereData Version="3">
  <Sequence ObjectUID="seq-1">
    <TrackGroups>
      <TrackGroup Index="0"><First>a</First><Second ObjectRef="21"/></TrackGroup>
      <TrackGroup Index="1"><First>d</First><Second ObjectRef="22"/></TrackGroup>
    </TrackGroups>
    <Name>Shorts</Name>
  </Sequence>
  <AudioTrackGroup ObjectID="21"><TrackGroup><Tracks><Track Index="0" ObjectURef="at"/></Tracks></TrackGroup></AudioTrackGroup>
  <DataTrackGroup ObjectID="22"><TrackGroup><Tracks><Track Index="0" ObjectURef="ct"/></Tracks></TrackGroup></DataTrackGroup>
  <AudioClipTrack ObjectUID="at"><ClipTrack><Track><Index>0</Index></Track>
    <ClipItems><TrackItems><TrackItem Index="0" ObjectRef="40"/><TrackItem Index="1" ObjectRef="50"/></TrackItems></ClipItems>
  </ClipTrack></AudioClipTrack>
  {_audio_item(40, 0.0, 4.0, 10.0)}
  {_audio_item(50, 4.0, 8.0, 30.0)}
  <Media ObjectUID="m1"><FilePath>F:\\Me\\Works\\{DAY}\\1. FOOTAGE\\TALK.wav</FilePath></Media>
  <CaptionDataClipTrack ObjectUID="ct"><DataClipTrack><ClipTrack><Track><Index>0</Index></Track>
    <ClipItems><TrackItems>{"".join(f'<TrackItem Index="{i}" ObjectRef="{60 + 2 * i}"/>' for i in range(len(cues)))}</TrackItems></ClipItems>
  </ClipTrack></DataClipTrack></CaptionDataClipTrack>
  {"".join(_caption_item(60 + 2 * i, *cue) for i, cue in enumerate(cues))}
  <Block ObjectID="99"><FormattedTextData Encoding="base64" BinaryHash="h2">{BLOB["h2"]}</FormattedTextData></Block>
</PremiereData>"""


def write_day(root, xml=None, name="final.prproj"):
    """A day folder: 40 s of footage audio, the agent's SRT with the first cue only, and the final."""
    day = root / DAY
    (day / "1. FOOTAGE").mkdir(parents=True, exist_ok=True)
    talk = day / "1. FOOTAGE" / "talk.wav"
    if not talk.exists():
        sf.write(talk, (np.random.default_rng(0).standard_normal(40 * 16000) * 0.1).astype(np.float32), 16000)
    srt = day / "4. PROJECTS" / "1. PREMIERE PRO" / "CutDeck" / "Shorts.srt"
    srt.parent.mkdir(parents=True, exist_ok=True)
    srt.write_text(f"1\n00:00:00,000 --> 00:00:01,440\n{TEXT['h1']}\n", encoding="utf-8")
    final = day / "4. PROJECTS" / "1. PREMIERE PRO" / name
    final.write_bytes(gzip.compress((xml or project_xml()).encode()))
    yesterday = time.time() - 86400
    os.utime(final, (yesterday, yesterday))
    return day, final


def test_reads_each_caption_with_its_text_and_sequence_time(tmp_path):
    _, final = write_day(tmp_path)
    assert read_captions(final) == [
        Cue("Shorts", 0, 0.0, 1.44, TEXT["h1"]),
        Cue("Shorts", 0, 1.44, 3.28, TEXT["h2"]),  # its block is empty: the text comes by BinaryHash
        Cue("Shorts", 0, 3.28, 4.32, TEXT["h3"]),
        Cue("Shorts", 0, 5.0, 6.0, TEXT["h4"]),
    ]


def test_maps_cues_to_source_time_groups_them_and_drops_one_across_a_cut(tmp_path):
    day, final = write_day(tmp_path)
    clips, dropped = gold_clips(final, day)
    assert dict(dropped) == {"straddles_cut": 1}
    first, second = clips
    assert first.media == str((day / "1. FOOTAGE" / "talk.wav").resolve())  # saved on F:, found by name
    assert (first.source_in, first.source_out, first.sequence, first.source) == (10.0, 13.28, "Shorts", "footage")
    assert [(c["text"], c["start_ms"], c["end_ms"], c["script"], c["in_agent_srt"]) for c in first.cues] == [
        (TEXT["h1"], 0, 1440, "thai", True), (TEXT["h2"], 1440, 3280, "thai", False)]
    assert (second.source_in, second.source_out) == (31.0, 32.0)
    assert [c["text"] for c in second.cues] == [TEXT["h4"]]


def test_a_cue_with_no_footage_file_left_is_dropped_as_media_missing(tmp_path):
    day, final = write_day(tmp_path)
    (day / "1. FOOTAGE" / "talk.wav").unlink()
    clips, dropped = gold_clips(final, day)
    assert clips == []
    assert dict(dropped) == {"media_missing": 3, "straddles_cut": 1}


def test_a_render_in_the_days_exports_is_a_source_marked_render(tmp_path):
    """20260521 - canada: the camera files are gone and the captions sit on a re-imported render."""
    day, final = write_day(tmp_path)
    (day / "5. EXPORTS").mkdir()
    (day / "1. FOOTAGE" / "talk.wav").rename(day / "5. EXPORTS" / "talk.wav")
    clips, dropped = gold_clips(final, day)
    assert dict(dropped) == {"straddles_cut": 1}
    assert [(c.media, c.source, c.source_in) for c in clips] == [
        (str((day / "5. EXPORTS" / "talk.wav").resolve()), "render", 10.0),
        (str((day / "5. EXPORTS" / "talk.wav").resolve()), "render", 31.0)]
