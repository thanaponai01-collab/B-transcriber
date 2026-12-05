"""The native_* commands pass one CutDeck Bridge verb each, through the helper's own entry."""
import asyncio
import contextvars
from types import SimpleNamespace

import pytest

from cutdeck import keys, menu, native_bridge, native_registry
from cutdeck.ai_backend import Backend
from cutdeck.helper import Jobs, serve
from cutdeck.native_bridge import NativeBridgeError


@pytest.fixture(autouse=True)
def bridge(monkeypatch):
    fake = SimpleNamespace(sent=[], focused=[], fronts=[], reply=None)

    def send(verb, timeout, args):
        fake.sent.append((verb, args))
        if fake.reply is not None:
            raise fake.reply
        return {"status": "dispatched", **args}

    async def run_focused(premiere, focus, sequence, action, front=True):
        fake.focused.append((focus, sequence))
        fake.fronts.append(front)
        return {**action(), "sequence": sequence, "focus": focus}
    monkeypatch.setattr(native_bridge, "_send", send)
    monkeypatch.setattr(keys, "run_focused", run_focused)
    monkeypatch.setattr(native_bridge, "receipts", native_bridge.ReceiptLedger())
    monkeypatch.setattr(menu, "open_projects", lambda: ["copy.prproj"])
    return fake


def run(tmp_path, command, args):
    return asyncio.run(Jobs(tmp_path).premiere(command, args))


@pytest.mark.parametrize("command, args, sent", [
    ("native_list_commands", {}, ("cmd.list", {"offset": 0, "limit": 500})),
    ("native_list_commands", {"offset": 500, "limit": 20}, ("cmd.list", {"offset": 500, "limit": 20})),
    ("native_command", {"command": "cmd.sequence.lift", "focus": None}, ("cmd.run", {"context": "global", "command": "cmd.sequence.lift"})),
    ("native_mixer", {}, ("mixer.list", {})),
    ("native_mixer", {"channel": 2}, ("mixer.get", {"channel": 2})),
    ("native_mixer", {"channel": 2, "mute": True}, ("mixer.set", {"channel": 2, "mute": True})),
    ("native_mixer", {"channel": 2, "fader": -6}, ("mixer.set", {"channel": 2, "fader": -6})),
    ("native_mixer", {"select": 3}, ("mixer.set", {"select": 3})),
    ("native_mixer", {"clip_mixer_mode": False}, ("mixer.set", {"clip_mixer_mode": False})),
    ("native_lumetri", {}, ("lumetri.list", {})),
    ("native_lumetri", {"parameter": "Lumetri.Basic.Exposure"}, ("lumetri.get", {"parameter": "Lumetri.Basic.Exposure"})),
    ("native_lumetri", {"parameter": "Lumetri.Basic.Exposure", "delta": 0.5},
     ("lumetri.set", {"parameter": "Lumetri.Basic.Exposure", "delta": 0.5})),
    ("native_lumetri", {"menu": "Lumetri.Look", "delta": -1}, ("lumetri.set", {"menu": "Lumetri.Look", "delta": -1})),
    ("native_lumetri", {"menu": "Lumetri.Look", "reset": True}, ("lumetri.reset", {"menu": "Lumetri.Look"})),
    ("native_transport", {}, ("transport.get", {})),
    ("native_transport", {"action": "goto_start"}, ("transport.do", {"action": "goto_start"})),
    ("native_transport", {"action": "jog", "ticks": -10, "ticks_per_revolution": 100},
     ("transport.do", {"action": "jog", "ticks": -10, "ticks_per_revolution": 100})),
])
def test_each_command_sends_its_verb_with_only_the_fields_set(tmp_path, bridge, command, args, sent):
    run(tmp_path, command, args)
    assert bridge.sent == [sent]


