# Pass 3, CutDeck group 2: kill matrices and deleted tests

Goal: cut tracked code toward 46,500 lines. This pass trims 26 CutDeck node test files by
table-driving same-shape cases and deleting cases whose mutants a staying case also kills
(`docs/debloat/RECIPE.md`, Pass 3).

## How the runs were made

- Lever: `tools/debloat/mutants_js.py V8_DIR TESTS...`, no `--cap`, run in a scratch copy made
  by `git archive` of the commit under test. V8 coverage was captured in that copy by the node
  half of `tools/debloat/who_tests_what.sh` over this group's files (the pytest half was skipped:
  no Python file changed).
- One run per partition, so a deleted case is only ever credited to a staying case of the
  same run:
  - `K1`: transform_edit, transform_flicker, transform_params, measure_no_mute
  - `K2`: one_panel, input_commit, panel_settings_presets, preset_adjustment_selection,
    panel_ui_contract, gate_issue55
  - `K3`: native_sync, native_cut_probe, workflow, host_project, host_ticks, keyframe_probe,
    transform_probe, gate_issue57
  - one run each: helper_start, layout_probe, preset_store, progress_text, rpc
- Not mutated, and untouched here: `cutdeck_native_cut.test.cjs` (14 s per rerun, so a run is
  about an hour), `cutdeck_structure.test.cjs` and `cutdeck_syntax.test.cjs` (they cover no
  function, so they have no sites).
- `mutants_js.py` names a mutant `file:line:token:function`, so two sites on one line share an
  id (seen at `capabilityProbe.js:52:===:readTick`). Every comparison below keys a site as
  `id#n`, n its ordinal among same-id entries, with `kills.py` (source at the end).
- `file::*` (a timeout or a crash outside a named case) is never credited as a staying case.

## Killed sets

Base `e6ae80a`, then after the deletions: K1, K2 and the single-file runs at `2467e40` (their
files are byte-identical at `6a6fce2`), K3 at `6a6fce2`. K3 was also run after the table-drive
commit (`39d3486`, matrix: [k3_table_drive.json](p3-cutdeck-group2/k3_table_drive.json)), and
its deletions were planned on that run.

| run | sites base / after | killed base / after | killed by a named case | same killed set |
| --- | --- | --- | --- | --- |
| K1 | 660 / 660 | 353 / 353 | 353 / 353 | yes |
| K2 | 575 / 575 | 115 / 115 | 113 / 113 | one noise site each way, below |
| K3 (table-drive `39d3486` to after) | 565 / 565 | 311 / 311 | 310 / 310 | yes |
| K3 (base to after) | 565 / 565 | 312 / 311 | 309 / 310 | one noise site, below |
| helper_start | 37 / 37 | 29 / 29 | 27 / 27 | yes |
| layout_probe | 72 / 72 | 38 / 38 | 37 / 38 | yes |
| preset_store | 48 / 48 | 32 / 33 | 32 / 32 | one noise site, below |
| progress_text | 7 / 7 | 7 / 7 | 7 / 7 | yes |
| rpc | 40 / 40 | 30 / 30 | 23 / 24 | yes |

K3 base to table-drive: 565 / 565 sites, 312 / 311 killed. The one difference,
`timeline/nativeSync.js:290:===:syncSequence#1`, was "killed" in the base run only by `file::*`
of seven files at once, including files that never load nativeSync.js (host_ticks). Rerun alone
with the base tests, it survives in every file: a load spike on the shared machine, not a kill.

