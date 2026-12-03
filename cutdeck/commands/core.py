"""What the command table (cutdeck/driver_commands.py) and the command families in cutdeck/commands/
share: the Command type and the argument checks more than one family uses."""
from __future__ import annotations

import difflib
import inspect
import re
from dataclasses import dataclass
from typing import Awaitable, Callable

# Runs one command through the helper and returns its result: the helper's own dispatch, or
# `Backend().premiere` in a script.
Premiere = Callable[[str, dict], Awaitable]


@dataclass(frozen=True)
class Command:
    timeout_s: int
    # (args the caller sent, job lookup) -> the arguments the command receives
    prepare: Callable[[dict, Callable[[str], dict]], dict]
    # read (changes nothing), write, destructive, or outside (Adobe's own service); the helper's
    # command log keeps only a read's result size
    hint: str
    doc: str  # the description `pp.py help <name>` shows
    # The arguments the helper accepts: (name, type) or (name, type, default)
    params: tuple[tuple, ...]
    # None: the CutDeck panel runs it. Else the helper runs it (Win32 routes: menu, keys, window
    # pixels), with `premiere` for any panel command it needs on the way.
    run: Callable[[dict, Premiere], Awaitable] | None = None
    # The ROUTES this command takes, its own and those of the commands it runs on the way.
    routes: tuple[str, ...] = ("uxp",)
    # True: `run` also receives the helper's own dispatch, for a command that runs a helper job
    # (prepare, start, status), as rough_cut does.
    jobs: bool = False


PIECE_SUFFIX = " (CutDeck piece)"  # the only sequences remove_piece deletes


def _ticks(value, name: str, signed: bool = False) -> str:
    if not (isinstance(value, str) and re.fullmatch(r"-?\d+" if signed else r"\d+", value)):
        raise ValueError(f"{name} must be a tick string{' (may be negative)' if signed else ''}")
    return value


def _optional_ticks(args: dict, *keys: str) -> dict:
    return {key: _ticks(args[key], key) for key in keys if args.get(key) is not None}


def _flag(args: dict, key: str, default: bool = False) -> bool:
    value = args.get(key, default)
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be true or false")
    return value


def _nonblank(value, message: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(message)
    return value


def _sequence(args: dict) -> dict:
    name = args.get("sequence")
    if name is None:
        return {}
    return {"sequence": _nonblank(name, "sequence must be a sequence name (omit it for the active sequence)")}


def _focus_arguments(args: dict) -> dict:
    from cutdeck import keys  # here, so a family that never checks a focus loads no Win32 input code
    focus = args.get("focus", "timeline")
    if focus is not None and focus not in keys.FOCUS:
        raise ValueError(f"focus must be one of {', '.join(keys.FOCUS)}, or null")
    return {"focus": focus, "sequence": _sequence(args).get("sequence")}


def _range_arguments(args: dict) -> dict:
    result = {"in_ticks": _ticks(args.get("in_ticks"), "in_ticks"), "out_ticks": _ticks(args.get("out_ticks"), "out_ticks")}
    if int(result["out_ticks"]) <= int(result["in_ticks"]):
        raise ValueError("out_ticks must be after in_ticks")
    return result


def unknown_command(commands: dict, command) -> str:
    near = difflib.get_close_matches(str(command), commands, n=3)
    return (f"Unknown Premiere command {command!r}; did you mean {', '.join(near)}?" if near
            else f"Unknown Premiere command {command!r}; one of: {', '.join(commands)}")


def command_entries(commands: dict, names: list[str]) -> dict:
    """The table as data, all of it or the named commands: {name: {"params": [[name, type,
    default?]], "doc", "hint"}} (the helper's `commands` answer, and pp.py's)."""
    for name in names:
        if name not in commands:
            raise ValueError(unknown_command(commands, name))

    def kind(t):
        return t.__name__ if isinstance(t, type) else str(t)
    return {name: {"params": [[p[0], kind(p[1]), *p[2:]] for p in commands[name].params],
                   "doc": inspect.cleandoc(commands[name].doc), "hint": commands[name].hint}
            for name in names or commands}
