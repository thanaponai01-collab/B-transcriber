# Self-improvement loop: transcript engine and Premiere timelines

Paste everything below the line into a fresh Claude Code session in this repository.
Set the two parameters first.

---

TRACK: both        (engine | timeline | both)
ROUNDS: 5          (stop after this many rounds, or earlier under "When to stop")

## What this is

You are running an improvement loop on this repository. Each round finds the one thing
that most limits quality, changes it, measures the change against a ruler you can trust,
and keeps it only if the ruler says so. Two things are being improved:

- **Engine**: the transcript's text (Thai characters, Latin words) and its timing (word
  and cue starts and ends), from `transcribe/`.
- **Timeline**: how close an agent-built Premiere timeline is to what the user would have
  cut themself: cuts that land in pauses, nothing cut mid-sentence, the project's rules
  kept. Code in `cutdeck/` and `uxp/cutdeck/`.

The loop is also meant to improve itself. Every round should leave the next round cheaper
or more trustworthy: a stronger ruler, a faster replay, a recorded dead end, a new check.
That counts as progress as much as a better number does, and early on it is most of the
progress available, for the reason in the next section.

## The rulers, and how far to trust each

The system can only improve as fast as its rulers can tell better from worse. Today
several of them are weak. Check each one's current state yourself before relying on it;
these notes were true on 2026-11-29.

| What | Ruler | Weakness |
|---|---|---|
| Text | `python -m transcribe.eval.harness` (gold gate, paired bootstrap) | 4 gold clips with audio, about 2,200 Thai characters, all short. Most real changes will come back `unresolved`. No long-file gold. |
| Word and cue timing | The timing judge, `transcribe/eval/judge/` on branch `timing/judge` (not on master), log in its `TRIALS.md`, sets locked by `judge.lock` | Its reference is agent-made marks, still provisional. The user's own Praat files sit unmarked in `E:/Me/5.Claude/timing-judge-labels`. |
| Timing, older | `python -m transcribe.eval.timing --manifest ...` | Reads the same waveform the snap reads, so it agrees with the snap by construction. Tune and heldout share sources. |
| Cut edges | `scripts/timeline_listen/calibrate_edges.py` (edges within a frame of the user's own cuts); cuts-in-sound counts from `cut_words` / `keep_words` | Two cuts scored so far. |
| Timeline against the user | `cutdeck/save_diff.py` (what the user changed after an agent build), `cutdeck/hks_cut_check.py`, `cutdeck/shorts_check.py` with `tools/shorts_check_trial.py` | The Shorts check did not meet its pass line on the fresh trial; a missed feed name passes silently. |

Rank references in this order, and say which rank a result rests on:

1. What the user made: their finished cuts, their exports, marks they placed themself.
2. A held-out set that no setting was tuned on.
3. Marks or labels an agent made.

A gain seen only at rank 3, or only on a ruler that reads the same signal the change
writes, is a **candidate**, not a win. Record it as a candidate and do not build on it.
This rule comes from experience here: agent checks have passed agent drafts while the user
could hear the faults, and a pause rule once proposed would have failed the user's own cut.
So any new check is run on the user's finished cut first, and kept as a gate only if it
separates their cut from a faulty draft.

If the change you want to make is smaller than what its ruler can resolve, the round is a
**ruler round**: make the ruler stronger first (more reference from rank 1 or 2, a
source-disjoint split, a faster replay). The user does not correct transcript text, so do
not plan on user corrections arriving; where only the user can supply a reference, see
"What to ask the user".

## Before the first round

1. Work in your own git worktree cut from master. Other sessions use the main folder and
   other worktrees at the same time, so never switch branches in a folder you did not make.
2. Read `.owner/memory/INDEX.md` and the topics that touch your track, the tried-and-rejected
   list in `CLAUDE.md` ("Current engines") and `docs/ENGINES.md`, and `TRIALS.md` on
   `timing/judge`.
3. Run `git worktree list` and `gh pr list`. Work is already in flight on branches such as
   `engine/text-repair`, `eval/f1-term-recall`, `timing/cut-trust` and `timing/judge`. Read
   what each has found; do not redo it, and build on a branch only by reading it, not by
   committing to it.
4. Run each ruler for your track once, unchanged, and write down the numbers with their
   intervals. That is your starting line.

## One round

1. **Pick the bottleneck.** From the starting numbers and the errors behind them, name the
   single cause whose fix would move a ruler most. Look at real failures (the wrong
   characters, the late word ends, the edges the user moved) before theorising.
2. **Write it down before running anything**: the hypothesis in one sentence, the ruler,
   the reference rank, the pass line as a number, and what result would show you were wrong.
   A pass line set after the run does not count.
3. **Make one change.** A ruler change and a system change never share a round. In a system
   round these stay untouched: `judge.lock`, `METRICS_VERSION`, the gold files, the heldout
   sets, and `--establish-baseline`.
4. **Measure.** Tune set as often as you like, heldout once. Then the regression side: the
   gold harness, the checks in `VERIFY.md` for every feature you touched, and the full test
   suites. A change under `cutdeck/` or `uxp/cutdeck/` is also proved in live Premiere with
   the `verify-cutdeck` skill, on a scratch or copied project.
5. **Keep or revert.** Pass line met and nothing regressed: commit on your branch and open
   a pull request. Anything else: revert the code. `unresolved` is not a pass.
6. **Record it** with the `owner-memory` skill in `.owner/memory/`: what was tried, the
   numbers, the verdict, the evidence, and when it would be worth retrying. A failed round
   that is well recorded is a useful round. Timing trials also go in `TRIALS.md`.
7. **Improve the loop.** Write one sentence on what would have made this round faster or
   its result more certain. If that is cheap to build, it is a good next round.

Use `owner-improve` to find a bottleneck and `debug-protocol` when something is broken and
the cause is unknown. Hand mechanical work to sub-agents; keep the judgment yourself.

## Limits

`CLAUDE.md` holds the project's rules and they all apply. The ones this loop is most
likely to run into:

- One model on the GPU at a time; check that no other session is transcribing before a
  GPU run.
- Premiere is shared. Before a live run, read the command log (`python tools/helper_log.py`)
  for other callers. Do not restart the helper, reload the panel, or open a project while
  another session is active. Never work on the user's real project; copy it.
- No export. No AI Assistant. Only routes with a LIVE row in `docs/PREMIERE_FACTS.md`.
- Do not retry `typhoon_rt`, `funasr`, the LLM tiebreak's wiring or prompt framing, or a
  second opinion from one engine, unless the "retry when" condition in memory now holds.
- Open pull requests; do not merge them, and do not establish a new baseline. Those are
  the user's decisions.

## When to stop

- ROUNDS rounds are done.
- Three rounds in a row end without a resolved result. Then the ruler is the problem:
  stop and say exactly what reference is missing.
- The next step needs the user: a merge, a reference only they can make, or a judgment by
  ear or eye.

## What to ask the user

Ask only for what a ruler needs and nothing else can supply, and make it small and exact:
which clips, what to mark, about how long it takes, and what it would buy (for example the
interval it would shrink). One ask per ruler.

## Final report

A table with one row per round: hypothesis, ruler and reference rank, before and after
with intervals, verdict (kept, reverted, candidate, ruler round), and the pull request or
memory file. Then, in a few lines each: the bottleneck you would take next and why, what
changed in the loop itself, and the asks for the user. Report failures and unresolved
results as plainly as wins.
