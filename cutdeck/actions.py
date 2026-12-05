"""Canonical Native-First Action Engine, FocusManager, ExecutionLanes, and Verified Write Middleware.

Unifies Bridge, UXP, Menu, Keys, and UI dispatch behind one native-first path (`Bridge -> UXP ->
Menu -> Keys -> UI`), caches active `(panel, sequence)` focus across short bursts, separates
execution into explicit lanes (`bridge_lane`, `panel_lane`, `ui_input_lock`), and lifts
settle-poll + read-back + `undo_receipt` middleware so any proved native command can verify and
support `native_undo(receipt)`.
"""
from __future__ import annotations

import asyncio
import contextvars
import dataclasses
import time
from typing import Awaitable, Callable

from cutdeck import keys, native_bridge, native_registry

FALLBACK = ("unavailable",)
SETTLE_S, POLL_S = 2.0, 0.05

_ORIG_RUN_FOCUSED = keys.run_focused


@dataclasses.dataclass
class ExecutionLanes:
    """Per-plane async locks so Bridge calls never contend on the UXP panel lock or UI input."""
    panel_lock: asyncio.Lock = dataclasses.field(default_factory=asyncio.Lock)
    bridge_lock: asyncio.Lock = dataclasses.field(default_factory=asyncio.Lock)
    ui_input_lock: asyncio.Lock = dataclasses.field(default_factory=asyncio.Lock)
    gpu_active: str | None = None
    cpu_active: str | None = None


class FocusManager:
    """Tracks the last focused `(panel, sequence)` within a short TTL to avoid redundant switches."""

    def __init__(self, ttl_s: float = 2.0):
        self.ttl_s = ttl_s
        self.panel: str | None = None
        self.sequence: str | None = None
        self.focused_at: float = 0.0

    def invalidate(self) -> None:
        self.panel = None
        self.sequence = None
        self.focused_at = 0.0

    def record(self, panel: str | None, sequence: str | None = None) -> None:
        if panel is None:
            return
        self.panel = panel
        self.sequence = sequence if panel == "timeline" else None
        self.focused_at = time.monotonic()

    def matches(self, panel: str | None, sequence: str | None, front: bool) -> bool:
        if front or panel is None or self.panel != panel:
            return False
        if panel == "timeline" and (sequence is None or self.sequence != sequence):
            return False
        return (time.monotonic() - self.focused_at) <= self.ttl_s


CURRENT_LANES: contextvars.ContextVar[ExecutionLanes | None] = contextvars.ContextVar("cutdeck_lanes", default=None)
CURRENT_FOCUS: contextvars.ContextVar[FocusManager | None] = contextvars.ContextVar("cutdeck_focus", default=None)


async def run_on_bridge(fn: Callable):
    lanes = CURRENT_LANES.get()
    if lanes is not None:
        async with lanes.bridge_lock:
            return await asyncio.to_thread(fn)
    return await asyncio.to_thread(fn)


async def run_on_ui_input(fn: Callable):
    lanes = CURRENT_LANES.get()
    if lanes is not None:
        async with lanes.ui_input_lock:
            return await asyncio.to_thread(fn)
    return await asyncio.to_thread(fn)


async def run_focused(
    premiere,
    focus: str | None,
    sequence: str | None,
    action: Callable[[], dict],
    front: bool = True,
    *,
    on_bridge: bool = False,
    force_focus: bool = False,
) -> dict:
    """Focus `(focus, sequence)` once per burst if needed, then run `action` on its lane."""
    lanes = CURRENT_LANES.get()
    focus_mgr = CURRENT_FOCUS.get()
    monkeypatched = keys.run_focused is not _ORIG_RUN_FOCUSED

    async def _exec_action():
        return await (run_on_bridge(action) if on_bridge else run_on_ui_input(action))

    if not monkeypatched:
        if focus is None:
            result = await _exec_action()
            return {**result, "sequence": None, "focus": None}
        if not force_focus and focus_mgr is not None and focus_mgr.matches(focus, sequence, front):
            result = await _exec_action()
            return {
                **result,
                "sequence": sequence if focus == "timeline" else None,
                "focus": {"focused": focus, "via": "cached"},
            }

    async def _call_keys():
        try:
            result = await keys.run_focused(premiere, focus, sequence, action, front=front)
        except Exception:
            if focus_mgr is not None:
                focus_mgr.invalidate()
            raise
        if focus_mgr is not None and focus is not None and not front:
            focus_mgr.record(focus, result.get("sequence") if focus == "timeline" else None)
        return result

    if lanes is not None:
        lock = lanes.bridge_lock if on_bridge else lanes.ui_input_lock
        async with lock:
            return await _call_keys()
    return await _call_keys()


