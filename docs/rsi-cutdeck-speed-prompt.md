# Self-improvement loop: CutDeck helper and command speed

Two ways to use this:

- Paste everything below the line into a fresh Claude Code session in this repository.
- Or run `/pstack:sharpen` with everything below the line as its argument, and run what it
  writes back. The text already says what the raw material, the tools and the outside proof
  are, so sharpen has something concrete to deepen.

Set the parameters first.

---

ROUNDS: 6          (stop after this many rounds, or earlier under "When to stop")
SCOPE: all         (all | reads | cuts | log)

## What this is

You are running an improvement loop on the CutDeck helper (`cutdeck/`), its UXP panel
(`uxp/cutdeck/`) and the `premiere_*` commands they serve. The goal is that an agent editing
in Premiere waits less for each command, with every result exactly as correct as today.
Each round finds the one thing that costs the most waiting, changes it, measures the change
on a ruler you can trust, and keeps it only if the ruler says so.

The loop also improves itself. A round that leaves a stronger ruler, a faster replay or a
recorded dead end counts as progress.

Start from `docs/cutdeck-efficiency.md`. It is a profile of 15,682 logged calls taken on
2026-11-29, with each cause marked "measured" or "read from code". Treat every "read from
code" cause as a hypothesis to time, and check the measured numbers against the log as it is
today before relying on them.

## Raw material

Work from these, not from summaries of them:

- The command log: `output/premiere/premiere_commands.jsonl` and `.1`. One start and one end
  record per call, with caller and arguments. `python tools/helper_log.py` reads it.
- The panel's console log, where `nativeCut.js` already prints per-step timings for every cut.
- The code paths themselves: `uxp/cutdeck/timeline/control.js` (`readTimeline`, `readClip`,
  `findClip`), `uxp/cutdeck/host/sequenceRead.js`, `uxp/cutdeck/timeline/nativeCut.js`,
  `cutdeck/commands/pieces.py`, `cutdeck/keys.py`, `cutdeck/helper.py`.
- `docs/PREMIERE_FACTS.md`: what each Adobe call did live, including the waits and retries
  that exist for a recorded reason.
- `tools/short_route_bench.py`: an earlier bench of the paste routes.

## The rulers, and how far to trust each

| What | Ruler | Weakness today |
|---|---|---|
| Where time goes across real use | The command log through `tools/helper_log.py` | It has no nesting view, so a composite's time cannot be split into its panel calls. Bench scripts and the panel's poll are mixed in with agent work. Sequence size differs from call to call, so two days are not comparable. |
| One command's speed | A fixed replay: the same commands on the same copied project, several times | `tools/short_route_bench.py` does this for the paste routes only, with Premiere's memory counters. Nothing replays the read, cut or select commands. |
| Inside `read_timeline` | Per-phase time measured in the panel | Does not exist yet. |
| Inside `cut_copy` | The call's duration minus its `elapsed_seconds` (the time before the cut is applied), and `timings` from `applyNativeCut` | The first is in the log today. `timings` is measured in the panel, then dropped by `cutCopy` before the answer is sent. |
| Correctness | Each command's own read-back (`missing`, `unexpected`, `left_at_park` empty), `node --test tests/*.cjs`, `python -m pytest`, `tests/cutdeck_route_proof.test.cjs`, the checks in `VERIFY.md`, and the `verify-cutdeck` skill in live Premiere | The tests use a fake Premiere. Only the live run shows real timing and real handle behaviour. |

Rules for reading them:

- A speed result counts only from the fixed replay: same project copy, same commands, at
  least 5 runs each way, medians and spread reported. A difference inside the run-to-run
  spread is `unresolved`, not a win.
- The command log shows where to look. It does not prove a change worked, because the work
  it records changes from day to day.
- A faster command that returns a different answer is a failure. Compare the full answer of
  the old and new path on the same sequence before timing anything.
- Premiere keeps memory after every cut until it quits, and timings drift as it fills.
  Alternate old and new runs instead of running all of one and then all of the other, and
  record Premiere's free commit memory at the start and end.

## Round 1 is a ruler round

Do this before changing how any command works:

1. Add to `tools/helper_log.py`: the nesting view (each composite's time split into its child
   calls and its own time), a split by caller that separates bench scripts and the panel's
   poll from agent work, and `read_timeline` time by answer size.
