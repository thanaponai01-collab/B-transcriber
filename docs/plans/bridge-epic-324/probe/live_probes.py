"""THROWAWAY live probes for issue 324 (a: Suite3/ColorGrade, b: panel focus, c: batch, d: callbacks).

Run from anywhere: python live_probes.py <b|a|c|d> <evidence_dir>
Uses the main checkout's helper (UXP read-backs) and pipes. Never sends Undo or a history step.
Each probe refuses to start unless the open project is a scratch copy and Premiere is not foreground.
"""
import ctypes
import ctypes.wintypes as W
import json
import sys
import time
from pathlib import Path

MAIN = Path(r"E:\Me\5.Claude\Transcriber_v2")
sys.path.insert(0, str(MAIN))
sys.path.insert(0, str(Path(__file__).parent))
from cutdeck import native_bridge  # noqa: E402  v0.1 pipe CutDeckNative
from pp import pp  # noqa: E402

u = ctypes.windll.user32


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("dwTime", W.DWORD)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("flags", W.DWORD), ("hwndActive", W.HWND), ("hwndFocus", W.HWND),
                ("hwndCapture", W.HWND), ("hwndMenuOwner", W.HWND), ("hwndMoveSize", W.HWND),
                ("hwndCaret", W.HWND), ("rcCaret", W.RECT)]


def text(h):
    if not h:
        return None
    buf = ctypes.create_unicode_buffer(256)
    u.GetWindowTextW(h, buf, 256)
    cls = ctypes.create_unicode_buffer(128)
    u.GetClassNameW(h, cls, 128)
    return f"{buf.value!r} <{cls.value}>"


def premiere_hwnd():
    found = []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        buf = ctypes.create_unicode_buffer(512)
        u.GetWindowTextW(h, buf, 512)
        if u.IsWindowVisible(h) and buf.value.startswith("Adobe Premiere"):
            found.append((h, buf.value))
        return True

    u.EnumWindows(cb, 0)
    return found[0] if found else (None, None)


def state():
    li = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    u.GetLastInputInfo(ctypes.byref(li))
    fg = u.GetForegroundWindow()
    ph, title = premiere_hwnd()
    gti = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    tid = u.GetWindowThreadProcessId(ph, None) if ph else 0
    ok = bool(tid and u.GetGUIThreadInfo(tid, ctypes.byref(gti)))
    return {"t": time.time(), "foreground": fg, "foreground_text": text(fg), "last_input": li.dwTime,
            "premiere": ph, "premiere_title": title,
            "premiere_focus": gti.hwndFocus if ok else None, "premiere_focus_text": text(gti.hwndFocus) if ok else None,
            "premiere_active": gti.hwndActive if ok else None}


import os
COPY = os.environ["PROBE_COPY"]  # exact .prproj path of this run's own fixture copy


def guard():
    s = state()
    title = s["premiere_title"] or ""
    stem = Path(COPY).stem
    if stem not in title:
        raise SystemExit(f"refusing: active project is not {stem}: {title}")
    lp = pp.list_project()
    if lp["path"].removeprefix("\\\\?\\").lower() != COPY.lower():
        raise SystemExit(f"refusing: UXP sees {lp['path']}, not {COPY}")
    if s["foreground"] == s["premiere"]:
        raise SystemExit("refusing: Premiere is the foreground window; put another app in front first")
    return s


def bracket(label, fn):
    before = state()
    t0 = time.perf_counter()
    try:
        result, error = fn(), None
    except Exception as e:  # noqa: BLE001 probe records every outcome
        result, error = None, f"{type(e).__name__}: {e}"
    ms = (time.perf_counter() - t0) * 1000
    time.sleep(0.4)
    after = state()
    if Path(COPY).stem not in (after["premiere_title"] or ""):
        raise SystemExit(f"STOP: active project changed after {label}: {after['premiere_title']}")
    return {"label": label, "ms": round(ms, 2), "result": result, "error": error,
            "foreground_unchanged": before["foreground"] == after["foreground"],
            "last_input_unchanged": before["last_input"] == after["last_input"],
            "premiere_focus_before": before["premiere_focus_text"], "premiere_focus_after": after["premiere_focus_text"],
            "before": before, "after": after}


def flush(out, name, rows):
    (out / name).write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")


def run_cmd(context, command):
    return native_bridge.call("cmd.run", context=context, command=command)


