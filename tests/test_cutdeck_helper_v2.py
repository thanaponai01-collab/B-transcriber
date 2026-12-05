"""Helper v2 (docs/archive/arch-design-helper-v2.md): request ids answered out of order, pushed job
events, the CPU lane, jobs that outlive the helper, and the panel as the Premiere driver.
Every test talks to a real helper socket on an ephemeral port."""

import sys
import asyncio
import json
import time

import pytest
from pathlib import Path

from cutdeck import helper
from cutdeck.ai_backend import Backend
from cutdeck.helper import PPRO_TICKS_PER_SECOND, Jobs, serve


async def _with_helper(jobs, body):
    server = await serve(jobs, 0)
    try:
        return await body(server.sockets[0].getsockname()[1])
    finally:
        server.close()
        await server.wait_closed()


def _connect(port):
    from websockets.asyncio.client import connect
    return connect(f"ws://127.0.0.1:{port}", max_size=1 << 24)


async def _recv(ws, timeout=5):
    return json.loads(await asyncio.wait_for(ws.recv(), timeout))


def test_replies_carry_the_request_id_and_do_not_wait_for_slower_ones(tmp_path, monkeypatch):
    """A slow frame_bounds (on its worker thread) doesn't hold up a status sent after it."""
    monkeypatch.setattr(helper.frame_bounds, "measure_request",
                        lambda *_: (time.sleep(0.5), {"bounds": None})[1])

    async def body(port):
        async with _connect(port) as ws:
            await ws.send(json.dumps({"id": 1, "type": "frame_bounds"}))
            await ws.send(json.dumps({"id": 2, "type": "status", "job_id": "0" * 32}))
            first, second = await _recv(ws), await _recv(ws)
        assert (first["id"], first["ok"]) == (2, False) and "Unknown job" in first["message"]
        assert (second["id"], second["ok"], second["bounds"]) == (1, True, None)

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_a_request_without_an_id_gets_a_reply_without_one(tmp_path):
    async def body(port):
        async with _connect(port) as ws:
            await ws.send(json.dumps({"type": "hello", "version": helper.VERSION}))
            reply = await _recv(ws)
        assert reply["ok"] and "id" not in reply

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_a_one_megabyte_request_is_read(tmp_path):
    """The old 64 KB cap closed the socket at ~200 clips; a JSON sequence read is bigger."""
    async def body(port):
        async with _connect(port) as ws:
            await ws.send(json.dumps({"id": "big", "type": "status", "job_id": "x", "pad": "p" * (1 << 20)}))
            reply = await _recv(ws)
        assert reply["id"] == "big" and "Unknown job" in reply["message"]

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def _media(folder):
    path = folder / "A.mp4"
    path.write_bytes(b"")
    return str(path)


def test_watch_pushes_progress_then_the_finished_job(tmp_path, monkeypatch):

    def slow_loader(*_):
        while not release_flag:
            time.sleep(0.01)
        raise RuntimeError("no audio stream")  # a finding in the plan, not a failed job

    release_flag = False
    monkeypatch.setattr(helper, "_load_audio", slow_loader)
    jobs = Jobs(tmp_path / "jobs")

    async def body(port):
        nonlocal release_flag
        async with _connect(port) as ws:
            await ws.send(json.dumps({"id": 1, "type": "plan_sync",
                                      "clips": [{"id": "a", "path": _media(tmp_path), "duration_s": 5}]}))
            job = await _recv(ws)
            await ws.send(json.dumps({"id": 2, "type": "watch", "job_id": job["job_id"]}))
            watched = await _recv(ws)
            assert watched["id"] == 2 and watched["state"] == "running"
            release_flag = True
            events = []
            while not events or events[-1]["job"]["state"] == "running":
                events.append(await _recv(ws))
        assert all(e["event"] == "job" and e["job"]["job_id"] == job["job_id"] for e in events)
        assert events[-1]["job"]["state"] == "ready"
        assert events[-1]["job"]["plan"]["placements"][0]["status"] == "no_audio"
        assert not jobs.watchers  # a finished job keeps no watchers

    asyncio.run(_with_helper(jobs, body))


