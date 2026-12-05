# Edit learning: the revised plan

Status: for approval, 2026-12-05. Replaces the version in commit `eedf4089`.
Decision log: [external-brain-edit-learning-plan.decisions.tsv](external-brain-edit-learning-plan.decisions.tsv).
Probe scripts and outputs: `output/scratch/external-brain-plan/` (gitignored; every number below names its file).

## What changes for you

The old plan built a new database layer, a new diff engine, a new eval harness and a debrief
questionnaire. Most of that already exists in the repo for HKS. This plan extends what exists, in
three PRs that each end in a check you can run. PR 5 starts later, when the data for it exists.

1. **PR 1.** Every outcome row also shows Keep F1 and boundary recall and stores its body range, and you can replay every row from the harvest store with G: unplugged.
2. **PR 2.** Harvest finds builds in the records that already exist (HKS handover records and Rough Cut copies), so new (build, final) pairs stop depending on a hand-kept list. No new table. Outside HKS a pair also needs a rule for which sequence is your final, which is a question for you.
3. **PR 3.** A new module lists your dialogue edits as operations (a whole piece dropped or added, an edge trimmed, a cut inside a piece), with the words they touched. Its counts add up to the dialogue edges that edits per minute counts.
4. **PR 5**, gated. A measured pause profile per project type, kept only if a preregistered round shows it lowers edits per minute on held-out days.

## What changed and why

| # | Change | Evidence |
|---|---|---|
| 1 | Dropped the `timeline_snapshot`, `timeline_clip` and `timeline_diff` tables. The content-addressed save store is the snapshot, and the diff is computed on demand. | `tools/harvest.py` already copies every save by sha256 (2.8 GB, 183 day folders in `output/harvest`). `cutdeck/edit_distance.py` already diffs build and final in source time. |
| 2 | Dropped `eval_run kind='cutdeck'`. The `outcome` table is the CutDeck eval record. | `transcribe/db/schema.sql:219` (`outcome`), 11 rows, keyed by save hashes. `eval_run` has a `kind` column meant for CutDeck runs (`schema.sql:134`), but every metric column is a transcription metric and nothing writes a CutDeck row. |
| 3 | Keep F1 and boundary error now come from `cutdeck/hks_score.py`, not new code. | `hks_score.score` already returns keep precision, keep recall and boundary precision and recall at 500 ms, in source milliseconds. |
| 4 | Replaced the premise "no clip ID survives a save". Audio track items carry a `<ID>` GUID that survives saves inside one sequence. Video items carry none, and a duplicated sequence gets fresh GUIDs. | Probe (a): 128 save pairs, 76,068 audio clips, 100% carry the GUID. 20261124 HKS consecutive autosaves shared 750 of 765 up to 1583 of 1583 GUIDs. 0 GUIDs are shared between `1 YOUTUBE agent v1` and `1 YOUTUBE D1`. |
| 5 | Ops are set operations on source intervals per media file: kept, dropped and added, each dropped or added span classed as a whole piece, an edge trim, or a cut inside a piece. No clip matcher. Reframed, sfx_added and restored are cut. | Probe (a): two content matchers passed held-out same-sequence pairs (precision 0.995) but fell to 0.794 and 0.929 on the one real build-to-final pair. The interval ops need no identity. On dialogue they reproduce edit_distance's edges exactly on 5 of 11 rows and miss by up to 3.8% on the rest. On covers they match 0 of 11 rows, so cover ops are cut. `docs/MEASUREMENT.md` says the outcome cannot see effects or Motion. |
| 6 | Dropped the `edit_decision` table and embeddings. The HKS correction registry is that table. Linking corrections to ops (the old PR 4) is out of this approval. | `projects/hks/registry/corrections/`: 84 corrections, 34 already have `source: diff`. 80 of the 84 sit on the four paired days. |
| 7 | Cut the per-episode debrief questionnaire. Corrections you already speak go through `tools/hks_correct.py`. | Memory `user-does-not-correct-transcripts`. #129 closed because no corrections were spoken in its one session. |
| 8 | Added PR 2: harvest reads builds from the HKS handover records (`output/hks_gates/records.jsonl`, `CutDeck/Drafts`) and from Rough Cut copies, with no new table. | Probe (b): all 11 pairs are HKS on 4 days, from a hand-kept list. The handover store already holds sequence, GUID, cut hash, body range and a save copy, and writes a record even when gates fail (7 records, all 20261126). 37 day folders hold a Rough Cut copy in their final save; on 3 of 4 days checked it is unchanged across every stored save. Nothing picks a final outside HKS (`harvest.py:245`). |
| 9 | Outcome rows store their body ranges and name the scoring code they used. | Interrogate: all 11 rows reproduce from the store when the footage names come from the save. The stored hash is `d5dfecda` and today's is `b0629453`, so the next harvest rescores every pair. The 20261126 body ends at 1580.64 s, set by one sound-effect clip 443 s after the end logo. |
| 10 | Every lint gate needs a true-positive check on seeded faults, not only 0 false positives on your finals. The repo's existing challenge set does this. | Probe (d): in round 1 every gate passed every held-out final, yet `near_miss_covers` was never seeded (dose reached on 0 of 15 finals) and `same_frame_share` killed 6 of 9 seeded faults. |
| 11 | M-3 is cited as a candidate, not a rule. | `projects/PRINCIPLES.md:63` lists M-3 as held. |
| 12 | Rewrote the source-of-truth rule. | The old rule said Premiere is never the master, but your final is made in Premiere. |
| 13 | Cut Piece B (diarization, shot index, beat index) from this plan. | No phase below reads speakers, shots or beats. `cutdeck/hks_turns.py`, `cutdeck/camera_cuts.py` and `cutdeck/segment.py` already exist for when one does. |
| 14 | Cut Piece D (template bin compiler, recipes). | `cutdeck/prproj_compile.py` and `prproj_donor.py` are live-proven (PREMIERE_FACTS.md:196, 199). The planner change waits for PR 5. |
| 15 | Open question 1 is answered from data. Question 3 is answered from data. Question 2 is left for you. | Probe (b) and "Questions" below. |
| 16 | PR 3 writes a new module and leaves `cutdeck/edit_distance.py` unchanged. | Round 02 is locked and open, and it freezes `edit_distance.py` (`projects/hks/gates/prereg/round-02.json`). `tests/test_prereg.py` fails on any edit to it. |
| 17 | `save_diff.py` stays. | `tools/premiere/snapshot.py:44` and `prove_native.py:115` call it, and `cdv.py:333` imports `snapshot`. |

