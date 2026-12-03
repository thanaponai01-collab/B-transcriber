"""Drive live CutDeck in Premiere for verification, and keep the evidence.

    python .claude/skills/verify-cutdeck/scripts/cdv.py <step> [...]

Steps (see ../SKILL.md): launch, doctor, start, scratch, call, shot, cleanup, fixture-copy, replay,
prove-native.
State of the current run: output/verify-cutdeck/current.json. Evidence of each run:
output/verify-cutdeck/runs/<run_id>/ (never deleted by cleanup). Exit code 0 means the step
passed; anything else prints why on stderr.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools" / "premiere"))

from cutdeck.helper_protocol import PORT, VERSION, ask, exchange  # noqa: E402

ROOT = REPO / "output" / "verify-cutdeck"
STATE = ROOT / "current.json"
MEDIA = ROOT / "media" / "verify-clip-1080x1920-30fps.mp4"
SCRATCH = "CutDeck verify (scratch)"
PRESET = Path("C:/Program Files/Adobe/Adobe Premiere Pro 2027/Settings/SequencePresets/Social/"
              "Social Media Portrait 9x16 30 fps.sqpreset")
UDT_WORKSPACE = Path(os.environ.get("APPDATA", "")) / "Adobe" / "Adobe UXP Developer Tool" / "plugins_workspace.json"


def fail(message: str) -> None:
    print(f"FAIL  {message}", file=sys.stderr)
    raise SystemExit(1)


def load_state() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def save_state(state: dict) -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding="utf-8")


def run_dir(state: dict) -> Path:
    if not state.get("run_id"):
        fail("no run started: run `cdv.py start` first")
    return ROOT / "runs" / state["run_id"]


def premiere(command: str, args: dict | None = None):
    for attempt in range(5):  # the panel's own hks_status poll can hold it for a moment (live 2026-11-29)
        try:
            return ask({"type": "premiere", "command": command, "args": args or {}})["result"]
        except ValueError as exc:
            if "busy" not in str(exc) or attempt == 4:
                raise
            time.sleep(1)


def helper_hello() -> dict | None:
    """The helper's hello reply ({version, pid}), or None when nothing answers on the port."""
    try:
        return exchange([{"type": "hello", "version": VERSION}], open_timeout=3, check=False)
    except Exception:
        return None


def process_started(pid: int) -> float | None:
    """Epoch seconds the process started (Windows), or None."""
    import ctypes
    k32 = ctypes.windll.kernel32
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        times = [ctypes.c_ulonglong() for _ in range(4)]
        if not k32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
            return None
        return times[0].value / 1e7 - 11644473600  # FILETIME (1601) -> Unix epoch
    finally:
        k32.CloseHandle(handle)


def newest_python_change() -> float:
    return max(p.stat().st_mtime for p in (REPO / "cutdeck").rglob("*.py"))


def wait_for_panel(timeout_s: float = 60) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            status = ask({"type": "premiere_status"})
            if status.get("connected"):
                return status
        except Exception:
            pass
        time.sleep(2)
    fail(f"the CutDeck panel did not connect to the helper within {timeout_s:.0f} s: open it in Premiere "
         "(Window > UXP Plugins > CutDeck), or load it in UXP Developer Tool")


# --- steps ---------------------------------------------------------------------------------------

