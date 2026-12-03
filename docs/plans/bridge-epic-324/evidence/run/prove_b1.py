"""Blast-radius proof for PR B1 (feat/native-registry). Runs the branch's real native_routes, keys.run_focused
and native_registry with a fake panel (premiere), fake Bridge, fake menu/keys. Compares with trunk's
native_routes (git show master:cutdeck/native_routes.py, saved next to this file).
Run from the worktree root:  python <this file>"""
import asyncio, importlib.util, os, subprocess, sys, time
from pathlib import Path

REPO = Path.cwd()
sys.path.insert(0, str(REPO))
HERE = Path(__file__).resolve().parent

t0 = time.perf_counter()
from cutdeck import native_registry as reg  # noqa: E402
print(f"import native_registry: {(time.perf_counter() - t0) * 1000:.1f} ms")
from cutdeck import keys, menu, native_bridge, native_routes, screenshot  # noqa: E402

spec = importlib.util.spec_from_file_location("trunk_native_routes", HERE / "trunk_native_routes.py")
trunk = importlib.util.module_from_spec(spec); spec.loader.exec_module(trunk)

fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not ok:
        fails.append(name)

# A. Which ids routing dropped versus trunk's PROVEN, and menu paths dropped.
dropped = sorted(set(trunk.PROVEN) - set(reg.ROUTED))
added = sorted(set(reg.ROUTED) - set(trunk.PROVEN))
print("trunk PROVEN", len(trunk.PROVEN), "branch ROUTED", len(reg.ROUTED))
print("dropped from routing:", dropped)
print("added to routing:", added)
print("menu paths no longer routed:", sorted(p for p, i in trunk.MENU.items() if reg.command_for(menu_path=p, focus=None) is None))

# Fakes. log records every side effect in order.
log = []
state = {"bridge": "up", "panel": True, "active": "Edit"}

async def premiere(command, args=None):
    if not state["panel"]:
        raise ValueError("No CutDeck panel is connected: ... These run without it: menu_command with focus null, ...")
    log.append(("panel", command, (args or {}).get("sequence")))
    if command == "read_sequence":
        if state["active"] is None:
            raise ValueError("no active sequence")
        return {"name": state["active"]}
    if command == "open_sequence":
        state["active"] = args["sequence"]
    return {}

def bridge_call(verb, timeout=2.0, **a):
    if state["bridge"] != "up":
        log.append(("bridge-refused", a.get("command")))
        raise native_bridge.NativeBridgeError("unavailable", None, "no pipe")
    log.append(("bridge", verb, a.get("context"), a.get("command")))
    return {"status": "dispatched"}

native_bridge.call = bridge_call
menu.invoke = lambda path: (log.append(("menu-post", path)), {"posted": path})[1]
keys.press_command = lambda c, settle_s=0.5: (log.append(("key-press", c)), {"pressed": c})[1]
keys.pick = lambda table, c: None
keys.load = lambda: {}
keys._bring_to_front = lambda hwnd: (log.append(("FRONT", hwnd)), True)[1]
screenshot.premiere_window = lambda: 4242

def go(fn, **args):
    log.clear()
    try:
        out = asyncio.run(fn(args, premiere))
        return out, None
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"

def kinds():
    return [e[0] + (":" + e[1] if e[0] == "panel" else "") for e in log]

# B. Routed menu item, focus null, Bridge absent: the menu fallback still runs, after open_sequence, no foreground.
state.update(bridge="down", panel=True, active="Edit")
out, err = go(native_routes.run_menu, path="Sequence > Add Edit", focus=None, sequence=None)
print("B branch:", kinds(), err)
check("B fallback menu post runs after open_sequence when Bridge absent (focus null)",
      err is None and kinds() == ["panel:read_sequence", "panel:open_sequence", "panel:read_sequence", "bridge-refused", "menu-post"]
      and out.get("native_unavailable"), str(out and out.get("native_unavailable")))
check("B no foreground for focus null", not any(e[0] == "FRONT" for e in log))
out, err = go(trunk.run_menu, path="Sequence > Add Edit", focus=None, sequence=None)
print("B trunk: ", kinds(), err)

# C. Same with the Bridge up: cmd.run after open_sequence, nothing posted.
state.update(bridge="up")
out, err = go(native_routes.run_menu, path="Sequence > Add Edit", focus=None, sequence="Other")
check("C Bridge up: open_sequence(Other) then cmd.run, no post, no front",
      err is None and kinds() == ["panel:open_sequence", "panel:read_sequence", "bridge"] and out["route"] == "native")

# C2. focus timeline (default): front=True still.
out, err = go(native_routes.run_menu, path="Sequence > Add Edit", focus="timeline", sequence="Edit")
check("C2 focus timeline still brings Premiere to front", err is None and any(e[0] == "FRONT" for e in log), str(kinds()))