## The goal, restated

You want the agent's rough cuts to need fewer of your fixes, and you want that to happen because
the system learned why you cut the way you do, not because someone copied your numbers into a preset.
Every claim of "fewer fixes" has to be a number you can rerun.

The smallest version that already helps you: after each episode, one command shows how far the
agent's build was from your final, split into what was chosen (Keep F1), where the edges were
(boundary recall), and a list of each edit with its words. That needs PRs 1 to 3 and nothing that learns.

## Source of truth, restated

The database and the harvest store hold the record. Premiere holds the working copy, and you make
the final there.

- The store keeps every save's bytes by sha256. The database keeps the keys (build records) and the
  scores (`outcome`), each tied to the save hashes and the scoring code's hash.
- The record is read from saves. Nothing in this plan writes back into your working project.
- Agent builds go into a copy or a new sequence. That practice is the held candidate M-3 (see
  "Questions"). No PR depends on promoting it.

## Reconciled inventory

The verdict follows Subtract Before You Add. "Extend" means the plan builds on the module.
"Delete" means the plan migrates its callers and then removes it in the same PR.

| Item | What it already does | Verdict | What the plan does with it |
|---|---|---|---|
| `tools/harvest.py` | Copies every save by content hash; scores listed builds; writes caption gold | Extend | PR 1 stores body ranges and new metrics, and adds `cutdeck/hks_score.py` to `SCORER`. PR 2 reads builds from the handover records and Rough Cut copies, and snapshots `CutDeck/Drafts`. |
| `outcome` table | One row per (build save, final save, scorer hash), edits per minute | Extend | PR 1 adds body-range and Keep F1 columns. |
| `cutdeck/edit_distance.py` | Source-time diff; edits per minute; keys media by basename; `FRAME = 0.04` | Extend, by import only | Round 02 freezes this file. PR 3's ops module imports it. Its 25 fps constant stays until a non-25 fps pair exists (none does today). |
| `cutdeck/hks_score.py` | Keep and boundary scoring in source ms, HKS only | Extend | PR 1 calls `score()` on two bodies. |
| `tools/ruler_audit.py`, `projects/hks/gates/` | Challenge set, prereg rounds, gate lifecycle | Extend | Every new gate goes through a prereg round (probe d). |
| `cutdeck/save_diff.py` | Save-to-save diff, whole-record matching, command-log attribution | Keep as is | It diffs whole clip records for `tools/premiere/snapshot.py` and `prove_native.py`, which `cdv.py` runs. Interval ops cannot express that. Its docstring premise "no ID survives a save" is false for audio (probe a); fixing the docstring is outside this plan. |
| `DRAFTS`, `EXTRA_DRAFTS` | Hand-kept build list | Migrate, then delete | PR 2 moves the 11 listed builds into `projects/hks/gates/legacy_builds.json` and `harvest.py` reads them from there. `ruler_audit.py` and `hks_gates_backtest.py` keep their lists until round 02 closes, because round 02's tooling runs them and its second lock covers `ruler_audit.py` doses. Then both move to the JSON file and the lists are deleted. |
| `cutdeck/prproj_compile.py`, `prproj_donor.py` | Offline compiler, cloning real Premiere objects | Extend, later | Out of this plan. PR 2 records its output as a build. |
| `cutdeck/topic_speakers.py`, `hks_turns.py` | Host vs guest turns | Keep as is | Not read by any phase. |
| `cutdeck/caption_gold.py` | Transcript gold from finals | Keep as is | Outside edit learning. |
| `cut_plan` table | CutPlan storage, written only by CLI `main()`s | Extend, later | Not needed while the build record holds the save. |
| `cutdeck/rough_cut_presets.yaml`, `rules.py` | Two measured presets; three cut rules | Extend | PR 5 writes a measured preset with its `use_when`. |
| `cutdeck/hks_enforce.py`, `hks_gate_store` | The HKS handover copies the save into `CutDeck/Drafts` and keeps a record by GUID, cut hash and body range | Extend | PR 2's harvest reads these records as builds. |
| `tools/hks_correct.py`, correction and rule registry | The only way a correction becomes a rule; 84 corrections, 194 rules | Keep as is | It is the decision memory. Linking it to ops waits (see "What this plan cut"). |
| `projects/memory/`, project principle files | Free-text memory and principles | Keep as is | No PR reads them. |
| `scripts/timeline_listen/pause_ruler.py` | Kept vs cut pauses against your hand cuts | Extend | PR 5 derives the profile from it. |

