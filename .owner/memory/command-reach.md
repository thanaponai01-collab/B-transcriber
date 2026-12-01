---
name: command-reach
status: open
updated: 2026-12-01
---

# How agents reach a `premiere_*` command, and what it costs them

## What we know

- Rulers: `file:tools/reach_cost.py` (transcripts joined to the helper log: chars written, wall,
  helper wait, model gap, failures), `file:tools/lookup_runs.py` (lookup runs before a command call),
  `file:tools/reach_score.py` (real helper + fake panel, fixed task set, per-design score).
- 2026-11-25..30: MCP took 0 of ~24,700 calls and is registered nowhere. Agents used
  `helper_protocol.ask` 307, `Backend().premiere` 97, `premiere_cli` 58, `cdv.py call` 39 times.
- Model gap before a tool call = 2.29 s + 0.0059 s per character written (Theil-Sen, 523 calls).
  The 2.29 s floor caps any per-call speedup near 3x; 10x needs fewer tool calls per goal.
- Lookup runs before a command call: 122, mean 3.2 lookups, 7,835 s; includes API research by dev
  sessions, so it overstates command lookup. No gain from `help` shown yet (round 4 inconclusive).
- Live client cost per call (list_project, 10 alternated): ask 60 ms, pp 75 ms, Backend 207 ms,
  premiere_cli 330 ms (the 256 ms command-table import and asyncio).
- The helper used to accept unknown arg keys silently (`read_timeline sequence_id=` read the active
  sequence). Now refused for every client; commands with an `options` param keep top-level options.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-01 | `pp.py`: one stdlib file, CLI + `from pp import pp`; helper serves its table (`commands`) | task-set score 1.54x (agent_s 1.25x, chars_in 2.7x); live 75 ms/call | worked | `branch:perf/command-reach`, `docs/command-reach-ledger.md` |
| 2026-12-01 | `pp.py help <words>`: search commands + control-map task rows | 7/7 scripted lookups in one call, but no gain in two agent A/Bs | removed in round 8 | same |
| 2026-12-01 | delete `premiere_cli` + `Command.cli_target`; docs teach pp | table byte-equal to master; 1480 tests pass; live proof 11/11 | worked | `output/verify-cutdeck/runs/20261201-*-pp-live` (worktree) |
| 2026-12-01 | Discovery A/B: fresh Sonnet agents, 6 held-out goals, master docs vs branch docs | 6 vs 7-9 tool calls, all answers right; master arm contaminated by this branch's context | inconclusive (retry: master export outside the project, one goal per agent) | ledger round 4 |
| 2026-12-01 | Clean discovery A/B (master vs branch exports outside the project, one goal per agent) | 13 vs 13 calls, 44.5 vs 40.9 s, all right | failed (no gain); `help` search removed (round 8) | ledger rounds 7-8 |
| 2026-12-01 | Registered MCP server, scored on the same tasks | 0.81x vs master (28 tool calls vs 18, whole results back) | failed (worse than ad hoc Python) | ledger round 6 |
| 2026-12-01 | Helper queues panel calls (one at a time) | live, 8 concurrent reads: 1/8 ok -> 8/8 ok, slowest 0.49 s | worked | ledger round 5 |
| 2026-12-01 | Wait for the panel when none is connected | only 7 of 177 refusals were followed by a panel within 10 s | failed (not built: outages) | ledger round 5 |
| 2026-12-01 | One socket per script instead of one per call | live 7.0 -> 4.0-5.1 ms per call; seconds over 5 days | failed (not worth the state) | ledger |
| 2026-12-01 | Rewrite the 502 real calls into pp form (`tools/reach_rewrite.py`) | chars written 1.06x (floor), ~0.3 s per call | worked, small | ledger round 9 |
| 2026-12-01 | Count look-then-act pairs across tool calls | 27 of 144 (19%); reads are orientation for the next decision | failed (no lever) | ledger round 11 |
| 2026-12-01 | `rough_cut` composite: range read + helper job + apply in one pp call; presets as a data file | was ~4 calls of hand-written Python (no command since #277); live plan in 9 s, one call | worked (live, plan and full cut) | `docs/rough-cut.md`, runs `20261201-124708-rough-cut-command`, `20261201-130533-rough-cut-apply` |

## Retry when

- The command layer is no longer where agent time goes: past it, fewer calls per editing goal
  needs higher-level commands (the composites), not a faster way to call one.
- Re-run `tools/reach_cost.py` a week after merge: adoption (pp share of calls) and lookups per need
  are the outcome; the task-set score cannot see turns per goal.
