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

Real helper on port 7896 + fake panel (instant canned answers), 18 tasks written once per design.
agent_s = 2.29 + 0.00589*chars_in + wall per call (failed task counts double). Score = geometric
mean of baseline/design over agent_s, chars_in, chars_out, client_lines. Chars are exact; wall
noise ±10 ms. Arbitrary part: the task set is hand-written; its baselines are the commonest real
idiom, written tersely (real calls median 748 chars). Rounds 1-5 ran the baseline against the
branch's helper (so it already had the key check); the final run uses master's helper
(`--baseline-root`, a `git archive master` export).

## Rounds

| # | Prediction | Change | agent_s | chars_in | chars_out | lines | Score | Verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | pp ≥5x chars_in, ≥1.2x agent_s | `pp.py` (one stdlib file: CLI + `pp.<cmd>(**kw)`); helper serves the table (`commands`), refuses unknown arg keys, "did you mean" for a typo | 1.25x | 2.72x | 1.18x | 1.41x | 1.54x | chars_in missed (2.7x: task set baseline is terse vs real 748); kept |

| 2 | `help <words>` finds the command in 1 call on the 7 real lookups | `pp.py help` = list / one command / search over commands + control-map task rows (map rows first) | 1.19x | 2.68x | 1.24x | 1.30x | 1.51x | 7/7 found in one call; score flat because the ruler counts one lookup per need (see below); kept |

| 3 | one way in; docs teach it; no worse on the score | deleted `cutdeck/premiere_cli.py` + `Command.cli_target` (12 entries); docs, skill and CLAUDE.md teach `pp.py`; pp falls back to this checkout's table when the helper is down or older; table helpers moved to `commands/core.py` | 1.19x | 2.68x | 1.24x | 1.24x | 1.49x | kept: command table byte-equal to master's (dumped and compared); 1480 tests pass; driver_commands.py 1749 → 1737 lines |

