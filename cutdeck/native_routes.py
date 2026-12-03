"""Menu items and shortcut commands that menu_command and key_command send through the CutDeck
Bridge instead of posting the menu item or pressing the key (docs/PREMIERE_CONTROL_MAP.md).

Only commands the Bridge has proved equal to the menu route are listed: the gap probe's
SAME-AS-MENU cases (PREMIERE_FACTS "Bridge `cmd.run` against the menu route's goldens",
output/verify-cutdeck/runs/20261203-104917-native-gap-probe/native_replay.json) plus Undo
(PREMIERE_FACTS route proof row `native_command`) and Copy (PREMIERE_FACTS "Bridge `cmd.edit.copy` against Edit > Copy"). Redo, the paused 1/8 and 1/16 resolutions and
the comparison view did nothing through the Bridge in that run, so they stay on the menu. Commands
act on the focused panel; the seam was proved with focus null after open_sequence and with focus
timeline (live runs output/verify-cutdeck/runs/20261203-114927-native-seam and
20261203-120321-native-seam-timeline), so every other focus keeps the old route. When the Bridge
is not loaded the old route runs.
"""
from __future__ import annotations

from cutdeck import keys, menu, native_bridge

# Bridge command id -> its context, for every command proved equal to the menu or key route.
PROVEN: dict[str, str] = {
    "cmd.edit.undo": "global",
    "cmd.sequence.razorateditline": "global",
    "cmd.sequence.razorateditline.all": "global",
    "cmd.sequence.applydefaultaudiotransition": "global",
    "cmd.sequence.applydefaultvideotransition": "global",
    "cmd.sequence.applydefaulttransitions": "global",
    "cmd.clip.enable": "global",
    "cmd.edit.clear": "global",
    "cmd.set.marker": "global",
    "cmd.marker.clearmarker.all": "global",
    "cmd.common.setin": "global",
    "cmd.common.setout": "global",
    "cmd.clip.frameblend": "global",
    "cmd.clip.opticalflow": "global",
    "cmd.clip.framesample": "global",
    "cmd.marker.setsequenceinoutmarkeraroundselection.out": "global",
    "cmd.clear.inandout": "global",
    "cmd.edit.cut": "global",
    "cmd.edit.copy": "global",
    "cmd.clip.linkaudioandvideo": "global",
    "cmd.clip.videooptions.addframehold": "global",
    "cmd.clip.videooptions.insertframeholdsegment": "global",
    "cmd.edit.rippledelete": "global",
    "cmd.sequence.lift": "global",
    "cmd.sequence.extract": "global",
    "cmd.set.rangedmarker.inandout": "global",
    "cmd.set.rangedmarker": "global",
    "cmd.clear.in": "global",
    "cmd.clear.out": "global",
    "cmd.marker.clearmarker.current": "global",
    "cmd.edit.paste": "global",
    "cmd.edit.pasteinsert": "global",
    "cmd.sequence.makesubsequence": "global",
    "cmd.sequence.increaseclipvolume": "global",
    "cmd.sequence.decreaseclipvolume": "global",
    "cmd.timeline.slide.right.one": "timeline",
    "cmd.timeline.slip.left.one": "timeline",
    "cmd.sequence.rippletrimnextedittoplayhead": "global",
    "cmd.marker.setsequenceinoutmarkeraroundtargetclip": "global",
    "cmd.graphics.add.text": "global",
    "cmd.graphics.add.text.vertical": "global",
    "cmd.graphics.add.shape.rectangle": "global",
    "cmd.graphics.add.shape.ellipse": "global",
    "cmd.graphics.add.shape.polygon": "global",
    "cmd.graphics.alignment.horizontal.left": "global",
    "cmd.graphics.alignment.horizontal.center": "global",
    "cmd.graphics.alignment.horizontal.right": "global",
    "cmd.graphics.alignment.vertical.top": "global",
    "cmd.graphics.alignment.vertical.center": "global",
    "cmd.graphics.alignment.vertical.bottom": "global",
    "cmd.monitor.playback.resolution.full": "global",
    "cmd.monitor.playback.resolution.quarter": "global",
    "cmd.monitor.playback.resolution.eighth": "global",
    "cmd.monitor.playback.resolution.sixteenth": "global",
    "cmd.monitor.paused.resolution.half": "global",
    "cmd.monitor.paused.resolution.quarter": "global",
    "cmd.monitor.output.alpha": "global",
    "cmd.monitor.output.red": "global",
    "cmd.monitor.output.green": "global",
    "cmd.monitor.output.blue": "global",
    "cmd.set.colorgrade.marker": "global",
    "cmd.sequence.showthroughedits": "global",
    "cmd.sequence.selectionfollowsplayhead": "global",
    "cmd.marker.copypaste.includessequencemarkers": "global",
}