def test_watching_a_finished_job_just_returns_it(tmp_path):
    jobs = Jobs(tmp_path)
    folder = tmp_path / ("a" * 32)
    folder.mkdir()
    jobs.jobs["a" * 32] = {"job_id": "a" * 32, "job_type": "cut", "state": "no_cuts"}

    async def body(port):
        async with _connect(port) as ws:
            await ws.send(json.dumps({"id": 1, "type": "watch", "job_id": "a" * 32}))
            assert (await _recv(ws))["state"] == "no_cuts"
        assert not jobs.watchers

    asyncio.run(_with_helper(jobs, body))


# --- move 4: jobs survive a helper restart ---------------------------------------------------

def _saved_job(folder, job_id, **fields):
    (folder / job_id).mkdir(parents=True)
    job = {"job_id": job_id, "job_type": "cut", **fields}
    (folder / job_id / "job.json").write_text(json.dumps(job), encoding="utf-8")


def test_a_job_running_when_the_helper_stopped_reads_as_interrupted(tmp_path):
    _saved_job(tmp_path, "b" * 32, state="running", progress={"pct": 40, "stage": "Transcribing"})
    _saved_job(tmp_path, "c" * 32, state="ready", cuts={"cuts_frames": [[1, 2]]})
    _saved_job(tmp_path, "d" * 32, state="prepared", source_path=str(tmp_path / "sequence.json"))

    async def _test():
        jobs = Jobs(tmp_path)  # a fresh helper: nothing in memory
        running = await jobs.dispatch({"type": "status", "job_id": "b" * 32})
        assert running["state"] == "interrupted" and "restarted" in running["message"]
        saved = json.loads((tmp_path / ("b" * 32) / "job.json").read_text(encoding="utf-8"))
        assert saved["state"] == "interrupted"
        assert (await jobs.dispatch({"type": "status", "job_id": "c" * 32}))["cuts"] == {"cuts_frames": [[1, 2]]}
        # Prepared is still startable: its source is on disk, and start reads it from there.
        assert (await jobs.dispatch({"type": "status", "job_id": "d" * 32}))["state"] == "prepared"
        for bad in ("../" + "e" * 29, "E" * 32, 7, None, "f" * 32):
            with pytest.raises(ValueError, match="Unknown job"):
                await jobs.dispatch({"type": "status", "job_id": bad})

    asyncio.run(_test())


def test_mcp_reports_an_interrupted_job(tmp_path):
    _saved_job(tmp_path, "b" * 32, state="running")

    async def body(port):
        return await Backend(port).status("b" * 32)

    view = asyncio.run(_with_helper(Jobs(tmp_path), body))
    assert view["state"] == "interrupted"


# --- move 3: the panel as the Premiere driver ------------------------------------------------

async def _driver(port, answer, commands=("read_sequence", "apply_cuts", "add_markers")):
    """A stand-in panel: registers, then answers each call with `answer(call)`."""
    ws = await _connect(port).__aenter__()
    await ws.send(json.dumps({"id": "r", "type": "register_driver", "commands": list(commands)}))
    assert (await _recv(ws))["registered"]
    calls = []

    async def loop():
        async for raw in ws:
            call = json.loads(raw)
            calls.append(call)
            reply = answer(call)
            if reply is not None:
                await ws.send(json.dumps({"type": "driver_reply", "call": call["call"], **reply}))

    return ws, calls, asyncio.create_task(loop())