@pytest.mark.parametrize("command, args, message", [
    ("native_list_commands", {"limit": 501}, "limit 1 to 500"),
    ("native_list_commands", {"offset": -1}, "offset must be"),
    ("native_command", {}, "command must be a command id"),
    ("native_command", {"command": "cmd.sequence.lift", "context": " "}, "context must be"),
    ("native_command", {"command": "cmd.sequence.lift", "focus": "anywhere"}, "focus must be one of"),
    ("native_mixer", {"channel": 2, "mute": True, "fader": 0}, "one of .* per call, not mute, fader"),
    ("native_mixer", {"mute": True}, "mute needs channel"),
    ("native_mixer", {"channel": 2, "select": 3}, "select takes no channel"),
    ("native_mixer", {"channel": 2, "mute": 1}, "mute must be true or false"),
    ("native_mixer", {"channel": True}, "channel must be a mixer channel id"),
    ("native_mixer", {"channel": 2, "fader": "-6"}, "fader must be a number"),
    ("native_lumetri", {"parameter": "a", "menu": "b"}, "not both"),
    ("native_lumetri", {"delta": 1}, "need a parameter or a menu"),
    ("native_lumetri", {"parameter": "a", "delta": 1, "reset": True}, "delta or reset"),
    ("native_lumetri", {"menu": "Lumetri.Look", "delta": 1.5}, "whole number for a menu"),
    ("native_lumetri", {"parameter": ""}, "parameter must be an id"),
    ("native_transport", {"action": "pause"}, "play, stop, goto_start, jog"),
    ("native_transport", {"action": "record"}, "proven live"),
    ("native_transport", {"action": "jog", "ticks": 10}, "jog needs ticks"),
    ("native_transport", {"action": "jog", "ticks": 10, "ticks_per_revolution": 0}, "above 0"),
    ("native_transport", {"action": "play", "ticks": 10}, "are for action jog"),
    ("native_transport", {"shuttle": True}, "takes no shuttle"),
])
def test_bad_arguments_are_refused_before_the_bridge(tmp_path, bridge, command, args, message):
    with pytest.raises(ValueError, match=message):
        run(tmp_path, command, args)
    assert bridge.sent == []


def test_a_bridge_error_reaches_the_caller_with_its_code_and_is_not_retried(tmp_path, bridge):
    bridge.reply = NativeBridgeError("sdk_error", 1348563565, "GetMenuValue failed")

    async def go():  # a helper on a free port, asked as pp.py and Backend ask
        server = await serve(Jobs(tmp_path), 0)
        try:
            await Backend(server.sockets[0].getsockname()[1]).premiere("native_lumetri", {"menu": "no.such.menu"})
        finally:
            server.close()
            await server.wait_closed()
    with pytest.raises(ValueError, match=r"sdk_error: GetMenuValue failed \(SPErr 1348563565\)"):
        asyncio.run(go())
    assert len(bridge.sent) == 1


def test_native_command_runs_inside_run_focused_with_its_focus(tmp_path, bridge):
    out = run(tmp_path, "native_command", {"command": "cmd.sequence.razorateditline.all", "sequence": "Edit"})
    assert bridge.focused == [("timeline", "Edit")]
    assert bridge.sent == [("cmd.run", {"context": "global", "command": "cmd.sequence.razorateditline.all"})]
    assert out["status"] == "dispatched" and out["sequence"] == "Edit"
    run(tmp_path, "native_command", {"command": "cmd.sequence.lift", "focus": None})
    assert bridge.focused[-1] == (None, None) and bridge.fronts == [False, False]


@pytest.mark.parametrize("command, deny_class", [
    ("cmd.file.save", "save"), ("cmd.edit.undo", "history"), ("cmd.history.clearhistory", "history"),
    ("cmd.sequence.preview", "long-running"), ("cmd.clip.enableenhancespeech", "ai"),
    ("cmd.sequence.close.gaps", "plugin-v0.1-words"), ("cmd.timeline.nudge.left.one", "unregistered"),
])
def test_native_command_refuses_a_denied_or_unregistered_id_before_focusing(tmp_path, bridge, command, deny_class):
    with pytest.raises(NativeBridgeError, match=f"denied: {deny_class}: ") as raised:
        run(tmp_path, "native_command", {"command": command, "context": "timeline" if "timeline." in command else "global"})
    assert raised.value.deny_class == deny_class and bridge.sent == [] and bridge.focused == []


@pytest.fixture
def old_routes(monkeypatch):
    """Record what the menu and key routes would have done, without Premiere."""
    old = SimpleNamespace(posted=[], pressed=[])
    monkeypatch.setattr(menu, "invoke", lambda path, front=False: old.posted.append(path) or {"menu": path})
    monkeypatch.setattr(keys, "press_command", lambda command: old.pressed.append(command) or {"command": command})

    async def run_command(premiere, command, focus, sequence):
        return {**keys.press_command(command), "focus": focus}
    monkeypatch.setattr(keys, "run_command", run_command)
    return old