## Probe results

Each probe ran on copies from the harvest store. Nothing touched G:, Premiere or the main database,
which was opened read-only.

### Probe (a): clip identity

The premise "no clip ID survives a save" (`cutdeck/save_diff.py:8`) is false for audio.

- Audio track items carry a `<ID>` GUID. All 164,283 audio clips on both sides of 128 save pairs carry one (pairs with fewer than 5 ID'd clips were filtered out first).
- Video track items carry none. Covers can only be matched by content.
- A razor keeps the GUID on the left half. The right half gets a new GUID (2, 12 and 12 splits on three days).
- Duplicating a sequence gives every item a fresh GUID. So the GUID labels evolution inside one sequence only.
- 17 of 145 same-name sequence pairs share under 30% of their GUIDs. A sequence name does not prove lineage.

The GUID is ground truth only inside one sequence. A build and your final are usually different
sequences, so the old plan's trimmed, reordered and restored ops needed a content matcher. The arena
tested that premise. Two runners each wrote a matcher that never sees the GUID. The GUID graded them
on same-sequence save pairs: 78 tune pairs, and 50 held-out pairs from day folders neither runner saw.
Pass lines were written before any matcher ran (`probe_a/PREREG.md`).

| Matcher | Held-out precision | Held-out recall | Per-pair precision | Trimmed | Real build-to-final pair (20261125): precision, trimmed |
|---|---|---|---|---|---|
| Baseline, edit_distance's both-edges rule | 0.998 | 0.949 | 0.846 | 0 of 641 | 1.000, 0 of 14 |
| C1, staged exact then overlap (Fable runner) | 0.995 | 0.999 | 0.972 | 629 of 641 | 0.794, 11 of 14 |
| C2, anchors then min-cost assignment (Opus runner) | 0.995 | 0.999 | 0.979 | 628 of 641 | 0.929, 10 of 14 |

Sources: `arena/eval/held_*.json` and `arena/eval/pair_20261125.json`. The cross-judge (Opus, the
same vendor as the runners, because no other vendor was available) picked C1 for its 4 tuned constants
against about 12.

Both matchers pass on same-sequence pairs and fail on the one real build-to-final pair, which has 30
true matches. That is the pair where you cut the final inside the agent's own sequence. The C1 errors
there share one shape (6 of 7 inspected; the cause is my reading, inferred). You deleted the agent's piece and laid the same source again with new
edges. The GUID calls that a delete and an add. The source says an edge moved. Object identity is not
what the learning needs. Where you cut is.

So the plan drops the matcher and defines every op on source intervals per media file, as
`hks_score` and `edit_distance` already do. The prototype (`probe_c/ops.py`) splits the 11 stored
pairs into these ops:

| Op | Count | Share |
|---|---|---|
| Added whole piece | 800 | 36% |
| Dropped inside a piece | 512 | 23% |
| Dropped at an edge (trim in) | 351 | 16% |
| Dropped whole piece | 260 | 12% |
| Added at an edge (trim out) | 184 | 8% |
| Added inside a piece | 131 | 6% |

These shares match the "where the user's edits go" row in `.owner/memory/measure-before-faster.md`
(pieces added 30%, cuts inside a piece 18.7%), whose evidence folder was deleted. The 11 rows come
from 4 days, so read the shares as 4 days. Two checks by the interrogate adversaries narrow what
the ops can claim:

- On dialogue, the ops' boundary points equal edit_distance's edges as point sets on 5 of 11 rows.
  On the other 6 they miss 3 to 20 edges (at most 3.8%, on 20261126 with its stored body). On one
  row the ops have 2 points more than the edges. 24 edges on 5 rows sit strictly inside time both
  sides keep: an edge with no change of source time, which no dropped or added interval can carry.
- On covers, the same method matches 0 of 11 rows and misses 14% to 42% of the edges. Covers carry
  zero-length frame holds (5 to 40 per final), which an interval has no room for.

So PR 3 covers dialogue only, and its first job is the residue above. Covers stay counted by
edit_distance alone. No pair had a move: `moves` is 0 on all 11 rows.

### Probe (b): gold set size

| Project | Day folders | (build, final) pairs | Raw footage still on disk | Days with transcripts |
|---|---|---|---|---|
| HKS | 19 | 11 pairs on 4 days | unknown, G: unmounted | 19 |
| 1RaceClub | 137 | 0 | all 13, some 58, none 60 | 9 |
| CFD | 5 | 0 | unknown | 1 |
| Other (MGI, Puttalk, rest) | 22 | 0 | unknown | 2 |

Source: `probe_b/results.md`. Three more facts change the plan:

- On 3 of the 4 HKS days the build is read from your final save, not from a copy taken at handover. The 20261125 build is a save 20 minutes into your edit, so its 13.2 edits per minute reads low.
- 37 day folders hold a Rough Cut copy (`— CutDeck <hash>`) in their final save, 35 of them 1RaceClub. On 3 of 4 days checked, the copy is identical in every stored save, so it is the build as Rough Cut made it. They are not pairs yet because nothing names your final outside HKS (`harvest.py:245` scores HKS roots only, and `user_finals` reads HKS folders only).
- `20261202 - โหนกระแส` has `1 YOUTUBE agent v1.1`, which no list holds.

What each stage can honestly claim from 4 HKS days:

| Stage | Claim it can make | Claim it cannot make |
|---|---|---|
| Measured profile | Describe your kept and cut pauses on 4 days | That the profile lowers edits on a new day |
| Why memory | Show the 84 corrections beside the day's ops for you to read | That a correction explains a given op: 45 of the 46 spoken ones carry no timecode or span |
| Eval | Reproduce and A/A the outcome | Detect a change: round 1 needs 6 paired days and was inconclusive at 3 |

### Probe (c): metrics on one unit

The unit is source milliseconds per media file, inside the final's body span (`hks_score` span
`body`: first to last final keep). The body is the one `edit_distance.body_of` reads.