def test_a_premiere_command_round_trips_through_the_panel(tmp_path):
    async def body(port):
        ws, calls, task = await _driver(port, lambda c: {"ok": True, "result": {"name": "Seq 1"}})
        backend = Backend(port)
        assert await backend.premiere_status() == {
            "connected": True, "commands": ["read_sequence", "apply_cuts", "add_markers"]}
        assert await backend.premiere("read_sequence") == {"name": "Seq 1"}
        assert calls[0]["command"] == "read_sequence" and calls[0]["args"] == {}
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_without_a_panel_the_command_says_to_open_it(tmp_path):
    async def body(port):
        with pytest.raises(ValueError, match="open the CutDeck panel"):
            await Backend(port).premiere("read_sequence")
        assert (await Backend(port).premiere_status())["connected"] is False

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_a_panel_that_disconnects_fails_the_pending_call(tmp_path):
    async def body(port):
        ws, calls, task = await _driver(port, lambda c: None)  # never answers
        pending = asyncio.create_task(Backend(port).premiere("read_sequence"))
        while not calls:
            await asyncio.sleep(0.01)
        task.cancel()
        await ws.close()
        with pytest.raises(ValueError, match="disconnected"):
            await pending
        with pytest.raises(ValueError, match="open the CutDeck panel"):
            await Backend(port).premiere("read_sequence")

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_without_a_panel_the_routes_the_refusal_names_still_run(tmp_path, monkeypatch):
    # The refusal tells a stranded agent how to save and look (2026-11-24: an agent sent File > Save
    # with the default timeline focus, which needs the panel, and concluded nothing could save).
    from cutdeck import keys, menu, native_bridge, screenshot
    posted, bridge_calls = [], []
    monkeypatch.setattr(menu, "invoke", lambda path, front=False: posted.append(path) or {"menu": path})
    monkeypatch.setattr(keys, "_bring_to_front", lambda hwnd: True)  # no real Premiere to bring forward
    monkeypatch.setattr(keys.screenshot, "premiere_window", lambda: 1)
    monkeypatch.setattr(menu, "list_items", lambda query: [{"path": "File > Save"}])
    monkeypatch.setattr(keys, "list_commands", lambda query: [])
    monkeypatch.setattr(keys, "active_kys", lambda: "Win.kys")
    monkeypatch.setattr(screenshot, "capture", lambda: {"path": "C:/shot.png"})
    monkeypatch.setattr(native_bridge, "_send", lambda verb, timeout, args: bridge_calls.append((verb, args)) or {"ok": True})
    runs = {
        "menu_command with focus null": ("menu_command", {"path": "File > Save", "focus": None}),
        "list_menu": ("list_menu", {}),
        "list_key_commands": ("list_key_commands", {}),
        "screenshot": ("screenshot", {}),
        "native_list_commands": ("native_list_commands", {}),
        "native_command with focus null": ("native_command", {"command": "cmd.sequence.lift", "focus": None}),
        "native_mixer": ("native_mixer", {}),
        "native_lumetri": ("native_lumetri", {}),
        "native_transport": ("native_transport", {}),
    }
    assert set(runs) == set(helper.PANEL_FREE)

    async def body(port):
        backend = Backend(port)
        ws, _, task = await _driver(port, lambda c: {"ok": True, "result": {}})
        task.cancel()
        await ws.close()  # the panel was here and left
        while (await backend.premiere_status())["connected"]:
            await asyncio.sleep(0.01)
        with pytest.raises(ValueError, match=r"since \d\d:\d\d:\d\d.*menu_command with focus null"):
            await backend.premiere("read_sequence")
        for command, args in runs.values():
            await backend.premiere(command, args)
        assert posted == ["File > Save"]
        assert [v for v, _ in bridge_calls] == ["cmd.list", "cmd.run", "mixer.list", "lumetri.list", "transport.get"]

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_the_panels_refusal_is_the_callers_error(tmp_path):
    async def body(port):
        ws, _, task = await _driver(port, lambda c: {"ok": False, "message": "CutDeck panel is busy"})
        with pytest.raises(ValueError, match="panel is busy"):
            await Backend(port).premiere("read_sequence")
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_apply_cuts_sends_a_finished_jobs_cut_list_and_nothing_else(tmp_path):
    jobs = Jobs(tmp_path)
    cuts = {"cuts_frames": [[10, 20]], "ticks_per_frame": "8475667200", "sequence_duration_frames": 900}
    jobs.jobs["a" * 32] = {"job_id": "a" * 32, "job_type": "cut", "state": "ready", "cuts": cuts,
                           "context": {"sequence_id": "seq-guid", "sequence_name": "Interview"},
                           "result_name": "Interview — CutDeck aaaaaaaa"}
    jobs.jobs["b" * 32] = {"job_id": "b" * 32, "job_type": "cut", "state": "running"}
    jobs.jobs["c" * 32] = {"job_id": "c" * 32, "job_type": "transcribe", "state": "ready"}

    async def body(port):
        ws, calls, task = await _driver(port, lambda c: {"ok": True, "result": {"cuts": 1}})
        backend = Backend(port)
        assert await backend.premiere("apply_cuts", {"job_id": "a" * 32}) == {"cuts": 1}
        assert calls[0]["args"] == {"cuts": cuts, "sequence_id": "seq-guid", "sequence_name": "Interview",
                                    "result_name": "Interview — CutDeck aaaaaaaa"}
        for job_id in ("b" * 32, "c" * 32):
            with pytest.raises(ValueError, match="finished rough cut"):
                await backend.premiere("apply_cuts", {"job_id": job_id})
        with pytest.raises(ValueError, match="Unknown job"):
            await backend.premiere("apply_cuts", {"job_id": "d" * 32})
        assert len(calls) == 1  # refused requests never reach the panel
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(jobs, body))


