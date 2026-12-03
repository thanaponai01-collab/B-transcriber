"""menu_command and key_command through the CutDeck Bridge: a menu item or shortcut id with a Route in
cutdeck/native_registry.py (its own live proof in docs/research/native-proofs.json) becomes `cmd.run`
instead of posting the item or pressing the key (docs/PREMIERE_CONTROL_MAP.md).

A command acts on the focused panel, and each proof ran with its panel in focus. So the helper focuses
that panel before every Bridge call. Until background focus (issue 324 B4) the only such panel is the
timeline, focused by open_sequence (keys.run_focused); with focus timeline Premiere also comes to the
front, as on the menu route, and with focus null it does not. A caller's other focus keeps the old
route. When the Bridge is not loaded the old route runs.
"""
from __future__ import annotations

from cutdeck import keys, menu, native_bridge
from cutdeck.native_registry import Route, command_for

FALLBACK = ("unavailable",)


def run_or(route: Route, fallback):
    try:
        reply = native_bridge.call("cmd.run", context=route.spec.context, command=route.spec.id)
    except native_bridge.NativeBridgeError as error:
        if error.code not in FALLBACK:
            raise
        return {**fallback(), "native_unavailable": str(error)}
    return {"route": "native", "command": route.spec.id, "context": route.spec.context, "reply": reply,
            "note": "The bridge reports only dispatched: read the result back (premiere_read_timeline)."}


async def _native(route: Route, args: dict, premiere, fallback) -> dict:
    return await keys.run_focused(premiere, route.proof.panel, args["sequence"], lambda: run_or(route, fallback),
                                  front=args["focus"] is not None)


async def run_key(args: dict, premiere) -> dict:
    route = command_for(key_command=args["command"], focus=args["focus"])
    if route is None:
        return await keys.run_command(premiere, args["command"], args["focus"], args["sequence"])
    return await _native(route, args, premiere, lambda: keys.press_command(args["command"]))


async def run_menu(args: dict, premiere) -> dict:
    route = command_for(menu_path=args["path"], focus=args["focus"])
    if route is None:
        return await keys.run_focused(premiere, args["focus"], args["sequence"], lambda: menu.invoke(args["path"]))
    return await _native(route, args, premiere, lambda: menu.invoke(args["path"]))