def test_a_proven_menu_item_goes_through_the_bridge_and_posts_nothing(tmp_path, bridge, old_routes):
    out = run(tmp_path, "menu_command", {"path": "Sequence > Add Edit to All Tracks", "focus": None})
    assert bridge.sent == [("cmd.run", {"context": "global", "command": "cmd.sequence.razorateditline.all"})]
    assert out["route"] == "native" and old_routes.posted == []
    assert bridge.focused == [("timeline", None)] and bridge.fronts == [False]
    run(tmp_path, "menu_command", {"path": "Sequence > Lift", "sequence": "Edit"})
    assert bridge.focused[-1] == ("timeline", "Edit") and bridge.fronts[-1] is False
    assert bridge.sent[-1] == ("cmd.run", {"context": "global", "command": "cmd.sequence.lift"})


def test_undo_is_posted_from_the_menu_not_sent_to_the_bridge(tmp_path, bridge, old_routes):
    out = run(tmp_path, "menu_command", {"path": "Edit > Undo", "focus": None})
    assert bridge.sent == [] and old_routes.posted == ["Edit > Undo"] and out["focus"] is None


def test_deleting_a_proof_sends_its_item_back_to_the_menu(tmp_path, bridge, old_routes, monkeypatch):
    monkeypatch.setattr(native_registry, "ROUTED", {k: r for k, r in native_registry.ROUTED.items() if k != "cmd.sequence.lift"})
    run(tmp_path, "menu_command", {"path": "Sequence > Lift", "focus": None})
    assert bridge.sent == [] and old_routes.posted == ["Sequence > Lift"]


@pytest.mark.parametrize("args", [
    {"path": "Edit > Redo", "focus": None},  # did nothing through the bridge in the gap probe
    {"path": "Clip > Unlink", "focus": None},  # never probed
    {"path": "Edit > Ripple Delete", "focus": None},  # Undo after a bridge run left the timeline changed
    {"path": "Sequence > Make Subsequence", "focus": None},  # the same
    {"path": "Sequence > Lift", "focus": "program"},  # the bridge did nothing with another panel focused
])
def test_an_unproven_item_or_focus_keeps_the_menu(tmp_path, bridge, old_routes, args):
    run(tmp_path, "menu_command", args)
    assert bridge.sent == [] and old_routes.posted == [args["path"]]


def test_no_bridge_loaded_falls_back_to_the_menu(tmp_path, bridge, old_routes):
    bridge.reply = NativeBridgeError("unavailable", None, "pipe absent")
    out = run(tmp_path, "menu_command", {"path": "Sequence > Lift", "focus": None})
    assert old_routes.posted == ["Sequence > Lift"] and "pipe absent" in out["native_unavailable"]


def test_a_bridge_that_got_the_request_is_never_followed_by_the_menu(tmp_path, bridge, old_routes):
    bridge.reply = NativeBridgeError("timeout", None, "no host tick")  # it may still run
    with pytest.raises(NativeBridgeError, match="timeout"):
        run(tmp_path, "menu_command", {"path": "Sequence > Lift", "focus": None})
    assert old_routes.posted == []


def test_a_proven_key_command_goes_through_the_bridge_and_presses_nothing(tmp_path, bridge, old_routes):
    out = run(tmp_path, "key_command", {"command": "cmd.timeline.slide.right.one", "sequence": "Edit"})
    assert bridge.sent == [("cmd.run", {"context": "timeline", "command": "cmd.timeline.slide.right.one"})]
    assert out["route"] == "native" and old_routes.pressed == [] and bridge.focused == [("timeline", "Edit")]
    run(tmp_path, "key_command", {"command": "cmd.edit.redo", "focus": None})
    run(tmp_path, "key_command", {"command": "cmd.sequence.lift", "focus": "program"})
    assert old_routes.pressed == ["cmd.edit.redo", "cmd.sequence.lift"] and len(bridge.sent) == 1


def test_edit_copy_goes_through_the_bridge(tmp_path, bridge, old_routes):
    """paste_from's copy step (cutdeck/commands/pieces.py) sends this with focus timeline."""
    out = run(tmp_path, "menu_command", {"path": "Edit > Copy", "sequence": "piece"})
    assert bridge.sent == [("cmd.run", {"context": "global", "command": "cmd.edit.copy"})]
    assert out["route"] == "native" and old_routes.posted == []


