"""30-day usage evidence for the debloat passes: what agents ran, not what they read.

    python tools/debloat/usage.py [--days 30] > usage.json

Sources: Claude Code transcripts of this repo and its worktrees (tool calls, shell commands)
and every premiere_commands.jsonl helper log. Test runs (pytest, node --test) are not usage.
"""
import argparse, collections, datetime as dt, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT if not (ROOT / ".git").is_file() else Path(
    subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                   capture_output=True, text=True, cwd=ROOT).stdout.strip()).parent
PROJECTS = Path.home() / ".claude" / "projects"
SHELLS = {"Bash", "PowerShell"}
TEST_RUN = re.compile(r"pytest|node\s+--test|tests[/\\]\S+\.(?:py|cjs)")
MODULE = re.compile(r"python\S*\s+(?:-\S+\s+)*-m\s+([\w.]+)")
RUN = re.compile(r"(?:python\S*|py|node|powershell\S*|pwsh|cmd\s+/c|&)\s+(?:-\S+\s+)*[\"']?"
                 r"([\w.:/\\ -]*?[\w.-]+\.(?:py|cjs|mjs|js|ps1|cmd|vbs))\b")
CLI = re.compile(r"premiere_cli\s+([a-z_]+)")


def tracked():
    out = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT,
                         encoding="utf-8").stdout.splitlines()
    return [f for f in out if f.endswith((".py", ".js", ".cjs", ".mjs", ".ps1", ".cmd", ".vbs"))]


def transcripts(since):
    for d in PROJECTS.glob("*" + re.sub(r"[^A-Za-z0-9]", "-", MAIN.name) + "*"):
        for f in d.rglob("*.jsonl"):  # sessions and their subagents/
            if dt.datetime.fromtimestamp(f.stat().st_mtime) >= since:
                yield f


def tool_calls(path):
    for line in path.open(encoding="utf-8", errors="ignore"):
        if '"tool_use"' not in line:
            continue
        try:
            msg = json.loads(line).get("message") or {}
        except json.JSONDecodeError:
            continue
        for part in msg.get("content") or []:
            if isinstance(part, dict) and part.get("type") == "tool_use":
                yield part.get("name", ""), part.get("input") or {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    days = ap.parse_args().days
    since = dt.datetime.now() - dt.timedelta(days=days)
    files = tracked()
    stems = {}
    for f in files:
        stems.setdefault(Path(f).name, []).append(f)
        if f.endswith(".py"):
            mod = f[:-3].replace("/", ".").removesuffix(".__init__")
            stems.setdefault("-m " + mod, []).append(f)
    tools, runs, modules, sessions, cli = (collections.Counter() for _ in range(5))
    for t in transcripts(since):
        seen = set()
        for name, inp in tool_calls(t):
            tools[name] += 1
            if name not in SHELLS:
                continue
            cmd = str(inp.get("command", ""))
            if TEST_RUN.search(cmd):
                continue
            for m in MODULE.findall(cmd):
                modules[m] += 1
                for f in stems.get("-m " + m, []):
                    runs[f] += 1; seen.add(f)
            for sub in CLI.findall(cmd):
                cli[sub] += 1
            for path in RUN.findall(cmd):
                for f in stems.get(re.split(r"[/\\]", path)[-1], []):
                    runs[f] += 1; seen.add(f)
        for f in seen:
            sessions[f] += 1
    helper = collections.Counter()
    for log in list(MAIN.glob("output/premiere/premiere_commands.jsonl*")) + list(
            MAIN.glob(".claude/worktrees/*/output/premiere/premiere_commands.jsonl*")):
        for line in log.open(encoding="utf-8", errors="ignore"):
            if '"start"' in line:
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if e.get("event") == "start" and e.get("time", "") >= since.isoformat():
                    helper[e.get("command")] += 1
    json.dump({"days": days, "since": since.isoformat(timespec="seconds"),
               "tools": dict(tools.most_common()), "helper_commands": dict(helper.most_common()),
               "python_modules": dict(modules.most_common()),
               "premiere_cli": dict(cli.most_common()),
               "file_runs": dict(runs.most_common()), "file_sessions": dict(sessions.most_common())},
              sys.stdout, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
