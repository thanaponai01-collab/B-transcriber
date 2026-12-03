"""Live proof for the CutDeck Frame plugin (issue 308) on a scratch sequence. Premiere must be
running with the plugin ticked under Preferences > Playback, the CutDeck panel connected, and
Premiere in front (Premiere pushes nothing in the background while "Disable video output when in
the background" is ticked).

    python tools/native-transmit/live_proof.py latency  SEQUENCE OUT_DIR [N]
    python tools/native-transmit/live_proof.py compare  SEQUENCE OUT_DIR [N]
    python tools/native-transmit/live_proof.py correct  SEQUENCE OUT_DIR
    python tools/native-transmit/live_proof.py readframe SEQUENCE OUT_DIR [N]
    python tools/native-transmit/live_proof.py playback SEQUENCE OUT_DIR X Y W H [SECONDS]
    python tools/native-transmit/live_proof.py reader-loop

`playback` counts distinct pictures in a screen region of the Program Monitor (X Y W H in
physical pixels) while Premiere plays: it works the same with the plugin on or off.
`reader-loop` reads frames until killed (the safety check kills it mid-playback).
"""

import ctypes
import hashlib
import json
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import psutil
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cutdeck import premiere_ui, screenshot  # noqa: E402
from cutdeck.transmit_reader import TransmitReader  # noqa: E402
from pp import pp  # noqa: E402

TICKS_PER_FRAME = 8467200000  # 30 fps
CDV = ROOT / ".claude" / "skills" / "verify-cutdeck" / "scripts" / "cdv.py"
u = ctypes.windll.user32


def premiere_front() -> None:
    h = screenshot.premiere_window()
    if u.IsIconic(h):
        u.ShowWindow(h, 9)
    if u.GetForegroundWindow() != h:
        premiere_ui.press(0x12)  # lets SetForegroundWindow through; a second tap would open the menu bar
        u.SetForegroundWindow(h)
        time.sleep(0.4)
    if u.GetForegroundWindow() != h:
        sys.exit("Premiere is not in front")


def open_reader() -> TransmitReader:
    reader = TransmitReader.open()
    if reader is None or not reader.active:
        sys.exit("CutDeck Frame is not publishing: is it ticked under Preferences > Playback?")
    return reader


def rgb(frame) -> np.ndarray:
    return np.frombuffer(frame.bgra, np.uint8).reshape(frame.height, frame.width, 4)[:, :, 2::-1]


def summary(values: list[float]) -> dict:
    v = sorted(values)
    return {"n": len(v), "p50": round(statistics.median(v), 3), "p90": round(v[int(0.9 * len(v)) - 1], 3),
            "min": round(v[0], 3), "max": round(v[-1], 3)}


def seek(reader: TransmitReader, sequence: str, ticks: int):
    before = reader.published
    start = time.perf_counter()
    pp.set_playhead(sequence=sequence, ticks=str(ticks))
    returned = time.perf_counter()
    frame = reader.wait_for_new_frame(before, timeout_s=2.0, ticks=ticks)
    seen = time.perf_counter()
    return frame, (returned - start) * 1000, (seen - start) * 1000