| 4 | branch docs cut tool calls per discovery goal vs master docs | experiment: fresh Sonnet agents, 6 held-out discovery-only goals, 2 runs per arm | — | — | — | — | — | **inconclusive**: no clean baseline. Neither master-arm agent read CLAUDE.md yet both looked for `pp.py` (they inherited this branch's context), and one entered the worktree. Arms: master 6 calls (the less contaminated run), branch 7 and 9; all answers right, ~19-21 s, 76-86 K tokens. Six goals in one brief also let an agent batch greps, which is not how needs arrive. Retry: baseline from a master export outside this project, one goal per agent. Found: `pp.py --help` was not understood (fixed) |
| 5 | panel "busy" refusals from other callers go to 0 | helper queues panel calls one at a time (`panel_turn` lock; the wait in line and the call each get the command's timeout, so a write is never sent with too little time left); a refusal now means the user's own panel action | — | — | — | — | — | **worked, live**: 8 concurrent `read_timeline`, 3 trials: main helper 1/8 ok each (7 "busy"), worktree helper 8/8 ok each (slowest 0.49 s in line). Test fails without the lock, passes with it |

Final score, baseline on the branch's helper (5 runs per task): agent_s 1.19x, chars_in 2.68x,
chars_out 1.24x, client_lines 1.22x, SCORE 1.48x.
Final score, baseline on MASTER's helper (`--baseline-root`, 5 runs): agent_s 1.26x, chars_in 2.68x,
chars_out 5.56x, client_lines 1.22x, SCORE 2.19x; baseline 17/18 (a misspelled key returns the whole
timeline, 112 KB, into context). Without that one task: agent_s 1.18x, chars_in 2.62x, chars_out 1.25x.
Target was 10x: the 2.29 s model gap per tool call caps per-call gains near 3x.

| 6 | a registered MCP server beats pp (no process start) | scored MCP analytically on the same tasks (one call per command, ToolSearch per first use of a tool, JSON args written, whole result back); fake panel now honours `tracks` | see below | | | | | **pp wins**: vs master, pp 2.61x, MCP 0.82x (28 tool calls vs 18; no chaining or projection; 172 K chars back vs 11.5 K) |

Round 6 scores, baseline on master's helper (3 runs; fake panel filters `tracks` as the panel does):
pp agent_s 1.25x, chars_in 2.68x, chars_out 11.33x, client_lines 1.22x, SCORE 2.61x (without the
bad-key task: 1.18x / 2.62x / 1.56x). MCP agent_s 0.77x, chars_in 1.02x, chars_out 0.76x,
client_lines 0.74x, SCORE 0.82x. So the design is not arbitrary on this ruler: of three ways in, pp
is best and a registered MCP server is worse than today's ad hoc Python.

| 7 | `help` search cuts calls per need, clean A/B | fresh Sonnet agents, one goal each, arms = `git archive` exports of master and this branch outside the project (no cross-reading) | — | — | — | — | — | **no gain**: master 13 calls / 44.5 s / 226 K tokens, branch 13 / 40.9 s / 208 K over 3 goals; all 6 answers right. n=1 per cell, within noise |
| 8 | same score, less code | removed `help` search and its control-map coupling (-15 lines); `help` lists all, `help <command>` gives one; scorer: a task in words is the same control-map grep in both designs | 1.22x | 2.15x | 9.33x | 1.33x | 2.39x | kept: simpler at measured-equal agent performance (search was +0.22 on this ruler, 0 in both agent experiments). Without the bad-key task 1.15x / 2.08x / 1.28x. MCP 0.81x |

Rejected (round 5): waiting for the panel when none is connected. Of 177 logged "No CutDeck panel"
refusals, the panel answered again within 10 s after only 7 (30 s: 27); they were outages, so a wait
would only slow each failure.

Live, round 3 (real helper and panel, `list_project`, 10 runs alternated, medians): `ask` 60 ms,
`pp.py` 75 ms, `Backend().premiere` 207 ms, `premiere_cli` 330 ms. Real per-call overhead by idiom
from transcripts: ask 0.35 s, Backend 0.69 s, premiere_cli 0.77 s (they import asyncio, websockets
and the 256 ms command table; pp imports only the 21 ms socket client).

Pre-existing on master: `tests/test_command_file_size.py` fails (driver_commands.py 1749 > 1690).

Discovery, round 2 (`tools/lookup_runs.py`): 122 lookup runs that end in a command call, mean 3.20
lookups per run (median 2), 7,835 s in all. These counts include PREMIERE_FACTS reads and API
research by sessions developing CutDeck, so they overstate what command lookup costs; round 4 could
not show `help` beats a capable agent's batched grep. Not claimed as a win. Held-out replay
(`lookup_runs.py --replay`): one `help` with the agent's own first search words names the command it
then called in 14 of 41 runs; weak ground truth (many runs are API research, and the next call is
often a status check), so not used in the score.

Found on the way (round 1): the helper took unknown arg keys silently. Logged real cases:
`read_timeline sequence_id=` read the ACTIVE sequence, `open_sequence name=`,
`duplicate_sequence name/source`. A wrong key on read_timeline returned 112 KB into context.
Now refused for every client (commands with an `options` param keep top-level option keys).

## Rounds 9-11 (real calls instead of the task set)

| # | Prediction | Change / measurement | Result | Verdict |
|---|---|---|---|---|
| 9 | real chars written fall ≥1.5x | `tools/reach_rewrite.py`: the 502 real calls (2026-11-25..30, cdv left as is) rewritten mechanically into pp form (literal forms only, a floor); `import pp` now sets UTF-8 output too | ask 1.07x, Backend 1.02x, premiere_cli 1.11x, all **1.06x** (471,802 -> 446,335 chars): ~0.30 s of model time per call, ~150 s over 5 days | missed: real calls are mostly the agent's own logic; the task set's 2.68x overstated it |
| 10 | — | use-task A/B with real agents (3 per cell) | not run: a 6% effect cannot be resolved at n=3 when tool calls per agent range 3-9 on the same goal | rejected (no power) |
| 11 | many look-then-act pairs to merge | 144 real Premiere tool calls joined to the log, classed by what they ran | read-only 86, mixed 45, write-only 13; read→write or read→mixed pairs 27 (19%), read→read 54 | no lever: reads are the agent's orientation for its next decision, not overhead |

## What the branch does to real failures

The 54 failed Premiere tool calls of 2026-11-25..30 (transcripts), by class: prevented 7 (cp1252
print crash 4: pp prints UTF-8; "panel busy" from another caller 3: the queue); clearer 1 (unknown
key or command, now one line); not addressed 46: the command's own refusal 18 (correct), panel,
helper or Premiere unavailable 10 (outages; a wait was measured and rejected), agent script bugs 9
(guessed result shapes, string ticks divided), stale Premiere objects 9 (panel side; another
session works on the crash class). Silent wrong-key reads never showed as failures; they are now
loud.

## Where the 10x went

Not reached. Per call, the model's ~2.3 s gap before every tool call is the floor, so a client
can win at most ~3x on time; on the task set the branch wins 1.15-1.25x on time, 2.1-2.7x on
characters written (1.06x on the 502 real calls, round 9),
1.3x (9x with the bad-key task) on characters read, and 1.33x on client code. Fewer calls per goal is
the only way past 3x, and the two places measured for that (discovery, retries after failures) gave
no gain (discovery) and 13% fewer failures (retries).

## Corrections (review, 2026-12-01 ~01:40)

- **Code size, net vs origin/master:** production (cutdeck/, uxp/, pp.py) +215 -93 = **+122 lines**
  (pp.py +123, helper +30, commands/core.py +20; premiere_cli -53, cli_target -12); tests +154,
  tools +583, docs +183. The "client_lines" ratio in the score compares a hand-picked file list and
  is not a code-size result. Production code grew.
- **Ways in:** before 5 (MCP, premiere_cli, `Backend().premiere`, `helper_protocol.ask`, `cdv.py
  call`); after 5 (pp.py replaces premiere_cli). The docs teach pp first; "one way in" was wrong.
  The only further cut on the table is the unreachable MCP path (-174 lines + `Backend.capabilities`).
- **pp's speed has two paths:** no arguments 66 ms live; with arguments 362 ms live against today's
  helper (it cannot serve the table, so pp imports it) vs `ask` 113 ms. After merge and a helper
  restart, the helper serves it in one round trip (offline bench, branch helper: 76-140 ms).
- **Queue tradeoffs:** a caller behind a long panel call waits (now capped at 60 s in line, ~2x the
  longest logged panel call, then fails naming the holder) instead of failing at once. Another
  caller's write could already land between a composite's child calls (the panel was idle there);
  the queue makes that more likely. Holding the turn for a whole composite would close it; not done.
- **Child calls:** `tools/child_keys.py` (+ test) checks all 89 literal child calls; the 5 dynamic
  ones were read by hand. None sends a key its child does not take.
- **Live helper:** the helper on :7891 was stopped and restarted by hand three times tonight (each
  time back on the main checkout's code); the restarted one writes no `helper.log`.

## Live proof (2026-12-01 00:2x, worktree helper on 7891 with the main panel; both other sessions said go)

Evidence: `output/verify-cutdeck/runs/20261201-*-pp-live/` in the worktree (outputs + the helper's
command log). All 11 pass: `commands` served; `list_project` / `read_sequence` with `-q`;
`set_playhead ticks=254016000000` typed as text, landed at exactly those ticks; `read_timeline
sequence_id=x` refused in one line; typo answered "did you mean read_timeline"; `build_sequence` with
top-level `into`/`steps` reached its own check (not the key check); `menu_command path="Edit >
Deselect All"` (helper route); `add_markers` typed JSON; composite `timeline_transcript` (its child
`read_timeline` passed the key check); `help set_speed` served by the helper. Main helper restored.

Queued write, live (round 8 state, 6e951c88): a `set_playhead` sent 20 ms after six
`read_timeline effects=params` (~0.47 s each), 3 trials: master's helper refused it "busy" 3/3 (reads
1/6 ok); the queue landed it at exactly the asked ticks 3/3 after ~2.7 s in line (reads 6/6 ok).

Strict key check, safety: static scan of every command's prepare/run (and their callees): no literal
key outside `params` except build_sequence's options (allowed) and closure false positives (child
commands' own args). Variable-key reads, read by hand: add_subclip, make_subclip, finish_multicam,
hks_handover (no logged calls), read_timeline, set_in_out, place_media, paste_from, arrange,
timeline_transcript, cut_words, clean_speech, plan_pieces, keep_words, paste_pieces each loop over a
literal tuple of declared params. `hks_assemble --out` writes seed_sequence, name, items, save (all
compile_sequence params); 5 days of logged calls, children included, show only the 4 silently-ignored keys.
Pinned by `test_a_key_the_command_does_not_take_is_refused_before_it_runs`.

## Blocked / pending

- MCP removal, the user's call: PR #277 (stacked on #276) deletes the unreachable server, -191
  production lines net (mcp_server.py 160, start script 14, Backend.capabilities); tests 1483 pass
  (same pre-existing size failure), node 582/582. Drops transcribe/get_job/find_camera_cuts as MCP
  tools; scripts keep them through Backend.
- Nothing blocked. MCP: still registered nowhere; CLAUDE.md no longer claims agents use it, but the
  control map and the verify-cutdeck skill still describe it. Delete or register: the user's call.
