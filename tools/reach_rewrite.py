"""Rewrite the Premiere tool calls agents really made into pp form, and count what it saves.

    python tools/reach_rewrite.py [--since 2026-11-25] [--show 3]

Conservative: only literal forms are rewritten (an `ask({... 'command': 'X', 'args': A})['result']`,
`asyncio.run(<backend>.premiere('X', A))`, a premiere_cli line, the imports and the PYTHONIOENCODING
prefix); anything else stays as it was, so the saving is a floor. `cdv.py call` is left alone (it
records evidence, a different job). Prints chars written before and after, by idiom, and the model
time that is worth by the fitted gap (0.00589 s per char, tools/reach_cost.py).
"""
from __future__ import annotations

import argparse
import glob
import os
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import reach_cost as rc

PER_CHAR = 0.00589
ENCODING = re.compile(r"(?:export\s+)?PYTHONIOENCODING=utf-?8\s*(?:;|&&)?\s*", re.I)
IMPORTS = [
    (re.compile(r"from cutdeck\.helper_protocol import [\w, ]*\bask\b[\w, ]*"), "from pp import pp"),
    (re.compile(r"from cutdeck import helper_protocol as \w+"), "from pp import pp"),
]
BACKEND = re.compile(r"from cutdeck\.ai_backend import Backend")
CLI = re.compile(r"python -m cutdeck\.premiere_cli (\w+)(?: ('[^']*'|\"[^\"]*\"|\S+))?")
CLI_KEY = {"menu_command": "path", "list_menu": "query", "open_sequence": "sequence", "set_playhead": "ticks",
           "apply_cuts": "job_id", "run_probe": "probe", "list_key_commands": "query", "key_command": "command"}


def _close(text: str, start: int, open_: str, close: str) -> int:
    """Index just past the bracket that closes the one at `start`, or -1."""
    depth, i, quote = 0, start, None
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == open_:
            depth += 1
        elif ch == close:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1


def _call(command: str, args: str) -> str:
    args = args.strip()
    return f"pp.{command}()" if args in ("", "{}") else f"pp.{command}(**{args})"


def rewrite(text: str) -> str:
    text = ENCODING.sub("", text)
    for pattern, new in IMPORTS:
        text = pattern.sub(new, text)
    text = CLI.sub(lambda m: f"python pp.py {m.group(1)}" + (
        f" {CLI_KEY.get(m.group(1), 'target')}={m.group(2)}" if m.group(2) else ""), text)
    out, i = [], 0
    for m in re.finditer(r"(?:\b\w+\.)?ask\(|asyncio\.run\(\s*(?:Backend\(\)|\w+)\.premiere\(", text):
        if m.start() < i:
            continue
        end = _close(text, m.end() - 1, "(", ")")
        if end < 0:
            continue
        inner = text[m.end():end - 1]
        if m.group(0).startswith("asyncio"):
            pm = re.match(r"\s*['\"](\w+)['\"]\s*(?:,\s*(.*))?\)\s*$", inner, re.S)
            if not pm:
                continue
            new = _call(pm.group(1), pm.group(2) or "")
        else:
            cm = re.search(r"['\"]command['\"]\s*:\s*['\"](\w+)['\"]", inner)
            am = re.search(r"['\"]args['\"]\s*:\s*", inner)
            if not cm or not am or not inner.lstrip().startswith("{"):
                continue
            args_end = _close(inner, am.end(), "{", "}") if inner[am.end():am.end() + 1] == "{" else -1
            if args_end < 0:
                continue
            new = _call(cm.group(1), inner[am.end():args_end])
            tail = re.match(r"\[['\"]result['\"]\]", text[end:])
            if tail:
                end += tail.end()
        out.append(text[i:m.start()] + new)
        i = end
    text = "".join(out) + text[i:]
    if len(re.findall(r"Backend", text)) == 1:  # only the import is left: jobs still need Backend
        text = BACKEND.sub("from pp import pp", text)
    return text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", default="2026-11-25")
    parser.add_argument("--until", default="2026-12-01")
    parser.add_argument("--show", type=int, default=0)
    args = parser.parse_args()
    since, until = (datetime.fromisoformat(d).timestamp() for d in (args.since, args.until))
    by = defaultdict(lambda: [0, 0, 0])
    shown = 0
    for transcript in glob.glob(str(rc.PROJECTS / "*.jsonl")):
        if os.path.getmtime(transcript) < since:
            continue
        for name, data, start, end, text, gap in rc.tool_calls(Path(transcript)):
            command = data.get("command", "") if name in ("Bash", "PowerShell") else ""
            idioms = [k for k, p in rc.IDIOMS.items() if k != "pp" and p.search(command)]
            if not idioms or not since <= start < until:
                continue
            new = command if idioms[0] == "cdv" else rewrite(command)
            row = by[idioms[0]]
            row[0] += 1
            row[1] += len(command)
            row[2] += len(new)
            if shown < args.show and new != command and 200 < len(command) < 700:
                shown += 1
                print(f"--- before ({len(command)})\n{command}\n--- after ({len(new)})\n{new}\n")
    calls = sum(r[0] for r in by.values())
    before = sum(r[1] for r in by.values())
    after = sum(r[2] for r in by.values())
    for idiom, (n, b, a) in sorted(by.items()):
        print(f"{idiom:8s} {n:4d} calls  chars {b:7d} -> {a:7d}  ({b / max(a, 1):.2f}x)")
    print(f"all      {calls:4d} calls  chars {before:7d} -> {after:7d}  ({before / max(after, 1):.2f}x); "
          f"model time saved ~{(before - after) * PER_CHAR:.0f} s, {(before - after) * PER_CHAR / max(calls, 1):.2f} s per call")


if __name__ == "__main__":
    main()
