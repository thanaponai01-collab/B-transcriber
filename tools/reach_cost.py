"""Where an agent's Premiere command really costs: join Claude Code transcripts to the helper log.

    python tools/reach_cost.py [--since 2026-11-25] [--log output/premiere/premiere_commands.jsonl]

For every Bash tool call that runs a premiere command (any of the client idioms below), it
measures: characters the agent wrote, wall time of the tool call, the helper's own wait for that
session inside that window, the rest (process start, imports, printing), characters the result
put back into context, and whether it failed. It also counts the reads an agent spent learning a
command (driver_commands.py, commands/*.py, PREMIERE_CONTROL_MAP.md, PREMIERE_FACTS.md) and the
model's think time before each call. Prints one table and writes JSON with --out.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

PROJECTS = Path.home() / ".claude" / "projects" / "E--Me-5-Claude-Transcriber-v2"
IDIOMS = {
    "ask": re.compile(r"helper_protocol"),
    "backend": re.compile(r"Backend\("),
    "cli": re.compile(r"premiere_cli"),
    "cdv": re.compile(r"cdv\.py\s+call"),
    "pp": re.compile(r"(?:^|[\s;&|(])pp(?:\.py)?\s+[a-z_]+"),  # the new entry, once it exists
}
DISCOVERY = re.compile(r"driver_commands\.py|cutdeck[/\\]commands[/\\]|PREMIERE_CONTROL_MAP|PREMIERE_FACTS")
FAILED = re.compile(r"Traceback \(most recent call last\)|^error: |ValueError: |RuntimeError: |ConnectionError",
                    re.M)


def _time(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def helper_calls(paths: list[Path]) -> dict[str, list[tuple[float, float, str]]]:
    """session id -> [(start, end, command)] for top-level calls."""
    starts, out = {}, defaultdict(list)
    for path in paths:
        if not path.exists():
            continue
        for line in open(path, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("event") == "start":
                if not r.get("parent"):
                    starts[r["call"]] = r
            elif (s := starts.pop(r.get("call"), None)) is not None:
                session = (s.get("caller") or "").split(" ")[-1]
                out[session].append((_time(s["time"]), _time(r["time"]), s["command"]))
    return out


def tool_calls(transcript: Path):
    """Yield (kind, input text, start, end, result text) per tool call, plus the gap before it."""
    uses, results = {}, {}
    order = []
    for line in open(transcript, encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        message, stamp = r.get("message"), r.get("timestamp")
        if not isinstance(message, dict) or not stamp:
            continue
        for c in message.get("content") or []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "tool_use":
                uses[c["id"]] = (c.get("name"), c.get("input") or {}, _time(stamp))
                order.append(c["id"])
            elif c.get("type") == "tool_result":
                content = c.get("content")
                text = content if isinstance(content, str) else "".join(
                    x.get("text", "") for x in content or [] if isinstance(x, dict))
                results[c.get("tool_use_id")] = (text, _time(stamp))
    previous_end = None
    for uid in order:
        name, data, start = uses[uid]
        text, end = results.get(uid, ("", start))
        gap = start - previous_end if previous_end is not None else None
        previous_end = end
        yield name, data, start, end, text, gap


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", default="2026-11-25")
    parser.add_argument("--log", default="output/premiere/premiere_commands.jsonl")
    parser.add_argument("--out")
    args = parser.parse_args()
    since = datetime.fromisoformat(args.since).timestamp()
    log = Path(args.log)
    helper = helper_calls([log.with_name(log.name + ".1"), log])

    rows, discovery = [], Counter()
    for transcript in glob.glob(str(PROJECTS / "*.jsonl")):
        if os.path.getmtime(transcript) < since:
            continue
        session = Path(transcript).stem
        calls = helper.get(session, [])
        for name, data, start, end, text, gap in tool_calls(Path(transcript)):
            if start < since:
                continue
            blob = json.dumps(data, ensure_ascii=False)
            if name in ("Read", "Grep") and DISCOVERY.search(blob):
                discovery[session] += len(text)
                continue
            if name not in ("Bash", "PowerShell"):
                continue
            command = data.get("command", "")
            idioms = [k for k, p in IDIOMS.items() if p.search(command)]
            if not idioms:
                continue
            inside = [(s, e, c) for s, e, c in calls if start - 0.5 <= s and e <= end + 0.5]
            wait = sum(e - s for s, e, _ in inside)
            rows.append({"session": session, "idiom": idioms[0], "chars_in": len(command), "wall": end - start,
                         "helper": wait, "commands": len(inside), "chars_out": len(text),
                         "failed": bool(FAILED.search(text)), "think": gap})
    joined = [r for r in rows if r["commands"]]
    print(f"{len(rows)} premiere tool calls in {len({r['session'] for r in rows})} sessions; "
          f"{len(joined)} joined to the helper log")

    def stat(key, rs):
        values = [r[key] for r in rs if r[key] is not None]
        return (statistics.median(values) if values else 0, sum(values))

    for label, rs in [("all", rows), ("joined", joined)]:
        if not rs:
            continue
        print(f"\n[{label}] n={len(rs)}")
        for key in ("chars_in", "chars_out", "wall", "helper", "think", "commands"):
            med, total = stat(key, rs)
            print(f"  {key:10s} median {med:10.2f}  total {total:12.1f}")
        overhead = [r["wall"] - r["helper"] for r in rs if r["commands"]]
        if overhead:
            print(f"  overhead   median {statistics.median(overhead):10.2f}  total {sum(overhead):12.1f}")
        print(f"  failed     {sum(r['failed'] for r in rs)} of {len(rs)}")
    print("\nby idiom:", Counter(r["idiom"] for r in rows).most_common())
    single = sum(1 for r in joined if r["commands"] == 1)
    print(f"one command per tool call: {single} of {len(joined)}")
    print(f"discovery reads: {sum(discovery.values())} chars in {len(discovery)} sessions")
    if args.out:
        Path(args.out).write_text(json.dumps({"rows": rows, "discovery": discovery}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
