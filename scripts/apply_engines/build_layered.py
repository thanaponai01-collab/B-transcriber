"""Build `layered test` in the open (copied) project and plan its cut list (cuts-layered.json).

V1/A1 the transcribed file, 0-120 s; V2/A2 a linked cover (15 s at 20 s); V3/A3 a clip at 150% speed
(6 s of media at 50 s); Motion Scale keyframes on V1 at 10 s and 40 s of media.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1])); sys.path.insert(0, str(HERE))
import bench  # noqa: E402

call = bench.call
S = 254016000000
import sqlite3  # noqa: E402
MEDIA = sqlite3.connect(r"E:\Me\5.Claude\Transcriber_v2\transcriber.db").execute(
    "select path from media where path like ? order by id desc", ("%IcCYWoeoWlc%",)).fetchone()[0]
PRESET = r"C:\Program Files\Adobe\Adobe Premiere Pro 2027\Settings\SequencePresets\Legacy\AVCHD\1080p\AVCHD 1080p25.sqpreset"
SEQ = "layered test"


def clips(track):
    r = call("read_timeline", sequence=SEQ, tracks=[track])
    return r["tracks"][0]["clips"]


bench.guard_copy()
call("create_sequence", name=SEQ, preset_path=PRESET)
call("open_sequence", sequence=SEQ)
call("place_media", media=MEDIA, at_ticks="0", v=0, a=0, sequence=SEQ)
v1, a1 = clips("V1")[0], clips("A1")[0]
call("edit_clips", sequence=SEQ, edits=[{"clip": c["id"], "op": "trim_out", "out_ticks": str(int(c["in_ticks"]) + 120 * S)} for c in (v1, a1)])
call("place_media", media=MEDIA, at_ticks=str(20 * S), v=1, a=1, sequence=SEQ)
v2, a2 = clips("V2")[0], clips("A2")[0]
call("edit_clips", sequence=SEQ, edits=[{"clip": c["id"], "op": "trim_out", "out_ticks": str(int(c["in_ticks"]) + 15 * S)} for c in (v2, a2)])
call("place_media", media=MEDIA, at_ticks=str(50 * S), v=2, a=2, sequence=SEQ)
v3, a3 = clips("V3")[0], clips("A3")[0]
call("edit_clips", sequence=SEQ, edits=[{"clip": c["id"], "op": "trim_out", "out_ticks": str(int(c["in_ticks"]) + 6 * S)} for c in (v3, a3)])
v3, a3 = clips("V3")[0], clips("A3")[0]
print(call("set_speed", sequence=SEQ, clips=[v3["id"], a3["id"]], speed=150))
v1 = clips("V1")[0]
for t, value in ((10, 100.0), (40, 130.0)):
    call("set_param", sequence=SEQ, clip=v1["id"], component=1, param=1, value=value, at_ticks=str(int(v1["in_ticks"]) + t * S))
r = call("read_timeline", sequence=SEQ, effects="params")
print(json.dumps({t["name"]: [(c["id"], c["start_ticks"], c["end_ticks"], c["speed"]) for c in t["clips"]] for t in r["tracks"]}, indent=0))
call("save_project")