def test_add_markers_reach_the_panel_as_exact_ticks(tmp_path):
    async def body(port):
        ws, calls, task = await _driver(port, lambda c: {"ok": True, "result": {"added": 1}})
        backend = Backend(port)
        await backend.premiere("add_markers", {"markers": [
            {"start_s": 1.5, "duration_s": 0.25, "name": "cut 1", "comment": "removed 0.3 s"}]})
        assert calls[0]["args"]["markers"] == [{
            "start_ticks": str(PPRO_TICKS_PER_SECOND * 3 // 2), "duration_ticks": str(PPRO_TICKS_PER_SECOND // 4),
            "name": "cut 1", "comment": "removed 0.3 s"}]
        for bad in ([], [{"start_s": -1}], [{"start_s": "1"}], [{"start_s": 1, "name": 5}], "x",
                    [{"start_s": 1}] * (helper.MAX_MARKERS + 1)):
            with pytest.raises(ValueError):
                await backend.premiere("add_markers", {"markers": bad})
        assert len(calls) == 1
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_only_the_fixed_commands_exist(tmp_path):
    async def body(port):
        ws, calls, task = await _driver(port, lambda c: {"ok": True, "result": None}, commands=["read_sequence"])
        backend = Backend(port)
        with pytest.raises(ValueError, match="Unknown Premiere command"):
            await backend.premiere("eval", {"code": "app.quit()"})
        with pytest.raises(ValueError, match="does not offer add_markers"):
            await backend.premiere("add_markers", {"markers": [{"start_s": 0}]})
        async with _connect(port) as other:
            await other.send(json.dumps({"id": 1, "type": "register_driver", "commands": ["eval"]}))
            assert "Unknown driver commands" in (await _recv(other))["message"]
        assert calls == []
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_menu_and_key_routes_run_in_the_helper_and_reach_the_panel_through_it(tmp_path, monkeypatch):
    # One way in: a script's Backend reaches the Win32 routes too, and they reach the panel
    # through the helper's own command path (docs/PREMIERE_CONTROL_MAP.md).
    from cutdeck import keys, menu, screenshot
    posted = []
    monkeypatch.setattr(menu, "invoke", lambda path, front=False: posted.append(path) or {"menu": path})
    monkeypatch.setattr(keys, "_bring_to_front", lambda hwnd: True)  # no real Premiere to bring forward
    monkeypatch.setattr(keys.screenshot, "premiere_window", lambda: 1)
    monkeypatch.setattr(screenshot, "capture", lambda: {"path": "C:/shot.png"})

    async def body(port):
        backend = Backend(port)
        assert await backend.premiere("screenshot") == {"path": "C:/shot.png"}  # no panel needed
        ws, calls, task = await _driver(port, lambda c: {"ok": True, "result": {"name": "Edit"}},
                                        commands=["read_sequence", "open_sequence"])
        out = await backend.premiere("menu_command", {"path": "Clip > Unlink"})
        assert out["menu"] == "Clip > Unlink" and out["sequence"] == "Edit"
        assert posted == ["Clip > Unlink"]
        assert [c["command"] for c in calls] == ["read_sequence", "open_sequence", "read_sequence"]
        with pytest.raises(ValueError, match="focus must be one of"):
            await backend.premiere("key_command", {"command": "cmd.edit.rippledelete", "focus": "anywhere"})
        async with _connect(port) as other:  # a panel cannot claim a helper command
            await other.send(json.dumps({"id": 1, "type": "register_driver", "commands": ["menu_command"]}))
            assert "Unknown driver commands" in (await _recv(other))["message"]
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(Jobs(tmp_path), body))


# --- pp.py: the one way in for agents and scripts ----------------------------------------------

