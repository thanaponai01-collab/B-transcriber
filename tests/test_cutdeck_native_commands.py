"""The native_* commands pass one CutDeck Bridge verb each, through the helper's own entry."""
import asyncio
from types import SimpleNamespace

import pytest

from cutdeck import keys, menu, native_bridge, native_routes
from cutdeck.ai_backend import Backend
from cutdeck.helper import Jobs, serve
from cutdeck.native_bridge import NativeBridgeError


@pytest.fixture(autouse=True)
def bridge(monkeypatch):
    """A fake bridge: records (verb, args) and answers like the plugin. No test reaches the pipe."""
    fake = SimpleNamespace(sent=[], focused=[], reply=None)

    def call(verb, timeout=2.0, **args):
        fake.sent.append((verb, args))
        if fake.reply is not None:
            raise fake.reply
        return {"status": "dispatched", **args}

    async def run_focused(premiere, focus, sequence, action):
        fake.focused.append((focus, sequence))
        return {**action(), "sequence": sequence, "focus": focus}
    monkeypatch.setattr(native_bridge, "call", call)
    monkeypatch.setattr(keys, "run_focused", run_focused)
    return fake


def run(tmp_path, command, args):
    return asyncio.run(Jobs(tmp_path).premiere(command, args))


@pytest.mark.parametrize("command, args, sent", [
    ("native_list_commands", {}, ("cmd.list", {"offset": 0, "limit": 500})),
    ("native_list_commands", {"offset": 500, "limit": 20}, ("cmd.list", {"offset": 500, "limit": 20})),
    ("native_command", {"command": "cmd.edit.undo", "focus": None}, ("cmd.run", {"context": "global", "command": "cmd.edit.undo"})),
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
    ("native_command", {"command": "cmd.edit.undo", "context": " "}, "context must be"),
    ("native_command", {"command": "cmd.edit.undo", "focus": "anywhere"}, "focus must be one of"),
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
    run(tmp_path, "native_command", {"command": "cmd.edit.undo", "focus": None})
    assert bridge.focused[-1] == (None, None)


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
    run(tmp_path, "menu_command", {"path": "Edit > Undo", "sequence": "Edit"})
    assert bridge.focused[-1] == ("timeline", "Edit")  # the same focusing as the menu route
    assert bridge.sent[-1] == ("cmd.run", {"context": "global", "command": "cmd.edit.undo"})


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


def test_every_menu_item_maps_to_a_proven_command():
    assert set(native_routes.MENU.values()) <= set(native_routes.PROVEN)
