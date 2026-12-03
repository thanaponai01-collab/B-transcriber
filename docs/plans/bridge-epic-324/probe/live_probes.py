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


def guard():
    s = state()
    title = s["premiere_title"] or ""
    if "copy-" not in title and "scratch" not in title.lower():
        raise SystemExit(f"refusing: open project is not a scratch copy: {title}")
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
    return {"label": label, "ms": round(ms, 2), "result": result, "error": error,
            "foreground_unchanged": before["foreground"] == after["foreground"],
            "last_input_unchanged": before["last_input"] == after["last_input"],
            "premiere_focus_before": before["premiere_focus_text"], "premiere_focus_after": after["premiere_focus_text"],
            "before": before, "after": after}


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
    panels = ["Timelines", "Program Monitors", "Effect Controls", "Source Monitors", "Projects", "Audio Mixers",
              "Properties2", "Scopes", "MarkerList", "Effects", "Color Controls"]
    for form in ("", ".0.0"):
        for p in panels:
            cid = f"uif.window.{p}{form}"
            row = bracket(cid, lambda cid=cid: run_cmd("global", cid))
            row["shot"] = pp.screenshot().get("path") if form == "" else None
            rows[cid] = row
            print(cid, row["error"], row["foreground_unchanged"], row["last_input_unchanged"], row["premiere_focus_after"])
    # Behaviour: a timeline-only command works only when the timeline panel has focus.
    tl = pp.read_timeline()
    clip = next(c for t in video_tracks(tl) for c in t["clips"])
    mid = str((int(clip["start_ticks"]) + int(clip["end_ticks"])) // 2)
    pp.set_playhead(ticks=mid)
    behaviour = {}
    for p in ("Program Monitors", "Timelines", "Effect Controls", "Timelines"):
        pp.select_clips(clips=[])
        f = bracket(f"focus {p}", lambda p=p: run_cmd("global", f"uif.window.{p}"))
        s = bracket("select at playhead", lambda: run_cmd("global", "cmd.tlnav.select.clip.at.playhead"))
        behaviour[p + f"#{len(behaviour)}"] = {"focus": f, "select": s, "selection_after": selection()}
        print("behaviour", p, behaviour[p + f"#{len(behaviour) - 1}"]["selection_after"], s["foreground_unchanged"])
    pp.select_clips(clips=[])
    rows["behaviour"] = behaviour
    (out / "probe_b.json").write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")


def probe_a(out):
    import probe_client as pc
    rows = {"start": guard()}
    rows["host.info"] = pc.call("host.info")
    rows["events.stats"] = pc.call("events.stats")
    rows["colorgrade.info"] = pc.call("colorgrade.info")
    for op in (1, 2, 3):
        rows[f"colorgrade.info op{op}"] = pc.call("colorgrade.info", {"operation": op})
    (out / "probe_a.json").write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    print(json.dumps(rows, default=str)[:3000])


def probe_c(out):
    import probe_client as pc
    rows = {"start": guard()}
    pc.call("tick.stats", {"reset": True})
    time.sleep(10)
    rows["tick idle 10s"] = pc.call("tick.stats", {"reset": True})
    # Latency: N singles vs one batch of N (read-only verbs).
    for n in (1, 5, 15, 50):
        singles = [pc.call("transport.get")[1] for _ in range(n)]
        reply, ms = pc.batch([("transport.get", None)] * n)
        rows[f"n={n}"] = {"singles_total_ms": round(sum(singles), 2), "batch_round_trip_ms": round(ms, 2),
                          "batch_tick_ms": reply["result"]["tickMs"]}
        print(n, rows[f"n={n}"])
    seq0 = pp.read_timeline()
    v0 = len(video_tracks(seq0))
    # Failure semantics: op k fails; are earlier/later ops applied?  add-track, bogus, add-track.
    ops = [("cmd.run", {"context": "global", "command": "cmd.sequence.addvideotrack"}),
           ("cmd.run", {"context": "global", "command": "cmd.no.such.command"}),
           ("cmd.run", {"context": "global", "command": "cmd.sequence.addvideotrack"})]
    rows["fail continue"] = pc.batch(ops, stop_on_error=False)
    time.sleep(1)
    v1 = len(video_tracks(pp.read_timeline()))
    rows["fail stop"] = pc.batch(ops, stop_on_error=True)
    time.sleep(1)
    v2 = len(video_tracks(pp.read_timeline()))
    rows["tracks"] = {"before": v0, "after_continue": v1, "after_stop": v2}
    # Same-tick read-after-write on the mixer (does a get in the same tick see the set?).
    ch = pc.call("mixer.list")[0]["result"]["channels"][0]["id"]
    rows["mixer same tick"] = pc.batch([("mixer.set", {"channel": ch, "mute": True}), ("mixer.get", {"channel": ch})])
    time.sleep(0.2)
    rows["mixer next tick"] = pc.call("mixer.get", {"channel": ch})
    pc.call("mixer.set", {"channel": ch, "mute": False})
    time.sleep(0.2)
    rows["mixer restored"] = pc.call("mixer.get", {"channel": ch})
    rows["cleanup delete empty tracks"] = pc.call("cmd.run", {"context": "global", "command": "cmd.sequence.deletetracks.empty"})
    time.sleep(1)
    rows["tracks"]["after_cleanup"] = len(video_tracks(pp.read_timeline()))
    print(rows["tracks"])
    (out / "probe_c.json").write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")


def probe_d(out):
    import probe_client as pc
    rows = {"start": guard()}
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
        print(name, phases[name]["counts"], phases[name]["threads"])

    window("idle", lambda: None, 5)
    window("play 5s", lambda: pc.call("transport.do", {"action": "play"}), 5)
    window("stop", lambda: pc.call("transport.do", {"action": "stop"}), 1)
    ch = pc.call("mixer.list")[0]["result"]["channels"][0]["id"]
    window("mixer mute", lambda: pc.call("mixer.set", {"channel": ch, "mute": True}), 1)
    window("mixer unmute", lambda: pc.call("mixer.set", {"channel": ch, "mute": False}), 1)
    window("panel focus Effect Controls", lambda: pc.call("cmd.run", {"context": "global", "command": "uif.window.Effect Controls"}), 1)
    window("panel focus Timelines", lambda: pc.call("cmd.run", {"context": "global", "command": "uif.window.Timelines"}), 1)
    rows["phases"] = phases
    rows["stats"] = pc.call("events.stats")
    (out / "probe_d.json").write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    {"a": probe_a, "b": probe_b, "c": probe_c, "d": probe_d}[sys.argv[1]](out)