# Menu path (as premiere_list_menu prints it) -> Bridge command id, from the replay set's drives.
MENU: dict[str, str] = {
    "Edit > Undo": "cmd.edit.undo",
    "Edit > Clear": "cmd.edit.clear",
    "Edit > Cut": "cmd.edit.cut",
    "Edit > Copy": "cmd.edit.copy",
    "Edit > Paste": "cmd.edit.paste",
    "Edit > Paste Insert": "cmd.edit.pasteinsert",
    "Edit > Ripple Delete": "cmd.edit.rippledelete",
    "Clip > Enable": "cmd.clip.enable",
    "Clip > Link": "cmd.clip.linkaudioandvideo",
    "Clip > Video Options > Add Frame Hold": "cmd.clip.videooptions.addframehold",
    "Clip > Video Options > Insert Frame Hold Segment": "cmd.clip.videooptions.insertframeholdsegment",
    "Clip > Video Options > Time Interpolation > Frame Blending": "cmd.clip.frameblend",
    "Clip > Video Options > Time Interpolation > Optical Flow": "cmd.clip.opticalflow",
    "Clip > Video Options > Time Interpolation > Frame Sampling": "cmd.clip.framesample",
    "Sequence > Add Edit": "cmd.sequence.razorateditline",
    "Sequence > Add Edit to All Tracks": "cmd.sequence.razorateditline.all",
    "Sequence > Apply Audio Transition": "cmd.sequence.applydefaultaudiotransition",
    "Sequence > Apply Video Transition": "cmd.sequence.applydefaultvideotransition",
    "Sequence > Apply Default Transitions to Selection": "cmd.sequence.applydefaulttransitions",
    "Sequence > Lift": "cmd.sequence.lift",
    "Sequence > Extract": "cmd.sequence.extract",
    "Sequence > Make Subsequence": "cmd.sequence.makesubsequence",
    "Sequence > Show Through Edits": "cmd.sequence.showthroughedits",
    "Sequence > Selection Follows Playhead": "cmd.sequence.selectionfollowsplayhead",
    "Markers > Add Marker": "cmd.set.marker",
    "Markers > Clear Markers": "cmd.marker.clearmarker.all",
    "Markers > Mark In": "cmd.common.setin",
    "Markers > Mark Out": "cmd.common.setout",
    "Markers > Mark Selection": "cmd.marker.setsequenceinoutmarkeraroundselection.out",
    "Markers > Mark Clip": "cmd.marker.setsequenceinoutmarkeraroundtargetclip",
    "Markers > Clear In and Out": "cmd.clear.inandout",
    "Markers > Clear In": "cmd.clear.in",
    "Markers > Clear Out": "cmd.clear.out",
    "Markers > Clear Selected Marker": "cmd.marker.clearmarker.current",
    "Markers > Add Range Marker": "cmd.set.rangedmarker",
    "Markers > Add Range Marker to In and Out": "cmd.set.rangedmarker.inandout",
    "Markers > Add Color Reference Marker": "cmd.set.colorgrade.marker",
    "Markers > Copy Paste Includes Sequence Markers": "cmd.marker.copypaste.includessequencemarkers",
    "Graphics and Titles > New Layer > Text": "cmd.graphics.add.text",
    "Graphics and Titles > New Layer > Vertical Text": "cmd.graphics.add.text.vertical",
    "Graphics and Titles > New Layer > Rectangle": "cmd.graphics.add.shape.rectangle",
    "Graphics and Titles > New Layer > Ellipse": "cmd.graphics.add.shape.ellipse",
    "Graphics and Titles > New Layer > Polygon": "cmd.graphics.add.shape.polygon",
    "Graphics and Titles > Align to Video Frame > Left": "cmd.graphics.alignment.horizontal.left",
    "Graphics and Titles > Align to Video Frame > Center Horizontally": "cmd.graphics.alignment.horizontal.center",
    "Graphics and Titles > Align to Video Frame > Right": "cmd.graphics.alignment.horizontal.right",
    "Graphics and Titles > Align to Video Frame > Top": "cmd.graphics.alignment.vertical.top",
    "Graphics and Titles > Align to Video Frame > Center Vertically": "cmd.graphics.alignment.vertical.center",
    "Graphics and Titles > Align to Video Frame > Bottom": "cmd.graphics.alignment.vertical.bottom",
    "View > Playback Resolution > Full": "cmd.monitor.playback.resolution.full",
    "View > Playback Resolution > 1/4": "cmd.monitor.playback.resolution.quarter",
    "View > Playback Resolution > 1/8": "cmd.monitor.playback.resolution.eighth",
    "View > Playback Resolution > 1/16": "cmd.monitor.playback.resolution.sixteenth",
    "View > Paused Resolution > 1/2": "cmd.monitor.paused.resolution.half",
    "View > Paused Resolution > 1/4": "cmd.monitor.paused.resolution.quarter",
    "View > Display Mode > Alpha": "cmd.monitor.output.alpha",
    "View > Display Mode > Red": "cmd.monitor.output.red",
    "View > Display Mode > Green": "cmd.monitor.output.green",
    "View > Display Mode > Blue": "cmd.monitor.output.blue",
}