class TrackPanel:
    def __init__(self, *reads, clip_end="100"):
        self.reads, self.calls, self.counts, self.clip_end = list(reads), [], reads[0], clip_end

    async def __call__(self, command, args):
        self.calls.append(command)
        n = len(self.calls)
        if command == "read_timeline":
            tracks = [{"id": f"{kind[0].upper()}{i + 1}", "kind": kind, "name": "", "muted": False,
                       "clips": [{"id": f"{kind[0].upper()}{i + 1}@0", "start_ticks": "0", "end_ticks": self.clip_end,
                                  "selected": n % 2 == 0}]}
                      for kind, count in zip(("video", "audio"), self.counts) for i in range(count)]
            return {"name": "Edit", "sequence_id": "s-1", "active": True, "in_ticks": "0", "out_ticks": "100",
                    "playhead_ticks": str(n), "markers": [], "tracks": tracks, "timings": {"total": n / 100}}
        if command != "read_sequence":
            return {}
        self.counts = self.reads.pop(0) if len(self.reads) > 1 else self.reads[0]
        return {"name": "Edit", "project_path": "p.prproj", "video_track_count": self.counts[0], "audio_track_count": self.counts[1]}


def track_run(name, args, panel, monkeypatch):
    from cutdeck.commands import native
    monkeypatch.setattr(native, "POLL_S", 0)
    return asyncio.run(native.COMMANDS[name].run(native.COMMANDS[name].prepare(args, None), panel))


def test_add_video_track_opens_runs_and_reads_until_the_counts_change(bridge, monkeypatch):
    panel = TrackPanel((3, 4), (3, 4), (3, 4), (4, 4))
    out = track_run("add_video_track", {"sequence": "Edit"}, panel, monkeypatch)
    assert bridge.focused == [("timeline", "Edit")] and bridge.fronts == [False]
    assert bridge.sent == [("cmd.run", {"context": "global", "command": "cmd.sequence.addvideotrack"})]
    assert out["changed"] and out["before"] == {"video": 3, "audio": 4} and out["after"] == {"video": 4, "audio": 4}


def test_a_track_command_that_did_nothing_says_so(bridge, monkeypatch):
    from cutdeck.commands import native
    monkeypatch.setattr(native, "SETTLE_S", 0.01)
    out = track_run("delete_empty_tracks", {}, TrackPanel((3, 4)), monkeypatch)
    assert bridge.sent == [("cmd.run", {"context": "global", "command": "cmd.sequence.deletetracks.empty"})]
    assert out["changed"] is False and out["before"] == out["after"]


def test_a_track_command_with_no_bridge_fails_and_reads_nothing_more(bridge, monkeypatch):
    bridge.reply = NativeBridgeError("unavailable", None, "pipe absent")
    panel = TrackPanel((3, 4))
    with pytest.raises(NativeBridgeError, match="unavailable"):
        track_run("add_video_track", {}, panel, monkeypatch)
    assert panel.calls == ["read_sequence", "read_timeline"]


def test_a_track_command_without_a_proof_is_refused_and_sends_nothing(bridge, monkeypatch):
    monkeypatch.setattr(native_registry, "ROUTED", {})
    panel = TrackPanel((3, 4))
    with pytest.raises(ValueError, match="no proof that routes"):
        track_run("add_video_track", {}, panel, monkeypatch)
    assert bridge.sent == [] and panel.calls == []


def test_a_change_mints_an_undo_receipt_and_no_change_mints_none(bridge, monkeypatch):
    out = track_run("add_video_track", {"sequence": "Edit"}, TrackPanel((3, 4), (4, 4)), monkeypatch)
    assert out["undo_receipt"].startswith("undo-")
    from cutdeck.commands import native
    monkeypatch.setattr(native, "SETTLE_S", 0.01)
    assert track_run("delete_empty_tracks", {}, TrackPanel((3, 4)), monkeypatch)["undo_receipt"] is None


@pytest.mark.parametrize("projects, why", [(["copy.prproj", "user.prproj"], "2 projects are open"),
                                           (RuntimeError("no menu bar"), "cannot tell how many projects")])
def test_a_change_with_not_one_project_open_mints_no_receipt_and_says_why(bridge, monkeypatch, projects, why):
    monkeypatch.setattr(menu, "open_projects", lambda: (_ for _ in ()).throw(projects) if isinstance(projects, Exception) else projects)
    out = track_run("add_video_track", {"sequence": "Edit"}, TrackPanel((3, 4), (4, 4)), monkeypatch)
    assert out["changed"] and out["undo_receipt"] is None and why in out["undo_receipt_refused"]


