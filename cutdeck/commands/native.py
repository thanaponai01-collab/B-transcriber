"""The native commands: each passes one verb family of the CutDeck Bridge, a Control Surface plugin
serving Premiere's command table and its mixer, Lumetri and transport suites over a named pipe
(tools/native-cutdeck/README.md, client cutdeck/native_bridge.py). A bridge error is the command's
error, with its code, and is never retried. native_bridge.call refuses any `cmd.run` outside
cutdeck/native_registry.py or in a cutdeck/deny.json class; Undo runs only as native_undo. The
marker suite has no command: it saw no sequence markers live (PREMIERE_FACTS "Bridge marker.list").
cutdeck/driver_commands.py lists them in the one table."""
from __future__ import annotations

import asyncio
import textwrap
import time

from cutdeck import keys, menu, native_bridge, native_registry
from cutdeck.commands.core import Command, Premiere, _flag, _focus_arguments, _nonblank, _sequence

MAX_PAGE = 500  # the bridge's cmd.list limit
# transport.do actions with a live run (PREMIERE_FACTS "Bridge transport.do"); the bridge has more.
TRANSPORT_ACTIONS = ("play", "stop", "goto_start", "jog")
BOOLEAN, NUMBER, WHOLE = "true or false", "a number", "a whole number from 0"
MIXER_SETS = {"mute": BOOLEAN, "solo": BOOLEAN, "record": BOOLEAN, "fader": NUMBER, "select": WHOLE,
              "clip_mixer_mode": BOOLEAN}


def _is(value, kind: str) -> bool:
    if kind == BOOLEAN:
        return type(value) is bool
    return type(value) in (int, float) if kind == NUMBER else type(value) is int and value >= 0


def _list_commands_arguments(args: dict, jobs) -> dict:
    offset, limit = args.get("offset", 0), args.get("limit", MAX_PAGE)
    if not _is(offset, WHOLE) or not _is(limit, WHOLE) or not 1 <= limit <= MAX_PAGE:
        raise ValueError(f"offset must be a whole number from 0 and limit 1 to {MAX_PAGE}")
    return {"verb": "cmd.list", "args": {"offset": offset, "limit": limit}}


def _command_arguments(args: dict, jobs) -> dict:
    context = _nonblank(args.get("context", "global"), "context must be a context id (premiere_native_list_commands)")
    command = _nonblank(args.get("command"), "command must be a command id (premiere_native_list_commands)")
    return {"verb": "cmd.run", "args": {"context": context, "command": command}, **_focus_arguments(args)}


def _mixer_arguments(args: dict, jobs) -> dict:
    channel = args.get("channel")
    if channel is not None and not _is(channel, WHOLE):
        raise ValueError("channel must be a mixer channel id (premiere_native_mixer with no arguments lists them)")
    sets = [name for name in MIXER_SETS if args.get(name) is not None]
    if len(sets) > 1:
        raise ValueError(f"set one of {', '.join(MIXER_SETS)} per call, not {', '.join(sets)}")
    if not sets:
        return {"verb": "mixer.get", "args": {"channel": channel}} if channel is not None else {"verb": "mixer.list", "args": {}}
    name = sets[0]
    if not _is(args[name], MIXER_SETS[name]):
        raise ValueError(f"{name} must be {MIXER_SETS[name]}")
    if (channel is None) == (name in ("mute", "solo", "record", "fader")):
        raise ValueError(f"{name} {'needs' if channel is None else 'takes no'} channel")
    return {"verb": "mixer.set", "args": {**({} if channel is None else {"channel": channel}), name: args[name]}}


def _lumetri_arguments(args: dict, jobs) -> dict:
    named = [name for name in ("parameter", "menu") if args.get(name) is not None]
    delta, reset = args.get("delta"), _flag(args, "reset")
    if len(named) > 1:
        raise ValueError("name a parameter or a menu, not both")
    if not named:
        if delta is not None or reset:
            raise ValueError("delta and reset need a parameter or a menu (premiere_native_lumetri with no arguments lists them)")
        return {"verb": "lumetri.list", "args": {}}
    name = named[0]
    target = {name: _nonblank(args[name], f"{name} must be an id from premiere_native_lumetri")}
    if delta is not None and reset:
        raise ValueError("give delta or reset, not both")
    if delta is None:
        return {"verb": "lumetri.reset" if reset else "lumetri.get", "args": target}
    if not (type(delta) is int if name == "menu" else _is(delta, NUMBER)):
        raise ValueError("delta must be a number (a whole number for a menu)")
    return {"verb": "lumetri.set", "args": {**target, "delta": delta}}