def run_bridge_or(route: native_registry.Route, fallback: Callable[[], dict]) -> dict:
    try:
        reply = native_bridge.call("cmd.run", context=route.spec.context, command=route.spec.id)
    except native_bridge.NativeBridgeError as error:
        if error.code not in FALLBACK:
            raise
        return {**fallback(), "native_unavailable": str(error)}
    return {
        "route": "native",
        "command": route.spec.id,
        "context": route.spec.context,
        "reply": reply,
        "note": "The bridge reports only dispatched: read the result back (premiere_read_timeline).",
    }


async def run_key(args: dict, premiere) -> dict:
    route = native_registry.command_for(key_command=args["command"], focus=args["focus"])
    if route is None:
        lanes = CURRENT_LANES.get()
        if lanes is not None:
            async with lanes.ui_input_lock:
                return await keys.run_command(premiere, args["command"], args["focus"], args["sequence"])
        return await keys.run_command(premiere, args["command"], args["focus"], args["sequence"])
    return await run_focused(
        premiere,
        route.proof.panel,
        args["sequence"],
        lambda: run_bridge_or(route, lambda: keys.press_command(args["command"])),
        front=False,
        on_bridge=True,
    )


async def run_menu(args: dict, premiere) -> dict:
    from cutdeck import menu

    route = native_registry.command_for(menu_path=args["path"], focus=args["focus"])
    if route is None:
        return await run_focused(
            premiere,
            args["focus"],
            args["sequence"],
            lambda: menu.invoke(args["path"]),
            on_bridge=False,
        )
    return await run_focused(
        premiere,
        route.proof.panel,
        args["sequence"],
        lambda: run_bridge_or(route, lambda: menu.invoke(args["path"], front=args["focus"] is not None)),
        front=False,
        on_bridge=True,
    )


async def run_multicam_switch(premiere, seq: str, route: native_registry.Route) -> bool:
    try:
        await run_focused(
            premiere,
            "timeline",
            seq,
            lambda: native_bridge.call("cmd.run", context=route.spec.context, command=route.spec.id),
            front=False,
            on_bridge=True,
        )
    except native_bridge.NativeBridgeError as error:
        if error.code not in FALLBACK:
            raise
        return False
    return True


def _track_counts(sequence: dict) -> dict:
    return {"video": sequence["video_track_count"], "audio": sequence["audio_track_count"]}


def _state(timeline: dict) -> dict:
    tracks = [{**t, "clips": [{k: v for k, v in c.items() if k != "selected"} for c in t["clips"]]}
              for t in timeline["tracks"]]
    return {**{k: v for k, v in timeline.items() if k not in ("playhead_ticks", "active", "timings")},
            "tracks": tracks}


async def read_timeline_state(premiere) -> dict:
    return _state(await premiere("read_timeline", {}))


def _state_counts(state: dict) -> dict:
    return {kind: sum(t["kind"] == kind for t in state["tracks"]) for kind in ("video", "audio")}


def state_differences(now: dict, then: dict) -> list[str]:
    a, b = ({t["id"]: t for t in s["tracks"]} for s in (now, then))
    return ([k for k in sorted(now.keys() | then.keys()) if k != "tracks" and now.get(k) != then.get(k)]
            + sorted(i for i in a.keys() | b.keys() if a.get(i) != b.get(i)))


async def _single_project_error(
    seq_info: dict,
    check_single_project: Callable[[], Awaitable[str | None]] | None,
) -> str | None:
    if check_single_project is not None:
        return await check_single_project()
    count = seq_info.get("open_project_count")
    if count is not None and count != 1:
        return f"{count} projects are open; native Undo needs exactly one"
    return None


