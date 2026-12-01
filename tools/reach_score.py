"""Score a way of reaching Premiere commands by what an agent pays, on a fixed task set.

    python tools/reach_score.py [--designs baseline,pp] [--runs 5] [--out score.json]

Starts the real helper on a spare port (CUTDECK_PORT) with a fake CutDeck panel that answers
every panel command at once with a canned answer, so only the client's cost is timed. Each task
is written once per design, as an agent would type it in one Bash call. Per task it measures:

  chars_in   characters the agent writes (its generation time)
  wall_s     wall time of the call, median of --runs
  chars_out  characters the call puts back into the agent's context
  ok         the output has the task's answer (or, for a mistake task, names the fix)

agent_s = 2.29 + 0.00589 * chars_in + wall_s per call: the model's gap before a tool call,
fitted on 523 real Premiere calls (tools/reach_cost.py, Theil-Sen, 2026-12-01). The score of a
design is the geometric mean, over agent_s, chars_in, chars_out and client lines, of
baseline / design. A task a design fails counts double its agent_s (a retry turn).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 7896
THINK_S, THINK_PER_CHAR = 2.29, 0.00589
TICKS = 254016000000
SEQ = "1 YOUTUBE D1"


def _clips(track: str, n: int) -> list[dict]:
    return [{"id": f"{track}@{i * 5 * TICKS}", "name": f"C{i:04d}.MP4", "start_ticks": str(i * 5 * TICKS),
             "end_ticks": str((i * 5 + 4) * TICKS), "in_ticks": str(i * TICKS), "out_ticks": str((i + 4) * TICKS),
             "disabled": False, "media_path": f"G:\\Me\\Works\\20261126 - โหนกระแส\\1. FOOTAGE\\C{i:04d}.MP4"}
            for i in range(n)]


TIMELINE = {"sequence_id": "4e8f8b03-1", "name": SEQ, "end_ticks": str(300 * 5 * TICKS),
            "tracks": [{"id": t, "name": t, "kind": "video" if t[0] == "V" else "audio", "clips": _clips(t, 60)}
                       for t in ("V1", "V2", "V3", "A1", "A2", "A3", "A4")]}
ANSWERS = {
    "list_project": {"project": "G:\\Me\\Works\\20261126.prproj",
                     "sequences": [{"name": n, "id": f"id{i}"} for i, n in enumerate([SEQ, "2 FB D1", "Backup"] +
                                                                                       [f"piece {i}" for i in range(27)])]},
    "read_timeline": TIMELINE,
    "open_sequence": {"opened": SEQ},
    "save_project": {"saved": "G:\\Me\\Works\\20261126.prproj"},
    "set_playhead": {"ticks": "254016000000"},
    "export_frame": {"path": "C:\\Users\\x\\CutDeck\\Frames\\f1.jpg", "ticks": "254016000000"},
    "select_clips": {"selected": 60},
    "set_param": {"set": True},
}

# (name, expected text in the output, {design: invocation}). Baseline is the commonest real idiom
# (helper_protocol.ask in a python -c / heredoc, 307 of 523 calls), as agents wrote it.
ASK = "PYTHONIOENCODING=utf-8 python -c \"\nfrom cutdeck.helper_protocol import ask\n"
HEREDOC = "PYTHONIOENCODING=utf-8 python - <<'EOF'\nfrom cutdeck.helper_protocol import ask\n"
TASKS = [
    ("sequence names", "2 FB D1", {
        "baseline": ASK + "r=ask({'type':'premiere','command':'list_project','args':{}})['result']\n"
                          "print([s['name'] for s in r['sequences']])\"",
        "pp": "python pp.py list_project -q \"[s['name'] for s in r['sequences']]\""}),
    ("A1 clip starts", "A1@0", {
        "baseline": ASK + f"r=ask({{'type':'premiere','command':'read_timeline','args':{{'sequence':'{SEQ}','tracks':['A1']}}}})['result']\n"
                          "print([(c['id'],c['start_ticks']) for t in r['tracks'] for c in t['clips']])\"",
        "pp": f"python pp.py read_timeline sequence='{SEQ}' tracks='[\"A1\"]' "
              "-q \"[(c['id'],c['start_ticks']) for t in r['tracks'] for c in t['clips']]\""}),
    ("save", "saved", {
        "baseline": ASK + "print(ask({'type':'premiere','command':'save_project','args':{}})['result'])\"",
        "pp": "python pp.py save_project"}),
    ("playhead", "254016000000", {
        "baseline": ASK + "print(ask({'type':'premiere','command':'set_playhead','args':{'ticks':'254016000000'}})['result'])\"",
        "pp": "python pp.py set_playhead ticks=254016000000"}),
    ("export frame", "f1.jpg", {
        "baseline": ASK + "r=ask({'type':'premiere','command':'export_frame','args':{'ticks':'254016000000'}})['result']\n"
                          "print(r['path'])\"",
        "pp": "python pp.py export_frame ticks=254016000000 -q \"r['path']\""}),
    ("select V2", "60", {
        "baseline": HEREDOC + f"p=lambda c,a={{}}:ask({{'type':'premiere','command':c,'args':a}})['result']\n"
                              f"t=p('read_timeline',{{'sequence':'{SEQ}','tracks':['V2']}})\n"
                              "ids=[c['id'] for x in t['tracks'] for c in x['clips']]\n"
                              f"print(p('select_clips',{{'sequence':'{SEQ}','clips':ids}}))\nEOF",
        "pp": "python - <<'EOF'\nfrom pp import pp\n"
              f"t=pp.read_timeline(sequence='{SEQ}',tracks=['V2'])\n"
              f"print(pp.select_clips(sequence='{SEQ}',clips=[c['id'] for x in t['tracks'] for c in x['clips']]))\nEOF"}),
    ("set param", "true", {
        "baseline": ASK + "print(ask({'type':'premiere','command':'set_param','args':{'clip':'V2@0','component':1,'param':1,'value':120}})['result'])\"",
        "pp": "python pp.py set_param clip=V2@0 component=1 param=1 value=120"}),
    ("open then end", "381024000000000", {
        "baseline": HEREDOC + f"ask({{'type':'premiere','command':'open_sequence','args':{{'sequence':'{SEQ}'}}}})\n"
                              "print(ask({'type':'premiere','command':'read_timeline','args':{}})['result']['end_ticks'])\nEOF",
        "pp": f"python pp.py open_sequence sequence='{SEQ}' && python pp.py read_timeline -q \"r['end_ticks']\""}),
    ("typo names the fix", "read_timeline", {
        "baseline": ASK + "print(ask({'type':'premiere','command':'read_timline','args':{}})['result'])\"",
        "pp": "python pp.py read_timline"}),
    ("bad arg names the fix", "tracks", {
        "baseline": ASK + "print(ask({'type':'premiere','command':'read_timeline','args':{'track':['A1']}})['result'])\"",
        "pp": "python pp.py read_timeline track='[\"A1\"]'"}),
    # Finding the command for a task: baselines are the real lookups agents ran (transcripts,
    # 2026-11-25..30), each its first try. pp has no search (rounds 4 and 7: no gain), so for a task
    # in words it is the same grep of the control map (None); `help <command>` answers argument lookups.
    ("find: add a transition", "add_transition", {
        "baseline": "grep -n -i \"transition\" docs/PREMIERE_CONTROL_MAP.md | head -20",
        "pp": None}),
    ("find: ripple delete", "edit_clips", {
        "baseline": "grep -n -i \"ripple\" docs/PREMIERE_CONTROL_MAP.md | head -15",
        "pp": None}),
    ("find: export", "export_sequence", {
        "baseline": r'grep -n -i "export\|render audio\|encode" docs/PREMIERE_CONTROL_MAP.md | head -30',
        "pp": None}),
    ("find: in/out marks", "set_in_out", {
        "baseline": r"""grep -n -i '"set_in_out\|"set_in\|in_out\|"mark_' cutdeck/driver_commands.py | head""",
        "pp": None}),
    ("find: place media args", "at_ticks", {
        "baseline": "grep -n '\"place_media\"' -A14 cutdeck/driver_commands.py | head -18",
        "pp": "python pp.py help place_media"}),
    ("find: razor", "Add Edit", {
        "baseline": "grep -n -i \"razor\" docs/PREMIERE_CONTROL_MAP.md | head",
        "pp": None}),
    ("find: speed", "set_speed", {
        "baseline": "grep -n -i \"speed\" cutdeck/driver_commands.py | head -20",
        "pp": None}),
    ("learn set_param", "at_ticks", {
        "baseline": "grep -n -A 30 '\"set_param\": Command' cutdeck/driver_commands.py",
        "pp": "python pp.py help set_param"}),
]
BASELINE_CLIENT_LINES = 300  # helper_protocol + premiere_cli + ai_backend at master 1a5160ad (premiere_cli since deleted)
MCP_CLIENT_LINES = 407  # helper_protocol + mcp_server + ai_backend at 95b8440d (mcp_server since deleted)
CLIENT_FILES = {"baseline": ["cutdeck/helper_protocol.py", "cutdeck/premiere_cli.py", "cutdeck/ai_backend.py"],
                "pp": ["cutdeck/helper_protocol.py", "pp.py"]}  # + the helper's _on_commands


async def _fake_panel(stop: threading.Event) -> None:
    from websockets.asyncio.client import connect
    from cutdeck.driver_commands import PANEL_COMMANDS
    from cutdeck.helper_protocol import VERSION
    while not stop.is_set():
        try:
            async with connect(f"ws://127.0.0.1:{PORT}", max_size=1 << 24) as ws:
                await ws.send(json.dumps({"type": "hello", "version": VERSION}))
                await ws.recv()
                await ws.send(json.dumps({"type": "register_driver", "commands": list(PANEL_COMMANDS)}))
                async for raw in ws:
                    msg = json.loads(raw)
                    if "call" in msg:
                        answer = ANSWERS.get(msg["command"])
                        wanted = (msg.get("args") or {}).get("tracks")
                        if msg["command"] == "read_timeline" and wanted:  # as the panel does
                            answer = {**answer, "tracks": [t for t in answer["tracks"] if t["id"] in wanted]}
                        reply = {"type": "driver_reply", "call": msg["call"], "ok": answer is not None,
                                 "result": answer, "message": f"fake panel has no answer for {msg['command']}"}
                        await ws.send(json.dumps(reply, ensure_ascii=False))
        except OSError:
            await asyncio.sleep(0.2)


def start_helper(jobs: Path, root: Path):
    """The helper of the checkout at `root` (the baseline's: master's), with the fake panel."""
    env = {**os.environ, "CUTDECK_PORT": str(PORT), "PYTHONIOENCODING": "utf-8"}
    helper = subprocess.Popen([sys.executable, "-m", "cutdeck.helper", "--port", str(PORT), "--jobs-dir", str(jobs)],
                              cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    stop = threading.Event()
    threading.Thread(target=lambda: asyncio.run(_fake_panel(stop)), daemon=True).start()
    from cutdeck.helper_protocol import exchange
    for _ in range(100):
        try:
            if exchange([{"type": "premiere_status"}], PORT)["connected"]:
                return helper, stop
        except Exception:
            pass
        time.sleep(0.2)
    helper.kill()
    raise SystemExit("helper or fake panel did not come up")


def run(invocation: str) -> tuple[float, str]:
    env = {**os.environ, "CUTDECK_PORT": str(PORT)}
    env.pop("PYTHONIOENCODING", None)  # an agent's shell has none unless the call sets it
    started = time.perf_counter()
    done = subprocess.run(["bash", "-c", invocation], cwd=ROOT, env=env, capture_output=True)
    wall = time.perf_counter() - started
    return wall, (done.stdout + done.stderr).decode("utf-8", errors="replace")


# A registered MCP server, scored analytically (it is registered nowhere, so no agent ran it): one tool
# call per command (MCP cannot chain or project), one ToolSearch per tool's first use (tools load
# deferred), the agent writes the JSON arguments, the whole result comes back, no process start.
_V2 = [c["id"] for t in TIMELINE["tracks"] if t["id"] == "V2" for c in t["clips"]]
MCP_STEPS = {
    "sequence names": [("call", "list_project", {})],
    "A1 clip starts": [("call", "read_timeline", {"sequence": SEQ, "tracks": ["A1"]})],
    "save": [("call", "save_project", {})],
    "playhead": [("call", "set_playhead", {"ticks": "254016000000"})],
    "export frame": [("call", "export_frame", {"ticks": "254016000000"})],
    "select V2": [("call", "read_timeline", {"sequence": SEQ, "tracks": ["V2"]}),
                  ("call", "select_clips", {"sequence": SEQ, "clips": _V2})],
    "set param": [("call", "set_param", {"clip": "V2@0", "component": 1, "param": 1, "value": 120})],
    "open then end": [("call", "open_sequence", {"sequence": SEQ}), ("call", "read_timeline", {})],
    "typo names the fix": [("error", "No such tool available: premiere_read_timline")],
    "bad arg names the fix": [("call", "read_timeline", {"track": ["A1"]})],
    "find: add a transition": [("search", "transition")], "find: ripple delete": [("search", "ripple delete")],
    "find: export": [("search", "export")], "find: in/out marks": [("search", "in out marks")],
    "find: place media args": [("search", "select:premiere_place_media")], "find: razor": [("search", "razor")],
    "find: speed": [("search", "speed")], "learn set_param": [("search", "select:premiere_set_param")],
}


def mcp_rows() -> list[dict]:
    from cutdeck.commands.core import command_entries
    from cutdeck.driver_commands import COMMANDS
    from cutdeck.helper_protocol import VERSION, exchange
    schema = sum(len(json.dumps(e)) for e in command_entries(COMMANDS, []).values()) / len(COMMANDS)
    loaded, rows = set(), []
    for name, _, _ in TASKS:
        calls = chars_in = chars_out = 0
        wall = 0.0
        for kind, what, *rest in MCP_STEPS[name]:
            calls += 1
            if kind == "search":  # ToolSearch returns up to 5 tool schemas
                chars_in += len(what) + 30
                chars_out += int(schema * (1 if what.startswith("select:") else 5))
                continue
            if kind == "error":
                chars_in += 30
                chars_out += len(what)
                continue
            if what not in loaded:  # first use of this tool: ToolSearch to load it
                loaded.add(what)
                calls += 1
                chars_in += len(what) + 40
                chars_out += int(schema)
            args = rest[0]
            chars_in += len(f"premiere_{what}") + len(json.dumps(args, ensure_ascii=False))
            started = time.perf_counter()
            try:
                reply = exchange([{"type": "hello", "version": VERSION},
                                  {"type": "premiere", "command": what, "args": args}], PORT)
                chars_out += len(json.dumps(reply["result"], ensure_ascii=False))
            except ValueError as exc:
                chars_out += len(str(exc))
            wall += time.perf_counter() - started
        agent = calls * THINK_S + THINK_PER_CHAR * chars_in + wall
        rows.append({"task": name, "chars_in": chars_in, "wall_s": round(wall, 3), "chars_out": chars_out,
                     "ok": True, "agent_s": round(agent, 2), "calls": calls})
    return rows


def lines(files: list[str]) -> int:
    return sum(len((ROOT / f).read_text(encoding="utf-8").splitlines()) for f in files if (ROOT / f).exists())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--designs", default="baseline,pp")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--out")
    parser.add_argument("--baseline-root", type=Path, default=ROOT,
                        help="checkout whose helper the baseline runs against, e.g. a `git archive master` export")
    args = parser.parse_args()
    designs = args.designs.split(",")
    sys.path.insert(0, str(ROOT))
    os.environ["CUTDECK_PORT"] = str(PORT)
    report = {}
    for design in designs:
        with tempfile.TemporaryDirectory() as jobs:
            helper, stop = start_helper(Path(jobs), args.baseline_root if design == "baseline" else ROOT)
            try:
                rows = mcp_rows() if design == "mcp" else []
                for name, expect, invocations in (TASKS if design != "mcp" else []):
                    text = invocations[design] or invocations["baseline"]  # None: the same lookup as today
                    results = [run(text) for _ in range(args.runs)]
                    wall = statistics.median(w for w, _ in results)
                    out = results[-1][1]
                    ok = expect.lower() in out.lower() and (len(out) < 5000 or not name.endswith("fix"))
                    calls = 1
                    agent = calls * THINK_S + THINK_PER_CHAR * len(text) + wall
                    rows.append({"task": name, "chars_in": len(text), "wall_s": round(wall, 3),
                                 "chars_out": len(out), "ok": ok, "agent_s": round(agent * (1 if ok else 2), 2),
                                 "out": out[:160]})
                report[design] = {"tasks": rows, "agent_s": sum(r["agent_s"] for r in rows),
                                  "chars_in": sum(r["chars_in"] for r in rows),
                                  "chars_out": sum(r["chars_out"] for r in rows),
                                  "wall_s": sum(r["wall_s"] for r in rows),
                                  "ok": sum(r["ok"] for r in rows),
                                  "client_lines": {"baseline": BASELINE_CLIENT_LINES, "mcp": MCP_CLIENT_LINES}.get(
                                      design) or lines(CLIENT_FILES[design])}
            finally:
                stop.set()
                helper.kill()
    base = report.get("baseline")
    for design, r in report.items():
        print(f"\n== {design}: ok {r['ok']}/{len(TASKS)}  agent_s {r['agent_s']:.1f}  chars_in {r['chars_in']}  "
              f"chars_out {r['chars_out']}  wall_s {r['wall_s']:.2f}  client_lines {r['client_lines']}")
        for t in r["tasks"]:
            print(f"  {t['task']:24s} in {t['chars_in']:5d} out {t['chars_out']:6d} wall {t['wall_s']:.3f} "
                  f"ok {t['ok']!s:5s} agent {t['agent_s']:.2f}")
        if base and design != "baseline":
            ratios = {k: base[k] / r[k] for k in ("agent_s", "chars_in", "chars_out", "wall_s", "client_lines")}
            score = math.exp(statistics.mean(math.log(ratios[k]) for k in ("agent_s", "chars_in", "chars_out",
                                                                            "client_lines")))
            r["ratios"], r["score"] = ratios, score
            print("  ratios " + ", ".join(f"{k} {v:.2f}x" for k, v in ratios.items()) + f"  SCORE {score:.2f}x")
            keep = [i for i, t in enumerate(TASKS) if t[0] != "bad arg names the fix"]
            sub = {k: sum(base["tasks"][i][k] for i in keep) / sum(r["tasks"][i][k] for i in keep)
                   for k in ("agent_s", "chars_in", "chars_out")}
            print("  without the bad-key task: " + ", ".join(f"{k} {v:.2f}x" for k, v in sub.items()))
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
