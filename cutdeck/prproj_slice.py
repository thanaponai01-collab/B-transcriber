"""prproj_slice.py — offline .prproj sequence slicer for cut_copy, arrange, and paste_pieces.

Clones existing clip subgraphs from a saved .prproj into a fresh donor sequence,
trimming <InPoint>/<OutPoint>/<Start>/<End> while preserving effects, masks, keyframes,
disabled state, FrameHold, label colours, N-way links, non-overlapping transitions, and markers.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import time
import uuid
from bisect import bisect_right
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from cutdeck._native_core import get_core
from cutdeck.prproj_compile import (
    _Compiler,
    _build_links_block,
    _collect_subgraph,
    _patch_track_xml,
    _replace_once,
    _set_clip_points,
    _set_track_item_timing,
)
from cutdeck.prproj_reader import PPRO_TICKS_PER_SECOND, _LazyObjects, _LazyRoot, _Objects, _sequence


def _link_object_xml_n(link_oid: str, item_oids: list[str]) -> str:
    refs = "\n".join(f'\t\t\t\t<TrackItem Index="{i}" ObjectRef="{oid}" />' for i, oid in enumerate(item_oids))
    return (
        f'<Link ObjectID="{link_oid}" ClassID="149d4ea5-a7d4-4b34-9bb7-16d783904bf2" Version="1">\n'
        '\t\t<TrackItemGroup Version="1">\n'
        '\t\t\t<TrackItems Version="1">\n'
        f"{refs}\n"
        "\t\t\t</TrackItems>\n"
        "\t\t</TrackItemGroup>\n"
        "\t</Link>\n"
    )


def _patch_track_xml_full(track_xml: str, clip_oids: list[str], trans_oids: list[str]) -> str:
    """Patch both <ClipItems> and <TransitionItems> on a track XML slice."""
    track_xml = _patch_track_xml(track_xml, clip_oids)
    if not trans_oids:
        return track_xml

    def _replace_trans_items(match: re.Match) -> str:
        body = re.sub(r"\n?\s*<TrackItems\b[\s\S]*?</TrackItems>", "", match.group(2))
        entries = "\n".join(f'\t\t\t\t\t<TrackItem Index="{i}" ObjectRef="{oid}" />' for i, oid in enumerate(trans_oids))
        block = f'\n\t\t\t\t<TrackItems Version="1">\n{entries}\n\t\t\t\t</TrackItems>'
        return f"{match.group(1)}{block}{body}{match.group(3)}"

    return re.sub(
        r"(<TransitionItems\b[^>]*>)([\s\S]*?)(</TransitionItems>)",
        _replace_trans_items,
        track_xml,
        count=1,
    )


def _track_groups(comp: _Compiler, seq_el: ET.Element) -> tuple[list[ET.Element], list[ET.Element], int | None]:
    video_tracks: list[ET.Element] = []
    audio_tracks: list[ET.Element] = []
    v_frame_rate: int | None = None
    for group_ref in seq_el.findall("TrackGroups/TrackGroup/Second"):
        group = comp.objs.ref(group_ref)
        if group is None:
            continue
        if group.tag == "VideoTrackGroup":
            fr = group.findtext("TrackGroup/FrameRate")
            if fr and fr.isdigit():
                v_frame_rate = int(fr)
            video_tracks = [comp.objs.ref(t) for t in group.findall("TrackGroup/Tracks/Track") if comp.objs.ref(t) is not None]
        elif group.tag == "AudioTrackGroup":
            audio_tracks = [comp.objs.ref(t) for t in group.findall("TrackGroup/Tracks/Track") if comp.objs.ref(t) is not None]
    return video_tracks, audio_tracks, v_frame_rate


def _locate_sequence(comp: _Compiler, sequence_name: str | None, sequence_id: str | None) -> ET.Element:
    if sequence_id:
        matches = [el for el in comp.root.findall("Sequence") if el.get("ObjectUID") == sequence_id]
        if len(matches) != 1:
            raise ValueError(f"expected one sequence with ObjectUID={sequence_id!r}, found {len(matches)}")
        return matches[0]
    if not sequence_name:
        raise ValueError("sequence_name or sequence_id is required")
    return comp.sequence_by_name(sequence_name)


def _check_result_name(comp: _Compiler, source_name: str, result_name: str) -> None:
    if not result_name or not isinstance(result_name, str) or not result_name.strip():
        raise ValueError("result_name is required")
    if result_name == source_name:
        raise ValueError(f"result_name must differ from source sequence ({source_name!r} is never edited)")
    if any(el.findtext("Name") == result_name for el in comp.root.findall("Sequence")):
        raise ValueError(f"a sequence named {result_name!r} already exists in the project")


def _clip_bounds(item_el: ET.Element) -> tuple[int, int]:
    start = int(item_el.findtext("ClipTrackItem/TrackItem/Start") or 0)
    end = int(item_el.findtext("ClipTrackItem/TrackItem/End") or 0)
    return start, end


def _trans_bounds(trans_el: ET.Element) -> tuple[int, int]:
    start = int(trans_el.findtext("TransitionTrackItem/TrackItem/Start") or 0)
    end = int(trans_el.findtext("TransitionTrackItem/TrackItem/End") or 0)
    return start, end


def _unsupported_reason(objs: _Objects, item_el: ET.Element) -> str | None:
    sub = objs.ref(item_el.find("ClipTrackItem/SubClip"))
    clip = objs.ref(sub.find("Clip")) if sub is not None else None
    if clip is None:
        return None
    src = objs.ref(clip.find("Clip/Source"))
    if src is not None and (src.tag == "SequenceSource" or src.find("SequenceSource/Sequence") is not None):
        return "a nested sequence"
    if clip.findtext("Clip/IsMulticam") == "true":
        return "a multicam clip"
    if clip.findtext("Clip/Reversed") == "true":
        return "reversed"
    speed_raw = clip.findtext("Clip/PlaybackSpeed") or clip.findtext("Clip/Speed")
    if speed_raw is not None:
        try:
            spd = float(speed_raw)
        except ValueError:
            return f"at unsupported speed {speed_raw!r}"
        if spd < 0:
            return "reversed"
        if abs(spd - 1.0) > 1e-6:
            return f"at {spd * 100:g}% speed"
    return None


def _overlaps_any(start: int, end: int, intervals: list[tuple[int, int]]) -> bool:
    if not intervals:
        return False
    starts = [a for a, _ in intervals]
    idx = bisect_right(starts, end - 1) - 1
    if idx < 0:
        return False
    return intervals[idx][1] > start


def _shift_for(t: int, cuts: list[tuple[int, int]], prefix: list[int]) -> int:
    if not cuts:
        return 0
    starts = [a for a, _ in cuts]
    idx = bisect_right(starts, t) - 1
    if idx < 0:
        return 0
    a, b = cuts[idx]
    if b <= t:
        return prefix[idx + 1]
    return prefix[idx] + (t - a)


def _keep_subranges(start: int, end: int, cuts: list[tuple[int, int]]) -> list[tuple[int, int, int]]:
    """Return surviving [(s, e, gap_idx), ...] in [start, end) outside cuts.

    ``gap_idx`` identifies which inter-cut gap (0..len(cuts)) the piece falls in, so linked
    items (including J/L-cuts) sharing the same inter-cut gap keep their link.
    """
    kept: list[tuple[int, int, int]] = []
    cursor = start
    gap_idx = 0
    for a, b in cuts:
        if b <= cursor:
            gap_idx += 1
            continue
        if a >= end:
            break
        if a > cursor:
            kept.append((cursor, min(a, end), gap_idx))
        if b > cursor:
            cursor = b
        gap_idx += 1
        if cursor >= end:
            break
    if cursor < end:
        kept.append((cursor, end, gap_idx))
    return kept


def _clone_track_item_exact(
    comp: _Compiler,
    item_el: ET.Element,
    *,
    in_ticks: int,
    out_ticks: int,
    at_ticks: int,
    end_ticks: int,
    disabled: bool,
    trans_id_map: dict[str, str] | None = None,
    keep_head: bool = False,
    keep_tail: bool = False,
) -> str:
    """Clone an existing VideoClipTrackItem / AudioClipTrackItem preserving all effects, masks,
    keyframes, FrameHold, TimeInterpolationType, label colours, and optional transition refs."""
    sub_el = comp.objs.ref(item_el.find("ClipTrackItem/SubClip"))
    clip_el = comp.objs.ref(sub_el.find("Clip")) if sub_el is not None else None
    if sub_el is None or clip_el is None:
        raise ValueError(f"clip item <{item_el.tag} ObjectID={item_el.get('ObjectID')}> is missing SubClip/Clip")

    chain_el = comp.objs.ref(item_el.find("ClipTrackItem/ComponentOwner/Components"))
    chain_order = _collect_subgraph(comp.objs, chain_el, chain_el.tag) if chain_el is not None else []
    all_els = [item_el, sub_el, clip_el, *chain_order]
    id_map = {el.get("ObjectID"): comp.alloc_oid() for el in all_els}
    if trans_id_map:
        for k, v in trans_id_map.items():
            id_map.setdefault(k, v)

    swap = lambda m: f'{m.group(1)}="{id_map.get(m.group(2), m.group(2))}"'
    cloned = {
        id_map[el.get("ObjectID")]: re.sub(r'(ObjectID|ObjectRef)="(\d+)"', swap, comp.object_text(el))
        for el in all_els
    }

    new_item_oid = id_map[item_el.get("ObjectID")]
    new_clip_oid = id_map[clip_el.get("ObjectID")]

    item_xml = cloned[new_item_oid]
    if not keep_head:
        item_xml = re.sub(r"\n?\s*<HeadTransition\b[^>]*/>", "", item_xml)
    if not keep_tail:
        item_xml = re.sub(r"\n?\s*<TailTransition\b[^>]*/>", "", item_xml)
    cloned[new_item_oid] = _set_track_item_timing(item_xml, comp.alloc_node_id(), at_ticks, end_ticks, disabled)
    cloned[new_clip_oid] = _set_clip_points(cloned[new_clip_oid], in_ticks, out_ticks)

    comp.appended.extend(cloned.values())
    return new_item_oid


def _clone_transition(comp: _Compiler, trans_el: ET.Element, new_start: int, new_end: int) -> str:
    order = _collect_subgraph(comp.objs, trans_el, trans_el.tag)
    id_map = {el.get("ObjectID"): comp.alloc_oid() for el in order}
    swap = lambda m: f'{m.group(1)}="{id_map.get(m.group(2), m.group(2))}"'
    cloned = {
        id_map[el.get("ObjectID")]: re.sub(r'(ObjectID|ObjectRef)="(\d+)"', swap, comp.object_text(el))
        for el in order
    }
    new_oid = id_map[trans_el.get("ObjectID")]
    tx = cloned[new_oid]
    tx = re.sub(r"\n?\s*<Start>\d+</Start>", "", tx, count=1)
    if new_start > 0:
        tx = re.sub(r"(\s*<End>)", f"\n\t\t\t\t<Start>{new_start}</Start>\\1", tx, count=1)
    tx = re.sub(r"<End>\d+</End>", f"<End>{new_end}</End>", tx, count=1)
    cloned[new_oid] = tx
    comp.appended.extend(cloned.values())
    return new_oid


def _clone_shifted_markers(
    comp: _Compiler,
    seq_el: ET.Element,
    seq_xml: str,
    transform_fn,
) -> str:
    """Clone sequence MarkerOwner/Markers, transforming or dropping each marker via ``transform_fn(t) -> int | None``."""
    mo_ref = seq_el.find("MarkerOwner/Markers")
    mo_el = comp.objs.ref(mo_ref)
    if mo_ref is None or mo_el is None:
        return seq_xml

    new_entries: list[str] = []
    idx = 0
    for entry in mo_el.findall("Markers/Marker"):
        m_el = comp.objs.ref(entry.find("Second"))
        raw = m_el.findtext("DVAMarker") if m_el is not None else None
        if m_el is None or not raw:
            continue
        data = json.loads(raw)
        dva = data.get("DVAMarker", {})
        t_val = dva.get("mStartTime", {}).get("ticks")
        if t_val is None:
            continue
        new_t = transform_fn(int(t_val))
        if new_t is None:
            continue

        new_guid = str(uuid.uuid4())
        dva["mMarkerID"] = new_guid
        dva["mStartTime"]["ticks"] = new_t
        new_m_oid = comp.alloc_oid()
        m_xml = comp.object_text(m_el)
        m_xml = re.sub(r'ObjectID="\d+"', f'ObjectID="{new_m_oid}"', m_xml, count=1)
        new_dva_text = escape(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
        m_xml = re.sub(r"<DVAMarker>[\s\S]*?</DVAMarker>", f"<DVAMarker>{new_dva_text}</DVAMarker>", m_xml, count=1)
        comp.appended.append(m_xml)

        new_entries.append(
            f'\t\t\t<Marker Version="1" Index="{idx}">\n'
            f"\t\t\t\t<First>{new_guid}</First>\n"
            f'\t\t\t\t<Second ObjectRef="{new_m_oid}" />\n'
            "\t\t\t</Marker>"
        )
        idx += 1

    new_markers_oid = comp.alloc_oid()
    mo_xml = comp.object_text(mo_el)
    mo_xml = re.sub(r'ObjectID="\d+"', f'ObjectID="{new_markers_oid}"', mo_xml, count=1)
    replacement = (
        f'<Markers Version="1">\n' + "\n".join(new_entries) + "\n\t\t</Markers>"
        if new_entries
        else '<Markers Version="1" />'
    )
    mo_xml = re.sub(
        r'<Markers\b(?![^>]*\bObjectID=)[^>]*?(?:/>|>[\s\S]*?</Markers>)',
        lambda _m: replacement,
        mo_xml,
        count=1,
    )
    comp.appended.append(mo_xml)

    old_ref = mo_ref.get("ObjectRef")
    new_seq_xml, n = re.subn(
        rf'(<MarkerOwner\b[\s\S]*?<Markers\s+ObjectRef="){re.escape(old_ref)}(")',
        rf"\g<1>{new_markers_oid}\g<2>",
        seq_xml,
        count=1,
    )
    if n != 1:
        raise ValueError(f"expected one MarkerOwner/Markers ObjectRef={old_ref!r}, replaced {n}")
    return new_seq_xml


def _finalize_donor(
    comp: _Compiler,
    dst: str | Path,
    target_el: ET.Element,
    target_name: str,
    result_name: str,
    edits: list[tuple[int, int, str]],
    links: list[tuple[str, list[str]]],
    *,
    in_place: bool = False,
) -> str:
    out_xml = comp.xml
    old_tag, new_tag = f"<Name>{escape(target_name)}</Name>", f"<Name>{escape(result_name)}</Name>"
    multi_same_name = sum(1 for el in comp.root.findall("Sequence") if el.findtext("Name") == target_name) > 1
    seq_start, seq_end = comp.uid_span(target_el)

    edits.sort(key=lambda e: e[0])
    parts: list[str] = []
    pos = 0
    for start, end, repl in edits:
        if start < pos:
            raise ValueError(f"overlapping XML span edit at {start} < {pos}")
        if not in_place and multi_same_name and start == seq_start and end == seq_end:
            repl = _replace_once(repl, old_tag, new_tag, "sequence Name")
        parts.append(out_xml[pos:start])
        parts.append(repl)
        pos = end
    parts.append(out_xml[pos:])
    out_xml = "".join(parts)

    old_id = target_el.get("ObjectUID")
    if in_place:
        new_id = old_id
    else:
        if not multi_same_name:
            if old_tag not in out_xml:
                raise ValueError(f"no {old_tag} to rename")
            out_xml = out_xml.replace(old_tag, new_tag)
        new_id = str(uuid.uuid4())
        out_xml = out_xml.replace(old_id, new_id)

    link_blocks = [_link_object_xml_n(oid, item_oids) for oid, item_oids in links]
    added_text = "".join(f"\t{blk}\n" for blk in [*comp.appended, *link_blocks])
    out_xml = _replace_once(out_xml, "</PremiereData>", added_text + "</PremiereData>", "</PremiereData>")

    core = get_core()
    if core is not None:
        core.write_gzip(str(dst), out_xml.encode("utf-8"), 1)
    else:
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        Path(dst).write_bytes(gzip.compress(out_xml.encode("utf-8"), compresslevel=1))
    return new_id


def backup_and_replace_prproj(
    src: str | Path,
    patched_tmp: str | Path,
    *,
    backup_dir: str | Path | None = None,
    keep_backups: int = 10,
) -> Path | None:
    """Copy ``src`` to ``backup_dir`` (pruning old backups) and atomically replace ``src`` with ``patched_tmp``."""
    src_path = Path(src)
    tmp_path = Path(patched_tmp)
    backup_path: Path | None = None
    if backup_dir is not None:
        bdir = Path(backup_dir)
        bdir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup_path = bdir / f"{src_path.stem}-{stamp}-{uuid.uuid4().hex[:6]}.prproj"
        shutil.copy2(src_path, backup_path)
        existing = sorted(bdir.glob("*.prproj"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in existing[keep_backups:]:
            try:
                old.unlink()
            except OSError:
                pass
    os.replace(tmp_path, src_path)
    return backup_path


def _patch_sequence_links(seq_xml: str, links: list[tuple[str, list[str]]]) -> str:
    blocks = _build_links_block([(oid, oids[0], oids[1]) for oid, oids in links])
    if "<PersistentGroupContainer" in seq_xml:
        return re.sub(
            r"\s*<PersistentGroupContainer\b[\s\S]*?</PersistentGroupContainer>",
            f"\n{blocks}",
            seq_xml,
            count=1,
        )
    return _replace_once(seq_xml, "<TrackGroups", f"{blocks}\n\t\t<TrackGroups", "<TrackGroups")


def _verify_sliced(
    comp: _Compiler,
    dst: str | Path,
    result_id: str,
    result_name: str,
    expected_v: dict[int, list[tuple[int, int, int, bool]]],
    expected_a: dict[int, list[tuple[int, int, int, bool]]],
    expected_links: list[list[str]],
) -> None:
    """Verify XML integrity and exact 0-tick read-back fidelity against expected clip specs."""
    problems: list[str] = []
    core = get_core()
    if core is not None and comp._doc is not None:
        src_dangling = set(comp._doc.dangling_refs())
        dst_doc = core.PrprojDoc.open(str(dst))
        if dst_doc.duplicate_oid_count:
            problems.append(f"duplicate ObjectID count: {dst_doc.duplicate_oid_count}")
        extra_dangling = set(dst_doc.dangling_refs()) - src_dangling
        if extra_dangling:
            problems.append(f"new dangling ObjectRef(s): {sorted(extra_dangling)}")
        dst_root = _LazyRoot(dst_doc)
        dst_objs = _LazyObjects(dst_doc)
        seqs = [el for el in dst_root.findall("Sequence") if el.get("ObjectUID") == result_id]
    else:
        src_dangling = {
            d.get("ObjectRef")
            for d in comp.root.iter()
            if d.get("ObjectRef") and d.get("ObjectRef") not in comp.objs.by_id
        }
        dst_root = ET.fromstring(gzip.decompress(Path(dst).read_bytes()).decode("utf-8"))
        ids = [el.get("ObjectID") for el in dst_root if el.get("ObjectID")]
        if len(ids) != len(set(ids)):
            problems.append(f"duplicate ObjectID count: {len(ids) - len(set(ids))}")

        dst_objs = _Objects(dst_root)
        extra_dangling = {
            d.get("ObjectRef")
            for d in dst_root.iter()
            if d.get("ObjectRef") and d.get("ObjectRef") not in dst_objs.by_id
        } - src_dangling
        if extra_dangling:
            problems.append(f"new dangling ObjectRef(s): {sorted(extra_dangling)}")

        seqs = [el for el in dst_root if el.tag == "Sequence" and el.get("ObjectUID") == result_id]
    if len(seqs) != 1 or seqs[0].findtext("Name") != result_name:
        problems.append(f"expected one sequence {result_name!r} with ObjectUID={result_id!r}, found {len(seqs)}")
        raise ValueError("sliced sequence failed verification: " + "; ".join(problems))

    seq = _sequence(dst_objs, seqs[0])
    for prefix, tracks, exp_map in (
        ("V", seq["video_tracks"], expected_v),
        ("A", seq["audio_tracks"], expected_a),
    ):
        for t_idx, track in enumerate(tracks):
            exp_list = sorted(exp_map.get(t_idx, []))
            got_list = track["clips"]
            if len(got_list) != len(exp_list):
                problems.append(f"{prefix}{t_idx + 1}: expected {len(exp_list)} clips, got {len(got_list)}")
                continue
            for c_idx, ((at_t, end_t, in_t, exp_dis), got) in enumerate(zip(exp_list, got_list)):
                for fname, exp_sec, got_sec in (
                    ("start", at_t / PPRO_TICKS_PER_SECOND, got["start"]),
                    ("end", end_t / PPRO_TICKS_PER_SECOND, got["end"]),
                    ("source_in", in_t / PPRO_TICKS_PER_SECOND, got["source_in"]),
                ):
                    if abs(exp_sec - got_sec) > 1e-9:
                        problems.append(f"{prefix}{t_idx + 1} clip {c_idx} {fname}: {got_sec} != {exp_sec}")
                if exp_dis != bool(got.get("disabled", False)):
                    problems.append(f"{prefix}{t_idx + 1} clip {c_idx} disabled mismatch")

    if problems:
        raise ValueError("sliced sequence failed verification: " + "; ".join(problems))


def _orig_links_by_item(seq_el: ET.Element, objs: _Objects) -> dict[str, str]:
    by_item: dict[str, str] = {}
    for link_ref in seq_el.findall("PersistentGroupContainer/LinkContainer/Links/Link"):
        link_el = objs.ref(link_ref)
        if link_el is None:
            continue
        l_oid = link_el.get("ObjectID")
        for ti in link_el.findall("TrackItemGroup/TrackItems/TrackItem"):
            ref = ti.get("ObjectRef")
            if ref and l_oid:
                by_item[ref] = l_oid
    return by_item


def slice_cuts(
    src: str | Path,
    dst: str | Path,
    *,
    sequence_name: str | None = None,
    result_name: str,
    cuts_frames: list[list[int] | tuple[int, int]],
    ticks_per_frame: int | str,
    sequence_id: str | None = None,
    verify: bool = False,
    in_place: bool = False,
) -> dict:
    """Apply frame cuts offline to a copy of ``sequence_name`` (or ``sequence_id``) in ``src``."""
    tpf = int(ticks_per_frame) if str(ticks_per_frame).isdigit() else 0
    if tpf <= 0:
        raise ValueError(f"ticks_per_frame must be a positive integer, got {ticks_per_frame!r}")

    cuts: list[tuple[int, int]] = []
    for i, c in enumerate(cuts_frames):
        if len(c) != 2 or not all(isinstance(x, int) and not isinstance(x, bool) for x in c):
            raise ValueError(f"cut {i + 1} must be [start_frame, end_frame]")
        a, b = c[0] * tpf, c[1] * tpf
        if a < 0 or b <= a:
            raise ValueError(f"cut {i + 1} is empty or negative: {c}")
        if cuts and a < cuts[-1][1]:
            raise ValueError(f"cut {i + 1} overlaps or precedes cut {i}")
        cuts.append((a, b))

    comp = _Compiler.from_path(src, index_prototypes=False)
    seq_el = _locate_sequence(comp, sequence_name, sequence_id)
    source_name = seq_el.findtext("Name") or ""
    if not in_place:
        _check_result_name(comp, source_name, result_name)

    video_tracks, audio_tracks, v_frame_rate = _track_groups(comp, seq_el)
    if v_frame_rate is not None and v_frame_rate != tpf:
        raise ValueError(f"cut list was built at {tpf} ticks/frame but sequence {source_name!r} is {v_frame_rate}")

    # Whole-plan refusal before cloning anything.
    for prefix, tracks in (("video", video_tracks), ("audio", audio_tracks)):
        for t_idx, track_el in enumerate(tracks):
            for r in track_el.findall("ClipTrack/ClipItems/TrackItems/TrackItem"):
                item_el = comp.objs.ref(r)
                if item_el is None:
                    continue
                s, e = _clip_bounds(item_el)
                if _overlaps_any(s, e, cuts):
                    why = _unsupported_reason(comp.objs, item_el)
                    if why:
                        raise ValueError(
                            f"clip on {prefix} track {t_idx + 1} at {s}..{e} is {why} and a cut lands inside it — refusing"
                        )
            for r in track_el.findall("ClipTrack/TransitionItems/TrackItems/TrackItem"):
                tr_el = comp.objs.ref(r)
                if tr_el is None or tr_el.find("TransitionTrackItem") is None:
                    continue
                s, e = _trans_bounds(tr_el)
                if _overlaps_any(s, e, cuts):
                    name = tr_el.findtext("TransitionTrackItem/DisplayName") or "transition"
                    raise ValueError(
                        f"{name} on {prefix} track {t_idx + 1} at {s}..{e} is a transition and a cut lands inside it — refusing"
                    )

    prefix = [0]
    for a, b in cuts:
        prefix.append(prefix[-1] + (b - a))

    orig_links = _orig_links_by_item(seq_el, comp.objs)
    link_groups: dict[tuple[str, int], list[str]] = {}
    edits: list[tuple[int, int, str]] = []
    expected_v: dict[int, list[tuple[int, int, int, bool]]] = {}
    expected_a: dict[int, list[tuple[int, int, int, bool]]] = {}
    v_count = a_count = splits = 0
    duration_ticks = 0

    for is_video, tracks in ((True, video_tracks), (False, audio_tracks)):
        for t_idx, track_el in enumerate(tracks):
            trans_id_map: dict[str, str] = {}
            trans_oids: list[str] = []
            for r in track_el.findall("ClipTrack/TransitionItems/TrackItems/TrackItem"):
                tr_el = comp.objs.ref(r)
                if tr_el is None or tr_el.find("TransitionTrackItem") is None:
                    continue
                ts, te = _trans_bounds(tr_el)
                sh = _shift_for(ts, cuts, prefix)
                new_t_oid = _clone_transition(comp, tr_el, ts - sh, te - sh)
                trans_id_map[tr_el.get("ObjectID")] = new_t_oid
                trans_oids.append(new_t_oid)

            clip_oids: list[str] = []
            for r in track_el.findall("ClipTrack/ClipItems/TrackItems/TrackItem"):
                item_el = comp.objs.ref(r)
                if item_el is None:
                    continue
                orig_oid = item_el.get("ObjectID")
                start, end = _clip_bounds(item_el)
                sub_el = comp.objs.ref(item_el.find("ClipTrackItem/SubClip"))
                clip_el = comp.objs.ref(sub_el.find("Clip")) if sub_el is not None else None
                if clip_el is None:
                    continue
                src_in = int(clip_el.findtext("Clip/InPoint") or 0)
                src_out = int(clip_el.findtext("Clip/OutPoint") or (src_in + (end - start)))
                disabled = item_el.findtext("ClipTrackItem/IsMuted") == "true"

                head_el = item_el.find("ClipTrackItem/HeadTransition")
                tail_el = item_el.find("ClipTrackItem/TailTransition")
                head_ref = head_el.get("ObjectRef") if head_el is not None else None
                tail_ref = tail_el.get("ObjectRef") if tail_el is not None else None

                kept = _keep_subranges(start, end, cuts) if _overlaps_any(start, end, cuts) else [(start, end, -1)]
                if len(kept) > 1:
                    splits += len(kept) - 1
                for s, e, gap_idx in kept:
                    new_start = s - _shift_for(s, cuts, prefix)
                    new_end = e - _shift_for(e, cuts, prefix)
                    if s == start and e == end:
                        new_in, new_out = src_in, src_out
                    else:
                        new_in = src_in + (s - start)
                        new_out = src_in + (e - start)
                    new_oid = _clone_track_item_exact(
                        comp,
                        item_el,
                        in_ticks=new_in,
                        out_ticks=new_out,
                        at_ticks=new_start,
                        end_ticks=new_end,
                        disabled=disabled,
                        trans_id_map=trans_id_map,
                        keep_head=(s == start and head_ref in trans_id_map),
                        keep_tail=(e == end and tail_ref in trans_id_map),
                    )
                    clip_oids.append(new_oid)
                    duration_ticks = max(duration_ticks, new_end)
                    exp_map = expected_v if is_video else expected_a
                    exp_map.setdefault(t_idx, []).append((new_start, new_end, new_in, disabled))
                    if is_video:
                        v_count += 1
                    else:
                        a_count += 1
                    if orig_oid in orig_links:
                        # For untouched clips (gap_idx == -1), use gap_idx=-1; for cut clips, match same gap.
                        link_groups.setdefault((orig_links[orig_oid], gap_idx), []).append(new_oid)

            t_start, t_end = comp.uid_span(track_el)
            edits.append((t_start, t_end, _patch_track_xml_full(comp.xml[t_start:t_end], clip_oids, trans_oids)))

    links = [(comp.alloc_oid(), oids) for oids in link_groups.values() if len(oids) >= 2]
    seq_start, seq_end = comp.uid_span(seq_el)
    seq_xml = _patch_sequence_links(comp.xml[seq_start:seq_end], links)
    seq_xml = _clone_shifted_markers(
        comp,
        seq_el,
        seq_xml,
        lambda t: None if any(a < t < b for a, b in cuts) else t - _shift_for(t, cuts, prefix),
    )
    edits.append((seq_start, seq_end, seq_xml))

    new_id = _finalize_donor(comp, dst, seq_el, source_name, result_name, edits, links, in_place=in_place)
    if verify:
        _verify_sliced(comp, dst, new_id, result_name, expected_v, expected_a, [oids for _, oids in links])

    removed_ticks = prefix[-1]
    return {
        "sequence_id": new_id,
        "name": result_name,
        "path": str(dst),
        "cuts": len(cuts),
        "removed_ticks": removed_ticks,
        "removed_seconds": round(removed_ticks / PPRO_TICKS_PER_SECOND, 3),
        "splits": splits,
        "video_clips": v_count,
        "audio_clips": a_count,
        "links": len(links),
        "duration_ticks": duration_ticks,
    }


def slice_arrange(
    src: str | Path,
    dst: str | Path,
    *,
    sequence_name: str,
    result_name: str,
    blocks: list[tuple[int, int]],
    verify: bool = False,
) -> dict:
    """Reorder contiguous ``blocks`` [(from_ticks, to_ticks), ...] offline onto a copy."""
    if len(blocks) < 2:
        raise ValueError("blocks must list 2 or more (from_ticks, to_ticks)")
    tiled = sorted(blocks)
    if any(t <= f for f, t in blocks) or any(a[1] != b[0] for a, b in zip(tiled, tiled[1:])):
        raise ValueError("blocks must cover one stretch contiguously with no gaps or overlaps")

    stretch_start, stretch_end = tiled[0][0], tiled[-1][1]
    dest_at = stretch_start
    block_shifts: list[tuple[int, int, int]] = []
    for f, t in blocks:
        block_shifts.append((f, t, dest_at - f))
        dest_at += t - f

    def _shift_for_span(s: int, e: int) -> int:
        if e <= stretch_start or s >= stretch_end:
            return 0
        for f, t, delta in block_shifts:
            if f <= s and e <= t:
                return delta
        raise ValueError(f"clip/transition {s}..{e} crosses a block boundary")

    comp = _Compiler.from_path(src, index_prototypes=False)
    seq_el = _locate_sequence(comp, sequence_name, None)
    _check_result_name(comp, sequence_name, result_name)
    video_tracks, audio_tracks, _ = _track_groups(comp, seq_el)

    orig_links = _orig_links_by_item(seq_el, comp.objs)
    link_groups: dict[str, list[str]] = {}
    edits: list[tuple[int, int, str]] = []
    expected_v: dict[int, list[tuple[int, int, int, bool]]] = {}
    expected_a: dict[int, list[tuple[int, int, int, bool]]] = {}
    v_count = a_count = 0
    duration_ticks = 0

    for is_video, tracks in ((True, video_tracks), (False, audio_tracks)):
        for t_idx, track_el in enumerate(tracks):
            trans_id_map: dict[str, str] = {}
            trans_entries: list[tuple[int, str]] = []
            for r in track_el.findall("ClipTrack/TransitionItems/TrackItems/TrackItem"):
                tr_el = comp.objs.ref(r)
                if tr_el is None or tr_el.find("TransitionTrackItem") is None:
                    continue
                ts, te = _trans_bounds(tr_el)
                delta = _shift_for_span(ts, te)
                new_t_oid = _clone_transition(comp, tr_el, ts + delta, te + delta)
                trans_id_map[tr_el.get("ObjectID")] = new_t_oid
                trans_entries.append((ts + delta, new_t_oid))

            clip_entries: list[tuple[int, str]] = []
            for r in track_el.findall("ClipTrack/ClipItems/TrackItems/TrackItem"):
                item_el = comp.objs.ref(r)
                if item_el is None:
                    continue
                orig_oid = item_el.get("ObjectID")
                start, end = _clip_bounds(item_el)
                delta = _shift_for_span(start, end)
                sub_el = comp.objs.ref(item_el.find("ClipTrackItem/SubClip"))
                clip_el = comp.objs.ref(sub_el.find("Clip")) if sub_el is not None else None
                if clip_el is None:
                    continue
                src_in = int(clip_el.findtext("Clip/InPoint") or 0)
                src_out = int(clip_el.findtext("Clip/OutPoint") or (src_in + (end - start)))
                disabled = item_el.findtext("ClipTrackItem/IsMuted") == "true"
                head_el = item_el.find("ClipTrackItem/HeadTransition")
                tail_el = item_el.find("ClipTrackItem/TailTransition")
                head_ref = head_el.get("ObjectRef") if head_el is not None else None
                tail_ref = tail_el.get("ObjectRef") if tail_el is not None else None

                new_start = start + delta
                new_end = end + delta
                new_oid = _clone_track_item_exact(
                    comp,
                    item_el,
                    in_ticks=src_in,
                    out_ticks=src_out,
                    at_ticks=new_start,
                    end_ticks=new_end,
                    disabled=disabled,
                    trans_id_map=trans_id_map,
                    keep_head=(head_ref in trans_id_map),
                    keep_tail=(tail_ref in trans_id_map),
                )
                clip_entries.append((new_start, new_oid))
                duration_ticks = max(duration_ticks, new_end)
                exp_map = expected_v if is_video else expected_a
                exp_map.setdefault(t_idx, []).append((new_start, new_end, src_in, disabled))
                if is_video:
                    v_count += 1
                else:
                    a_count += 1
                if orig_oid in orig_links:
                    link_groups.setdefault(orig_links[orig_oid], []).append(new_oid)

            clip_entries.sort(key=lambda p: p[0])
            trans_entries.sort(key=lambda p: p[0])
            t_start, t_end = comp.uid_span(track_el)
            edits.append((
                t_start,
                t_end,
                _patch_track_xml_full(
                    comp.xml[t_start:t_end],
                    [oid for _, oid in clip_entries],
                    [oid for _, oid in trans_entries],
                ),
            ))

    links = [(comp.alloc_oid(), oids) for oids in link_groups.values() if len(oids) >= 2]
    seq_start, seq_end = comp.uid_span(seq_el)
    seq_xml = _patch_sequence_links(comp.xml[seq_start:seq_end], links)

    def _move_marker(t: int) -> int:
        if t < stretch_start or t >= stretch_end:
            return t
        for f, tp, delta in block_shifts:
            if f <= t < tp:
                return t + delta
        return t

    seq_xml = _clone_shifted_markers(comp, seq_el, seq_xml, _move_marker)
    edits.append((seq_start, seq_end, seq_xml))

    new_id = _finalize_donor(comp, dst, seq_el, sequence_name, result_name, edits, links)
    if verify:
        _verify_sliced(comp, dst, new_id, result_name, expected_v, expected_a, [oids for _, oids in links])

    return {
        "sequence_id": new_id,
        "name": result_name,
        "path": str(dst),
        "video_clips": v_count,
        "audio_clips": a_count,
        "links": len(links),
        "duration_ticks": duration_ticks,
    }


def slice_pieces(
    src: str | Path,
    dst: str | Path,
    *,
    source_sequence: str,
    target_sequence: str,
    result_name: str,
    pieces: list[tuple[int, int]],
    at_ticks: int = 0,
    keep_target_clips: bool = True,
    verify: bool = False,
) -> dict:
    """Extract ``pieces`` [(from_ticks, to_ticks), ...] from ``source_sequence`` back-to-back
    into a copy of ``target_sequence`` starting at ``at_ticks``."""
    if not pieces or any(t <= f for f, t in pieces):
        raise ValueError("pieces must be non-empty (from_ticks, to_ticks) with to_ticks > from_ticks")
    ordered = sorted(pieces)
    if any(a[1] > b[0] for a, b in zip(ordered, ordered[1:])):
        raise ValueError("pieces must not overlap")
    if at_ticks < 0:
        raise ValueError("at_ticks must be >= 0")

    comp = _Compiler.from_path(src, index_prototypes=False)
    src_seq = _locate_sequence(comp, source_sequence, None)
    tgt_seq = _locate_sequence(comp, target_sequence, None)
    _check_result_name(comp, target_sequence, result_name)

    src_v, src_a, _ = _track_groups(comp, src_seq)
    tgt_v, tgt_a, _ = _track_groups(comp, tgt_seq)

    total_len = sum(t - f for f, t in pieces)
    paste_end = at_ticks + total_len
    orig_src_links = _orig_links_by_item(src_seq, comp.objs)

    v_placed: dict[int, list[tuple[int, str]]] = {}
    a_placed: dict[int, list[tuple[int, str]]] = {}
    expected_v: dict[int, list[tuple[int, int, int, bool]]] = {}
    expected_a: dict[int, list[tuple[int, int, int, bool]]] = {}
    link_groups: dict[tuple[str, int], list[str]] = {}

    # Check track counts and refuse unsupported speed/nested/multicam/reversed under piece spans.
    for is_video, tracks, tgt_tracks in ((True, src_v, tgt_v), (False, src_a, tgt_a)):
        kind_label = "video" if is_video else "audio"
        for t_idx, track_el in enumerate(tracks):
            for r in track_el.findall("ClipTrack/ClipItems/TrackItems/TrackItem"):
                item_el = comp.objs.ref(r)
                if item_el is None:
                    continue
                start, end = _clip_bounds(item_el)
                for f, t in pieces:
                    if start < t and end > f:
                        if t_idx >= len(tgt_tracks):
                            raise ValueError(
                                f"target sequence {target_sequence!r} has {len(tgt_tracks)} {kind_label} track(s), "
                                f"but source uses {kind_label} track {t_idx + 1}"
                            )
                        if start < f or end > t:
                            why = _unsupported_reason(comp.objs, item_el)
                            if why:
                                raise ValueError(
                                    f"clip on {kind_label} track {t_idx + 1} at {start}..{end} is {why} and a piece edge trims it"
                                )

    cursor = at_ticks
    for p_idx, (f, t) in enumerate(pieces):
        for is_video, tracks in ((True, src_v), (False, src_a)):
            placed = v_placed if is_video else a_placed
            exp_map = expected_v if is_video else expected_a
            for t_idx, track_el in enumerate(tracks):
                for r in track_el.findall("ClipTrack/ClipItems/TrackItems/TrackItem"):
                    item_el = comp.objs.ref(r)
                    if item_el is None:
                        continue
                    orig_oid = item_el.get("ObjectID")
                    start, end = _clip_bounds(item_el)
                    s, e = max(start, f), min(end, t)
                    if s >= e:
                        continue
                    sub_el = comp.objs.ref(item_el.find("ClipTrackItem/SubClip"))
                    clip_el = comp.objs.ref(sub_el.find("Clip")) if sub_el is not None else None
                    if clip_el is None:
                        continue
                    src_in = int(clip_el.findtext("Clip/InPoint") or 0)
                    src_out = int(clip_el.findtext("Clip/OutPoint") or (src_in + (end - start)))
                    disabled = item_el.findtext("ClipTrackItem/IsMuted") == "true"
                    new_start = cursor + (s - f)
                    new_end = cursor + (e - f)
                    if s == start and e == end:
                        new_in, new_out = src_in, src_out
                    else:
                        new_in = src_in + (s - start)
                        new_out = src_in + (e - start)
                    new_oid = _clone_track_item_exact(
                        comp,
                        item_el,
                        in_ticks=new_in,
                        out_ticks=new_out,
                        at_ticks=new_start,
                        end_ticks=new_end,
                        disabled=disabled,
                    )
                    placed.setdefault(t_idx, []).append((new_start, new_oid))
                    exp_map.setdefault(t_idx, []).append((new_start, new_end, new_in, disabled))
                    if orig_oid in orig_src_links:
                        link_groups.setdefault((orig_src_links[orig_oid], p_idx), []).append(new_oid)
        cursor += t - f

    # Keep existing target clips (trimmed around [at_ticks, paste_end) on tracks that received pieces).
    if keep_target_clips:
        orig_tgt_links = _orig_links_by_item(tgt_seq, comp.objs)
        tgt_cuts = [(at_ticks, paste_end)]
        for is_video, tracks in ((True, tgt_v), (False, tgt_a)):
            placed = v_placed if is_video else a_placed
            exp_map = expected_v if is_video else expected_a
            for t_idx, track_el in enumerate(tracks):
                has_pasted = bool(placed.get(t_idx))
                for r in track_el.findall("ClipTrack/ClipItems/TrackItems/TrackItem"):
                    item_el = comp.objs.ref(r)
                    if item_el is None:
                        continue
                    orig_oid = item_el.get("ObjectID")
                    start, end = _clip_bounds(item_el)
                    sub_el = comp.objs.ref(item_el.find("ClipTrackItem/SubClip"))
                    clip_el = comp.objs.ref(sub_el.find("Clip")) if sub_el is not None else None
                    if clip_el is None:
                        continue
                    src_in = int(clip_el.findtext("Clip/InPoint") or 0)
                    src_out = int(clip_el.findtext("Clip/OutPoint") or (src_in + (end - start)))
                    disabled = item_el.findtext("ClipTrackItem/IsMuted") == "true"

                    spans = (
                        [(s, e, g) for s, e, g in _keep_subranges(start, end, tgt_cuts)]
                        if has_pasted and start < paste_end and end > at_ticks
                        else [(start, end, -1)]
                    )
                    for s, e, g in spans:
                        new_in = src_in if (s == start and e == end) else src_in + (s - start)
                        new_out = src_out if (s == start and e == end) else src_in + (e - start)
                        new_oid = _clone_track_item_exact(
                            comp,
                            item_el,
                            in_ticks=new_in,
                            out_ticks=new_out,
                            at_ticks=s,
                            end_ticks=e,
                            disabled=disabled,
                        )
                        placed.setdefault(t_idx, []).append((s, new_oid))
                        exp_map.setdefault(t_idx, []).append((s, e, new_in, disabled))
                        if orig_oid in orig_tgt_links:
                            link_groups.setdefault((f"tgt:{orig_tgt_links[orig_oid]}", g), []).append(new_oid)

    edits: list[tuple[int, int, str]] = []
    v_count = a_count = 0
    for is_video, tracks, placed in ((True, tgt_v, v_placed), (False, tgt_a, a_placed)):
        for t_idx, track_el in enumerate(tracks):
            items_on_track = sorted(placed.get(t_idx, []), key=lambda p: p[0])
            if is_video:
                v_count += len(items_on_track)
            else:
                a_count += len(items_on_track)
            t_start, t_end = comp.uid_span(track_el)
            edits.append((t_start, t_end, _patch_track_xml(comp.xml[t_start:t_end], [oid for _, oid in items_on_track])))

    links = [(comp.alloc_oid(), oids) for oids in link_groups.values() if len(oids) >= 2]
    seq_start, seq_end = comp.uid_span(tgt_seq)
    seq_xml = _patch_sequence_links(comp.xml[seq_start:seq_end], links)
    if not keep_target_clips:
        seq_xml = _clone_shifted_markers(comp, tgt_seq, seq_xml, lambda _t: None)
    edits.append((seq_start, seq_end, seq_xml))

    new_id = _finalize_donor(comp, dst, tgt_seq, target_sequence, result_name, edits, links)
    if verify:
        _verify_sliced(comp, dst, new_id, result_name, expected_v, expected_a, [oids for _, oids in links])

    return {
        "sequence_id": new_id,
        "name": result_name,
        "path": str(dst),
        "pieces": len(pieces),
        "length_ticks": str(total_len),
        "video_clips": v_count,
        "audio_clips": a_count,
        "links": len(links),
    }