# D. Edit > Undo focus null: posted from the menu, no panel call, no Bridge (trunk: Bridge cmd.edit.undo).
out, err = go(native_routes.run_menu, path="Edit > Undo", focus=None, sequence=None)
check("D branch Undo focus null = menu post only", err is None and kinds() == ["menu-post"], str(kinds()))
out, err = go(trunk.run_menu, path="Edit > Undo", focus=None, sequence=None)
print("D trunk Undo focus null:", kinds())

# E. No panel connected (helper PANEL_FREE promises 'menu_command with focus null').
state.update(panel=False, bridge="up")
out, err = go(native_routes.run_menu, path="Sequence > Add Edit", focus=None, sequence=None)
print("E branch, no panel, routed item focus null:", kinds(), "->", err)
check("E (regression) routed focus-null menu_command fails with no panel", err is not None and "No CutDeck panel" in err)
out, err = go(trunk.run_menu, path="Sequence > Add Edit", focus=None, sequence=None)
print("E trunk,  no panel, routed item focus null:", kinds(), "->", err or "ok")
out, err = go(native_routes.run_menu, path="Edit > Undo", focus=None, sequence=None)
check("E Undo / File > Save style unrouted items still panel-free", err is None and kinds() == ["menu-post"])

# F. Routed key id, focus null, Bridge absent: key fallback after open_sequence, front=False (press_command fronts itself).
state.update(panel=True, bridge="down", active="Edit")
out, err = go(native_routes.run_key, command="cmd.timeline.slide.right.one", focus=None, sequence=None)
check("F key fallback presses after open_sequence when Bridge absent",
      err is None and kinds()[-2:] == ["bridge-refused", "key-press"] and "panel:open_sequence" in kinds(), str(kinds()))

# G. No active sequence, routed item, focus null: branch fails before acting; trunk would have acted.
state.update(bridge="up", active=None)
out, err = go(native_routes.run_menu, path="View > Playback Resolution > Full", focus=None, sequence=None)
print("G branch, no active sequence:", kinds(), "->", err)
out2, err2 = go(trunk.run_menu, path="View > Playback Resolution > Full", focus=None, sequence=None)
print("G trunk,  no active sequence:", kinds(), "->", err2 or "ok")

# H. Import-time: missing / malformed proofs file breaks every import of the helper's command table.
probe = ("import pathlib,sys; sys.path.insert(0, r'%s'); real=pathlib.Path.read_text\n"
         "def rt(self,*a,**k):\n"
         "    if self.name=='native-proofs.json':\n"
         "        if '%%s'=='missing': raise FileNotFoundError(self)\n"
         "        return '{\"proofs\": [{\"id\": 1}]}'\n"
         "    return real(self,*a,**k)\n"
         "pathlib.Path.read_text=rt\n"
         "import cutdeck.driver_commands") % str(REPO)
for mode in ("missing", "malformed"):
    r = subprocess.run([sys.executable, "-c", probe % mode], capture_output=True, text=True, cwd=REPO)
    last = (r.stderr.strip().splitlines() or ["(none)"])[-1]
    check(f"H {mode} proofs file breaks `import cutdeck.driver_commands`", r.returncode != 0, last)

# I. key_command now reaches the two track ids through the Bridge (new routed ids).
state.update(panel=True, bridge="up", active="Edit")
out, err = go(native_routes.run_key, command="cmd.sequence.addvideotrack", focus=None, sequence=None)
check("I key_command cmd.sequence.addvideotrack goes native", err is None and kinds()[-1] == "bridge", str(kinds()))

# J. key_command cmd.edit.undo: trunk sent it to the Bridge; branch presses the key (foreground + keyboard).
out, err = go(native_routes.run_key, command="cmd.edit.undo", focus=None, sequence=None)
check("J branch key_command Undo presses the key", err is None and kinds() == ["key-press"], str(kinds()))
out, err = go(trunk.run_key, command="cmd.edit.undo", focus=None, sequence=None)
print("J trunk key_command Undo:", kinds())

# K. Never both: a `lost` reply (may have run) must not fall back to the menu or key.
def lost_call(verb, timeout=2.0, **a):
    log.append(("bridge-lost", a.get("command")))
    raise native_bridge.NativeBridgeError("lost", None, "may have run")
native_bridge.call = lost_call
for fn, kw in ((native_routes.run_menu, {"path": "Sequence > Add Edit"}), (native_routes.run_key, {"command": "cmd.timeline.slide.right.one"})):
    out, err = go(fn, focus=None, sequence=None, **kw)
    check(f"K lost on {list(kw.values())[0]}: raises, no menu post or key press",
          err is not None and not any(e[0] in ("menu-post", "key-press") for e in log), f"{kinds()} {err}")

print("\nunexpected results:", fails or "none")