def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_pp_types_key_value_args_and_runs_them_through_the_panel(tmp_path, monkeypatch, capsys):
    import pp

    async def body(port):
        monkeypatch.setattr(pp, "PORT", port)
        ws, calls, task = await _driver(port, lambda c: {"ok": True, "result": {"did": c["command"], "n": 7}},
                                        commands=["add_markers", "open_sequence", "read_sequence"])
        run = lambda *argv: asyncio.to_thread(pp.main, list(argv))
        assert await run("add_markers", 'markers=[{"start_s": 2, "name": "check"}]') == 0
        assert calls[0]["args"]["markers"][0]["start_ticks"] == str(2 * PPRO_TICKS_PER_SECOND)
        assert await run("open_sequence", "sequence=2") == 0  # a text parameter stays text
        assert calls[1]["args"] == {"sequence": "2"}
        assert await run("read_sequence", "-q", "r['n'] * 2") == 0
        assert capsys.readouterr().out.split()[-1] == "14"
        assert await asyncio.to_thread(lambda: pp.pp.read_sequence()) == {"did": "read_sequence", "n": 7}
        assert await run("read_sequence", "sequence_id=x") == 1  # the helper refuses a key the command lacks
        assert "read_sequence takes no sequence_id" in capsys.readouterr().err
        assert await run("read_sequenc") == 1
        assert "did you mean read_sequence" in capsys.readouterr().err
        assert len(calls) == 4  # the refused ones never reach the panel
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_pp_saves_a_large_answer_and_prints_its_shape(tmp_path, monkeypatch, capsys):
    import pp
    big = {"tracks": [{"id": "A1", "clips": [{"id": f"A1@{i}"} for i in range(500)]}]}

    async def body(port):
        monkeypatch.setattr(pp, "PORT", port)
        monkeypatch.setattr(pp, "MAX_PRINT", 1000)
        monkeypatch.setattr(pp, "SAVED", tmp_path)
        ws, calls, task = await _driver(port, lambda c: {"ok": True, "result": big})
        assert await asyncio.to_thread(pp.main, ["read_sequence"]) == 0
        printed = json.loads(capsys.readouterr().out.splitlines()[-1])
        assert printed["shape"] == {"tracks": ["1 items", {"id": "str", "clips": ["500 items", {"id": "str"}]}]}
        assert json.loads(Path(printed["saved"]).read_text(encoding="utf-8")) == big
        # a bad -q after the command ran is not the command's failure
        assert await asyncio.to_thread(pp.main, ["read_sequence", "-q", "r['nope']"]) == 2
        assert "read_sequence ran (it is done; do not run it again)" in capsys.readouterr().err
        assert len(calls) == 2
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_pp_help_describes_commands_without_a_helper(monkeypatch, capsys):
    import pp
    monkeypatch.setattr(pp, "PORT", _free_port())
    assert pp.main(["help", "add_transition"]) == 0
    assert "add_transition clips:list[str]" in capsys.readouterr().out
    assert pp.main(["help", "set_parm"]) == 1
    assert "did you mean set_param" in capsys.readouterr().err
    assert pp.main(["list_project"]) == 1
    assert "python -m cutdeck.helper" in capsys.readouterr().err