- **Keep F1.** Keep precision is the share of the build's kept source time, inside the final's span, that the final also keeps. Keep recall is the share of the final's kept time that the build kept. Build keeps outside the span are ignored: 69.7 s on 20261124 agent v4, which moves its precision from 0.446 to 0.474.
- **Boundary.** `hks_score` drop edges matched within 500 ms, as precision and recall.
- **Edits per minute** stays the primary outcome. Keep F1 says how much of the error is selection. Boundary recall says how much is edge placement.

Baseline, computed through `hks_score.score` (`probe_c/via_hks_score.json`):

| Day | Rows | Edits per minute | Keep F1 | Boundary recall at 500 ms |
|---|---|---|---|---|
| 20261123 | 5 drafts | 22.9 to 26.8 | 0.50 to 0.65 | 0.14 to 0.50 |
| 20261124 | 4 drafts | 22.7 to 32.2 | 0.34 to 0.47 | 0.035 to 0.07 |
| 20261125 | 1 (mid-edit save) | 13.2 | 0.73 | 0.27 |
| 20261126 | 1 | 23.917 | 0.36 | 0.036 |

The 20261126 row first read 32.23 in my mirror, which counted every referenced `.mp4` as footage.
Taking the footage names from the save reproduces 23.917 (interrogate, `interrogate/a1/f_1126.py`).
That body ends at 1580.64 s, set by one sound-effect clip 443 s after the end logo, with 23.5 s of
footage audio between them. The stored 23.917 may count a body you did not mean. That is a question
for you, not something PR 1 fixes silently.