def _transport_arguments(args: dict, jobs) -> dict:
    action, jog = args.get("action"), {k: args[k] for k in ("ticks", "ticks_per_revolution") if args.get(k) is not None}
    if action is None and not jog:
        return {"verb": "transport.get", "args": {}}
    if action not in TRANSPORT_ACTIONS:
        raise ValueError(f"action must be one of {', '.join(TRANSPORT_ACTIONS)} (the actions proven live)")
    if action == "jog":
        if len(jog) < 2 or not all(_is(v, NUMBER) for v in jog.values()) or jog["ticks_per_revolution"] <= 0:
            raise ValueError("jog needs ticks (a number, negative goes back) and ticks_per_revolution (above 0)")
    elif jog:
        raise ValueError("ticks and ticks_per_revolution are for action jog")
    return {"verb": "transport.do", "args": {"action": action, **jog}}


SETTLE_S, POLL_S = 2.0, 0.05  # how long a track command's read-back waits for Premiere's tick


def _track_counts(sequence: dict) -> dict:
    return {"video": sequence["video_track_count"], "audio": sequence["audio_track_count"]}


def _state(timeline: dict) -> dict:
    """What of a read_timeline an edit or an Undo changes: all of it but the playhead, the clip
    selection, which sequence is active and the read's own timings."""
    tracks = [{**t, "clips": [{k: v for k, v in c.items() if k != "selected"} for c in t["clips"]]} for t in timeline["tracks"]]
    return {**{k: v for k, v in timeline.items() if k not in ("playhead_ticks", "active", "timings")}, "tracks": tracks}


async def _read_state(premiere: Premiere) -> dict:
    return _state(await premiere("read_timeline", {}))


def _state_counts(state: dict) -> dict:
    return {kind: sum(t["kind"] == kind for t in state["tracks"]) for kind in ("video", "audio")}


def _differences(now: dict, then: dict) -> list[str]:
    """The fields and track ids where two states differ."""
    a, b = ({t["id"]: t for t in s["tracks"]} for s in (now, then))
    return ([k for k in sorted(now.keys() | then.keys()) if k != "tracks" and now.get(k) != then.get(k)]
            + sorted(i for i in a.keys() | b.keys() if a.get(i) != b.get(i)))


def _track_command(command: str):
    """`changed` false means nothing happened: send no Undo for it. A change mints an undo receipt for
    native_undo holding the sequence's state before and after."""
    async def run(args: dict, premiere: Premiere) -> dict:
        route = native_registry.ROUTED.get(command)
        if route is None:
            raise ValueError(f"{command} has no proof that routes (docs/research/native-proofs.json); nothing was sent")
        await keys.run_focused(premiere, route.proof.panel, args.get("sequence"), lambda: {}, front=False)
        writes = native_bridge.writes()  # another write command beginning from here on voids the receipt
        before = await premiere("read_sequence", {})
        before_state = await _read_state(premiere)
        await asyncio.to_thread(native_bridge.call, "cmd.run", context=route.spec.context, command=command)
        after, deadline = before, time.monotonic() + SETTLE_S
        while _track_counts(after) == _track_counts(before) and time.monotonic() < deadline:
            await asyncio.sleep(POLL_S)
            after = await premiere("read_sequence", {})
        changed = _track_counts(after) != _track_counts(before)
        receipt, refused = None, None
        if changed:
            refused = await _not_one_project() or (None if after.get("project_path") else "the project has no saved path")
            if refused is None:
                after_state = await _read_state(premiere)
                if native_bridge.writes() != writes:
                    refused = "another write command began during this one, and Undo could revert it"
                else:
                    receipt = native_bridge.mint_receipt(command, after["project_path"], after["name"], before_state, after_state)
        return {"sequence": after["name"], "project_path": after.get("project_path"), "command": command,
                "changed": changed, "before": _track_counts(before), "after": _track_counts(after),
                "undo_receipt": receipt, **({"undo_receipt_refused": refused} if refused else {})}
    return run


async def _not_one_project() -> str | None:
    """Why native Undo cannot run now, or None: it needs exactly one open project, because Undo acts on
    the project in front (Window > Projects lists exactly the open ones)."""
    try:
        projects = await asyncio.to_thread(menu.open_projects)
    except Exception as error:  # no Premiere window or menu bar to read
        return f"cannot tell how many projects are open ({error})"
    if len(projects) != 1:
        return f"{len(projects)} projects are open ({', '.join(projects) or 'none read'}); native Undo needs exactly one"
    return None


def _undo_arguments(args: dict, jobs) -> dict:
    return {"receipt": _nonblank(args.get("receipt"), "receipt must be the undo_receipt a native write replied")}


