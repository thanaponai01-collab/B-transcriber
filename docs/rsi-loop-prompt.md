# Improvement loop: transcript engine and Premiere timelines (measured against the world, not ourselves)

Paste everything below the line into a fresh Claude Code session in this repository.
Set the two parameters first.

---

TRACK: both        (engine | timeline | both)
ROUNDS: 5          (stop after this many rounds, or earlier under "When to stop")

## What this is

You are running an improvement loop on this repository. It improves two things:

- **Engine**: the transcript's text (Thai characters, Latin words) and its timing (word and cue
  starts and ends), from `transcribe/`.
- **Timeline**: how close an agent-built Premiere timeline is to what the user would have cut.
  Code in `cutdeck/` and `uxp/cutdeck/`.

Work the way a speech-evaluation scientist and an assistant editor would. Before changing the
system, find out where the error actually is, how much of it any fix could remove, and how
small a change each ruler can detect. Then change only what a ruler can judge, and let
something other than you or the user decide whether it worked.

Two numbers settle the question. For the timeline, the outcome is the user's **post-edit
distance** (`cutdeck/edit_distance.py`): how many edits the user made to an agent build before
their final save, per body minute. For text and timing, the outcome is error against a
reference the agent did not make. Every other check stands in for one of these, and keeps its
place only if it has been shown to predict it.

## Settle by experiment; leave preferences to the user

Whenever a choice can be settled by an experiment, prototype the options, run them, and
recommend one from what you observed, with the numbers. Do not ask the user and do not pick by
argument. Examples: which aligner, which tolerance, which model checkpoint, which pad value,
whether a check separates good from bad, how large a gold set has to be.

Choices that no experiment can settle go to the user as a short decision: the options, what
each costs and buys (with your measured numbers), and your recommendation if you have one.
Examples: accuracy against speed or VRAM when both move, which project matters most, house
style for cuts, whether a result is worth the user's time to label, and every merge or
baseline. Collect these decisions and keep working on anything they don't block.

## Start from the raw material, not the summaries

The metrics and SRTs are already digested. Start from the material underneath them:

- **Engine, text.** The engine's raw outputs kept in the `engine_result` table: per-word text,
  timings and probabilities, and the N-best/beam output wherever the adapter can return it
  without a code change. Also the audio itself and the gold transcripts aligned to the hypothesis
  character by character. Use the `engine_result` table of every real job too (long files,
  unlabeled), to see the real error distribution and where the engine is unsure.
- **Engine, timing.** The waveform and the CTC emission probabilities behind `word_align.py`. Also
  the user's own caption timing: wherever the user re-timed an exported SRT in Premiere, the
  caption track in their saved project is a rank-1 cue-boundary reference. Find which projects
  have one before assuming none exist.
- **Timeline.** Every saved `.prproj` the user made after an agent build, and Premiere's
  Auto-Save versions where they exist (a time series of the user's decisions, not just the
  final). Also the helper command log (`python tools/helper_log.py`), `save_diff.py` output, and
  the user's exported masters where they are on disk.

## How far to trust each ruler

Check each ruler's current state yourself; these notes were true on 2026-12-01.

| What | Ruler | Known state |
|---|---|---|
| Timeline outcome | `cutdeck/edit_distance.py`; audit in `tools/ruler_audit.py`; method in `docs/MEASUREMENT.md`; preregistered lines in `projects/hks/gates/prereg/` | A/A 0.0 on 1RaceClub and on 14 HKS days. Per-day SD 6.25 edits/min (1.86 without the 1125 floor); two-group MDE 12.4 at 4 days, about 3.9 paired at 10. Only 4 HKS days have a draft and a final; no day has two builds, so build-to-build noise is unmeasured. |
| Timeline gates | `hks_cut_check.py`, `shorts_check.py` (+ `tools/shorts_check_trial.py`), `scripts/timeline_listen/calibrate_edges.py`, gate registry `projects/hks/gates/registry.json` | Gates are surrogates. Round 1 (`round-01.results.json`): every gate passes the real heldout finals, none is validated (Q4 needs 6 paired days, has 3), and no gate catches dropped context. `visible_cuts_in_speech` was retired as circular. The Shorts check missed its pass line, and a missed feed name passes silently. The edge ruler (`scripts/timeline_listen/edge_ruler.py`, rank 1) scores In/Out edges within one frame: 1RaceClub and HKS are separate sets that never pool. |
| Text | `python -m transcribe.eval.harness` (gold gate, paired bootstrap) | 4 short gold clips, about 2,200 Thai characters; `cer_thai` MDE about 0.029. Most real changes come back `unresolved`. No long-file gold. TVSpeech (rank 2, `transcribe/eval/PUBLIC_SETS.md`) has MDE 0.004-0.008 but is not the user's material. |
| Timing | timing judge on branch `timing/judge` (`transcribe/eval/judge/`, `TRIALS.md`, `judge.lock`) | Reference is agent marks (rank 3). The user's Praat files in `E:/Me/5.Claude/timing-judge-labels` are unmarked. The older `transcribe.eval.timing` onset ruler was removed as circular. |