def undo_run(args, panel, monkeypatch, projects=("copy.prproj",)):
    from cutdeck.commands import native
    monkeypatch.setattr(native.menu, "open_projects", lambda: list(projects))
    return track_run("native_undo", args, panel, monkeypatch)


def test_native_undo_with_its_receipt_sends_undo_once_and_reads_the_counts_back(bridge, monkeypatch):
    receipt = track_run("add_video_track", {"sequence": "Edit"}, TrackPanel((3, 4), (4, 4)), monkeypatch)["undo_receipt"]
    panel = TrackPanel((4, 4), (4, 4), (3, 4))
    out = undo_run({"receipt": receipt}, panel, monkeypatch)
    assert bridge.sent[-1] == ("cmd.run", {"context": "global", "command": "cmd.edit.undo"})
    assert out["restored"] and out["after"] == {"video": 3, "audio": 4} and out["undid"] == "cmd.sequence.addvideotrack"
    assert bridge.focused[-1] == ("timeline", "Edit") and bridge.fronts[-1] is False
    sent = len(bridge.sent)
    with pytest.raises(NativeBridgeError, match="denied: history: no live undo receipt"):
        undo_run({"receipt": receipt}, TrackPanel((3, 4)), monkeypatch)
    assert len(bridge.sent) == sent


@pytest.mark.parametrize("why", ["no receipt", "forged", "a later bridge write", "two projects", "unreadable menu",
                                 "state moved"])
def test_native_undo_is_refused_and_sends_nothing(bridge, monkeypatch, why):
    receipt = track_run("add_video_track", {"sequence": "Edit"}, TrackPanel((3, 4), (4, 4)), monkeypatch)["undo_receipt"]
    sent, panel, projects = len(bridge.sent), TrackPanel((4, 4)), ["copy.prproj"]
    args = {"receipt": receipt}
    if why == "no receipt":
        with pytest.raises(ValueError, match="receipt must be"):
            undo_run({}, panel, monkeypatch)
        return
    if why == "forged":
        args = {"receipt": "undo-000000000000"}
    if why == "a later bridge write":
        native_bridge.call("cmd.run", context="global", command="cmd.sequence.lift")
        sent += 1
    if why == "two projects":
        projects = ["copy.prproj", "user.prproj"]
    if why == "unreadable menu":
        from cutdeck.commands import native
        monkeypatch.setattr(native.menu, "open_projects", lambda: (_ for _ in ()).throw(RuntimeError("no menu bar")))
        with pytest.raises(NativeBridgeError, match="cannot tell how many projects"):
            track_run("native_undo", args, panel, monkeypatch)
        assert len(bridge.sent) == sent
        return
    if why == "state moved":
        panel = TrackPanel((5, 4))
    with pytest.raises(NativeBridgeError, match="denied: history: "):
        undo_run(args, panel, monkeypatch, projects)
    assert len(bridge.sent) == sent


def test_native_undo_refuses_a_clip_change_that_keeps_the_track_counts(bridge, monkeypatch):
    receipt = track_run("add_video_track", {"sequence": "Edit"}, TrackPanel((3, 4), (4, 4)), monkeypatch)["undo_receipt"]
    sent = len(bridge.sent)
    with pytest.raises(NativeBridgeError, match=r"denied: history: .*differs: A1, A2, A3, A4, V1"):
        undo_run({"receipt": receipt}, TrackPanel((4, 4), clip_end="200"), monkeypatch)
    assert len(bridge.sent) == sent


def helper_run(tmp_path, monkeypatch, panel, command, args):
    from cutdeck.commands import native

    async def driver(self, command, args):
        return await panel(command, args)

    async def run_focused(premiere, focus, sequence, action, front=True):
        await premiere("open_sequence", {"sequence": sequence})
        return action()
    monkeypatch.setattr(Jobs, "_call_driver", driver)
    monkeypatch.setattr(keys, "run_focused", run_focused)
    monkeypatch.setattr(native, "POLL_S", 0)
    return asyncio.run(Jobs(tmp_path).premiere(command, args))