async def _native_undo(args: dict, premiere: Premiere) -> dict:
    """Undo the change a receipt records, through the Bridge, once. Refused unless exactly one project is
    open and the sequence still reads as the write left it; `restored` when it then reads as before."""
    token = native_bridge.UNDOING.set(True)  # opening the sequence on the way keeps the receipt
    try:
        receipt = native_bridge.redeem(args["receipt"])
        if (refused := await _not_one_project()) is not None:
            raise native_bridge.denied("history", refused)
        await keys.run_focused(premiere, "timeline", receipt.sequence, lambda: {}, front=False)
        now = await premiere("read_sequence", {})
        state = await _read_state(premiere)
        if now.get("project_path") != receipt.project or state != receipt.after:
            differs = _differences(state, receipt.after) or ["project_path"]
            raise native_bridge.denied("history", f"{now['name']} in {now.get('project_path')} no longer reads as "
                                                  f"{receipt.command} left it in {receipt.project} (differs: {', '.join(differs)}): "
                                                  "something changed since, and Undo would revert that")
        await asyncio.to_thread(native_bridge.undo, receipt)
        expected = _state_counts(receipt.before)
        after, deadline = now, time.monotonic() + SETTLE_S
        while _track_counts(after) != expected and time.monotonic() < deadline:
            await asyncio.sleep(POLL_S)
            after = await premiere("read_sequence", {})
        differs = _differences(await _read_state(premiere), receipt.before)
        return {"sequence": after["name"], "undid": receipt.command, "restored": not differs,
                "before": _state_counts(receipt.after), "after": _track_counts(after), "expected": expected,
                **({"differs": differs} if differs else {})}
    finally:
        native_bridge.UNDOING.reset(token)


def _track_arguments(args: dict, jobs) -> dict:
    return _sequence(args)


async def _call(args: dict, premiere: Premiere) -> dict:
    return await asyncio.to_thread(native_bridge.call, args["verb"], **args["args"])


async def _run_command(args: dict, premiere: Premiere) -> dict:
    native_bridge.admit(args["args"]["context"], args["args"]["command"])  # refuse before focusing anything
    return await keys.run_focused(premiere, args["focus"], args["sequence"],
                                  lambda: native_bridge.call(args["verb"], **args["args"]))


_ROUTED_DOC = """
        premiere_menu_command and premiere_key_command send these ids through the Bridge, each on its
        own live proof (cutdeck/native_registry.py, docs/research/native-proofs.json). Every proof ran
        with the timeline focused, so with focus null the helper first opens the sequence:
""" + textwrap.indent(native_registry.describe(), " " * 8)

