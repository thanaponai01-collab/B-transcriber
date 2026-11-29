---
name: cutdeck-command-speed
status: open
updated: 2026-11-29
---

# Where a `premiere_*` command's wait goes, and what cuts it

## What we know

- Ruler: `file:tools/helper_log.py` (nesting, caller split, read size), panel `timings` from `read_timeline` and `cut_copy`, and the fixed replay `python tools/short_route_bench.py --route replay --large yt --small "TT russell wall v5 (Claude)" --runs 5 --cut` on a COPY of `output/short-bench/short-bench.prproj`.
- Baseline 2026-11-29 (27.0.0, 5 runs, medians): full read of 7,859 clips 4.06 s; one-minute ranged read 0.80 s; audio-only read 2.21 s; 50-clip read 0.05 s; transcript of yt 3.34 s; select 20 clips 0.56 s; cut_copy of 2 cuts 2.39 s. Answers equal across all runs.
- Inside a full read: clip fields read one after another 40%, media lookup 22%, the 4 clip times 19%, header 14% (once 0.58 s). Inside cut_copy: the save first is 87% (2.08 of 2.39 s); the cut itself ~0.1 s.
- From the log: `read_timeline` reads over 1 MB are 107 of 555 reads but 494 of 609 s; `paste_from` is 58% reads.
- The fixture's yt footage is offline, so transcript cases time the read and the missing-media check, not line building.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-11-29 | Round 1 ruler: log parent ids, panel phase timings, fixed replay; baseline run | numbers above; replay spread 1-24% except cut_small (first run 7.1 s, then 2.35-2.53) | worked | `output/perf-bench/r1-baseline.jsonl` (worktree, not committed), `branch:perf/cutdeck-loop` |

## Retry when

- (no failures yet)