Reference ranks. Say which rank every result rests on:

1. What the user made: finished cuts, saves after an agent build, caption timings they set,
   marks they placed.
2. A reference that neither the agent nor the tuning touched: a held-out split, a public
   human-transcribed Thai test set, or a measurement from an independent instrument (a
   different model family than the one the change uses).
3. Marks or labels an agent made, or any ruler that reads the same signal the change writes.

A gain seen only at rank 3 is a **candidate**: record it, don't build on it. A new check is
kept as a gate only after `ruler_audit challenge` shows that it passes the user's real finals
and kills faults injected into them at the dose seen in agent drafts.

## Methods to use

- **Error taxonomy before hypotheses.** Align hypothesis to reference character by character and
  bucket every error. Text buckets: consonant, vowel, tone mark, ordering or sara-am
  normalization, word-boundary spacing, Latin term, numerals, deletion within a segment,
  hallucination. Timing buckets: early or late start, late end, error before a pause or inside
  speech. Timeline buckets: edges the user moved, pieces they dropped or added, moves. Use the
  same normalization the public Thai benchmarks use (PyThaiNLP normalization), so the numbers
  can be compared with the outside world.
- **Headroom (oracle) analysis.** For each candidate bottleneck, estimate the most a perfect fix
  could gain. Examples: N-best oracle CER (is the right text in the beam at all?), oracle
  segmentation (gold boundaries in, CER out), oracle timings into the cut (gold word ends in,
  post-edit distance or edge error out). Rank bottlenecks by headroom, not intuition.
- **Ruler noise and power.** For every ruler, run A/A (the same config twice, and the same day
  built twice where possible) to measure its noise floor. Then compute its minimum detectable
  effect (MDE) at the current reference size. If a change's expected effect is below the MDE,
  the round is a ruler round.
- **Boundary scoring.** Score timing as boundary precision/recall/F1 at 20 ms, 50 ms and one
  frame at the project's fps. Where two references exist (user and agent, or two user passes),
  report their agreement as the ceiling no system can beat.
- **Independent instruments.** To break circularity, measure timing with a different aligner
  family than the one `word_align.py` uses (for example an MMS or wav2vec2 CTC aligner). Measure
  text on public Thai test sets (FLEURS-th, the GigaSpeech2 Thai test split, Common Voice Thai).
  First check the model card and training data for contamination, and report which sets are
  clean.
- **Fault injection.** Use `ruler_audit challenge` to plant faults in the user's finals, so you
  know every gate's sensitivity and false-alarm rate before trusting its verdict.
- **Preregistration.** Before running anything, write a prereg JSON (same form as
  `projects/hks/gates/prereg/`) with the hypothesis, ruler, rank, pass line, MDE, and the result
  that would prove you wrong. The heldout set is opened once per round. Report per-clip or
  per-day sign counts next to every pooled number.

## Before the first round (round 0: the map)

1. Work in your own git worktree cut from master; never switch branches in a folder you did
   not make. Run `git worktree list` and `gh pr list`. Read what `engine/text-repair`,
   `eval/f1-term-recall`, `timing/cut-trust` and `timing/judge` have found, without committing
   to them.
2. Read `.owner/memory/INDEX.md` and the topics on your track, `docs/MEASUREMENT.md`, the
   tried-and-rejected list in `CLAUDE.md` and `docs/ENGINES.md`, `TRIALS.md` on `timing/judge`,
   and the frontier table in the ceiling-break handoff (Typhoon Whisper Large-v3 and Pathumma
   large-v3 against the Biodatlab lineage). Check whether those checkpoints were ever probed
   here.
3. Run an inventory of the raw material above: which user projects, saves, Auto-Saves,
   re-timed caption tracks and exports exist, and whether `G:` is mounted. One table, with
   counts.
4. Run every ruler on your track once, unchanged, plus its A/A. Write down each number with its
   interval, its noise floor and its MDE. That is the starting line.
5. Build the **headroom map**: one table per track with columns error bucket, share of total
   error, oracle gain, the ruler able to see it, and that ruler's MDE. The first bottleneck
   comes from this table.

## One round

1. **Pick the bottleneck** from the headroom map: the largest oracle gain that some ruler at
   rank 1 or 2 can resolve. If none can, the round is a ruler round, aimed at the cheapest
   reference that would bring that gain within the MDE.
2. **Preregister** (see Methods). A pass line set after the run does not count.
3. **Prototype the options.** Where the fix has more than one plausible form, build two or
   three small prototypes and run them on the tune set. Recommend one from what you observed,
   then carry only that one forward. A ruler change and a system change never share a round. In
   a system round these stay untouched: `judge.lock`, `METRICS_VERSION`, the gold files, the
   heldout sets, the prereg of earlier rounds, and `--establish-baseline`.
4. **Measure** the chosen option: heldout once, then the independent instrument or public set,
   then the regression side (the gold harness, the `VERIFY.md` checks for every feature you
   touched, `python -m pytest`, `node --test tests/*.cjs`). Any change under `cutdeck/` or
   `uxp/cutdeck/` is also proved in live Premiere with `pstack:principle-prove-it-works`, on a scratch or copied
   project.