COMMANDS: dict[str, Command] = {
    "native_list_commands": Command(
        30, _list_commands_arguments, "read",
        """
        Premiere's whole command table through the CutDeck Bridge plugin (1,486 commands in 20
        contexts on 27.0): `total` and rows of contextID, contextName, commandID, commandName, from
        `offset`, at most `limit` (1 to 500) per call. premiere_native_command runs only the ids
        it lists (each with its own live proof); the rest of the table is for reading. Needs the
        bridge installed and added under Preferences > Control Surface
        (tools/native-cutdeck/README.md), not the CutDeck panel.
        """,
        (("offset", int, 0), ("limit", int, MAX_PAGE)),
        run=_call, routes=("native",)),
    "native_command": Command(
        60, _command_arguments, "destructive",
        """
        Run one of Premiere's own commands by its id, through the CutDeck Bridge plugin, e.g.
        context global, command cmd.sequence.razorateditline.all (Add Edit to All Tracks). Only the
        ids listed below run, each on its own live proof. Any other id replies `denied` with its
        class: the cutdeck/deny.json class (save, history, dialog, ai, user-rules, ...) or
        `unregistered`, and nothing is sent. Undo is premiere_native_undo with a receipt, or
        premiere_menu_command "Edit > Undo". The command acts on the focused
        panel and the bridge reports only "dispatched", never whether it did anything: read the
        result back (premiere_read_timeline). With focus timeline (default) `sequence` (default: the
        active one) is opened, which focuses its timeline, as
        premiere_menu_command does, which brings Premiere to the front; another focus presses that
        panel's shortcut. With focus null nothing but the command is sent: no input, no foreground.
        Use this command for Add Edit (after premiere_open_sequence, focus null), for a listed id
        in neither the menu nor the shortcut file, or when no input and no foreground are wanted;
        premiere_menu_command and premiere_key_command take this route by themselves for these ids.
        """ + _ROUTED_DOC,
        (("context", str, "global"), ("command", str), ("focus", str | None, "timeline"), ("sequence", str | None, None)),
        run=_run_command, routes=("native", "menu", "keys", "uxp")),
    "native_mixer": Command(
        30, _mixer_arguments, "write",
        """
        Premiere's audio track mixer through the CutDeck Bridge plugin. No arguments: every
        channel (id, name, flags), the master and selected channel ids, and clipMixerMode. Channel
        ids are the mixer's own, not CutDeck track ids. `channel` alone: its name, flags, fader
        (dB) and mute, solo and record (null when the channel has none). `channel` with one of
        mute, solo, record (true or false) or fader (dB): set it. select (a channel id) or
        clip_mixer_mode (true: the clip mixer), without a channel: set that. One setting per call.
        A setting replies "dispatched" with the value asked for, and Premiere applies it a tick
        later: read it back with `channel` alone.
        """,
        (("channel", int | None, None), ("mute", bool | None, None), ("solo", bool | None, None),
         ("record", bool | None, None), ("fader", float | None, None), ("select", int | None, None),
         ("clip_mixer_mode", bool | None, None)),
        run=_call, routes=("native",)),
    "native_lumetri": Command(
        30, _lumetri_arguments, "write",
        """
        Lumetri Color through the CutDeck Bridge plugin. It acts on the clip the Lumetri panel is
        bound to, not the clip under the playhead: select the clip first (premiere_select_clips)
        and read it back on the timeline (premiere_read_timeline). With nothing selected a change
        may land on a clip outside the timeline, and that change makes no undo step. No name: every
        parameter (id, name, min, max) and menu (id, name). `parameter` or `menu` (an id from that
        list) alone: its value. With `delta`: change it by that much (a whole number for a menu;
        there is no absolute setter), which adds Lumetri Color to a clip without it. With `reset`:
        reset it.
        """,
        (("parameter", str | None, None), ("menu", str | None, None), ("delta", float | None, None), ("reset", bool, False)),
        run=_call, routes=("native",)),
    "native_transport": Command(
        30, _transport_arguments, "write",
        """
        Premiere's transport through the CutDeck Bridge plugin. No action: play, stop, record and
        solo states, timeDisplayMode, and the playhead as the displayed time (a timecode string).
        action play, stop, goto_start, or jog with ticks and ticks_per_revolution (10 at 100 moved
        10 frames live). The bridge's other actions have no live run and are refused. It replies
        "dispatched": read the time back with no action. There is no absolute seek: use
        premiere_set_playhead.
        """,
        (("action", str | None, None), ("ticks", float | None, None), ("ticks_per_revolution", float | None, None)),
        run=_call, routes=("native",)),
    "add_video_track": Command(
        60, _track_arguments, "write",
        """
        Add one empty video track at the top of `sequence` (default: the active one), through the
        CutDeck Bridge (Sequence > Add Video Track; no UXP call adds an empty track on 27.0). Opens the
        sequence, takes no input and no foreground. Replies the video and audio track counts before
        and after and `changed`; when `changed` is false nothing happened, so send no Undo. A change
        replies an `undo_receipt` (null, with `undo_receipt_refused`, unless exactly one project is
        open and no other write began meanwhile): premiere_native_undo with it reverts this change,
        once. Else Undo with premiere_menu_command "Edit > Undo", focus null.
        """,
        (("sequence", str | None, None),),
        run=_track_command("cmd.sequence.addvideotrack"), routes=("native", "uxp", "menu")),
    "delete_empty_tracks": Command(
        60, _track_arguments, "destructive",
        """
        Delete every empty video and audio track of `sequence` (default: the active one), through the
        CutDeck Bridge (Premiere's Delete Empty Tracks; no UXP call removes a track on 27.0). Opens
        the sequence, takes no input and no foreground. Replies the track counts before and after and
        `changed`; false (no empty track) means nothing happened, so send no Undo. A change replies an
        `undo_receipt` for premiere_native_undo (null unless exactly one project is open and no other
        write began meanwhile). Else Undo with premiere_menu_command "Edit > Undo", focus null.
        """,
        (("sequence", str | None, None),),
        run=_track_command("cmd.sequence.deletetracks.empty"), routes=("native", "uxp", "menu")),
    "native_undo": Command(
        60, _undo_arguments, "destructive",
        """
        Undo, through the CutDeck Bridge, the one change a native write read back: `receipt` is
        that write's `undo_receipt` (add_video_track, delete_empty_tracks). A receipt works once,
        only the newest is live, and any later write command (panel, menu, keys or Bridge) voids it.
        Refused (`denied`, class history, nothing sent, the receipt used up) without a live receipt,
        when not exactly one project is open (Window > Projects), or when the sequence no longer
        reads (premiere_read_timeline: tracks, clips, In/Out, markers) as the write left it: Undo
        would then revert something else. An edit that read cannot show (another sequence, effect
        settings, the bins), made by hand in Premiere in between, is not seen and would be the one
        undone. Opens the sequence, takes no input and no foreground. Replies `restored` when the
        sequence reads as before the write, else `differs` names what does not. Any other Undo:
        premiere_menu_command "Edit > Undo", focus null.
        """,
        (("receipt", str),),
        run=_native_undo, routes=("native", "menu", "uxp")),
}
