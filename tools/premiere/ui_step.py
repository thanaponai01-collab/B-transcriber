"""One gated step of an input route (the Premiere UI or keys) on the open fixture copy.

    python tools/premiere/ui_step.py shot NAME
    python tools/premiere/ui_step.py click X Y [NAME]       (also: dclick)
    python tools/premiere/ui_step.py key VK[+VK...] [NAME]  (hex or decimal virtual keys, held together)
    python tools/premiere/ui_step.py type TEXT [NAME]
    python tools/premiere/ui_step.py wait-idle               (blocks until the queue may run)

X Y are Premiere main-window coordinates, as in the screenshot. Before every step that sends input,
the user's three conditions are checked again (user, 2026-11-29): the active project is a fixture
copy, no other session is in the live helper's log, and the user (not the agent: win_input.user_idle_s)
gave no input for 5 min. Screenshots go to output/coverage/ui-steps/NAME.png.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools" / "premiere"))
sys.path.insert(0, str(REPO / ".claude" / "skills" / "verify-cutdeck" / "scripts"))

import snapshot  # noqa: E402
from cdv import INPUT_IDLE_S, other_sessions, premiere  # noqa: E402
from cutdeck import premiere_ui as ui, screenshot  # noqa: E402
from cutdeck.win_input import user_idle_s  # noqa: E402

OUT = REPO / "output" / "coverage" / "ui-steps"


def blocked() -> str | None:
    """Why the input queue may not run now, or None."""
    idle = user_idle_s()
    if idle < INPUT_IDLE_S:
        return f"user input {idle:.0f} s ago (needs {INPUT_IDLE_S} s)"
    others = other_sessions()
    if others:
        return f"another session is driving Premiere: {', '.join(others)}"
    try:
        snapshot.guard_fixture(premiere("list_project", {}).get("path"))
    except RuntimeError as e:
        return str(e)
    return None


def shot(name: str | None) -> None:
    if name:
        OUT.mkdir(parents=True, exist_ok=True)
        time.sleep(0.6)
        ui.window_image().save(OUT / f"{name}.png")
        print("saved", OUT / f"{name}.png")


def main(argv: list[str]) -> None:
    cmd, args = argv[0], argv[1:]
    if cmd == "wait-idle":
        while (why := blocked()):
            print("waiting:", why, flush=True)
            time.sleep(20)
        print("READY")
        return
    if cmd == "shot":
        shot(args[0])
        return
    why = blocked()
    if why:
        raise SystemExit(f"STOP: {why}")
    left, top, _, _ = ui._rect(screenshot.premiere_window())
    if cmd in ("click", "dclick"):
        (ui.double_click if cmd == "dclick" else ui.click)(int(args[0]) + left, int(args[1]) + top)
        shot(args[2] if len(args) > 2 else None)
    elif cmd == "key":
        ui.press(*[int(k, 0) for k in args[0].split("+")])
        shot(args[1] if len(args) > 1 else None)
    elif cmd == "type":
        ui.type_text(args[0])
        shot(args[1] if len(args) > 1 else None)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