def test_native_undo_through_the_helper_restores_and_a_read_in_between_keeps_the_receipt(tmp_path, bridge, monkeypatch):
    receipt = helper_run(tmp_path, monkeypatch, TrackPanel((3, 4), (4, 4)), "add_video_track", {"sequence": "Edit"})["undo_receipt"]
    helper_run(tmp_path, monkeypatch, TrackPanel((4, 4)), "read_timeline", {})
    out = helper_run(tmp_path, monkeypatch, TrackPanel((4, 4), (4, 4), (3, 4)), "native_undo", {"receipt": receipt})
    assert out["restored"] and out["after"] == {"video": 3, "audio": 4} and "differs" not in out
    assert bridge.sent[-1] == ("cmd.run", {"context": "global", "command": "cmd.edit.undo"})


def test_a_panel_write_between_the_receipt_and_native_undo_voids_it(tmp_path, bridge, monkeypatch):
    receipt = helper_run(tmp_path, monkeypatch, TrackPanel((3, 4), (4, 4)), "add_video_track", {"sequence": "Edit"})["undo_receipt"]
    helper_run(tmp_path, monkeypatch, TrackPanel((4, 4)), "set_playhead", {"ticks": "0"})
    sent = len(bridge.sent)
    with pytest.raises(NativeBridgeError, match="denied: history: no live undo receipt"):
        helper_run(tmp_path, monkeypatch, TrackPanel((4, 4), (4, 4), (3, 4)), "native_undo", {"receipt": receipt})
    assert len(bridge.sent) == sent


def test_a_write_command_beginning_during_a_track_command_leaves_it_no_receipt(bridge, monkeypatch):
    class Racing(TrackPanel):
        async def __call__(self, command, args):
            if command == "read_timeline" and self.counts == (4, 4):
                native_bridge.receipts.note_write()
            return await super().__call__(command, args)
    out = track_run("add_video_track", {"sequence": "Edit"}, Racing((3, 4), (4, 4)), monkeypatch)
    assert out["changed"] and out["undo_receipt"] is None and "another write command" in out["undo_receipt_refused"]


RUN_FOCUSED = keys.run_focused


class PanelWithClient(TrackPanel):
    """A panel whose sequence switches make another client (the CutDeck panel's own HKS refresh, or
    an agent's write) send a request, in that request's own task, before the switch replies."""

    def __init__(self, jobs, requests, *reads):
        super().__init__(*reads)
        self.jobs, self.requests, self.opened = jobs, requests, 0

    async def __call__(self, command, args):
        if command == "list_project":
            return {"path": "p.prproj", "sequences": []}
        if command == "open_sequence":
            self.opened += 1
            if (request := self.requests.get(self.opened)) is not None:
                await another_client(self.jobs, *request)
        return await super().__call__(command, args)


async def another_client(jobs, command, args):
    req = {"type": "premiere", "command": command, "args": args}
    await asyncio.create_task(jobs._on_premiere(req, None), context=contextvars.Context())


def add_then_undo(tmp_path, monkeypatch, requests, between=None):
    from cutdeck import hks_enforce
    from cutdeck.commands import native
    monkeypatch.setattr(keys, "run_focused", RUN_FOCUSED)
    monkeypatch.setattr(native, "POLL_S", 0)
    monkeypatch.setattr(hks_enforce, "status", lambda *args, **kwargs: [])
    jobs = Jobs(tmp_path)
    panel = PanelWithClient(jobs, requests, (3, 4), (3, 4), (4, 4), (4, 4), (4, 4), (4, 4), (3, 4))

    async def driver(self, command, args):
        return await panel(command, args)
    monkeypatch.setattr(Jobs, "_call_driver", driver)

    async def both():
        receipt = (await jobs.premiere("add_video_track", {"sequence": "Edit"}))["undo_receipt"]
        if between is not None:
            await another_client(jobs, *between)
        return await jobs.premiere("native_undo", {"receipt": receipt})
    return asyncio.run(both())


@pytest.mark.parametrize("during", [True, False], ids=["during native_undo", "between the two"])
def test_the_panels_hks_refresh_keeps_the_receipt(tmp_path, bridge, monkeypatch, during):
    poll = ("hks_status", {})
    out = add_then_undo(tmp_path, monkeypatch, {2: poll} if during else {}, None if during else poll)
    assert out["restored"] and out["after"] == {"video": 3, "audio": 4}
    assert bridge.sent[-1] == ("cmd.run", {"context": "global", "command": "cmd.edit.undo"})