def latency(sequence: str, out: Path, n: int) -> dict:
    premiere_front()
    reader = open_reader()
    me = psutil.Process()
    targets = [f * TICKS_PER_FRAME for f in random.Random(308).sample(range(0, 175), n)]
    rows, reads, seeks, exports_jpg, exports_png = [], [], [], [], []
    written = 0
    for ticks in targets:
        frame, call_ms, seen_ms = seek(reader, sequence, ticks)
        if frame is None or not frame.full_frame_still:
            rows.append({"ticks": ticks, "fresh": False})
            continue
        io = me.io_counters().write_bytes
        t = time.perf_counter()
        again = reader.latest()
        read_ms = (time.perf_counter() - t) * 1000
        written += me.io_counters().write_bytes - io
        same = again is not None and again.frame_no == frame.frame_no and again.ticks == ticks
        reads.append(read_ms)
        seeks.append(seen_ms)
        rows.append({"ticks": ticks, "fresh": True, "frame_no": frame.frame_no, "set_playhead_ms": round(call_ms, 2),
                     "seek_to_frame_ms": round(seen_ms, 2), "read_ms": round(read_ms, 3), "reread_same_frame": same,
                     "frame_age_at_read_ms": round(time.perf_counter() * 1e6 / 1e3 - again.written_us / 1e3, 2)
                     if again else None})
        t = time.perf_counter()
        pp.export_frame(sequence=sequence, ticks=str(ticks))
        exports_jpg.append((time.perf_counter() - t) * 1000)
        t = time.perf_counter()
        pp.export_frame(sequence=sequence, ticks=str(ticks), format="png")
        exports_png.append((time.perf_counter() - t) * 1000)
        time.sleep(0.2)
    result = {
        "read_1080p_ms": summary(reads),
        "bytes_written_by_reads": written,
        "set_playhead_to_fresh_frame_ms": summary(seeks),
        "export_frame_jpg_ms": summary(exports_jpg),
        "export_frame_png_ms": summary(exports_png),
        "fresh": sum(r["fresh"] for r in rows),
        "asked": len(rows),
        "rows": rows,
    }
    (out / "latency.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    reader.close()
    return {k: v for k, v in result.items() if k != "rows"}


def compare(sequence: str, out: Path, n: int) -> dict:
    """Seek-to-fresh-frame vs export_frame on the same ticks, each timed only when it is the
    first to touch its tick; two passes swap which side goes first, so both sides get every tick
    cold and the order alternates within a pass."""
    premiere_front()
    reader = open_reader()
    targets = [f * TICKS_PER_FRAME for f in random.Random(308).sample(range(0, 175), n)]
    rows = []
    for run in range(2):
        for i, ticks in enumerate(targets):
            transmit_first = (i + run) % 2 == 0
            for side in ("transmit", "export") if transmit_first else ("export", "transmit"):
                t = time.perf_counter()
                if side == "transmit":
                    frame, _, _ = seek(reader, sequence, ticks)
                    ok = frame is not None and frame.full_frame_still
                else:
                    ok = Path(pp.export_frame(sequence=sequence, ticks=str(ticks))["path"]).exists()
                ms = (time.perf_counter() - t) * 1000
                if (side == "transmit") == transmit_first:
                    rows.append({"run": run, "ticks": ticks, "side": side, "ok": ok, "ms": round(ms, 2)})
            time.sleep(0.2)
    result = {side: summary([r["ms"] for r in rows if r["side"] == side and r["ok"]]) for side in ("transmit", "export")}
    result["errors"] = sum(not r["ok"] for r in rows)
    (out / "compare.json").write_text(json.dumps({**result, "rows": rows}, indent=1), encoding="utf-8")
    reader.close()
    return result


def readframe(sequence: str, out: Path, n: int) -> dict:
    """cutdeck.program_frame.read_frame against export_frame's PNG of the same frame, across seeks,
    a second read on the same tick, and edits that change the picture at the playhead; timed
    against export_frame + decode, the way a caller that wants pixels gets them today."""
    from cutdeck.program_frame import read_frame
    from pp import call

    pp.open_sequence(sequence=sequence)
    clip = pp.read_timeline(sequence=sequence, tracks=["V1"])["tracks"][0]["clips"][0]["id"]
    rng = random.Random(3081)
    rows = []
    for i in range(n):
        ticks = str(rng.randrange(0, 175) * TICKS_PER_FRAME)
        for step in ("seek", "same tick", "after edit", "after undo edit"):
            if step == "after edit":
                pp.edit_clips(sequence=sequence, edits=[{"clip": clip, "op": "disable"}]) if i % 2 else                     pp.set_param(sequence=sequence, clip=clip, component=1, param=1, value=60 + i)
            elif step == "after undo edit":
                pp.edit_clips(sequence=sequence, edits=[{"clip": clip, "op": "enable"}]) if i % 2 else                     pp.set_param(sequence=sequence, clip=clip, component=1, param=1, value=100)
            if step.startswith("after"):  # move off and back, so the read is a seek
                pp.set_playhead(sequence=sequence, ticks=str(int(ticks) + TICKS_PER_FRAME))
            t = time.perf_counter()
            image, via = read_frame(call, sequence, ticks)
            read_ms = (time.perf_counter() - t) * 1000
            t = time.perf_counter()
            path = pp.export_frame(sequence=sequence, ticks=ticks, format="png")["path"]
            ref = np.asarray(Image.open(path).convert("RGBA"))
            export_ms = (time.perf_counter() - t) * 1000
            got = np.asarray(image)
            rows.append({"step": step, "ticks": ticks, "via": via, "read_ms": round(read_ms, 1),
                         "export_and_decode_ms": round(export_ms, 1),
                         "mae": round(float(np.abs(got.astype(np.int16) - ref).mean()), 4) if got.shape == ref.shape else None})
    steps = sorted({r["step"] for r in rows})
    result = {
        "reads": len(rows),
        "from_memory_by_step": {k: f'{sum(r["via"] == "transmit" for r in rows if r["step"] == k)}/{sum(r["step"] == k for r in rows)}' for k in steps},
        "not_equal_to_export_frame": [r for r in rows if r["mae"] != 0],
        "read_ms_from_memory": summary([r["read_ms"] for r in rows if r["via"] == "transmit"]),
        "read_ms_fallback": summary([r["read_ms"] for r in rows if r["via"] != "transmit"]),
        "export_and_decode_ms": summary([r["export_and_decode_ms"] for r in rows]),
    }
    (out / "readframe.json").write_text(json.dumps({**result, "rows": rows}, indent=1), encoding="utf-8")
    return result


def cdv_call(command: str, args: dict) -> dict:
    done = subprocess.run([sys.executable, str(CDV), "call", command, json.dumps(args)], capture_output=True,
                          text=True, encoding="utf-8", check=True, cwd=ROOT)
    return json.loads(done.stdout[done.stdout.index("{"):])


def correct(sequence: str, out: Path) -> list[dict]:
    premiere_front()
    reader = open_reader()
    rows = []
    for ticks in [f * TICKS_PER_FRAME for f in (0, 37, 60, 101, 149)]:
        frame, _, _ = seek(reader, sequence, ticks)
        if frame is None:
            rows.append({"ticks": ticks, "frame": None})
            continue
        push = rgb(frame)
        Image.fromarray(push).save(out / f"transmit-{ticks}.png")
        exported = cdv_call("export_frame", {"sequence": sequence, "ticks": str(ticks), "format": "png"})
        ref = np.asarray(Image.open(exported["path"]).convert("RGB"))
        diff = np.abs(push.astype(np.int16) - ref.astype(np.int16))
        rows.append({
            "ticks": ticks, "frame_no": frame.frame_no, "timeline_id": frame.timeline_id,
            "size": [frame.width, frame.height], "export_size": [ref.shape[1], ref.shape[0]],
            "mae": round(float(diff.mean()), 4), "max_abs": int(diff.max()),
            "transmit_pixels_sha256": hashlib.sha256(np.ascontiguousarray(push).tobytes()).hexdigest(),
            "export_pixels_sha256": hashlib.sha256(np.ascontiguousarray(ref).tobytes()).hexdigest(),
            "export_path": exported["path"],
        })
    (out / "correct.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    reader.close()
    return rows


def playback(sequence: str, out: Path, x: int, y: int, w: int, h: int, seconds: float) -> dict:
    sys.path.insert(0, str(Path(__file__).parent))
    u.SetProcessDPIAware()
    from screen_region import Region

    region = Region(x, y, w, h)
    pp.set_playhead(sequence=sequence, ticks="0")
    premiere_front()
    reader = TransmitReader.open()
    pushed0 = reader.published if reader else None
    still = region.grab()
    for _ in range(3):
        premiere_ui.press(0x20)
        moved = time.perf_counter() + 1.0
        while time.perf_counter() < moved and region.grab() == still:
            pass
        if region.grab() != still:
            break
    else:
        sys.exit("playback did not start")
    start, last, changes, samples = time.perf_counter(), region.grab(), 0, 0
    while time.perf_counter() - start < seconds:
        picture = region.grab()
        samples += 1
        changes += picture != last
        last = picture
    elapsed = time.perf_counter() - start
    premiere_ui.press(0x20)
    result = {
        "plugin_mapping": reader is not None,
        "plugin_active": bool(reader and reader.active),
        "seconds": round(elapsed, 3),
        "screen_samples_per_s": round(samples / elapsed, 1),
        "monitor_pictures_per_s": round(changes / elapsed, 2),
        "pushes_per_s": round((reader.published - pushed0) / elapsed, 2) if reader else None,
    }
    if reader:
        reader.close()
    name = "playback-on.json" if result["plugin_active"] else "playback-off.json"
    with open(out / name, "a", encoding="utf-8") as f:
        f.write(json.dumps(result) + "\n")
    return result


def reader_loop() -> None:
    reader = open_reader()
    print("reading", flush=True)
    while True:
        reader.latest()


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "reader-loop":
        reader_loop()
    sequence, out = sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    if command == "latency":
        report = latency(sequence, out, int(sys.argv[4]) if len(sys.argv) > 4 else 30)
    elif command == "readframe":
        report = readframe(sequence, out, int(sys.argv[4]) if len(sys.argv) > 4 else 8)
    elif command == "compare":
        report = compare(sequence, out, int(sys.argv[4]) if len(sys.argv) > 4 else 30)
    elif command == "correct":
        report = correct(sequence, out)
    elif command == "playback":
        x, y, w, h = map(int, sys.argv[4:8])
        report = playback(sequence, out, x, y, w, h, float(sys.argv[8]) if len(sys.argv) > 8 else 4.0)
    else:
        sys.exit(__doc__)
    print(json.dumps(report, indent=1))