Read this as 4 days, not 11 rows: the drafts of one day share a final. Across the 10 other rows
Keep F1 and edits per minute have Spearman rho of -0.57 (p 0.08). They are related, not redundant,
so both stay. The A/A for the final against itself is 0.0 edits per minute.

### Probe (d): gates need a true positive

A rule that never fires passes "0 false positives on your finished cuts". Round 1 shows the problem
on real data: every gate passed every held-out final, yet `near_miss_covers` was never seeded at its
dose and `same_frame_share` killed only 6 of 9 seeded faults
(`projects/hks/gates/prereg/round-01.results.json`). The repo's gate lifecycle already asks for both
checks (`projects/hks/gates/README.md:42-75`). Every lint gate in this plan uses it:

- 0 failures on your held-out finals, and
- a kill share at or above the prereg line on faults seeded at the drafts' dose (`tools/ruler_audit.py challenge`).

### Probe (e): principles

The old plan cited M-3 as a rule. `projects/PRINCIPLES.md:63` lists M-3 as held. The plan's gate rule
also rests on "test a check on the user's finished cut", which `PRINCIPLES.md:77` lists as a candidate.
Both are in "Questions" for you to promote or not. No PR depends on either.

### Probe (f): source of truth

See "Source of truth, restated". Your final is made in Premiere, so Premiere holds the working copy.
The database and the store hold the record, read from saves.

## Core types

Two shapes were compared (Model the Domain, Foundational Thinking).

- **Shape A**, the old plan: the database is the canonical timeline. Every save is parsed into
  `timeline_clip` rows and every diff into `timeline_diff` rows. Two copies of each save exist, and
  every change to the reader means migrating stored rows.
- **Shape B**, picked: the stored save is the canonical timeline. The reader parses it on demand into
  the types that exist today. The database keeps only keys and scores. Each piece of state has one
  owner: bytes in the store, numbers in `outcome` tied to `scorer_sha256`.

The types. Two exist today, two are new, and the last two exist and gain fields:

```python
# exists: cutdeck/edit_distance.py
Piece(media, source_in, source_out, tl_start, tl_end)
Body(keeps: list[Piece], covers: list[Piece], minutes)        # one sequence's body
# new, PR 2, in memory only: a build is a body inside one stored save
BuildRef(project, day, save_sha256, sequence, body_from, body_to, source)   # source: handover record, Rough Cut copy, legacy list
# new, PR 3: one edit as a source interval, so it needs no clip identity
Op(change: 'dropped' | 'added', shape: 'piece' | 'edge' | 'inside' | 'boundary',
   media, src_in_ms, src_out_ms)                               # dialogue only
    key = f"{change}:{media}:{src_in_ms}-{src_out_ms}"
# kept time is Kb ∩ Kf and needs no op; moves stay edit_distance's existing count
# exists: cutdeck/segment.py Segment(id, start_ms, end_ms, token_ids, text): the words an op touched
# exists: registry/corrections/K<n>.json, unchanged by this plan
```

The invariant PR 3 tests: the dialogue ops' boundary points equal `Distance.dialogue_edges` for
every pair. Cover ops are cut (probe a).

The schema change, all additive in `transcribe/db/schema.sql`:

```sql
-- PR 1
ALTER TABLE outcome ADD COLUMN build_from REAL;  -- and build_to, final_from, final_to
ALTER TABLE outcome ADD COLUMN keep_precision REAL;  -- and keep_recall, boundary_precision, boundary_recall
```

Embeddings are not in the schema. Add them only when tag search misses corrections that a
measured retrieval check needs (Laziness Protocol).

## PRs in landing order

```
PR 1 outcome-replay-and-keep-f1   from trunk
PR 2 build-record                 after PR 1 (both edit harvest.py and schema.sql)
PR 3 dialogue-ops                 after PR 1 (reads stored body ranges)
PR 5 pause-profile-round          after PR 2, and only when 6 HKS days have a build record and a final
```

PR 2 and PR 3 are independent of each other. Neither may edit the other's files. PR 2 owns
`tools/harvest.py` and `projects/hks/gates/legacy_builds.json`. PR 3 owns the new `cutdeck/edit_ops.py`. No PR edits
`cutdeck/edit_distance.py` or `tools/hks_gates_mutate.py`, which open round 02 freezes. No PR changes an interaction, so none waits for your review before merge.

Every database check runs on a copy of `transcriber.db`, never on the main file.

### PR 1: outcome rows replay from the store and show Keep F1

- [ ] Depends on: nothing.
- [ ] Files: `tools/harvest.py`, `transcribe/db/schema.sql`, `transcribe/db/store.py`, `cutdeck/hks_score.py` (a function that scores two `Body` values), `tests/test_harvest.py`.
- [ ] One change: each outcome row stores its body ranges and the `hks_score` keep and boundary numbers. Footage names come from the save, not from the live folder. `cutdeck/hks_score.py` joins `SCORER`. `harvest.py --replay` rescores every row from the store alone.
- [ ] Result you see: `python tools/harvest.py --list` prints edits per minute, Keep F1 and boundary recall per row.
- [ ] Unit: a test builds two bodies, stores a row, and checks that replay returns the same numbers. A test checks that a final against itself gives Keep F1 1.0 and 0 edits.
- [ ] Live: run `--replay` on the real store with G: unplugged, against a copy of the database. Pass: on 11 of 11 pairs the new row's edits per minute equals the `d5dfecda` row, and its Keep F1 and boundary recall equal `probe_c/via_hks_score.json`. Fail: any pair differs. This guards the move of footage names into the save read; the trunk code reads the live folder and cannot run with G: unplugged.
- [ ] Perf: scoring the 11 rows. Trunk-equivalent baseline 35.65 s, median of 3 runs timed in-process (36.87, 35.33, 35.65 s) with `probe_c/baseline.py`, which reads the same saves. Fail above 45 s.

### PR 2: harvest finds builds in the records that already exist

- [ ] Depends on: PR 1.
- [ ] Files: `tools/harvest.py`, new `projects/hks/gates/legacy_builds.json`, `tests/test_harvest.py`.
- [ ] One change: `harvest.py` builds its list of builds from three sources. They are the handover records in `output/hks_gates/records.jsonl` (sequence, GUID, cut hash, body range, `CutDeck/Drafts` copy), the Rough Cut copies (`— CutDeck <hash>`) in each day's saves, and the 11 legacy builds. It snapshots `CutDeck/Drafts` with the other saves. HKS builds are scored. Other builds are listed and wait for question 5.
- [ ] Result you see: after an HKS handover and your edit, `harvest.py --list` shows the pair without anyone editing a list.
- [ ] Unit: a test feeds a fixture handover record and a fixture save with a Rough Cut copy and checks the builds found. A test checks that the 11 legacy builds reproduce the 11 PR 1 rows.
- [ ] Live: copy one HKS day from the store into a scratch root laid out as a day folder. Open the copy through `.claude/skills/verify-cutdeck/scripts/cdv.py`, run `premiere_hks_handover` on a draft, change one clip, save, and run `harvest.py --root <scratch root>` against a copy of the database. Pass: the handover's build is listed, its `CutDeck/Drafts` save is in the store, and one outcome row has edits per minute above 0. Fail: no outcome row, or the Drafts save missing from the store. Unproven today: whether the handover writes its record when the copied project's media is offline. If it does not, the box runs with G: mounted.
- [ ] Perf: `harvest.py` over the whole store. Measure the trunk run first, median of 3. Fail if the median grows by more than 20%.

### PR 3: your dialogue edits as ops