def cmd_launch(args) -> None:
    """Make the stack drivable: a helper on this checkout's code, the panel connected, and with
    --reload-panel the panel reloaded on this checkout's code (the project is saved first)."""
    import subprocess  # here and below, not at import: `call` is one process per command and needs none of it
    from cutdeck import live_check
    if not live_check.premiere_running():
        fail("Premiere Pro is not running: start it and open a project (an agent never opens or closes projects)")
    hello = helper_hello()
    state = load_state()
    if hello and hello.get("ok") is False and hello.get("code") == "version_mismatch":
        fail(f"an older helper (pid {hello.get('pid')}) holds port {PORT}: run `cdv.py launch --restart-helper`")
    if hello and args.restart_helper:
        # The helper restarts in place: it starts its own successor on this checkout's code
        # (observed: the new helper's parent is the old one), so never start a second one here.
        _restart_request()
        for _ in range(60):
            time.sleep(0.5)
            new = helper_hello()
            if new and new.get("pid") and new["pid"] != hello["pid"]:
                print(f"PASS  helper restarted in place: pid {hello['pid']} -> {new['pid']}")
                hello = new
                break
        else:
            fail(f"no new helper answered on {PORT} after restarting pid {hello['pid']}; run `cdv.py launch`")
    if not hello:
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        log = (ROOT / "helper.log").open("ab")
        proc = subprocess.Popen([sys.executable, "-m", "cutdeck.helper", "--port", str(PORT),
                                 "--jobs-dir", str(REPO / "output" / "premiere")],
                                cwd=REPO, stdout=log, stderr=log, creationflags=flags)
        for _ in range(30):
            hello = helper_hello()
            if hello:
                break
            time.sleep(0.5)
        else:
            fail(f"the helper did not answer on {PORT}; see {ROOT / 'helper.log'}")
        if hello.get("pid") == proc.pid:
            state["helper_pid_started"] = proc.pid  # cleanup stops only this one
            save_state(state)
            print(f"PASS  started helper pid {proc.pid} (log {ROOT / 'helper.log'})")
        else:  # the panel launched its own helper first; ours lost the port and exited
            print(f"PASS  helper pid {hello.get('pid')} answers (not started by this run)")
    else:
        print(f"PASS  helper already running, pid {hello.get('pid')}")
    status = wait_for_panel()
    print(f"PASS  panel connected, {len(status['commands'])} panel commands")
    if args.reload_panel:
        print("      saving the project before reloading the panel:", premiere("save_project")["saved"])
        premiere("reload_panel")
        time.sleep(4)
        status = wait_for_panel()
        print(f"PASS  panel reloaded on {REPO / 'uxp' / 'cutdeck'}, {len(status['commands'])} panel commands")


def _restart_request() -> None:
    try:
        ask({"type": "restart"})
    except ValueError as exc:
        fail(f"helper refused restart: {exc}")


def cmd_doctor(args) -> None:
    """Read-only: is this instance worth driving? Exit 0 only when every line is PASS."""
    import subprocess
    from cutdeck import live_check
    ok = True
    steps, _ = live_check.check(PORT)
    for s in steps:
        print(("PASS  " if s.ok else "FAIL  ") + f"{s.name}: {s.detail}")
        ok &= s.ok
    hello = helper_hello()
    if hello and hello.get("pid"):
        started = process_started(hello["pid"])
        fresh = started is not None and started >= newest_python_change()
        print(("PASS  " if fresh else "FAIL  ") + f"helper pid {hello['pid']} "
              + ("started after the newest cutdeck/**/*.py change" if fresh else
                 "is older than the cutdeck/**/*.py code: run `cdv.py launch --restart-helper`"))
        ok &= fresh
    try:
        loaded = json.loads(UDT_WORKSPACE.read_text(encoding="utf-8"))["plugins"]
        here = [p for p in loaded if Path(p["manifestPath"]).resolve() == (REPO / "uxp/cutdeck/manifest.json").resolve()]
        print(("PASS  " if here else "WARN  ") + "panel source: " + (
            "UXP Developer Tool loads this checkout's uxp/cutdeck (a panel reload picks up its code)" if here else
            "UXP Developer Tool does not point at this checkout; the panel may run other code"))
    except (OSError, KeyError, ValueError):
        print("WARN  panel source: no UXP Developer Tool workspace found (an installed .ccx ignores this checkout)")
    rev = subprocess.run(["git", "-C", str(REPO), "log", "-1", "--format=%h %s"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(REPO), "status", "--short"], capture_output=True, text=True).stdout.strip()
    print(f"INFO  checkout {rev}{' (uncommitted changes)' if dirty else ''}")
    ok &= premiere_build_matches()
    state = load_state()
    if state.get("run_id"):
        owner = "this session" if state.get("session") and state["session"] == os.environ.get("CLAUDE_CODE_SESSION_ID")             else f"session {state.get('session') or 'unknown'} (not yours: leave it)"
        print(f"INFO  current run {state['run_id']}, started {state.get('started', '?')} by {owner}: evidence in {run_dir(state)}")
    raise SystemExit(0 if ok else 1)