The sites a named case kills never shrank in any run. Every other difference is a site killed
on one side only by a hang or a file-level crash, and each one survives when rerun alone
(`one.py` below swaps the one token and reruns the partition's files):

| run | site | killed by | rerun alone |
| --- | --- | --- | --- |
| preset_store, after | `presetStore.js:113:\|\|:scan#1` | `preset_store::*` | survives, base and after copies |
| K2, base | `host/trackItems.js:125:false:getSelectedVideoClips#1` | panel_ui_contract file crash | survives in all six files, both copies |
| K2, after | `core/alignPanel.js:426:&&:bind#2` | `input_commit::*`, `panel_settings_presets::*` | input_commit, unchanged by this PR, crashes at file level in 3 of 5 tries on the after copy and 0 of 4 on the base copy: timing, never a named case |

A few sites moved the other way, from a file-level kill to a named case
(`layoutProbe.js:203`, `rpc.js:123`, `timelineRange.js:61`): same killed set, clearer attribution.

## Table-driven (commit `39d3486`)

- `cutdeck_gate_issue57.test.cjs`: the two dead-code `MODULE_NOT_FOUND` cases run from one table.
- `cutdeck_host_project.test.cjs`: the two `activeProjectAndSequence` rejections run from one table.

Names, inputs and expected values are unchanged; node counts 14 + 20 cases before and after.
Most same-shape pairs in these files had one side deleted below, so there was little left to
table-drive.

## Deleted cases

124 cases. For each: its partition run, and every site it killed with up to three staying cases
of that run that also kill it: [p3-cutdeck-group2/deleted.md](p3-cutdeck-group2/deleted.md).
Compact matrices (site key to killing cases):
[before.json](p3-cutdeck-group2/before.json), [after.json](p3-cutdeck-group2/after.json).

The cover is greedy and weighted by case length: the staying set is the cheapest one, by lines,
that still kills every site the run killed. Cases that kill nothing and cases named from a
template stay. Only a named case counts as a staying killer: neither a hang (`file::*`) nor
node's line for a crashed file. Rerun with that rule, `kills.py cover` gives the same 124
cases, and every site each one killed has a named, staying killer in its planning run.

## kills.py

```python
"""Read mutants_js.py runs keyed per site, not per id (one id can name two sites on one line).

    python kills.py cover RUN.json [RUN.json ...]        deletion plan: weighted cover, per run
    python kills.py same BEFORE_DIR AFTER_DIR            killed sets per run equal?
    python kills.py killed RUN.json                      print the killed site keys

A site key is `id#n`, n its ordinal among same-id entries in the run's ordered mutants list.
A hang (`file::*`) or a crashed file is never credited as a staying test. Tests named from a template
(the loops) and tests killing nothing always stay. Run from the checkout root.
"""
import json, re, sys
from collections import Counter, defaultdict
from pathlib import Path


def keyed(run):
    seen, out = Counter(), []
    for m in json.load(open(run, encoding="utf-8"))["mutants"]:
        seen[m["id"]] += 1
        out.append((f"{m['id']}#{seen[m['id']]}", set(m["killed_by"])))
    return out


def is_case(t):
    """A named case: not file::* (a hang), nor file::tests\\file.cjs (node's line for a crashed file)."""
    name = t.split("::", 1)[1]
    return name != "*" and not name.startswith(("tests\\", "tests/"))


def named(run):
    """Sites killed by at least one named case."""
    return {k for k, by in keyed(run) if any(map(is_case, by))}


def spans(test_file):
    """name -> line count of each top-level test("literal name", ...) block."""
    lines = Path(test_file).read_text(encoding="utf-8").splitlines()
    out = {}
    for i, line in enumerate(lines):
        m = re.match(r'^test\((["\'])(.*?)\1,', line)
        if not m:
            continue
        end = next(j for j in range(i, len(lines)) if re.match(r"^\}\);?\s*$", lines[j]))
        out[m.group(2).replace('\\"', '"').replace("\\'", "'")] = end - i + 1
    return out


def cover(runs):
    plan = {}
    for run in runs:
        ms = keyed(run)
        kills = defaultdict(set)
        for key, by in ms:
            for t in by:
                kills[t].add(key)
        size = {}
        for t in kills:
            f, name = t.split("::", 1)
            size[t] = spans(f).get(name.replace("\\#", "#")) if name != "*" else None
        killed = {k for k, by in ms if by}
        keep = {t for t in kills if size[t] is None and is_case(t)}  # template-named
        left = killed - set().union(*(kills[t] for t in keep)) if keep else set(killed)
        while left:
            pool = sorted(t for t in kills if t not in keep and is_case(t))
            best = max(pool, key=lambda t: (len(kills[t] & left) / size[t], -size[t])) if pool else None
            if best is None or not kills[best] & left:  # killed only by a hang or a crashed file:
                break                                   # no named test to keep; the rerun checks it
            keep.add(best)
            left -= kills[best]
        drop = sorted(t for t in kills if t not in keep and is_case(t))
        plan[run] = {"drop": {t: {"lines": size[t],
                                  "covered_by": {k: sorted(x for x in b - {t} - set(drop) if is_case(x))
                                                 for k, b in ms if t in b}}
                              for t in drop},
                     "killed": len(killed), "sites": len(ms)}
    json.dump(plan, sys.stdout, indent=1)
    print(f"drop {sum(len(p['drop']) for p in plan.values())} tests, "
          f"{sum(d['lines'] for p in plan.values() for d in p['drop'].values())} lines", file=sys.stderr)


def same(before, after):
    ok = True
    for b in sorted(Path(before).glob("*.json")):
        a = Path(after) / b.name
        kb = {k for k, by in keyed(b) if by}
        ka = {k for k, by in keyed(a) if by} if a.exists() else set()
        sb, sa = len(keyed(b)), len(keyed(a)) if a.exists() else 0
        nb, na = named(b), named(a) if a.exists() else set()
        print(f"{b.stem}: sites {sb}/{sa} killed {len(kb)}/{len(ka)} lost {sorted(kb - ka)} "
              f"gained {sorted(ka - kb)}; by a named case {len(nb)}/{len(na)} "
              f"lost {sorted(nb - na)} gained {sorted(na - nb)}")
        ok &= kb == ka
    print("EQUAL" if ok else "DIFFERENT")


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    if cmd == "cover":
        cover(args)
    elif cmd == "same":
        same(*args)
    else:
        print("\n".join(sorted(k for k, by in keyed(args[0]) if by)))
```

The codemod that deleted the cases, `delete_tests.py`:

```python
"""Delete the top-level test("name", ...) blocks listed in a drop plan (JSON list of file::name).

    python delete_tests.py drop_plan.json      (run from the checkout root)

A block runs from its `test("` line at column 0 to the first `});` at column 0, plus one blank
line after it. A name that does not match exactly one block stops the run before any write.
"""
import collections, json, re, sys
from pathlib import Path

by = collections.defaultdict(set)
for t in json.load(open(sys.argv[1], encoding="utf-8")):
    f, name = t.split("::", 1)
    by[f].add(name)
edits = {}
for f, names in by.items():
    lines = Path(f).read_text(encoding="utf-8").split("\n")
    cut, found = set(), collections.Counter()
    for i, line in enumerate(lines):
        m = re.match(r'^test\((["\'])(.*?)\1,', line)
        if not m:
            continue
        name = m.group(2).replace('\\"', '"').replace("\\'", "'")
        if name not in names:
            continue
        found[name] += 1
        end = next(j for j in range(i, len(lines)) if re.match(r"^\}\);?\s*$", lines[j]))
        if end + 1 < len(lines) and not lines[end + 1].strip():
            end += 1
        cut.update(range(i, end + 1))
    bad = [n for n in names if found[n] != 1]
    if bad:
        sys.exit(f"{f}: no single block for {bad}")
    edits[f] = "\n".join(l for i, l in enumerate(lines) if i not in cut)
for f, text in edits.items():
    Path(f).write_text(text, encoding="utf-8", newline="")
    print(f"{f}: -{len(by[f])} tests")
```

The single-mutant rerun, `one.py`:

```python
"""one.py SRC LINE OLD NEW NTH TEST... : apply one swap on LINE (1-based, NTH occurrence of OLD), run each test file, restore."""
import re, subprocess, sys, time
from pathlib import Path
src, line, old, new, nth, *tests = sys.argv[1:]
p = Path(src); orig = p.read_bytes().decode()
lines = orig.split("\n"); i = int(line) - 1
assert old in lines[i], lines[i]
k = -1
for _ in range(int(nth)): k = lines[i].index(old, k + 1)
lines[i] = lines[i][:k] + new + lines[i][k + len(old):]
p.write_bytes("\n".join(lines).encode())
try:
    for t in tests:
        s = time.time()
        try:
            r = subprocess.run(["node", "--test", "--test-reporter=tap", t], capture_output=True, text=True,
                               encoding="utf-8", errors="ignore", timeout=120)
            print(t, "rc", r.returncode, f"{time.time()-s:.1f}s", re.findall(r"^\s*not ok \d+ - (.+)$", r.stdout, re.M)[:4])
        except subprocess.TimeoutExpired:
            print(t, "TIMEOUT")
finally:
    p.write_bytes(orig.encode())
```