- [ ] Depends on: PR 1.
- [ ] Files: new `cutdeck/edit_ops.py`, new `tests/test_edit_ops.py`.
- [ ] One change: `edit_ops.ops(build, final)` returns the dialogue ops as set operations on source intervals per media file, starting from `probe_c/ops.py`. It imports `edit_distance` and does not change it. A source range used twice stays two intervals. A fourth shape, `boundary`, holds an edge where neither side changes kept time (24 such edges on 5 of the 11 rows).
- [ ] Result you see: `python -m cutdeck.edit_ops BUILD SEQ FINAL SEQ` prints one line per op with its shape, its source span and the words in it.
- [ ] Unit: fixture tests for each shape (whole piece, edge, inside, boundary), a source range used twice, and a final against itself (no ops).
- [ ] Live: on the 11 stored pairs, the ops' boundary points equal `edit_distance`'s unmatched dialogue edges as point sets. Pass: 11 of 11 rows. Fail: any row differs. The prototype is at 5 of 11 today.
- [ ] Perf: ops for all 11 rows. Fail above 1.2 times PR 1's scoring time.

### PR 5: a measured pause profile, gated (not startable on approval)

- [ ] Depends on: PR 2, and 6 HKS days with a handover build and a final. Round 1's prediction question needs 6.
- [ ] Files: `scripts/timeline_listen/pause_ruler.py`, `cutdeck/rough_cut_presets.yaml`, `projects/hks/gates/prereg/round-03.json`.
- [ ] One change: a preset whose pause lines come from your kept and cut pauses in the ops, with a `use_when` that says why.
- [ ] Result you see: a new named preset in Rough Cut.
- [ ] Unit: the prereg file is locked before the held-out days are read (`ruler_audit lock`).
- [ ] Live: a Rough Cut with the new preset and one with the current default, on held-out days, each scored against your final. Pass: edits per minute lower by at least the round's minimum detectable effect, and Keep F1 not lower. Fail otherwise, and the preset is not shipped.
- [ ] Perf: Rough Cut time with the new preset. Fail above 1.1 times the default.

## What this plan cut, and what each cut costs

| Cut | Why | Cost |
|---|---|---|
| Snapshot, clip and diff tables | The store holds each save; the reader parses on demand | A query across all clips of all projects needs a read pass: 1.3 to 2.7 s per HKS save (median of 3 runs on 3 finals) |
| `eval_run kind='cutdeck'` | `outcome` is the record | None found |
| `edit_decision` table and embeddings | The correction registry is that table | No search by meaning, only by tag and op |
| Per-episode debrief questions | You would answer them by hand every episode | Edits you never comment on carry no "why". The ops still record them |
| A content clip matcher | It failed the one real build-to-final pair, and source-interval ops need no identity | The diff cannot say "you trimmed the same clip" apart from "you deleted it and laid the same source again" |
| Cover ops, and reframed, sfx_added and restored ops | Cover ops matched 0 of 11 rows; the outcome cannot see effects; restored needs a save chain | Cover edits stay a count in edits per minute, with no list of what changed |
| Diarization, shot index and beat index | No phase reads them | A profile cannot depend on speaker or shot yet |
| Template bin compiler and recipes | Already built; the planner change waits for PR 5 | None in this plan |
| Corrections citing ops (the old PR 4) | 45 of 46 spoken corrections on the paired days carry no timecode or span, so a link cannot be checked | The "why" stays in the correction text, not tied to an op. Revisit once you have read PR 3's op lists and want a link |
| Planner reading profile and memory (old Phase 4) | 4 paired days cannot show it helps | Learning stays descriptive until 6 paired days exist |

## Questions

Answered from data:

- **Do 3 to 5 past projects have a final and raw media?** HKS has 4 days with (build, final) pairs. 1RaceClub has 13 days with all raw footage, and 35 folders hold an untouched Rough Cut build, but none has a named final. See probe (b).
- **Where do the new tables live?** In `transcriber.db`. The `outcome` table already lives there and joins `media` and `token`. A second database would split the outcome from its joins.

Left for you, each with my pick:

