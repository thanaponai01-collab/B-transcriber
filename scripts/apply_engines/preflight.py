"""Preflight for the menu engines: refuse, by name, a copy whose tracks a menu edit would treat unevenly.

Sequence > Extract / Add Edit act on targeted tracks, ripple by sync lock, and follow the selection;
UXP reads none of the first two, so the copy is saved and its .prproj read (track Properties).

    python scripts/apply_engines/preflight.py SEQUENCE        # saves the open (copied) project
    python scripts/apply_engines/preflight.py props FILE SEQ  # every track's saved Properties, for finding fields
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1])); sys.path.insert(0, str(HERE))
from cutdeck import prproj_reader  # noqa: E402

_orig_track = prproj_reader._track


def _track_with_props(objs, track):
    out = _orig_track(objs, track)
    t = track.find("ClipTrack/Track")
    props = t.find("Node/Properties")
    out["props"] = {c.tag: c.text for c in props} if props is not None else {}
    out["fields"] = {c.tag: c.text for c in t if c.text and c.text.strip() and len(c) == 0}
    return out


prproj_reader._track = _track_with_props
SYNC_LOCK_OFF = ("fields", "IsSyncLocked", "false")  # saved on the Track when its sync lock is off (live diff, 2026-12-01)


def tracks(path, name):
    s = [s for s in prproj_reader.read_project(path)["sequences"] if s["name"] == name]
    if len(s) != 1:
        raise SystemExit(f"{len(s)} sequences named {name!r}")
    return [("V", t) for t in s[0]["video_tracks"]] + [("A", t) for t in s[0]["audio_tracks"]]


def problems(path, name, selected_ids):
    out = []
    for kind, t in tracks(path, name):
        label = f"{kind}{t['index'] + 1}"
        if t["props"].get("MZ.TrackTargeted") != "1":  # absent = untargeted (V5-V7, A8-A11 of the real Short, grey in the header)
            out.append(f"track {label} is not targeted")
        if SYNC_LOCK_OFF:
            where, key, value = SYNC_LOCK_OFF
            if t[where].get(key) == value:
                out.append(f"sync lock is off on track {label}")
    for cid in selected_ids:
        out.append(f"clip {cid} is selected")
    return out


def check(sequence):
    import bench
    bench.guard_copy()
    path = bench.call("save_project")["path"].replace("\\\\?\\", "")
    sel = [c["id"] for t in bench.call("read_timeline", sequence=sequence)["tracks"] for c in t["clips"] if c.get("selected")]
    p = problems(path, sequence, sel)
    if p:
        raise SystemExit("preflight refused: " + "; ".join(p))
    return "preflight passed"


if __name__ == "__main__":
    if sys.argv[1] == "props":
        for kind, t in tracks(sys.argv[2], sys.argv[3]):
            print(kind, t["index"], json.dumps(t["props"]), json.dumps(t["fields"]))
    else:
        print(check(sys.argv[1]))
