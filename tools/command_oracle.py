"""Differential oracle for the Premiere command table: today's table and a candidate get the same
input at the same moment, and any difference fails.

    python tools/command_oracle.py run --base BASE_ROOT --cand CAND_ROOT [--inputs inputs.jsonl ...]
                                       [--out report.json]
    python tools/command_oracle.py collect --out inputs.jsonl   # log calls + test captures + generated

Each side is a worker process importing `cutdeck` from its own root. An input is
{"command", "args"}; it goes through the helper's own entry (`Jobs.premiere`: unknown command, unknown
keys, then the command's prepare) with the panel and every helper `run` replaced by an echo of the
prepared arguments. Compared per input: accepted or refused, the prepared arguments as JSON text
(1, 1.0 and True differ), the exception type and its message (--wording-ok counts a message apart). Also compared:
the table dump (command_entries, timeout, routes, jobs, panel or helper, order). A baked .mogrt is
compared by its members' bytes, not its path.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import dataclasses
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- worker (runs inside one root)

def _norm(value):
    """Prepared arguments as comparable JSON: a baked .mogrt path becomes its content hash."""
    if isinstance(value, dict):
        return {k: (_mogrt_hash(v) if k == "mogrt" and isinstance(v, str) else _norm(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    return value


def _mogrt_hash(path: str) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            h = hashlib.sha256()
            for name in sorted(z.namelist()):
                data = z.read(name)
                if name == "definition.json":  # bake gives every copy a fresh capsuleID
                    data = json.dumps({k: v for k, v in json.loads(data).items() if k != "capsuleID"},
                                      sort_keys=True).encode()
                h.update(name.encode() + b"\0" + data)
            return "mogrt:" + h.hexdigest()[:16]
    except (OSError, zipfile.BadZipFile) as e:
        return f"mogrt-unreadable:{type(e).__name__}"


def worker(jobs_dir: str) -> None:
    from cutdeck import helper
    from cutdeck.commands.core import command_entries
    from cutdeck.driver_commands import COMMANDS, PANEL_COMMANDS

    dump = {"order": list(COMMANDS), "panel": list(PANEL_COMMANDS),
            "entries": command_entries(COMMANDS, []),
            "meta": {n: {"timeout_s": c.timeout_s, "routes": list(c.routes), "jobs": c.jobs,
                         "panel": c.run is None} for n, c in COMMANDS.items()}}

    async def echo(prepared, *_):
        return prepared
    for name, command in list(COMMANDS.items()):
        if command.run is not None:
            COMMANDS[name] = dataclasses.replace(command, run=echo)

    jobs = helper.Jobs(Path(jobs_dir))
    helper.Jobs._drop_old_jobs = lambda self: None

    async def call_driver(command, args):
        return COMMANDS[command].prepare(args, jobs._job)
    jobs._call_driver = call_driver
    loop = asyncio.new_event_loop()
    out = sys.stdout
    sys.stdout = sys.stderr  # nothing a command prints may corrupt the answer stream
    out.write(json.dumps({"dump": dump}, sort_keys=True, default=str) + "\n")
    out.flush()
    for line in sys.stdin:
        req = json.loads(line)
        try:
            prepared = loop.run_until_complete(jobs.premiere(req["command"], req["args"]))
            answer = {"ok": True, "prepared": json.dumps(_norm(prepared), sort_keys=True, default=repr)}
        except BaseException as e:  # noqa: BLE001 - today's crashes are behaviour too
            answer = {"ok": False, "type": type(e).__name__, "message": str(e)}
        out.write(json.dumps(answer) + "\n")
        out.flush()


# ---------------------------------------------------------------- driver

class Side:
    def __init__(self, root: Path, jobs_dir: Path):
        env = {**os.environ, "PYTHONHASHSEED": "0", "PYTHONPATH": os.pathsep.join([str(root), str(ROOT)]), "PYTHONIOENCODING": "utf-8"}
        self.p = subprocess.Popen([sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "worker", str(jobs_dir)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  cwd=str(root), env=env, text=True, encoding="utf-8")
        self.dump = json.loads(self.p.stdout.readline())["dump"]

    def ask(self, req: dict) -> dict:
        self.p.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def close(self):
        self.p.stdin.close()
        self.p.wait(30)


def read_inputs(paths: list[Path]) -> list[dict]:
    seen, out = set(), []
    for path in paths:
        for line in path.open(encoding="utf-8"):
            r = json.loads(line)
            key = json.dumps([r["command"], r["args"]], sort_keys=True, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                out.append({"command": r["command"], "args": r["args"], "source": r.get("source", path.stem)})
    return out


def run(base: Path, cand: Path, inputs: list[dict], jobs_fixture: Path | None, wording_ok: bool = False) -> dict:
    with tempfile.TemporaryDirectory(prefix="oracle-") as tmp:
        dirs = []
        for side in ("base", "cand"):
            d = Path(tmp) / side
            if jobs_fixture and jobs_fixture.is_dir():
                shutil.copytree(jobs_fixture, d)
            else:
                d.mkdir()
            dirs.append(d)
        a, b = Side(base, dirs[0]), Side(cand, dirs[1])
        try:
            table_diff = {k: [a.dump[k], b.dump[k]] for k in a.dump if a.dump[k] != b.dump.get(k)}
            per = collections.defaultdict(lambda: collections.Counter())
            diffs, wording = [], []
            for req in inputs:
                ra, rb = a.ask(req), b.ask(req)
                c = per[req["command"]]
                c["inputs"] += 1
                c[f"src:{req['source']}"] += 1
                c["accepted" if ra["ok"] else "refused"] += 1
                same = (ra["ok"] == rb["ok"] and ra.get("prepared") == rb.get("prepared") and ra.get("type") == rb.get("type")
                        and (wording_ok or ra.get("message") == rb.get("message")))
                if not same:
                    c["diff"] += 1
                    diffs.append({**req, "base": ra, "cand": rb})
                elif not ra["ok"] and ra["message"] != rb["message"]:
                    c["wording"] += 1
                    wording.append({**req, "base": ra["message"], "cand": rb["message"]})
        finally:
            a.close()
            b.close()
    return {"inputs": len(inputs), "table_diff": table_diff, "diffs": diffs, "wording": wording,
            "per_command": {k: dict(v) for k, v in sorted(per.items())},
            "uncovered": sorted(set(a.dump["order"]) - set(per)), "accept_never": sorted(
                n for n in a.dump["order"] if per.get(n, {}).get("accepted", 0) == 0)}


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    w = sub.add_parser("worker")
    w.add_argument("jobs_dir")
    r = sub.add_parser("run")
    r.add_argument("--base", type=Path, required=True)
    r.add_argument("--cand", type=Path, default=ROOT)
    r.add_argument("--inputs", type=Path, nargs="+", required=True)
    r.add_argument("--jobs", type=Path, help="job folders (job.json) both sides look jobs up in")
    r.add_argument("--out", type=Path)
    r.add_argument("--wording-ok", action="store_true", help="a changed error message is not a difference")
    args = ap.parse_args()
    if args.mode == "worker":
        worker(args.jobs_dir)
        return 0
    report = run(args.base.resolve(), args.cand.resolve(), read_inputs(args.inputs), args.jobs, args.wording_ok)
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"inputs {report['inputs']}  differences {len(report['diffs'])}  table differences "
          f"{len(report['table_diff'])}  wording-only {len(report['wording'])}")
    print(f"commands with no input: {report['uncovered']}")
    print(f"commands never accepted: {report['accept_never']}")
    return 1 if report["diffs"] or report["table_diff"] else 0


if __name__ == "__main__":
    sys.exit(main())