def test_a_key_the_command_does_not_take_is_refused_before_it_runs(tmp_path):
    # Logged 2026-11-25..30: read_timeline sequence_id= silently read the ACTIVE sequence.
    async def body(port):
        ws, calls, task = await _driver(port, lambda c: {"ok": True, "result": {}}, commands=["read_timeline"])
        backend = Backend(port)
        with pytest.raises(ValueError, match="read_timeline takes no sequence_id"):
            await backend.premiere("read_timeline", {"sequence_id": "4e8f"})
        # build_sequence's options may ride on top (into, steps, ...): its own check answers, not this one
        with pytest.raises(ValueError) as refused:
            await backend.premiere("build_sequence", {"project": "rel.prproj", "into": True, "steps": []})
        assert "takes no" not in str(refused.value)
        assert calls == []
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_calls_from_several_callers_take_turns_at_the_panel(tmp_path):
    # The panel refuses a second call while one runs (driver.js `handle`): logged 2026-11-28/29, the
    # panel's own hks_status poll and agents' calls refused each other as "busy".
    async def body(port):
        ws = await _connect(port).__aenter__()
        await ws.send(json.dumps({"id": "r", "type": "register_driver", "commands": ["read_sequence"]}))
        assert (await _recv(ws))["registered"]
        state = {"running": 0, "most": 0}

        async def answer(call):
            if state["running"]:
                reply = {"ok": False, "message": "CutDeck panel is busy with another action"}
            else:
                state["running"] += 1
                state["most"] = max(state["most"], state["running"])
                await asyncio.sleep(0.05)
                state["running"] -= 1
                reply = {"ok": True, "result": {"n": call["args"]}}
            await ws.send(json.dumps({"type": "driver_reply", "call": call["call"], **reply}))

        async def panel():
            async for raw in ws:
                asyncio.create_task(answer(json.loads(raw)))

        task = asyncio.create_task(panel())
        backend = Backend(port)
        results = await asyncio.gather(*(backend.premiere("read_sequence") for _ in range(3)))
        assert len(results) == 3 and state["most"] == 1
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_a_call_that_waited_its_turn_still_gets_its_whole_timeout(tmp_path, monkeypatch):
    # Sent with the time left after waiting, a write could be applied and still reported as failed.
    import dataclasses
    monkeypatch.setitem(helper.COMMANDS, "read_sequence", dataclasses.replace(helper.COMMANDS["read_sequence"], timeout_s=1))

    async def body(port):
        ws = await _connect(port).__aenter__()
        await ws.send(json.dumps({"id": "r", "type": "register_driver", "commands": ["read_sequence"]}))
        assert (await _recv(ws))["registered"]

        async def answer(call):
            await asyncio.sleep(0.7)
            await ws.send(json.dumps({"type": "driver_reply", "call": call["call"], "ok": True, "result": 1}))

        async def panel():
            async for raw in ws:
                asyncio.create_task(answer(json.loads(raw)))

        task = asyncio.create_task(panel())
        backend = Backend(port)
        assert await asyncio.gather(backend.premiere("read_sequence"), backend.premiere("read_sequence")) == [1, 1]
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_a_call_stuck_in_the_panel_fails_the_callers_behind_it_by_name(tmp_path, monkeypatch):
    monkeypatch.setattr(helper, "LINE_WAIT_S", 0.2)

    async def body(port):
        ws = await _connect(port).__aenter__()
        await ws.send(json.dumps({"id": "r", "type": "register_driver", "commands": ["read_sequence", "list_project"]}))
        assert (await _recv(ws))["registered"]
        calls = []

        async def panel():
            async for raw in ws:
                calls.append(json.loads(raw))  # never answers: the first call is stuck

        task = asyncio.create_task(panel())
        backend = Backend(port)
        stuck = asyncio.create_task(backend.premiere("read_sequence"))
        await asyncio.sleep(0.05)
        with pytest.raises(ValueError, match="busy with read_sequence for 0.2 s; list_project was not sent"):
            await backend.premiere("list_project")
        assert [c["command"] for c in calls] == ["read_sequence"]
        stuck.cancel()
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(Jobs(tmp_path), body))