def premiere_build_matches() -> bool:
    """Premiere's build and command-table hash on disk against the ledger's; on a mismatch, name
    the commands whose live proof no longer holds until they are re-probed."""
    import catalogue
    ledger = json.loads((REPO / "docs/research/premiere-coverage-ledger.json").read_text(encoding="utf-8"))
    want = ledger["build"]
    named = {n for n in ledger["commands"] if not n.startswith(("menu:", "id:"))}
    names = {n for n in catalogue.exe_names(catalogue.EXE) if n.startswith(catalogue.PREFIXES)}
    have = {"version": catalogue.exe_version(catalogue.EXE),
            "command_table_hash": hashlib.sha256("\n".join(sorted(names | named)).encode()).hexdigest()}
    same = all(have[k] == want[k] for k in have)
    print(("PASS  " if same else "FAIL  ") + f"Premiere build {have['version']}, command table "
          f"{have['command_table_hash'][:16]} (ledger: {want['version']}, {want['command_table_hash'][:16]})")
    if not same:
        stale = sorted(n for n, r in ledger["commands"].items() if r["status"] in ("LIVE", "LIVE-MODELLED"))
        print(f"INFO  re-probe before trusting a replay ({len(stale)}): {', '.join(stale)}")
    return same


def cmd_start(args) -> None:
    """Begin a run: a fresh evidence folder, and the user's active sequence remembered so
    cleanup can give it back."""
    state = load_state()
    me = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if state.get("run_id") and not args.force:
        mine = bool(me) and state.get("session") == me
        fail(f"run {state['run_id']} is still open, started by "
             + ("this session: run `cdv.py cleanup` first" if mine else
                f"session {state.get('session') or 'unknown'}: it is not yours, so do not clean it up or "
                "--force it; wait, or ask the user"))
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + (f"-{args.label}" if args.label else "")
    folder = ROOT / "runs" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    active = premiere("read_sequence")
    state.update({"run_id": run_id, "user_sequence": active["name"], "calls": 0, "session": me,
                  "started": datetime.now().isoformat(timespec="seconds")})
    save_state(state)
    (folder / "run.json").write_text(json.dumps({"run_id": run_id, "started": datetime.now().isoformat(),
                                                 "user_sequence": active["name"], "project": active["project_path"]},
                                                indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"PASS  run {run_id}; evidence in {folder}; user sequence {active['name']!r} remembered")


def cmd_scratch(args) -> None:
    """Make the scratch sequence ready: create it once (9:16 30 fps preset), clear it, and place
    the verify clip on V1/A1 at 0. Idempotent: every run starts from the same timeline."""
    import subprocess
    state = load_state()
    run_dir(state)
    if not MEDIA.exists():
        MEDIA.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30",
                        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "6",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(MEDIA)], check=True)
    project = premiere("list_project", {"depth": 1})
    if not any(s["name"] == SCRATCH for s in project["sequences"]):
        if not PRESET.exists():
            fail(f"sequence preset not found: {PRESET}")
        premiere("create_sequence", {"name": SCRATCH, "preset_path": str(PRESET)})
    timeline = premiere("read_timeline", {"sequence": SCRATCH})
    clips = [c["id"] for t in timeline["tracks"] for c in t["clips"]]
    if clips:
        premiere("edit_clips", {"sequence": SCRATCH, "edits": [{"clip": c, "op": "remove"} for c in clips]})
    premiere("open_sequence", {"sequence": SCRATCH})
    placed = premiere("place_media", {"sequence": SCRATCH, "media": str(MEDIA), "at_ticks": "0", "v": 0, "a": 0})
    state["scratch"] = SCRATCH
    save_state(state)
    print(f"PASS  scratch {SCRATCH!r} reset: removed {len(clips)} clip(s), placed {[c['id'] for c in placed['placed']]}")


def cmd_call(args) -> None:
    """Run one Premiere command through the helper (the user's one way in) and record the
    request, the result or error, and the time into the run's evidence folder."""
    state = load_state()
    folder = run_dir(state)
    payload = json.loads(args.args) if args.args else {}
    state["calls"] = state.get("calls", 0) + 1
    save_state(state)
    record = {"n": state["calls"], "command": args.command, "args": payload, "at": datetime.now().isoformat()}
    try:
        record["result"] = premiere(args.command, payload)
        record["ok"] = True
    except Exception as exc:
        record["error"], record["ok"] = str(exc), False
    path = folder / f"{record['n']:02d}-{args.command}{('-' + args.label) if args.label else ''}.json"
    path.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(record.get("result", record.get("error")), indent=1, ensure_ascii=False)[:4000])
    print(f"{'PASS' if record['ok'] else 'FAIL'}  recorded {path}", file=sys.stderr)
    raise SystemExit(0 if record["ok"] else 1)