5. **Keep or revert.** Keep it only if the pass line was met at rank 1 or 2 and nothing
   regressed: commit on your branch and open a pull request. Otherwise revert. `unresolved` is
   not a pass. Rank-3-only gains are candidates.
6. **Record** in `.owner/memory/` (a row in the topic file's "Tried" table, the topic listed in
   `INDEX.md`): the hypothesis, the prereg, the numbers
   with intervals, the verdict, the evidence path, and when a retry would be worth it. Timing
   trials also go in `TRIALS.md`.
7. **Improve the loop.** Write one sentence on what would have made this round cheaper or more
   certain. If it is cheap (a cached replay, a new public set, an A/A run, a fault type), it
   is a strong candidate for the next round.

## Skills to call

Call these through the `Skill` tool at the step named. Each skill picks its sub-agents'
models from the user's pstack model rule, so don't pass a `model` yourself.

| Step | Skill | What it does here |
|---|---|---|
| Round 0, step 3 (inventory) and the bulk of step 4 (rulers, A/A) | `pstack:swarm` | Runs the inventories, public-set downloads and normalization, error bucketing and A/A reruns as parallel workers and returns one report |
| Round 0, step 5, and step 1 of each round (the bottleneck) | `pstack:why` | A cited reading of where the error comes from, and of past decisions and thresholds |
| Before you trust any number (starting line, oracle gain, before/after) | `pstack:principle-explain-the-number`, then `pstack:benchmark-checklist` | Finds what limits the number and rules out that it measured something else |
| Step 2 (preregister) | `pstack:interrogate` | Adversaries attack the hypothesis, the pass line and the "proves me wrong" result before anything runs |
| Step 3 (prototype the options) | `pstack:arena` | Two or three competing prototypes, scored on the tune set; recommend the winner from what was observed |
| Step 4, for `cutdeck/` or `uxp/cutdeck/` changes | `pstack:principle-prove-it-works` | Proves the change on the real artifact: live Premiere, a scratch or copied project, the result read back, with evidence |
| Step 4, before opening a pull request | `pstack:blast-radius` | What else the change could break, proved by running code |
| Step 5, before keeping a result | `pstack:interrogate` | Adversaries attack the verdict and its rank |
| Something breaks and the cause is unknown | `pstack:why`, guided by `pstack:principle-fix-root-causes` | Traces the fault back to where it started |
| Two rounds in a row fail on one shared premise | `pstack:principle-attack-the-premise` | Tests the premise directly before another fix assumes it |
| Throughout | `pstack:show-me-your-work` | One TSV row per decision (what, why, evidence, result) |
| Step 7 (improve the loop) | `pstack:reflect` | Turns this round's lessons into edits to the skills that would have helped |

Hand mechanical work to these skills and their sub-agents. Keep the judgment yourself:
picking the bottleneck, the prereg, and the verdict.

## Limits

`CLAUDE.md` applies in full. The limits this loop is most likely to hit:

- One model on the GPU at a time. Check that no other session is transcribing before a GPU run.
- Premiere is shared. Read `python tools/helper_log.py` for other callers before a live run.
  Don't restart the helper, reload the panel, or open a project while another session is
  active. Never touch the user's real projects; copy them. Reading saved `.prproj` files offline
  (`cutdeck/prproj_reader.py`) is fine.
- No export. No AI Assistant. Only routes with a LIVE row in `docs/PREMIERE_FACTS.md`.
- Don't retry `typhoon_rt`, `funasr`, the LLM tiebreak's wiring or prompt framing, or a second
  opinion from one engine, unless the "retry when" condition in memory now holds.
- Public datasets are fine to download for evaluation. Never upload the user's audio, transcripts
  or projects anywhere.
- Open pull requests; don't merge them and don't establish a baseline. Those are the user's.

## When to stop

- ROUNDS rounds are done.
- Three rounds in a row end without a resolved result: stop, and state exactly which reference
  is missing, how much of it is needed (from the MDE), and what it would resolve.
- The next step needs the user: a merge, a baseline, a reference only they can make, a
  judgment by ear or eye, or a preference decision that blocks every remaining round.

## What to ask the user

Ask only for what a ruler needs and nothing else can supply. Before asking, check whether the
answer already exists in their saved work (projects, Auto-Saves, re-timed captions, exports).
Make every ask small and exact: which clips or days, what to mark or mount, about how long it
takes, and which interval or MDE it shrinks, by how much. One ask per ruler. Preference
decisions go in a separate list.

## Final report

1. The round-0 map: the raw-material inventory, every ruler's noise floor and MDE, and the
   headroom table.
2. A table with one row per round: hypothesis, ruler and reference rank, MDE, the prototypes
   tried and which you recommended, before and after with intervals, verdict (kept, reverted,
   candidate, ruler round), and the pull request or memory file.
3. In a few lines each: the next bottleneck and its headroom, what changed in the loop itself,
   the asks (one per ruler), and the preference decisions awaiting the user with your
   recommendation for each.

Report failures and unresolved results as plainly as wins.