def test_pp_imports_where_stdout_is_not_a_console():
    import subprocess
    code = ("import io, contextlib, sys\n"
            "with contextlib.redirect_stdout(io.StringIO()):\n    import pp\n"
            "sys.stdout = None\nimport importlib; importlib.reload(pp)\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def _lose_the_panel_mid_call(jobs):
    async def body(port):
        ws, calls, task = await _driver(port, lambda c: None)  # never answers
        pending = asyncio.create_task(Backend(port).premiere("read_sequence"))
        while not calls:
            await asyncio.sleep(0.01)
        task.cancel()
        await ws.close()
        with pytest.raises(ValueError, match="disconnected before it answered"):
            await pending

    asyncio.run(_with_helper(jobs, body))


def test_a_panel_lost_mid_command_keeps_premieres_crash_data(tmp_path, monkeypatch):
    from cutdeck import crash_capture
    db = tmp_path / "local/Temp/Adobe/Premiere Pro/27.0/SentryIO-db"
    logs = tmp_path / "roaming/Adobe/Premiere Pro/Logs"
    (db / "abc.run").mkdir(parents=True)
    (db / "abc.run/__sentry-breadcrumb1").write_bytes(b"crumbs")
    logs.mkdir(parents=True)
    (logs / "UXPLogs_2026-11-30_23-17-20_1.log").write_bytes(b"x" * crash_capture.LOG_TAIL + b"placed at 180 ms")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setattr(crash_capture, "premiere_running", lambda: False)
    threads = []
    jobs = Jobs(tmp_path / "jobs")
    jobs.on_loss = lambda folder, commands: threads.append(crash_capture.capture(folder, commands, watch_s=2))
    _lose_the_panel_mid_call(jobs)
    # the dump lands after the panel is gone, and Premiere's reporter deletes it once uploaded
    (db / "external").mkdir()
    (db / "external/1.envelope.acr").write_bytes(b"MDMP")
    threads[0].join(10)
    (kept,) = (tmp_path / "jobs/crashes").iterdir()
    assert (kept / "sentry/27.0/abc.run/__sentry-breadcrumb1").read_bytes() == b"crumbs"
    assert (kept / "sentry/27.0/external/1.envelope.acr").read_bytes() == b"MDMP"
    tail = (kept / "uxp/UXPLogs_2026-11-30_23-17-20_1.log").read_bytes()
    assert tail.endswith(b"placed at 180 ms") and len(tail) == crash_capture.LOG_TAIL
    note = json.loads((kept / "lost.json").read_text(encoding="utf-8"))
    assert note["in_flight"] == ["read_sequence"] and note["premiere_running_after_watch"] is False


def test_a_failed_capture_leaves_the_callers_error_alone(tmp_path):
    def broken(folder, commands):
        raise OSError("disk full")

    jobs = Jobs(tmp_path)
    jobs.on_loss = broken
    _lose_the_panel_mid_call(jobs)


def test_a_panel_closed_with_nothing_in_flight_captures_nothing(tmp_path):
    seen = []

    async def body(port):
        ws, calls, task = await _driver(port, lambda c: {"ok": True, "result": {}})
        await Backend(port).premiere("read_sequence")
        task.cancel()
        await ws.close()
        await asyncio.sleep(0.2)

    jobs = Jobs(tmp_path)
    jobs.on_loss = lambda folder, commands: seen.append(commands)
    asyncio.run(_with_helper(jobs, body))
    assert seen == []


def test_finished_cuts_evicted_from_jobs_memory_but_hydrated_for_status_and_apply_cuts(tmp_path, monkeypatch):
    jobs = Jobs(tmp_path / "jobs")
    job_id = "e" * 32
    folder = jobs.directory / job_id
    folder.mkdir()
    seq_snap = {"name": "Interview", "sequence_id": "seq-1", "tracks": [{"kind": "audio", "clips": [{"media": "a.wav"}]}]}
    seq_path = folder / "sequence.json"
    seq_path.write_text(json.dumps(seq_snap), encoding="utf-8")
    cuts_payload = {"cuts_frames": [[10, 20]], "ticks_per_frame": "8475667200",
                    "sequence_duration_frames": 900, "report": {"kept": 1}}
    (folder / "cuts.json").write_text(json.dumps(cuts_payload), encoding="utf-8")
    monkeypatch.setattr(helper, "check_reference_audio", lambda seq, trk: {"track": 0, "files": ["a.wav"]})
    monkeypatch.setattr(helper.sequence_model, "from_panel_json", lambda snap: snap)

    class _DoneProc:
        returncode = 0
        def __init__(self):
            self.stdout = self._lines()
        async def _lines(self):
            if False:
                yield b""
        async def wait(self):
            return 0

    async def fake_subproc(*a, **k):
        return _DoneProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_subproc)
    job = {"job_id": job_id, "job_type": "cut", "state": "running", "source_path": str(seq_path),
           "log_path": str(folder / "process.log"), "reference_track": None,
           "context": {"sequence_id": "seq-1", "sequence_name": "Interview", "asr": False},
           "result_name": "Interview — CutDeck eeeeeeee"}
    jobs.jobs[job_id] = job

    async def body(port):
        await jobs._run(job)
        assert "cuts" not in jobs.jobs[job_id]
        assert "cuts_path" in jobs.jobs[job_id]
        status = await jobs.dispatch({"type": "status", "job_id": job_id})
        assert status["cuts"]["cuts_frames"] == [[10, 20]]
        assert status["cuts"]["source_sequence"] == seq_snap

        ws, calls, task = await _driver(port, lambda c: {"ok": True, "result": {"cuts": 1}})
        assert await Backend(port).premiere("apply_cuts", {"job_id": job_id}) == {"cuts": 1}
        assert calls[0]["args"]["cuts"]["cuts_frames"] == [[10, 20]]
        task.cancel()
        await ws.close()

    asyncio.run(_with_helper(jobs, body))