def cmd_shot(args) -> None:
    """Evidence of what Premiere shows: the whole window, and (with --frame) the scratch
    sequence's rendered frame at the playhead. Both are copied into the run folder."""
    state = load_state()
    folder = run_dir(state)
    stamp = datetime.now().strftime("%H%M%S")
    window = premiere("screenshot")
    out = folder / f"shot-{stamp}-{args.label}-window.png"
    shutil.copyfile(window["path"], out)
    print(f"PASS  window {out}")
    if args.frame:
        frame = premiere("export_frame", {"sequence": state.get("scratch", SCRATCH), "format": "png"})
        out = folder / f"shot-{stamp}-{args.label}-frame.png"
        src = Path(frame["path"])
        try:
            shutil.copyfile(src, out)
        finally:
            src.unlink(missing_ok=True)
        print(f"PASS  frame {out}")


FIXTURE_COPY_NAME = re.compile(r"copy-\d{8}-\d{6}\.prproj")


def cmd_close_fixture_copies(args) -> None:
    """Close every open fixture copy but the active one, one at a time: make it active (its
    Window > Projects item), check through UXP that the active project is that fixture copy, save
    it, post File > Close Project, check it left Window > Projects. Refuses before closing anything
    when any open project is not a fixture copy (the user's projects are never closed). Sequences
    named alike in several open copies send Window > Timelines to the wrong one (PREMIERE_FACTS)."""
    import ctypes
    import snapshot
    from cutdeck import menu, screenshot

    def open_projects() -> dict[str, int]:
        return {it["path"].split(" > ", 2)[2]: it["id"] for it in menu.items() if it["path"].startswith("Window > Projects > ")}

    def post(item_id: int) -> None:  # menu.invoke refuses File > Close for agents; this path is guarded above
        if not ctypes.windll.user32.PostMessageW(screenshot.premiere_window(), 0x0111, item_id, 0):
            fail("PostMessage to Premiere failed")

    projects = open_projects()
    strangers = [n for n in projects if not FIXTURE_COPY_NAME.fullmatch(n)]
    if strangers:
        fail(f"not only fixture copies are open ({', '.join(strangers)}): close nothing")
    keep = Path(premiere("list_project", {})["path"]).name
    close_id = next(it["id"] for it in menu.items() if it["path"] == "File > Close Project")
    for name, item_id in projects.items():
        if name == keep:
            continue
        post(item_id)
        deadline = time.time() + 10
        while Path(premiere("list_project", {})["path"]).name != name:
            if time.time() > deadline:
                fail(f"{name} did not become the active project; stopped")
            time.sleep(0.3)
        snapshot.guard_fixture(premiere("list_project", {})["path"])
        snapshot.guard_fixture(premiere("save_project", {})["path"])
        post(close_id)
        deadline = time.time() + 15
        while name in open_projects():
            if time.time() > deadline:
                fail(f"{name} is still open after File > Close Project (a dialog?); stopped")
            time.sleep(0.5)
        print(f"PASS  closed {name}")
    post(open_projects()[keep])
    print(f"PASS  open now: {', '.join(open_projects())}")


def cmd_cleanup(args) -> None:
    """Give Premiere back: reopen the user's sequence, stop only a helper this run started, close
    the run. Never deletes evidence, never saves the project, never deletes the scratch sequence
    (no API can; it is reused next run)."""
    import subprocess
    state = load_state()
    folder = run_dir(state)
    notes = []
    if state.get("user_sequence"):
        try:
            premiere("open_sequence", {"sequence": state["user_sequence"]})
            notes.append(f"reopened {state['user_sequence']!r}")
        except Exception as exc:
            notes.append(f"could not reopen {state['user_sequence']!r}: {exc}")
    pid = state.get("helper_pid_started")
    if pid and not args.keep_helper:
        hello = helper_hello()
        if hello and hello.get("pid") == pid:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
            notes.append(f"stopped helper pid {pid} (this run started it)")
        state.pop("helper_pid_started", None)
    files = sorted(p.name for p in folder.iterdir())
    (folder / "cleanup.json").write_text(json.dumps({"at": datetime.now().isoformat(), "notes": notes,
                                                     "evidence": files}, indent=1, ensure_ascii=False), encoding="utf-8")
    for key in ("run_id", "user_sequence", "calls", "scratch", "session", "started"):
        state.pop(key, None)
    save_state(state)
    print("PASS  " + "; ".join(notes or ["nothing to undo"]))
    print(f"PASS  evidence kept: {folder} ({sum(1 for f in folder.rglob('*') if f.is_file())} files)")
    if state.get("fixture_copy"):
        print(f"INFO  still open in Premiere (no route closes it): {state['fixture_copy']}: ask the user to close it")


