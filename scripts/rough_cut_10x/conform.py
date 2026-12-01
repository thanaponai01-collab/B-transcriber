"""Prototype: the Rough Cut copy compiled offline from the saved .prproj (no Premiere edits).

Every source clip minus the cuts, shifted left by what was cut before it, as unlinked pieces on the same
lane (what the clone route leaves), each a copy of its own source clip's objects (effects, channel mapping).

    python scripts/rough_cut_10x/conform.py SRC.prproj SOURCE_SEQ RESULT_NAME cuts.json DST.prproj
"""
import functools
import gzip
import json
import re
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from cutdeck import prproj_compile as pc  # noqa: E402

pc._object_text = functools.lru_cache(maxsize=None)(pc._object_text)  # one whole-file scan per prototype object


def _ticks(el, path, default=0):
    t = el.findtext(path)
    return int(t) if t else default


def tracks_of(comp, seq):
    out = {}
    for group_ref in seq.findall("TrackGroups/TrackGroup/Second"):
        group = comp.objs.ref(group_ref)
        if group is not None and group.tag in ("VideoTrackGroup", "AudioTrackGroup"):
            out[group.tag[0]] = [comp.objs.ref(t) for t in group.findall("TrackGroup/Tracks/Track")]
    return out["V"], out["A"]


def conform(src, source_seq, result_name, cuts, dst):
    t0 = time.perf_counter()
    xml = gzip.decompress(Path(src).read_bytes()).decode("utf-8")
    comp = pc._Compiler.from_xml(xml)
    seq = comp.sequence_by_name(source_seq)
    vtracks, atracks = tracks_of(comp, seq)

    def shift(t):
        return sum(min(b, t) - a for a, b in cuts if a < t)

    placed, n = {}, 0
    for track in vtracks + atracks:
        oids = []
        for ref in track.findall("ClipTrack/ClipItems/TrackItems/TrackItem"):
            item = comp.objs.ref(ref)
            start = _ticks(item, "ClipTrackItem/TrackItem/Start")
            end = _ticks(item, "ClipTrackItem/TrackItem/End")
            clip = comp.objs.ref(comp.objs.ref(item.find("ClipTrackItem/SubClip")).find("Clip"))
            src_in = _ticks(clip, "Clip/InPoint")
            cur = start
            segs = []
            for a, b in cuts:
                if b <= cur or a >= end:
                    continue
                if a > cur:
                    segs.append((cur, a))
                cur = max(cur, b)
            if cur < end:
                segs.append((cur, end))
            for a, b in segs:
                oids.append(comp.clone_track_item(item, in_ticks=src_in + (a - start), out_ticks=src_in + (b - start),
                                                  at_ticks=a - shift(a), disabled=_disabled(item), clip_name=None,
                                                  motion=None, effects=None, default_from_seq=source_seq))
                n += 1
        placed[id(track)] = oids
    t_clone = time.perf_counter() - t0

    out = comp.xml
    for track in vtracks + atracks:
        old = pc._uid_object_text(out, track)
        out = pc._replace_once(out, old, pc._patch_track_xml(old, placed[id(track)]), "track")
    old_seq = pc._uid_object_text(out, seq)
    new_seq = re.sub(r"\s*<PersistentGroupContainer\b[\s\S]*?</PersistentGroupContainer>",
                     "\n" + pc._build_links_block([]), old_seq, count=1)
    out = pc._replace_once(out, old_seq, new_seq, "sequence")
    out = out.replace(f"<Name>{source_seq}</Name>", f"<Name>{result_name}</Name>")
    new_id = str(uuid.uuid4())
    out = out.replace(seq.get("ObjectUID"), new_id)
    out = pc._replace_once(out, "</PremiereData>", "".join(f"\t{b}\n" for b in comp.appended) + "</PremiereData>", "end")
    Path(dst).write_bytes(gzip.compress(out.encode("utf-8"), compresslevel=1))
    return {"clips": n, "sequence_id": new_id, "clone_s": round(t_clone, 2), "total_s": round(time.perf_counter() - t0, 2)}


def _disabled(item):
    return item.findtext("ClipTrackItem/IsMuted") == "true"


if __name__ == "__main__":
    src, source_seq, result_name, cutfile, dst = sys.argv[1:6]
    cj = json.loads(Path(cutfile).read_text(encoding="utf-8"))
    tpf = int(cj["ticks_per_frame"])
    print(json.dumps(conform(src, source_seq, result_name, [(a * tpf, b * tpf) for a, b in cj["cuts_frames"]], dst)))
