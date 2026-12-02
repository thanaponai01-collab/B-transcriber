"""Pass 3 lever for the CutDeck node tests: which test case kills which mutant of uxp/cutdeck.

    python tools/debloat/mutants_js.py V8_DIR TEST.cjs [TEST.cjs ...] [--cap N] > kills.json

V8_DIR is the v8/ folder who_tests_what.sh captured at this head. The functions the given test
files ran are mutated one site at a time (=== and !==, == and !=, < and >=, > and <=, && and ||,
true and false), up to N sites per function (default all), and every given test file reruns.
A failing case, keyed `file::name`, killed the mutant. Coverage is per test file, so each case
is judged against every function its file ran: a superset of what the case itself ran.
Run it in a scratch worktree: it rewrites source files while it runs and restores them after.
"""
import argparse, json, re, subprocess, sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path.cwd()
SWAP = {"===": "!==", "!==": "===", "==": "!=", "!=": "==", "<=": ">", ">=": "<", "<": ">=",
        ">": "<=", "&&": "||", "||": "&&", "true": "false", "false": "true"}
TOKEN = re.compile(r"===|!==|==|!=|<=|>=|&&|\|\||(?<![=<>!-])[<>](?![=>])|\btrue\b|\bfalse\b")


def covered(v8_dir, test):
    ranges = defaultdict(list)  # source file -> [(start, end, name)]
    d = Path(v8_dir) / (Path(test).name.removesuffix(".cjs"))
    for cov in d.glob("*.json"):
        for script in json.load(open(cov, encoding="utf-8")).get("result", []):
            m = re.search(r"/(uxp/cutdeck/.+\.js)$", script.get("url", "").replace("%20", " "))
            if not m:
                continue
            for fn in script["functions"]:
                r = fn["ranges"][0]
                if fn.get("functionName") and r["count"] > 0:
                    ranges[m.group(1)].append((r["startOffset"], r["endOffset"], fn["functionName"]))
    return ranges


def sites(text, spans, cap):
    out = []
    for start, end, name in spans:
        found = 0
        for m in TOKEN.finditer(text, start, end):
            line = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
            if line.lstrip().startswith(("//", "*")) or line.count("'") % 2 or line.count('"') % 2 \
                    or line.count("`") % 2:
                continue
            out.append((m.start(), m.group(0), name))
            found += 1
            if cap and found >= cap:
                break
    return sorted({pos: (pos, tok, name) for pos, tok, name in out}.values())  # nested functions share sites


def run(test):
    try:
        p = subprocess.run(["node", "--test", "--test-reporter=tap", test], capture_output=True,
                           text=True, timeout=120, encoding="utf-8", errors="ignore", cwd=ROOT)
    except subprocess.TimeoutExpired:
        return {f"{test}::*"}
    failed = {f"{test}::{n.strip()}" for n in re.findall(r"^\s*not ok \d+ - (.+)$", p.stdout, re.M)}
    return failed or ({f"{test}::*"} if p.returncode else set())


def cases(test):
    p = subprocess.run(["node", "--test", "--test-reporter=tap", test], capture_output=True,
                       text=True, encoding="utf-8", errors="ignore", cwd=ROOT)
    return {f"{test}::{n.strip()}" for n in re.findall(r"^\s*ok \d+ - (.+)$", p.stdout, re.M)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("v8")
    ap.add_argument("tests", nargs="+")
    ap.add_argument("--cap", type=int, default=0)
    a = ap.parse_args()
    spans = defaultdict(set)
    for t in a.tests:
        for f, rs in covered(a.v8, t).items():
            spans[f] |= set(rs)
    kills, mutants = defaultdict(set), []
    with ThreadPoolExecutor(max_workers=min(8, len(a.tests))) as pool:
        every = set().union(*pool.map(cases, a.tests))
        if set().union(*pool.map(run, a.tests)):
            sys.exit("null control failed: tests fail on unmutated code")
        for src, rs in sorted(spans.items()):
            path = ROOT / src
            if not path.exists():
                continue
            original = path.read_bytes().decode("utf-8")  # bytes: keep CRLF so offsets match V8
            try:
                for pos, tok, fn in sites(original, sorted(rs), a.cap):
                    path.write_bytes((original[:pos] + SWAP[tok] + original[pos + len(tok):]).encode("utf-8"))
                    killers = set().union(*pool.map(run, a.tests))
                    mid = f"{src}:{original.count(chr(10), 0, pos) + 1}:{tok}:{fn}"
                    mutants.append({"id": mid, "killed_by": sorted(killers)})
                    for k in killers:
                        kills[k].add(mid)
                    print(f"{mid} killed by {len(killers)}", file=sys.stderr)
            finally:
                path.write_bytes(original.encode("utf-8"))
    left, keep = {m["id"] for m in mutants if m["killed_by"]}, []
    while left:
        best = max(sorted(kills), key=lambda t: len(kills[t] & left))
        keep.append(best)
        left -= kills[best]
    json.dump({"mutants": mutants, "survived": [m["id"] for m in mutants if not m["killed_by"]],
               "cover": keep, "not_in_cover": sorted(set(kills) - set(keep)),
               "kill_nothing": sorted(every - set(kills))}, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