FIXTURE = ROOT / "fixture"
FIXTURE_MASTER = FIXTURE / "master.prproj"


def cmd_fixture_copy(args) -> None:
    """Copy the fixture master to a fresh copy-<stamp>.prproj and open it in Premiere (the shell's
    open verb, as a double-click does). The user's project stays open: Premiere 27 keeps several."""
    if not FIXTURE_MASTER.exists():
        fail(f"no fixture at {FIXTURE_MASTER}: build it with `python tools/premiere/fixture.py build`")
    copy = FIXTURE / f"copy-{datetime.now():%Y%m%d-%H%M%S}.prproj"
    shutil.copyfile(FIXTURE_MASTER, copy)
    def active_path():
        try:
            return premiere("list_project", {}).get("path")
        except ValueError as e:  # "Open a Premiere project first."
            if "project" not in str(e):
                raise
            return None
    before = active_path()
    os.startfile(str(copy))
    deadline = time.time() + 120
    while time.time() < deadline:
        time.sleep(1)
        path = active_path()
        if path and Path(path.removeprefix("\\\\?\\")).resolve() == copy.resolve():
            state = load_state()
            state.update(fixture_copy=str(copy), project_before_fixture=before)
            save_state(state)
            print(f"PASS  fixture copy open and active: {copy}")
            cmd_close_fixture_copies(args)  # one open copy: alike-named sequences confuse timeline focus
            return
    fail(f"{copy.name} did not become the active project in 120 s")


INPUT_IDLE_S = 300  # input routes run only after 5 min with no user input (user, 2026-11-29)


def user_idle_s() -> float:
    """Seconds since the user, not the agent, last gave input (cutdeck.win_input.user_idle_s)."""
    from cutdeck.win_input import user_idle_s as idle
    return idle()


def helper_command_log() -> Path | None:
    """The live helper's command log: the one in its own --jobs-dir (worktrees log apart)."""
    import subprocess
    hello = helper_hello() or {}
    line = subprocess.run(["powershell", "-NoProfile", "-Command",
                           f"(Get-CimInstance Win32_Process -Filter 'ProcessId={hello.get('pid', 0)}').CommandLine"],
                          capture_output=True, text=True).stdout
    jobs = line.split("--jobs-dir", 1)[1].strip().strip('"') if "--jobs-dir" in line else None
    return Path(jobs) / "premiere_commands.jsonl" if jobs else None


def other_sessions(window_s: float = INPUT_IDLE_S) -> list[str]:
    """Callers other than this session in the live helper's command log over the last window_s.
    Panel polls name none."""
    log = helper_command_log()
    if not log or not log.exists():
        return ["unknown: no command log found for the live helper"]
    me, since, seen = os.environ.get("CLAUDE_CODE_SESSION_ID", "no session id"), time.time() - window_s, set()
    with log.open("rb") as f:
        f.seek(max(0, log.stat().st_size - 400_000))
        for raw in f.read().decode("utf-8", "replace").splitlines()[1:]:
            try:
                rec = json.loads(raw)
                at = datetime.fromisoformat(rec["time"]).timestamp()
            except (ValueError, KeyError):
                continue
            who = rec.get("caller") or ""
            if rec.get("event") == "start" and at >= since and who and me not in who:
                seen.add(who)
    return sorted(seen)


