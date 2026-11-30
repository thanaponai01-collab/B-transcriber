"""pp: run any Premiere command through the CutDeck helper, from a shell or from Python.

    python pp.py                                    # every command, one line each
    python pp.py help read_timeline                 # its parameters and description
    python pp.py help add transition                # the commands and map rows for a task
    python pp.py list_project
    python pp.py read_timeline sequence="1 YOUTUBE D1" tracks='["A1"]'
    python pp.py read_timeline -q "[c['id'] for t in r['tracks'] for c in t['clips']]"

    from pp import pp
    timeline = pp.read_timeline(sequence="1 YOUTUBE D1")

key=value: the value is JSON when it parses as JSON (numbers, lists, true), else text; a
parameter typed text stays text. One JSON object instead of key=value pairs also works.
-q EXPR prints EXPR of the result `r` instead of the result. A printed answer over MAX_PRINT
characters goes to output/pp/last.json, and its shape is printed instead.
Commands need the helper (`python -m cutdeck.helper`); `help` describes the running helper's
table, or this checkout's when the helper is down or older.
"""
from __future__ import annotations

import difflib
import json
import sys
from pathlib import Path

from cutdeck.helper_protocol import PORT, VERSION, ask, exchange

MAX_PRINT = 20_000  # under Claude Code's 30,000-char Bash output cap, which would cut the JSON mid-way
ROOT = Path(__file__).resolve().parent
LAST = ROOT / "output" / "pp" / "last.json"
MAP = ROOT / "docs" / "PREMIERE_CONTROL_MAP.md"  # its table rows name the command for each task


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


def search(words: list[str], table: dict) -> str:
    """The commands and control-map rows that best match the words, best first."""
    terms = [w.lower() for w in words]

    def hits(text: str) -> int:
        return sum(term in text.lower() for term in terms)

    scored = sorted(((2 * hits(n.replace("_", " ")) + hits(e["doc"]), n) for n, e in table.items()), reverse=True)
    lines = [describe(n, table[n]).split(". ")[0][:240] for score, n in scored[:5] if score]
    rows = [r for r in MAP.read_text(encoding="utf-8").splitlines() if r.startswith("| ") and not r.startswith("| **") and hits(r) == len(terms)]
    return "\n".join([r[:240] for r in rows[:3]] + lines) or (f"nothing matches {' '.join(words)}; did you mean {', '.join(near)}?" if (
        near := difflib.get_close_matches("_".join(words), table, n=3)) else
        f"nothing matches {' '.join(words)}; `python pp.py help` lists all")


def shape(value, depth: int = 0):
    if isinstance(value, dict):
        return {k: shape(v, depth + 1) for k, v in value.items()} if depth < 6 else f"{{{len(value)} keys}}"
    if isinstance(value, list):
        return [f"{len(value)} items", shape(value[0], depth + 1)] if value else []
    return type(value).__name__


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    query = None
    if "-q" in argv:
        i = argv.index("-q")
        query, argv = argv[i + 1], argv[:i] + argv[i + 2:]
    try:
        if argv[:1] in (["-h"], ["--help"]):
            argv = ["help", *argv[1:]]
            print(__doc__)
        if not argv or argv[0] == "help":
            table, words = schema(), argv[1:]
            if not words:
                print("\n".join(f"{n:24s} {e['doc'].splitlines()[0][:100]}" for n, e in table.items()))
            else:
                print(describe(words[0], table[words[0]]) if words[0] in table and len(words) == 1 else search(words, table))
            return 0
        command = argv[0]
        result = call(command, parse(argv[1:], schema(command)[command]["params"]) if argv[1:] else {})
        if query is not None:
            result = eval(query, {"r": result})
    except Exception as exc:  # one line the agent can act on, never a traceback
        print(f"error: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) > MAX_PRINT:
        LAST.parent.mkdir(parents=True, exist_ok=True)
        LAST.write_text(text, encoding="utf-8")
        text = json.dumps({"saved": str(LAST), "chars": len(text), "shape": shape(result)}, ensure_ascii=False)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
