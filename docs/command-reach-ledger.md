# Command reach: round ledger (overnight loop 2026-11-30 → 2026-12-01 09:00)

Goal: reaching a `premiere_*` command should cost an agent ~10x less (time, characters, code) and
break less, judged by how agents really call commands. Branch `perf/command-reach`.

## How agents really reach commands (measured 2026-12-01, `tools/reach_cost.py`)

- MCP: 0 of ~24,700 logged calls in 5 days; `cutdeck/mcp_server.py` is registered nowhere
  (no `.mcp.json`, no user/project entry in `~/.claude.json`).
- 523 Premiere tool calls in 21 sessions, by idiom: `helper_protocol.ask` 307, `Backend().premiere`
  97, `premiere_cli` 58, `cdv.py call` 39.
- Per tool call (medians): model gap before it 7.3 s, wall 1.55 s (helper wait 0.13 s, the rest
  0.57 s process overhead; a trivial Bash call is 0.13 s wall), agent writes 748 chars, 435 chars
  come back, 10.5% fail. 140 of 368 joined calls run one command; the rest are scripts.
- Model gap = 2.29 s + 0.00589 s per character written (Theil-Sen over 523 calls). The 2.29 s is
  per tool call: no client can go under it, so per-call time has a ceiling near 3x; 10x on time
  needs fewer tool calls per goal.

## Score (`tools/reach_score.py`)

Real helper on port 7896 + fake panel (instant canned answers), 11 tasks written once per design.
agent_s = 2.29 + 0.00589*chars_in + wall per call (failed task counts double). Score = geometric
mean of baseline/design over agent_s, chars_in, chars_out, client_lines. Chars are exact; wall
noise ±10 ms. Arbitrary part: the task set is hand-written (round 2 replaces it with real calls).

## Rounds

| # | Prediction | Change | agent_s | chars_in | chars_out | lines | Score | Verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | pp ≥5x chars_in, ≥1.2x agent_s | `pp.py` (one stdlib file: CLI + `pp.<cmd>(**kw)`); helper serves the table (`commands`), refuses unknown arg keys, "did you mean" for a typo | 1.25x | 2.72x | 1.18x | 1.41x | 1.54x | chars_in missed (2.7x: task set baseline is terse vs real 748); kept |

Found on the way (round 1): the helper took unknown arg keys silently. Logged real cases:
`read_timeline sequence_id=` read the ACTIVE sequence, `open_sequence name=`,
`duplicate_sequence name/source`. A wrong key on read_timeline returned 112 KB into context.
Now refused for every client (commands with an `options` param keep top-level option keys).

## Blocked / pending

- Live proof: another session holds Premiere (build_sequence crash replay, 2026-12-01 ~00:20).
  Every round so far runs on the fake panel; live check of `pp.py` pending.