def cmd_replay(args) -> None:
    """Offline tier always; with --live, then every modelled command on the open fixture copy."""
    import replay
    families = {c["family"] for c in json.loads((REPO / "docs/research/premiere-replay-set.json").read_text(encoding="utf-8"))}
    if args.family and args.family not in families:
        fail(f"no replay case in family {args.family!r}; families: {', '.join(sorted(families))}")
    r = replay.offline(args.family, pairs=not args.record)
    for line in r["problems"]:
        print(f"  {line}")
    print(f"INFO  offline: {r['pairs']} pairs, {r['commands']} commands, {r['faked']} menu, key, dialog and Effect Controls cases on the helper-side fakes, Premiere {r['premiere']}")
    if r["problems"] or (not r["pairs"] and not args.record):
        fail("offline replay: " + ("no golden pair checked, not a pass" if not r["problems"] else "see above"))
    print("PASS  offline replay")
    if not args.live:
        return
    import snapshot
    state = load_state()
    folder = run_dir(state)
    cases = json.loads((REPO / "docs/research/premiere-replay-set.json").read_text(encoding="utf-8"))
    cases = [c for c in cases if args.all or args.family in (None, c["family"])]
    if not state.get("run_id"):
        fail("no run of your own: run `cdv.py start --label replay` first")
    results, baseline = [], None

    def gates(case: dict, step: str) -> str | None:
        """The user's three conditions, checked again right before every step that acts."""
        snapshot.guard_fixture(premiere("list_project", {}).get("path"))
        others = other_sessions()
        if others:
            fail(f"{case['id']} {step}: another session is driving Premiere ({', '.join(others)}): stop, retry later")
        if case.get("input") and user_idle_s() < INPUT_IDLE_S:
            return f"the user gave input {user_idle_s():.0f} s ago (needs {INPUT_IDLE_S} s)"
        return None

    def undo() -> None:
        premiere("menu_command", {"path": "Edit > Undo", "focus": None})

    for case in cases:
        why = gates(case, "start")
        if why:
            results.append({"id": case["id"], "verdict": "SKIPPED-INPUT", "seconds": None, "changed": []})
            print(f"SKIPPED-INPUT {case['id']}: {why}")
            continue
        out = (REPO / "docs/research/premiere-goldens/pairs" / case["id"]) if args.record else folder / case["id"]
        seqs = [case["sequence"]]
        start = snapshot.take(premiere, seqs, out, "start", tuple(case.get("frame_ticks", ["0"])), frames_out=folder / case["id"])
        if baseline is None:
            baseline = start
        # Check marks such as Clip > Enable follow the open sequence and selection, which setups change.
        elif not snapshot.is_empty(drift := snapshot.diff(baseline, start, ignore=snapshot.VIEW + ("menu",))):
            print(json.dumps({k: v for k, v in drift.items() if v}, ensure_ascii=False)[:1500])
            fail(f"{case['id']}: the fixture copy is not at its baseline (an earlier case left a change): "
                 "open a fresh copy with `cdv.py fixture-copy`")
        done: list[dict] = []
        before = None
        try:
            for step in case.get("setup", []):
                premiere(step["command"], step.get("args", {}))
                done.append(step)
            before = snapshot.take(premiere, seqs, out, "before", tuple(case.get("frame_ticks", ["0"])), frames_out=folder / case["id"])
            if gates(case, "drive"):
                fail(f"{case['id']}: the user came back before the drive; setup left in place, undo it by hand")
            t0 = time.perf_counter()
            premiere(case["drive"]["command"], case["drive"].get("args", {}))
            seconds = time.perf_counter() - t0
        except ValueError as error:  # the helper refused or the command failed: give the case its verdict, go on
            if before is not None:  # the drive failed: undo whatever it changed before failing
                left = snapshot.take(premiere, seqs, folder / case["id"], "error", frames_out=folder / case["id"])
                if not snapshot.is_empty(snapshot.diff(before, left, ignore=snapshot.VIEW)):
                    undo()
            for step in reversed(done):
                if step.get("undo"):
                    undo()
            results.append({"id": case["id"], "verdict": "ERROR", "seconds": None, "changed": [str(error)]})
            print(f"ERROR           {case['id']}: {error}")
            continue
        after = snapshot.take(premiere, seqs, out, "after", tuple(case.get("frame_ticks", ["0"])), frames_out=folder / case["id"])
        gates(case, "undo")
        if case.get("restore"):  # view state Undo does not hold: put back the value read before (round 26)
            for step in case["restore"]:
                premiere(step["command"], step.get("args", {}))
        else:
            undo()
        restored = snapshot.take(premiere, seqs, out, "undo", tuple(case.get("frame_ticks", ["0"])), frames_out=folder / case["id"])
        for step in case.get("setup", []):
            if step.get("undo"):  # only steps that leave an undo step (an extra Undo goes too far: FACTS)
                gates(case, "undo setup")
                undo()
        # View state (playhead, selection) is no edit: Undo never restores it, so neither diff counts it.
        effect, undone = snapshot.diff(before, after, ignore=snapshot.VIEW), snapshot.diff(before, restored, ignore=snapshot.VIEW)
        golden = REPO / "docs/research/premiere-goldens" / f"{case['id']}.json"
        if snapshot.is_empty(effect):
            verdict = "UNSEEN" if case.get("unseen_by") else "DID-NOTHING"
        elif args.record and not snapshot.is_empty(undone):
            verdict = "UNDO-INCOMPLETE"
            print(json.dumps({k: v for k, v in undone.items() if v}, ensure_ascii=False)[:1500])
        elif args.record:
            verdict = "RECORDED"
            saves = {"before": Path(before["prproj"]), "after": Path(after["prproj"]), "undo": Path(restored["prproj"])}
            golden.write_text(json.dumps({
                "command": case["command"], "family": case["family"], "drive": case["drive"],
                "setup": case.get("setup", []), "effect": effect["prproj"], "undo_effect": undone["prproj"],
                "timeline_effect": effect["timeline"], "frames": effect["frames"], "menu_effect": effect["menu"],
                "seconds": round(seconds, 3),
                "premiere": r["premiere"], "at": datetime.now().isoformat(timespec="seconds"),
                "pair": {**{w: str(f.relative_to(REPO)) for w, f in saves.items()},
                         "sha256": {w: hashlib.sha256(f.read_bytes()).hexdigest() for w, f in saves.items()},
                         "bytes": {w: f.stat().st_size for w, f in saves.items()}},
            }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        else:
            want = json.loads(golden.read_text(encoding="utf-8"))
            # The save diff misses parameter values (prproj_reader reads few) and read_timeline misses
            # transitions (FACTS), so all three must match: save, timeline, and which frames changed.
            same = (effect["prproj"] == want["effect"] and effect["timeline"] == want["timeline_effect"]
                    and set(effect["frames"]) == set(want["frames"])
                    and effect["menu"] == want.get("menu_effect", effect["menu"]))  # goldens before round 27 have none
            verdict = "PASS" if same and snapshot.is_empty(undone) else "CHANGED"
        changed = []
        if verdict == "CHANGED":
            want = json.loads(golden.read_text(encoding="utf-8"))
            changed = (snapshot.json_diff(want["effect"], effect["prproj"])
                       + snapshot.json_diff(want["timeline_effect"], effect["timeline"])
                       + snapshot.json_diff(sorted(want["frames"]), sorted(effect["frames"])))
        results.append({"id": case["id"], "verdict": verdict, "seconds": round(seconds, 3), "changed": changed})
        print(f"{verdict:16s}{case['id']} drive {seconds:.2f} s")
    if baseline is not None and any(x["verdict"] == "ERROR" for x in results):
        end = snapshot.take(premiere, [cases[-1]["sequence"]], folder / "end", "end", frames_out=folder / "end")
        if not snapshot.is_empty(drift := snapshot.diff(baseline, end, ignore=snapshot.VIEW)):
            print(json.dumps({k: v for k, v in drift.items() if v}, ensure_ascii=False)[:1500])
            print("FAIL  an errored case left a change on the fixture copy: open a fresh copy with `cdv.py fixture-copy`")
    (folder / "replay.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    if args.record:  # the ledger marks modelled commands from the goldens: rebuild it and its feature files
        import features
        import ledger
        ledger.main([])
        features.main([])
    bad = [x for x in results if x["verdict"] not in ("PASS", "RECORDED", "SKIPPED-INPUT")]
    if bad:
        fail(f"live replay: {len(bad)} of {len(results)} not PASS")
    skipped = sum(x["verdict"] == "SKIPPED-INPUT" for x in results)
    if skipped == len(results):
        fail(f"live replay: all {skipped} cases SKIPPED-INPUT (the user was not idle 5 min); nothing was checked")
    print(f"PASS  live replay: {len(results) - skipped} commands" + (f", {skipped} SKIPPED-INPUT" if skipped else ""))


def cmd_prove_native(args) -> None:
    """One live proof per Bridge command id (tools/premiere/prove_native.py): run it on the open
    fixture copy with the foreground bracketed, write each PASS or FAIL to
    docs/research/native-proofs.json and regenerate the PREMIERE_FACTS "Native proofs" table.
    Restores by the case's inverse or a fresh fixture copy; never Undo."""
    import catalogue
    import dataclasses
    import snapshot
    from datetime import date
    from cutdeck.helper_protocol import caller
    from tools.premiere import prove_native
    state = load_state()
    folder = run_dir(state)
    me, session = caller(), os.environ.get("CLAUDE_CODE_SESSION_ID")
    live = prove_native.LivePremiere(premiere, lambda: cmd_fixture_copy(args), helper_command_log(),
                                     lambda who: who == me or bool(session) and session in who)
    evidence = f"prove-native-{datetime.now():%H%M%S}.json"  # one per invocation: rows cite it
    outcomes = prove_native.prove(args.ids, live, run=state["run_id"], premiere=catalogue.exe_version(catalogue.EXE),
                                  today=date.today().isoformat(), evidence=evidence)
    (folder / evidence).write_text(json.dumps([dataclasses.asdict(o) for o in outcomes], indent=1,
                                                         ensure_ascii=False, default=str), encoding="utf-8")
    for o in outcomes:
        print(f"{o.verdict:13s}{o.id}: {o.reason}" + (f" (confirmed effect {o.latency_s} s, wall {o.wall_s} s, "
                                                      f"restore {o.restore})" if o.verdict != "REFUSED" else ""))
        if o.before is not None:
            for line in (snapshot.json_diff(o.before, o.after) or ["no change"])[:10]:
                print(f"    {o.readback} {line}")
    written = prove_native.write_proofs(outcomes)
    if written:  # the ledger reads the proofs: rebuild it and its feature files, as replay --record does
        import features
        import ledger
        ledger.main([])
        features.main([])
    print(f"INFO  {written} proof(s) written to docs/research/native-proofs.json; evidence {folder / evidence}")
    bad = [o.id for o in outcomes if o.verdict != "PASS"]
    if bad:
        fail(f"prove-native: {len(bad)} of {len(outcomes)} not PASS: {', '.join(bad)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="step", required=True)
    p = sub.add_parser("launch")
    p.add_argument("--restart-helper", action="store_true", help="restart the helper on this checkout's code")
    p.add_argument("--reload-panel", action="store_true", help="save the project, then reload the panel")
    p.set_defaults(fn=cmd_launch)
    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)
    p = sub.add_parser("start")
    p.add_argument("--label", default="")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_start)
    sub.add_parser("scratch").set_defaults(fn=cmd_scratch)
    p = sub.add_parser("call")
    p.add_argument("command")
    p.add_argument("args", nargs="?", help="JSON object of arguments")
    p.add_argument("--label", default="")
    p.set_defaults(fn=cmd_call)
    p = sub.add_parser("shot")
    p.add_argument("label")
    p.add_argument("--frame", action="store_true")
    p.set_defaults(fn=cmd_shot)
    sub.add_parser("fixture-copy").set_defaults(fn=cmd_fixture_copy)
    sub.add_parser("close-fixture-copies").set_defaults(fn=cmd_close_fixture_copies)
    p = sub.add_parser("replay")
    p.add_argument("--live", action="store_true", help="after the offline tier, replay on the open fixture copy")
    p.add_argument("--family")
    p.add_argument("--all", action="store_true")
    p.add_argument("--record", action="store_true", help="write golden diffs (the starting line) instead of comparing")
    p.set_defaults(fn=cmd_replay)
    p = sub.add_parser("prove-native", help="prove Bridge command ids on the open fixture copy; writes native-proofs.json")
    p.add_argument("ids", nargs="+", metavar="id")
    p.set_defaults(fn=cmd_prove_native)
    p = sub.add_parser("cleanup")
    p.add_argument("--keep-helper", action="store_true")
    p.set_defaults(fn=cmd_cleanup)
    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