FOCUSES = ("timeline", None)  # the focuses the seam was proved with
FALLBACK = ("unavailable", "busy")  # the Bridge got no request: the old route is safe to run


def command_for(menu_path: str | None = None, key_command: str | None = None, focus: str | None = None) -> str | None:
    """The Bridge command id to run instead, or None for the old route."""
    command = MENU.get(menu_path) if menu_path is not None else key_command
    return command if command in PROVEN and focus in FOCUSES else None


def run_or(command: str | None, fallback):
    """Run `command` through the Bridge, else (no command, or the Bridge got no request) `fallback()`."""
    if command is not None:
        try:
            reply = native_bridge.call("cmd.run", context=PROVEN[command], command=command)
        except native_bridge.NativeBridgeError as error:
            if error.code not in FALLBACK:
                raise
            return {**fallback(), "native_unavailable": str(error)}
        return {"route": "native", "command": command, "context": PROVEN[command], "reply": reply,
                "note": "The bridge reports only dispatched: read the result back (premiere_read_timeline)."}
    return fallback()


async def run_key(args: dict, premiere) -> dict:
    """key_command: through the Bridge when the command is proved there, else its key is pressed."""
    command = command_for(key_command=args["command"], focus=args["focus"])
    if command is None:
        return await keys.run_command(premiere, args["command"], args["focus"], args["sequence"])
    return await keys.run_focused(premiere, args["focus"], args["sequence"],
                                  lambda: run_or(command, lambda: keys.press_command(args["command"])))


async def run_menu(args: dict, premiere) -> dict:
    """menu_command: through the Bridge when the item is proved there, else the item is posted."""
    command = command_for(menu_path=args["path"], focus=args["focus"])
    return await keys.run_focused(premiere, args["focus"], args["sequence"],
                                  lambda: run_or(command, lambda: menu.invoke(args["path"])))