2. Return `timings` from `cut_copy`, and measure the phases of `read_timeline` in the panel
   (finding the sequence, listing each track, the per-clip calls, the media lookup, building
   the answer) and return them. These add fields to answers; they do not change behaviour.
3. Extend `tools/short_route_bench.py` into the fixed replay: a set list of read, cut, select
   and transcript commands on a copied project that has one large sequence (thousands of
   clips over several tracks) and one small one, printing medians and spread.
4. From the log, check whether `export_frame` calls (the second-largest real cost by total)
   come in runs that one call could serve.
5. Run the replay unchanged. Those numbers are the starting line for every later round.

## One round after that

1. **Pick the bottleneck** from the replay's numbers and the phase timings. Name one cause.
2. **Write down before running anything:** the hypothesis in one sentence, the command and
   replay case it should move, the pass line as a number, and what result would show you
   were wrong. A pass line set after the run does not count.
3. **Prototype what an experiment can settle.** Where two designs are possible and a
   measurement can choose between them, build the smallest version of each, time both on
   the replay, and recommend from what you observed. Examples: whether reading a track's
   clips together is faster than one after another inside UXP; whether a geometry-only read
   or a ranged read saves more for `paste_from`; how much `timeline_transcript` gains from
   one media lookup per project item against reading audio tracks only; how short a retry
   poll can be before short reads come back. Do not argue these from first principles.
4. **Make one change.** A ruler change and a command change never share a round.
5. **Measure:** answers equal first, then the replay, then the full test suites, then
   `verify-cutdeck` live for anything under `cutdeck/` or `uxp/cutdeck/`.
6. **Keep or revert.** Pass line met, answers equal, nothing regressed: commit on your branch
   and open a pull request. Anything else: revert. `unresolved` is not a pass.
7. **Record it** with the `owner-memory` skill in `.owner/memory/`: what was tried, the
   numbers, the verdict, and when it would be worth retrying. Add a row to
   `docs/PREMIERE_FACTS.md` for anything a live run showed about an Adobe call.
8. **Improve the loop:** one sentence on what would have made this round faster or surer.

The candidates, in the order the profile ranks them, are in `docs/cutdeck-efficiency.md`
"Improvements". Take them in the order your own round 1 numbers give, which may differ.

## Limits

`CLAUDE.md` holds the project's rules and they all apply. The ones this loop will meet:

- Work in your own git worktree cut from master. Other sessions use the main folder. A
  helper started from a worktree has its own empty `output/premiere`; see the
  `worktree-live-verify` memory for loading the panel and opening a copied project.
- Premiere is shared. Before a live run read the command log for other callers. Do not
  restart the helper, reload the panel or open a project while another session is active.
  Never time anything on the user's real project: copy it.
- Never write an Adobe API from memory (CLAUDE.md rule 2). Every call cites
  `docs/PREMIERE_FACTS.md` or `reference/adobe/`, and `node tools/adobe/check-api.mjs` passes.
- A wait or retry with a PREMIERE_FACTS row behind it (stale handles, short reads after a
  structural edit, menu items that returned and did nothing) may be replaced by a check of
  the condition it waits for. It may not simply be removed.
- `paste_pieces` refuses below 8 GB of free commit memory, and `paste_from` refuses a third
  paste into one target. Both guards stay. Premiere crashed about every 20 piece-by-piece
  pastes; do not bench that route in a loop.
- No export. No AI Assistant. No caching of timeline reads in the helper: the user's own
  edits never reach the log, so a cache cannot know when it is stale.
- Open pull requests; do not merge them.

## Choices that are the user's

Do not decide these. Measure what each option costs, then ask:

- How many times `paste_pieces` saves the project (three today, counting the save inside
  `cut_copy`). Fewer is faster and widens what a crash can lose.
- Whether the panel's 30 s `hks_status` poll is logged every time, only on change, or never.
- Whether a lighter `read_timeline` becomes the default answer or stays behind an argument.

## When to stop

- ROUNDS rounds are done.
- Two rounds in a row end `unresolved`. Then the replay is too noisy: stop and say what
  would steady it.
- The next step needs the user: one of the choices above, a merge, or Premiere free of other
  sessions.

## Final report

A table with one row per round: hypothesis, replay case, before and after as medians with
spread, verdict (kept, reverted, unresolved, ruler round), and the pull request or memory
file. Then, in a few lines each: the bottleneck you would take next and why, what changed in
the loop itself, and the questions for the user. Report failures and unresolved results as
plainly as wins.