def video_tracks(tl):
    return [t for t in tl["tracks"] if t["kind"] == "video"]


def selection():
    tl = pp.read_timeline()
    return {"selected": sum(c["selected"] for t in tl["tracks"] for c in t["clips"])}


def probe_b(out):
    """Panel focus via uif.window.* with Premiere in the background."""
    rows = {"start": guard()}
    tl0 = pp.read_timeline(tracks=["V1"])
    rows["active_sequence_start"] = (tl0.get("name"), tl0.get("sequence_id"))
    pp.open_sequence(sequence=tl0["name"])
    tl = pp.read_timeline()
    clip = next(c for t in video_tracks(tl) for c in t["clips"])
    mid = str((int(clip["start_ticks"]) + int(clip["end_ticks"])) // 2)
    pp.set_playhead(ticks=mid)
    pp.select_clips(clips=[])
    ctl = bracket("control: select at playhead after open_sequence", lambda: run_cmd("global", "cmd.tlnav.select.clip.at.playhead"))
    ctl["selection_after"] = selection()
    rows["control"] = ctl
    flush(out, "probe_b.json", rows)
    print("control", ctl["selection_after"], ctl["foreground_unchanged"], ctl["last_input_unchanged"])
    pp.select_clips(clips=[])
    if ctl["selection_after"]["selected"] < 1:
        raise SystemExit("control failed: select-at-playhead selected nothing with timeline focus; probe b is unreadable")
    panels = ["Timelines", "Program Monitors", "Effect Controls", "Source Monitors", "Projects", "Audio Mixers",
              "Properties2", "Scopes", "MarkerList", "Effects", "Color Controls"]
    for form in ("", ".0.0"):
        for p in panels:
            cid = f"uif.window.{p}{form}"
            row = bracket(cid, lambda cid=cid: run_cmd("global", cid))
            row["shot"] = pp.screenshot().get("path")
            tl = pp.read_timeline(tracks=["V1"])
            row["active_sequence_after"] = (tl.get("name"), tl.get("sequence_id"))
            rows[cid] = row
            flush(out, "probe_b.json", rows)
            print(cid, row["error"], row["foreground_unchanged"], row["last_input_unchanged"], row["premiere_focus_after"])
    # Behaviour: a timeline-only command works only when the timeline panel has focus.
    pp.set_playhead(ticks=mid)
    behaviour = {}
    for p in ("Program Monitors", "Timelines", "Effect Controls", "Timelines"):
        pp.select_clips(clips=[])
        f = bracket(f"focus {p}", lambda p=p: run_cmd("global", f"uif.window.{p}"))
        s = bracket("select at playhead", lambda: run_cmd("global", "cmd.tlnav.select.clip.at.playhead"))
        behaviour[p + f"#{len(behaviour)}"] = {"focus": f, "select": s, "selection_after": selection()}
        flush(out, "probe_b.json", {**rows, "behaviour": behaviour})
        print("behaviour", p, behaviour[p + f"#{len(behaviour) - 1}"]["selection_after"], s["foreground_unchanged"])
    pp.select_clips(clips=[])
    rows["behaviour"] = behaviour
    flush(out, "probe_b.json", rows)


def premiere_ui_thread():
    ph, _ = premiere_hwnd()
    return u.GetWindowThreadProcessId(ph, None) if ph else None


def lifecycle_lines():
    import glob, os
    files = sorted(glob.glob(os.path.join(os.environ["TEMP"], "CutDeckBridgeProbe", "lifecycle-*.jsonl")), key=os.path.getmtime)
    return Path(files[-1]).read_text(encoding="utf-8").splitlines() if files else []


def probe_a(out):
    import probe_client as pc
    rows = {"start": guard(), "lifecycle": lifecycle_lines()}
    rows["host.info"] = pc.call("host.info")[0]
    rows["acquire retry"] = pc.call("colorgrade.acquire")[0]
    flush(out, "probe_a.json", rows)
    name = "fixture nest"
    pp.open_sequence(sequence=name)
    tl = pp.read_timeline()
    clip = next(c for t in video_tracks(tl) for c in t["clips"])
    pp.select_clips(clips=[clip["id"]])
    rows["selected"] = clip["id"]
    rows["colorgrade.info selected"] = pc.call("colorgrade.info")[0]
    for op in (1, 2, 3):
        rows[f"colorgrade.info op{op}"] = pc.call("colorgrade.info", {"operation": op})[0]
    rows["events.stats"] = pc.call("events.stats")[0]
    rows["lifecycle_after"] = lifecycle_lines()
    pp.select_clips(clips=[])
    flush(out, "probe_a.json", rows)
    print(json.dumps(rows, default=str)[:2500])


def probe_c(out):
    import probe_client as pc
    rows = {"start": guard()}
    name = "fixture nest"
    pp.open_sequence(sequence=name)
    pc.call("tick.stats", {"reset": True})
    time.sleep(10)
    rows["tick idle 10s"] = pc.call("tick.stats", {"reset": True})[0]["result"]
    flush(out, "probe_c.json", rows)
    # Latency of a no-op: N singles vs one batch of N.
    for n in (1, 5, 15, 50):
        singles = [pc.call("transport.get")[1] for _ in range(n)]
        reply, ms = pc.batch([("transport.get", None)] * n)
        rows[f"noop n={n}"] = {"singles_total_ms": round(sum(singles), 2), "batch_round_trip_ms": round(ms, 2),
                               "batch_tick_ms": reply["result"]["tickMs"]}
        print(n, rows[f"noop n={n}"])
    flush(out, "probe_c.json", rows)
    # Control: one standalone add-track with read-back.
    v0 = len(video_tracks(pp.read_timeline()))
    rows["control addvideotrack"] = pc.call("cmd.run", {"context": "global", "command": "cmd.sequence.addvideotrack"})[0]
    time.sleep(1)
    v1 = len(video_tracks(pp.read_timeline()))
    rows["control tracks"] = [v0, v1]
    flush(out, "probe_c.json", rows)
    if v1 != v0 + 1:
        raise SystemExit(f"control failed: tracks {v0}->{v1}")
    # Real writes: faders on every channel, a host-refused set in the middle.
    chans = [c["id"] for c in pc.call("mixer.list")[0]["result"]["channels"]]
    before = {c: pc.call("mixer.get", {"channel": c})[0]["result"]["fader"] for c in chans}
    ops = []
    for i, c in enumerate(chans):
        ops.append(("mixer.set", {"channel": c, "fader": round(before[c] - 3.0, 3)}))
        if i == len(chans) // 2:
            ops.append(("mixer.set", {"channel": 999999, "fader": -3.0}))
    for stop in (False, True):
        pc.call("tick.stats", {"reset": True})
        reply, ms = pc.batch(ops, stop_on_error=stop)
        ticks = pc.call("tick.stats", {"reset": True})[0]["result"]
        time.sleep(0.3)
        after = {c: pc.call("mixer.get", {"channel": c})[0]["result"]["fader"] for c in chans}
        rows[f"fader batch stop_on_error={stop}"] = {"round_trip_ms": round(ms, 2), "reply": reply["result"],
            "tick_gap_max_ms_around": ticks["max_ms"], "before": before, "after": after}
        for c in chans:
            pc.call("mixer.set", {"channel": c, "fader": before[c]})
        time.sleep(0.3)
        rows[f"fader restored {stop}"] = {c: pc.call("mixer.get", {"channel": c})[0]["result"]["fader"] for c in chans}
        flush(out, "probe_c.json", rows)
        print("faders", stop, reply["result"]["ran"], reply["result"]["failed"], reply["result"]["stoppedAt"], after)
    # Same-tick read-after-write.
    c0 = chans[0]
    rows["mixer same tick"] = pc.batch([("mixer.set", {"channel": c0, "mute": True}), ("mixer.get", {"channel": c0})])[0]
    time.sleep(0.2)
    rows["mixer next tick"] = pc.call("mixer.get", {"channel": c0})[0]
    pc.call("mixer.set", {"channel": c0, "mute": False})
    # Lumetri deltas on a selected clip, then the inverse deltas.
    tl = pp.read_timeline()
    clip = next(c for t in video_tracks(tl) for c in t["clips"])
    pp.select_clips(clips=[clip["id"]])
    params = [p["id"] for p in pc.call("lumetri.list")[0]["result"]["parameters"]][:15]
    pv0 = {p: pc.call("lumetri.get", {"parameter": p})[0].get("result") for p in params}
    reply, ms = pc.batch([("lumetri.set", {"parameter": p, "delta": 1.0}) for p in params])
    pv1 = {p: pc.call("lumetri.get", {"parameter": p})[0].get("result") for p in params}
    reply2, ms2 = pc.batch([("lumetri.set", {"parameter": p, "delta": -1.0}) for p in params])
    pv2 = {p: pc.call("lumetri.get", {"parameter": p})[0].get("result") for p in params}
    rows["lumetri batch 15"] = {"round_trip_ms": round(ms, 2), "tick_ms": reply["result"]["tickMs"], "failed": reply["result"]["failed"],
                                "before": pv0, "after": pv1, "inverse_round_trip_ms": round(ms2, 2), "restored": pv2}
    pp.select_clips(clips=[])
    flush(out, "probe_c.json", rows)
    # Failure semantics with commands: add, bogus, add.
    ops = [("cmd.run", {"context": "global", "command": "cmd.sequence.addvideotrack"}),
           ("cmd.run", {"context": "global", "command": "cmd.no.such.command"}),
           ("cmd.run", {"context": "global", "command": "cmd.sequence.addvideotrack"})]
    t0 = len(video_tracks(pp.read_timeline()))
    rows["cmd fail continue"] = pc.batch(ops, stop_on_error=False)[0]
    time.sleep(1)
    t1 = len(video_tracks(pp.read_timeline()))
    rows["cmd fail stop"] = pc.batch(ops, stop_on_error=True)[0]
    time.sleep(1)
    t2 = len(video_tracks(pp.read_timeline()))
    pc.call("cmd.run", {"context": "global", "command": "cmd.sequence.deletetracks.empty"})
    time.sleep(1)
    rows["cmd tracks"] = {"before": t0, "after_continue": t1, "after_stop": t2,
                          "after_cleanup": len(video_tracks(pp.read_timeline()))}
    print(rows["cmd tracks"])
    flush(out, "probe_c.json", rows)


def probe_d(out):
    import probe_client as pc
    rows = {"start": guard(), "premiere_ui_thread": premiere_ui_thread()}
    pp.open_sequence(sequence="fixture nest")
    pc.call("events.drain", {"limit": 100000})
    phases = {}

    def window(name, action, seconds):
        pc.call("events.drain", {"limit": 100000})
        t0 = time.perf_counter()
        action()
        time.sleep(seconds)
        drained = pc.call("events.drain", {"limit": 100000})[0]["result"]
        dt = time.perf_counter() - t0
        counts = {}
        for e in drained["events"]:
            counts[e["name"]] = counts.get(e["name"], 0) + 1
        phases[name] = {"seconds": round(dt, 2), "counts": counts, "rates_hz": {k: round(v / dt, 1) for k, v in counts.items()},
                        "threads": sorted({e["thread"] for e in drained["events"]}), "sample": drained["events"][:12],
                        "dropped": drained["dropped"]}
        rows["phases"] = phases
        flush(out, "probe_d.json", rows)
        print(name, phases[name]["counts"], phases[name]["threads"])

    window("idle", lambda: None, 5)
    window("play 5s", lambda: pc.call("transport.do", {"action": "play"}), 5)
    window("stop", lambda: pc.call("transport.do", {"action": "stop"}), 1)
    ch = pc.call("mixer.list")[0]["result"]["channels"][0]["id"]
    window("mixer mute", lambda: pc.call("mixer.set", {"channel": ch, "mute": True}), 1)
    window("mixer unmute", lambda: pc.call("mixer.set", {"channel": ch, "mute": False}), 1)
    tl = pp.read_timeline()
    clip = next(c for t in video_tracks(tl) for c in t["clips"])
    window("select clip", lambda: pp.select_clips(clips=[clip["id"]]), 1)
    lid = pc.call("lumetri.list")[0]["result"]["parameters"][1]["id"]
    window("lumetri +1", lambda: pc.call("lumetri.set", {"parameter": lid, "delta": 1.0}), 1)
    window("lumetri -1", lambda: pc.call("lumetri.set", {"parameter": lid, "delta": -1.0}), 1)
    window("deselect", lambda: pp.select_clips(clips=[]), 1)
    window("panel focus Effect Controls", lambda: pc.call("cmd.run", {"context": "global", "command": "uif.window.Effect Controls"}), 1)
    window("panel focus Timelines", lambda: pc.call("cmd.run", {"context": "global", "command": "uif.window.Timelines"}), 1)
    window("idle 5s at end", lambda: None, 5)
    rows["stats"] = pc.call("events.stats")[0]
    rows["lifecycle"] = lifecycle_lines()
    flush(out, "probe_d.json", rows)


def front_notepad():
    import subprocess
    subprocess.Popen(["notepad.exe"])
    for _ in range(30):
        time.sleep(0.1)
        if "Notepad" in (text(u.GetForegroundWindow()) or ""):
            return True
    return False


def v_clips(tl):
    return sum(len(t["clips"]) for t in video_tracks(tl))


def probe_b2(out):
    """Premiere truly in the background: setup first, then Notepad in front, then uif.window.*."""
    rows = {"start": state()}
    name = "fixture nest"
    # 1. Which setup calls take the foreground?
    setup = {}
    for label, fn in [("open_sequence", lambda: pp.open_sequence(sequence=name)),
                      ("set_playhead", lambda: pp.set_playhead(ticks="254016000000")),
                      ("select_clips []", lambda: pp.select_clips(clips=[])),
                      ("read_timeline", lambda: pp.read_timeline(tracks=["V1"])),
                      ("screenshot", lambda: pp.screenshot())]:
        front_notepad()
        r = bracket(label, fn)
        setup[label] = {k: r[k] for k in ("foreground_unchanged", "last_input_unchanged", "error")} | {
            "fg_after": r["after"]["foreground_text"]}
        print("setup", label, setup[label])
    rows["setup"] = setup
    flush(out, "probe_b2.json", rows)
    guard_title = Path(COPY).stem
    # 2. Focus loop with Premiere in the background.
    pp.open_sequence(sequence=name)
    front_notepad()
    panels = ["Program Monitors", "Effect Controls", "Timelines", "Projects", "Properties2", "MarkerList",
              "Effects", "Timelines", "Timelines.0.0", "Effect Controls.0.0", "Color Controls.0.0"]
    loop = []
    for p in panels:
        if "Notepad" not in (text(u.GetForegroundWindow()) or ""):
            front_notepad()
        r = bracket(p, lambda p=p: run_cmd("global", f"uif.window.{p}"))
        tl = pp.read_timeline(tracks=["V1"])
        row = {"panel": p, "fg_unchanged": r["foreground_unchanged"], "last_input_unchanged": r["last_input_unchanged"],
               "fg_after": r["after"]["foreground_text"], "focus_hwnd_after": r["after"]["premiere_focus"],
               "focus_text_after": r["after"]["premiere_focus_text"], "sequence_after": tl.get("name"), "ms": r["ms"]}
        loop.append(row)
        rows["loop"] = loop
        flush(out, "probe_b2.json", rows)
        print(row)
    # 3. Discriminating behaviour: Add Edit to All Tracks only cuts with the timeline focused.
    behaviour = []
    pp.open_sequence(sequence=name)
    for i, p in enumerate(["Program Monitors", "Timelines", "Effect Controls", "Timelines"]):
        tl = pp.read_timeline()
        at = str(254016000000 * (2 + i))  # 1 s + i s (ticks per second 254016000000)
        pp.set_playhead(ticks=at)
        front_notepad()
        f = bracket(f"focus {p}", lambda p=p: run_cmd("global", f"uif.window.{p}"))
        cut = bracket("add edit all", lambda: run_cmd("global", "cmd.sequence.razorateditline.all"))
        time.sleep(0.5)
        tl2 = pp.read_timeline()
        row = {"panel": p, "at": at, "sequence_before": tl.get("name"), "sequence_after": tl2.get("name"),
               "v_clips_before": v_clips(tl), "v_clips_after": v_clips(tl2),
               "focus_fg_unchanged": f["foreground_unchanged"], "cut_fg_unchanged": cut["foreground_unchanged"],
               "focus_hwnd": f["after"]["premiere_focus"], "last_input_unchanged": f["last_input_unchanged"] and cut["last_input_unchanged"]}
        behaviour.append(row)
        rows["behaviour"] = behaviour
        flush(out, "probe_b2.json", rows)
        print(row)
        if tl2.get("name") != name:
            pp.open_sequence(sequence=name)


if __name__ == "__main__":
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    {"b2": probe_b2, "a": probe_a, "b": probe_b, "c": probe_c, "d": probe_d}[sys.argv[1]](out)