async def verified_native_write(
    premiere,
    context: str,
    command: str,
    *,
    focus: str | None = "timeline",
    sequence: str | None = None,
    summary_fn: Callable[[dict], dict] | None = None,
    check_single_project: Callable[[], Awaitable[str | None]] | None = None,
    settle_s: float = SETTLE_S,
    poll_s: float = POLL_S,
) -> dict:
    """Focus, snapshot state, run `cmd.run` on `bridge_lane`, settle-poll, and mint an undo receipt."""
    await run_focused(premiere, focus, sequence, lambda: {}, front=False, on_bridge=True)
    writes_seen = native_bridge.receipts.writes
    before_seq = await premiere("read_sequence", {})
    before_state = await read_timeline_state(premiere)
    await run_on_bridge(lambda: native_bridge.call("cmd.run", context=context, command=command))

    deadline = time.monotonic() + settle_s
    if summary_fn is not None:
        before_summary = summary_fn(before_seq)
        after_seq, after_summary = before_seq, before_summary
        while after_summary == before_summary and time.monotonic() < deadline:
            await asyncio.sleep(poll_s)
            after_seq = await premiere("read_sequence", {})
            after_summary = summary_fn(after_seq)
        changed = after_summary != before_summary
        after_state = await read_timeline_state(premiere) if changed else before_state
    else:
        after_state = before_state
        after_seq = before_seq
        while after_state == before_state and time.monotonic() < deadline:
            await asyncio.sleep(poll_s)
            after_state = await read_timeline_state(premiere)
        changed = after_state != before_state
        if changed:
            after_seq = await premiere("read_sequence", {})

    receipt, refused = None, None
    if changed:
        refused = await _single_project_error(after_seq, check_single_project) or (
            None if after_seq.get("project_path") else "the project has no saved path"
        )
        if refused is None:
            receipt = native_bridge.receipts.mint(
                writes_seen, command, after_seq["project_path"], after_seq["name"], before_state, after_state
            )
            if receipt is None:
                refused = "another write command began during this one, and Undo could revert it"

    if summary_fn is not None:
        before_out, after_out = before_summary, after_summary
    else:
        diffs = state_differences(after_state, before_state) if changed else []
        before_out = {"changed_keys": diffs}
        after_out = {"changed_keys": diffs}

    return {
        "sequence": after_seq["name"],
        "project_path": after_seq.get("project_path"),
        "command": command,
        "changed": changed,
        "before": before_out,
        "after": after_out,
        "undo_receipt": receipt,
        **({"undo_receipt_refused": refused} if refused else {}),
    }


async def verified_native_undo(
    premiere,
    receipt_id: str,
    *,
    check_single_project: Callable[[], Awaitable[str | None]] | None = None,
    settle_s: float = SETTLE_S,
    poll_s: float = POLL_S,
) -> dict:
    """Redeem an `undo_receipt`, verify timeline matches `receipt.after`, undo via Bridge, and verify."""
    with native_bridge.receipts.undoing():
        receipt = native_bridge.receipts.redeem(receipt_id)
        if check_single_project is not None and (refused := await check_single_project()) is not None:
            raise native_bridge.denied("history", refused)
        await run_focused(premiere, "timeline", receipt.sequence, lambda: {}, front=False, on_bridge=True,
                          force_focus=True)
        now = await premiere("read_sequence", {})
        if check_single_project is None and (refused := await _single_project_error(now, None)) is not None:
            raise native_bridge.denied("history", refused)
        state = await read_timeline_state(premiere)
        if now.get("project_path") != receipt.project or state != receipt.after:
            differs = state_differences(state, receipt.after) or ["project_path"]
            raise native_bridge.denied(
                "history",
                f"{now['name']} in {now.get('project_path')} no longer reads as "
                f"{receipt.command} left it in {receipt.project} (differs: {', '.join(differs)}): "
                "something changed since, and Undo would revert that",
            )
        await run_on_bridge(lambda: native_bridge.undo(receipt))
        expected = _state_counts(receipt.before)
        track_counts_differed = expected != _state_counts(receipt.after)
        after, deadline = now, time.monotonic() + settle_s
        if track_counts_differed:
            while _track_counts(after) != expected and time.monotonic() < deadline:
                await asyncio.sleep(poll_s)
                after = await premiere("read_sequence", {})
            final_state = await read_timeline_state(premiere)
        else:
            final_state = state
            while final_state != receipt.before and time.monotonic() < deadline:
                await asyncio.sleep(poll_s)
                final_state = await read_timeline_state(premiere)
            after = await premiere("read_sequence", {})
        differs = state_differences(final_state, receipt.before)
        return {
            "sequence": after["name"],
            "undid": receipt.command,
            "restored": not differs,
            "before": _state_counts(receipt.after),
            "after": _track_counts(after),
            "expected": expected,
            **({"differs": differs} if differs else {}),
        }


async def run_native_command(
    args: dict,
    premiere,
    *,
    check_single_project: Callable[[], Awaitable[str | None]] | None = None,
    settle_s: float = SETTLE_S,
    poll_s: float = POLL_S,
) -> dict:
    cmd_args = args["args"]
    native_bridge.admit(cmd_args["context"], cmd_args["command"])
    if args.get("verify"):
        return await verified_native_write(
            premiere,
            cmd_args["context"],
            cmd_args["command"],
            focus=args["focus"],
            sequence=args["sequence"],
            check_single_project=check_single_project,
            settle_s=settle_s,
            poll_s=poll_s,
        )
    return await run_focused(
        premiere,
        args["focus"],
        args["sequence"],
        lambda: native_bridge.call(args["verb"], **cmd_args),
        front=False,
        on_bridge=True,
    )