1. **How many debrief questions per episode will you answer?** Options: 0 (corrections you speak, as now), up to 3 picked from the largest unexplained ops, or up to 10. My pick is 0, with the top 3 unexplained ops shown in the handover so you can speak to them if you want.
2. **Split profiles per project type?** Options: one profile per type, or a shared base with per-type overrides. My pick is per type with no shared layer, because only HKS has pairs and the presets measured on 1RaceClub do not separate on HKS (`.owner/memory/rough-cut-presets.md`). Revisit when a second type has 6 paired days.
3. **Promote M-3** ("never edit the user's working project in place") to a rule? It is held at `projects/PRINCIPLES.md:63`. My pick is to promote it. The build commands already work on copies.
4. **Promote "test a check on the user's finished cut"** (`PRINCIPLES.md:77`)? My pick is to promote it together with the seeded-fault rule from probe (d), since one without the other passes a rule that never fires.
5. **Which sequence is your final outside HKS?** Without a rule, no 1RaceClub, CFD or Puttalk build can be scored. Options: a sequence name you already use (like HKS's `1 YOUTUBE D1`), a Premiere label colour you set when done, or the sequence in the newest save with the most source overlap with the build. My pick is a name rule per project, written in that project's README, because it costs you nothing if you already name your finals.
6. **Is the 20261126 body right?** Its stored body runs to 1580.64 s because of one sound-effect clip 443 s after the end logo. Options: keep it, or end the body at the end logo (edits per minute would read about 32 instead of 23.917). My pick is the end logo, but it is your cut.

## Interrogate findings

Two adversaries (Fable, and Opus as the parent model) tried to break this plan with runs. Their
repros are in `output/scratch/external-brain-plan/interrogate/a1/` and `a2/`. I reran each finding
below and it reproduced. Every one is fixed in the plan above, except the last, which is left for you.

| # | Finding | Found by | Fix |
|---|---|---|---|
| 1 | The 20261126 row does replay from the store: the mismatch came from my mirror counting every `.mp4` as footage, not from missing state | a1 | Change rows 9 and probe (c) rewritten; PR 1 reads footage names from the save |
| 2 | Open round 02 freezes `cutdeck/edit_distance.py`, so the PR 3 that edited it could not merge. The stated reason for keeping `DRAFTS` (a round-02 lock) was false | a1, a2 | PR 3 is a new module; `DRAFTS` are deleted in PR 2 (only closed round 01 hashed them) |
| 3 | `save_diff.py` has live callers (`tools/premiere/snapshot.py`, `prove_native.py`, via `cdv.py`) | a1, a2 | Kept; PR 3 no longer deletes it |
| 4 | Ops reproduce dialogue edges on 5 of 11 rows and miss by up to 3.8%, not 2%; covers match 0 of 11; 24 edges sit where no kept time changes | a1 | Cover ops cut; PR 3 is dialogue only, with a `boundary` shape and an 11 of 11 pass line |
| 5 | Stored rows use scorer `d5dfecda`, today's code hashes `b0629453`, and `hks_score.py` is not in `SCORER` | a1 | PR 1 adds it and compares the rescored rows with the old ones |
| 6 | PR 4's line was met by construction: 34 of the 80 corrections were written by an agent from a diff. A later check found 45 of the 46 spoken ones carry no timecode or span, so no retro-link can be scored | a1, a2, then me | PR 4 moved out of this approval ("What this plan cut") |
| 7 | No final picker exists outside HKS, so PR 2's "every project" could not score anything there | a2 | PR 2 scores HKS and lists other builds; question 5 asks you for the rule |
| 8 | The HKS handover already keeps each build (`hks_enforce.py`, `CutDeck/Drafts`) | a2 | PR 2 reads those records; the new `build` table is gone |
| 9 | The Rough Cut copies are untouched in 3 of 4 days checked, so the build was not lost | a2 | Probe (b) and change row 8 rewritten |
| 10 | `eval_run` does have a `kind` column meant for CutDeck | a2 | Change row 2 evidence corrected |
| 11 | Keep precision ignores build keeps outside the final's span (0.474 against 0.446 on 20261124 agent v4) | a2 | Definition now says so |
| 12 | The 20261126 stored body ends 443 s after the end logo because of one sound-effect clip | a1 | Left for you: question 6 |

The adversaries reviewed the plan before PR 2 was rewritten to read existing records and PR 4 was
moved out. Those two rewrites, and PR 3's `boundary` shape, have not been attacked. The PR 3
residue (2 to 20 edges per row on 6 rows) is unexplained until PR 3 traces it.

Dropped: none. Both adversaries noted they did not rerun the 35.65 s perf baseline. Its three
in-process timings are in the decision log.