def test_another_clients_write_during_native_undo_voids_it_and_sends_nothing(tmp_path, bridge, monkeypatch):
    with pytest.raises(NativeBridgeError, match="denied: history: native Undo runs only for the receipt just redeemed"):
        add_then_undo(tmp_path, monkeypatch, {2: ("set_playhead", {"ticks": "0"})})
    assert bridge.sent == [("cmd.run", {"context": "global", "command": "cmd.sequence.addvideotrack"})]


def test_native_command_verify_and_undo_works_for_non_track_commands(tmp_path, bridge, monkeypatch):
    from cutdeck.commands import native
    monkeypatch.setattr(native, "POLL_S", 0)
    monkeypatch.setattr(native, "SETTLE_S", 0.1)

    class LiftPanel(TrackPanel):
        def __init__(self):
            super().__init__((3, 4))
            self.step = 0

        async def __call__(self, command, args):
            if command == "read_timeline":
                self.step += 1
                self.clip_end = "100" if self.step <= 1 else "50" if self.step <= 3 else "100"
            return await super().__call__(command, args)

    panel = LiftPanel()
    out = helper_run(tmp_path, monkeypatch, panel, "native_command",
                     {"command": "cmd.sequence.lift", "sequence": "Edit", "verify": True})
    assert out["changed"] is True
    assert out["after"]["changed_keys"] == ["V1", "A1", "A2", "A3", "A4"] or "V1" in out["after"]["changed_keys"]
    receipt = out["undo_receipt"]
    assert receipt and receipt.startswith("undo-")

    undone = helper_run(tmp_path, monkeypatch, panel, "native_undo", {"receipt": receipt})
    assert undone["restored"] is True and undone["undid"] == "cmd.sequence.lift"
    assert bridge.sent[-1] == ("cmd.run", {"context": "global", "command": "cmd.edit.undo"})


def test_focus_manager_caches_burst_and_invalidates_on_sequence_change(tmp_path, bridge, monkeypatch):
    from cutdeck import actions
    monkeypatch.setattr(keys, "run_focused", RUN_FOCUSED)
    monkeypatch.setattr(actions, "_ORIG_RUN_FOCUSED", RUN_FOCUSED)
    jobs = Jobs(tmp_path)
    opened = []

    async def driver(self, command, args):
        if command == "open_sequence":
            opened.append(args["sequence"])
            return {"name": args["sequence"]}
        if command == "read_sequence":
            return {"name": opened[-1] if opened else "Edit"}
        if command == "create_sequence":
            return {"name": args["name"]}
        return {}
    monkeypatch.setattr(Jobs, "_call_driver", driver)

    async def scenario():
        await jobs.premiere("native_command", {"command": "cmd.sequence.lift", "sequence": "Edit"})
        r2 = await jobs.premiere("native_command", {"command": "cmd.sequence.lift", "sequence": "Edit"})
        assert opened == ["Edit"] and r2["focus"] == {"focused": "timeline", "via": "cached"}
        await jobs.premiere("open_sequence", {"sequence": "Other"})
        r3 = await jobs.premiere("native_command", {"command": "cmd.sequence.lift", "sequence": "Other"})
        assert opened == ["Edit", "Other"] and r3["focus"] == {"focused": "timeline", "via": "cached"}
        jobs.focus.invalidate()
        await jobs.premiere("native_command", {"command": "cmd.sequence.lift", "sequence": "Other"})
        assert opened == ["Edit", "Other", "Other"]

    asyncio.run(scenario())


def test_execution_lanes_run_bridge_while_panel_held_and_serialize_bridge(tmp_path, monkeypatch):
    import threading
    import time
    jobs = Jobs(tmp_path)
    active_bridge = 0
    max_bridge = 0
    lock = threading.Lock()

    def slow_send(verb, timeout, args):
        nonlocal active_bridge, max_bridge
        with lock:
            active_bridge += 1
            max_bridge = max(max_bridge, active_bridge)
        time.sleep(0.03)
        with lock:
            active_bridge -= 1
        return {"ok": True}

    monkeypatch.setattr(native_bridge, "_send", slow_send)

    async def scenario():
        await jobs.panel_turn.acquire()
        try:
            res = await asyncio.gather(
                jobs.premiere("native_transport", {}),
                jobs.premiere("native_mixer", {}),
            )
            assert len(res) == 2 and max_bridge == 1
        finally:
            jobs.panel_turn.release()

    asyncio.run(scenario())
