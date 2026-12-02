"""pp: run any Premiere command through the CutDeck helper, from a shell or from Python.

    python pp.py                                    # every command, one line each
    python pp.py help read_timeline                 # its parameters and description
    python pp.py list_project
    python pp.py read_timeline sequence="1 YOUTUBE D1" tracks='["A1"]'
    python pp.py read_timeline -q "[c['id'] for t in r['tracks'] for c in t['clips']]"

    from pp import pp
    timeline = pp.read_timeline(sequence="1 YOUTUBE D1")

key=value: the value is JSON when it parses as JSON (numbers, lists, true), else text; a
parameter typed text stays text. One JSON object instead of key=value pairs also works.
-q EXPR prints EXPR of the result `r` instead of the result. A printed answer over MAX_PRINT
characters goes to its own file in output/pp/, and its shape is printed instead. Exit 2 means the
command ran but printing its answer failed: do not run it again.
Commands need the helper (`python -m cutdeck.helper`); `help` describes the running helper's
table, or this checkout's when the helper is down or older.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from cutdeck.helper_protocol import PORT, VERSION, ask, exchange

# Thai text: Windows pipes default to cp1252, which crashed 4 of the 54 failed calls of 2026-11-25..30.
for _stream in (sys.stdout, sys.stderr):  # a notebook, redirect_stdout or pythonw has no reconfigure
    getattr(_stream, "reconfigure", lambda **_: None)(encoding="utf-8")
MAX_PRINT = 20_000  # under Claude Code's 30,000-char Bash output cap, which would cut the JSON mid-way
ROOT = Path(__file__).resolve().parent
SAVED = ROOT / "output" / "pp"  # one file per large answer: sessions share this folder


def schema(*names: str) -> dict:
    """The running helper's command table, or the named entries: {name: {"params": [[name, type,
    default?]], "doc", "hint"}}; an unknown name is refused with its nearest commands. A helper
    that is down, or older than the `commands` request, leaves this checkout's own table."""
    try:
        return exchange([{"type": "hello", "version": VERSION}, {"type": "commands", "names": list(names)}],
                        PORT)["commands"]
    except (RuntimeError, ValueError) as exc:
        if isinstance(exc, ValueError) and not str(exc).startswith(("Unknown request type", "Unknown job")):
            raise  # the helper's own refusal, e.g. an unknown command
    from cutdeck.commands.core import command_entries
    from cutdeck.driver_commands import COMMANDS
    return command_entries(COMMANDS, list(names))


def call(command: str, args: dict | None = None):
    return ask({"type": "premiere", "command": command, "args": args or {}}, PORT)["result"]


class _Commands:
    def __getattr__(self, command: str):
        return lambda **args: call(command, args)


pp = _Commands()


def _value(text: str, kind: str):
    try:
        value = json.loads(text)
    except ValueError:
        return text
    return text if kind in ("str", "str | None") and not isinstance(value, str) else value


def parse(words: list[str], params: list) -> dict:
    """key=value words (or one JSON object) -> args. The helper refuses a key the command lacks."""
    if len(words) == 1 and words[0].lstrip().startswith("{"):
        return json.loads(words[0])
    kinds = {p[0]: p[1] for p in params}
    pairs = [word.partition("=") for word in words]
    if not all(sep for _, sep, _ in pairs):
        raise ValueError("arguments are key=value (or one JSON object)")
    return {key: _value(text, kinds.get(key, "")) for key, _, text in pairs}


def describe(command: str, entry: dict) -> str:
    params = " ".join(f"{p[0]}={json.dumps(p[2])}" if len(p) > 2 else f"{p[0]}:{p[1]}" for p in entry["params"])
    return f"{command} {params}\n  [{entry['hint']}] {entry['doc']}"


def shape(value, depth: int = 0):
    if isinstance(value, dict):
        return {k: shape(v, depth + 1) for k, v in value.items()} if depth < 6 else f"{{{len(value)} keys}}"
    if isinstance(value, list):
        return [f"{len(value)} items", shape(value[0], depth + 1)] if value else []
    return type(value).__name__


def main(argv: list[str]) -> int:
    query = None
    if "-q" in argv:
        i = argv.index("-q")
        query, argv = argv[i + 1], argv[:i] + argv[i + 2:]
    try:
        if argv[:1] in (["-h"], ["--help"]):
            argv = ["help", *argv[1:]]
            print(__doc__)
        if not argv or argv[0] == "help":
            names = argv[1:]
            for name, entry in schema(*names).items():
                print(describe(name, entry) if names else f"{name:24s} {entry['doc'].splitlines()[0][:100]}")
            return 0
        command = argv[0]
        result = call(command, parse(argv[1:], schema(command)[command]["params"]) if argv[1:] else {})
    except Exception as exc:  # one line the agent can act on, never a traceback
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:  # the command has run: a failure from here on must not read as the command's own
        if query is not None:
            result = eval(query, {"r": result})
        text = json.dumps(result, ensure_ascii=False, default=str)
        if len(text) > MAX_PRINT:
            saved = SAVED / f"{command}-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.json"
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_text(text, encoding="utf-8")
            text = json.dumps({"saved": str(saved), "chars": len(text), "shape": shape(result)}, ensure_ascii=False)
    except Exception as exc:
        print(f"error after {command} ran (it is done; do not run it again): {exc}", file=sys.stderr)
        return 2
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
