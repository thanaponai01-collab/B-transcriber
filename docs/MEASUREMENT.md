# Measuring improvement before speeding it up

This page defines the one outcome that says whether an agent build got better. It also defines how
every existing gate earns its place as a stand-in for that outcome. The code is
`cutdeck/edit_distance.py` (the outcome) and `tools/ruler_audit.py` (the audit). Each round's pass
lines sit in `projects/hks/gates/prereg/`, locked before the round's data is run.

## The primary outcome is your post-edit distance

The outcome is the number of edits you made to an agent build before your final save, per minute
of the final's body. Lower is better. `cutdeck.edit_distance.distance(build, final).per_min`
computes it from two saved `.prproj` files.

Each side is the body of one sequence, from the body start to the show end. The body holds the
footage audio pieces (keeps) and the footage pictures on V2 and up that play out of sync with every
keep (covers). Matching happens in source time, per media file. A ripple shifts every later
timeline time, but it moves no source edge, so one early insert does not count as 200 changes.

These count as edits:

- A dialogue edge (a keep's source in or out) that has no edge of the same media within one frame
  on the other side. A trim moves one edge, so it costs 2. A dropped or an added piece costs its
  2 edges.
- A cover edge, counted the same way.
- A move. This is a piece that the final keeps whole, at another place in the order.

Neighbours that continue the same source at the same sync are merged first. A razor cut that
changes nothing costs nothing.

What the outcome cannot see:

- Labels, markers, and the day set-up. These change no frame of the cut.
- Effects, Motion, text, and graphics.
- A cover that moves by one frame together with its source. One frame is the match tolerance.

### The outcome's own checks

| Check | Result | Evidence |
|---|---|---|
| Identical saves score 0 | pass | `tests/test_edit_distance.py` |
| Each injected trim adds exactly 2 edits (dose 0 to 25) | pass | `test_distance_rises_with_fault_dose` |
| A/A: your final against every save after your last edit | 0.0 on 3 days with edits then stable saves | 1RaceClub 20261106, 1107, 1108 (measured 2026-11-29) |
| Determinism on sequences nobody edited | 0.0 on 3 days | 1RaceClub 20261119, 1126, 1031. The compared sequence was CutDeck-generated, so this checks the scorer only |
| Saves taken while you were still editing | 6.7 to 153 edits per minute | 1107, 1108, 1111, the saves before the last edit |
| A/A on HKS days (round 1 Q1) | pass: 0.0 on all 83 saves with the final's cut, 14 days | `tools/outcome_aa.py` 2026-11-30, `projects/hks/gates/evidence/round-01-q1-aa.json`. "Same cut" is `hks_gate_store.cut_hash`, not the outcome. 1003 not measured (no other save holds its final). 15 of 193 saves with another cut also read 0.0: label or enable changes, which the outcome does not see |
| Build-to-build A/A (the same day built twice) | pending | no day has two builds from the same code |

The A/A result means that the choice of "final save" adds no noise once you stop editing. The
remaining noise of the outcome is the variation between days and between builds of the same day.
That noise sets the outcome's minimum detectable effect, and it needs the HKS pairs (on F:\Me\Works on this machine).

### The outcome on the agent's HKS drafts

`tools/harvest.py --root F:\Me\Works` snapshots every day's saves (project and Auto-Save; HKS included) to
`output/harvest/` by content hash, then scores each listed build against that day's final into the
`outcome` table (`--list` prints it). A rerun with no new saves adds nothing. First run, 2026-11-30:

| Day | Builds | Edits per final body minute |
|---|---|---|
| 20261123 | YT draft, v2 to v5 | 26.8, 22.9, 24.2, 24.5, 24.3 |
| 20261124 | agent v1 to v4 | 24.8, 22.7, 29.9, 32.2 |
| 20261125 | agent v1 (an Auto-Save about 20 min into your edit, so it reads low) | 13.2 |
| 20261126 | agent v1 | 23.9 |

These match `ruler_audit outcomes`. The other 11 HKS days have a final and no listed agent build.

## A gate stays only if it predicts the outcome and kills faults

Every gate is a surrogate endpoint. A surrogate is a cheap number that stands in for the outcome.
A gate stays a validated surrogate only when both of these hold:

1. **It kills its fault on your finished cuts.** `ruler_audit challenge` puts each fault into a
   copy of each of your finals, at the dose the agent's own drafts showed. Every gate and the
   outcome then run on every mutant. A kill means that the gate passed your real final and fails
   the mutant.
2. **It predicts the outcome on real drafts.** `ruler_audit outcomes` scores every handed-over
   draft against that day's final. `ruler_audit table --outcomes` correlates each gate's value
   with the outcome, with a 95% interval that resamples whole source days.

A process gate checks how the work is set up, not the cut. `draft_labels` and `day_setup` are
process gates. The outcome cannot see them by construction, so they are judged on the kill test
alone and listed apart.

### Fault doses come from the drafts, not from the gate lines

| Fault | Dose | Where the dose comes from |
|---|---|---|
| `uncovered_cuts@0.371`, `@0.696`, `@0.705` | same-frame share raised to each value | the 3 drafts you flagged: 1123 v4, 1124 v2, 1125 v1 |
| `near_miss_early`, `near_miss_late` | 20% of sound cuts | 1123 v4, the one flagged draft |
| `source_repeats` | 4 overlaps | 1125 v1 at 19:34 |
| `unlabelled` | every body piece | 1123 v1 and v2 |
| `dropped_context` | 16% of body seconds, rippled | 1125, where you put back 189 s of about 1200 s |
| `cut_off_ends` | 10% of piece ends, 0.3 s early | a guess. 1125 ended pieces mid-thought, and no count was recorded |
| `body_from_half_show` | body start at half the show | the agent slip that `body_range` guards |

`tools/hks_gates_mutate.py` sized each fault to just cross its own gate's line (`need()`), so a
kill there was certain whenever the fault was reachable. Its kill rates are not evidence that a
gate works. `ruler_audit` keeps its fault code and replaces the sizing. Each fault also records
whether it reached its dose on a given final. A final where it did not is left out of that
fault's kill share.

Draft doses do not remove all of the arithmetic. Every own-fault dose except one sits past its
gate's line, so those kills are certain wherever the fault can be made. The exception is 1123 v4
at 0.371, under the 0.46 line. `same_frame_share` cannot kill that fault on any final, which
matches the backtest's one miss. The open parts are reachability on the heldout finals and the
cells off the diagonal. In the one local run, no gate killed `dropped_context` or
`cut_off_ends`, and the outcome saw both. That run used a draft file, so it is one data point
and not a result.

## Circular evidence in the current gates

A ruler is circular when the thing that it scores against was made from the thing that it judges.

- **Lines set at the extreme of the tuning finals.** "Passes every user final" holds by
  construction on the 11 tuning days. Only the 3 heldout finals (1002, 1109, 1118) test it.
- **Fault sizes set from the gate's own line.** See the section on fault doses above.
- **A positive added after the first run.** K11 on 1124 v2 became a positive after the
  backtest's first run. Without it, `same_frame_share` has 1 true positive, 2 false positives, and
  1 false negative (`projects/hks/gates/backtest.md`).
- **Doses and drafts from the tuning days.** The doses come from 1123 to 1125 drafts, which share
  sources with three tuning finals. For that reason the kill pass line applies to the heldout
  finals.

None of these makes a gate wrong. Each makes the old evidence for the gate weaker than it reads.
They are fixed in the evidence, not by removing a gate.

## Two circular rulers were removed

- **`visible_cuts_in_speech`** was retired on 2026-11-29. It reads the same `lv.QUIET` envelope
  that the agent uses to choose its cut points (`timeline_transcript` `cuts_in_sound`,
  `hks_tighten`). A pause that the agent misjudged looks like a pause to the check too. It also
  does not separate drafts from finals. Your finals list 4 to 27 cuts each, and the drafts list 5
  to 27. Its rules stay. HKS-X38 is now a handover question, and seven other rules no longer point
  at the gate. `hks_cut_check` still prints the list for the agent to read. These nine rule files
  were edited directly and the pages rebuilt with `tools/hks_registry_build.py`, because this is
  a gate retirement, not a correction from you, so `tools/hks_correct.py` does not apply. The
  retirement is a decision you can reverse: set the gate back to `kept` in
  `projects/hks/gates/registry.json` and restore the eight `gate` fields.
- **The onset ruler in `transcribe/eval/timing.py`** was removed with its manifest. The ruler found
  onsets with the same RMS window, quiet level, and peak margin that `word_align`'s snap uses, so
  it scored the snap against itself. `VERIFY.md` already said so. Its tune and heldout clips also
  shared sources. `_run` stays, because the timing judge on `timing/judge` and `timing/cut-trust`
  imports it.

## Rulers outside HKS are unvalidated against the outcome

None of these rulers can be checked against the post-edit distance yet, because no build carries
both a transcript change and a final save. They keep running as they are. Survey of 2026-11-29:

| Ruler | Reference and who made it | Circular? | Split by source? | Noise reported |
|---|---|---|---|---|
| Eval harness gate (`cer_thai`, `wer_latin`, the boundary rates, `speech_coverage_miss`) | Premiere SRTs frozen with `make_gold from-srt`. The SRTs were edited from pipeline output (`TODO_LEDGER.md`, `tools/pseudo_label.py`). | Partly. The engine's text and cue times may seed the reference. Only the singapore clip records that you edited cue boundaries. | No. Every clip gates. | A bootstrap over clips, not over sources, so three clips from one interview count as three. |
| Timing judge (branch `timing/judge`) | 726 edges marked by six blind agents from spectrograms. | Partly. No shared code, but the marks are agent marks, and the snap was tuned on its tune side. | Yes, by group. The gillette clips are heldout here but were tune clips in the removed manifest. | Marker repeat noise and a paired clip bootstrap. |
| Edge error bars (`cutdeck/edge_bars.json`, branch `timing/cut-trust`) | The timing judge's marks. | Partly, as the judge. | As the judge. | No interval on coverage. |
| `unsafe_holds` (HKS warning) | Clip geometry and source words. | No. | No split. | None. Finals list 1 to 16, drafts 0 to 9, so it does not separate either. |
| `shorts_check` | Your stated Shorts rules. The safe-zone x and top are still the agent's. | No. | Yes, alternating episodes. | None. |
| `hks_score`, `hks_versions --check` | Your keeps (`hks_gold`). | Partly. Proposals were tuned on the 8 days they are scored on. | Yes, by day. The holdout was read before step 0.6. | None. |

Two cheap fixes follow from the table:

- **Bootstrap by source, not by clip.** It widens the harness and judge intervals to their real
  width.
- **Say which gold SRTs you re-timed by hand.** Each one becomes a reference that the engine did
  not write.

## Ruler table: A/A noise and minimum detectable effect

The noise of a gate has three parts:

- **A rerun on the same save is 0.** The gates are deterministic. The `noop` row of every challenge
  run checks this.
- **The spread between days.** Your 14 finals are all acceptable cuts on 14 different days, so
  their standard deviation is how far a good cut moves the gate from one day to the next. This is
  between-day variance, not A/A.
- **A/A between builds.** This is the spread between two builds of the same day from the same code.
  It is pending, because no day has two such builds.

The minimum detectable effect (MDE) is the smallest difference in a gate's mean between two groups
of n source days that a two-sided test at alpha 0.05 with 80% power can see. It is 2.8 times the
between-day standard deviation, times the square root of 2/n. Drafts are averaged per day first,
because the drafts of one day are one cluster. "Days per group" is a planning estimate. It is the n
at which the drafts' mean gap reaches the MDE, with the standard deviation pooled over finals and
draft days.

Measured 2026-11-29 from `output/hks_gates/backtest.json` (14 finals on 14 days, 10 drafts on 3
days). Rerun with `python tools/ruler_audit.py table`.

| Gate | Between-day SD (finals) | MDE at 14 days per group | Draft mean minus final mean | Days per group to see it | Predicts the outcome |
|---|---|---|---|---|---|
| `same_frame_share` | 0.118 | 0.125 | 0.260 | 5 | pending |
| `near_miss_covers` | 0.016 | 0.017 | 0.001 | 6852 | pending |
| `source_repeats` | 0 | 0 | 0.667 | 7 | pending |
| `draft_labels` (process) | 0.015 | 0.016 | 0.128 | 8 | cannot, by construction |
| the outcome | pending | pending | pending | pending | is the outcome |

How to read the table:

- `same_frame_share` moves as a scale. The three draft days average 0.26 above the finals, so
  about 5 days per group would show a builder change of that size.
- `near_miss_covers` is a detector of a rare event, not a scale. One draft (1123 v4, 0.200) is far
  out, and the day means sit on the finals' mean. As a mean it would never show a change.
- `source_repeats` reads 0 on every final. Any repeat is a real signal. Its draft mean comes from
  one saved draft (1125 v1 at 19:34, 4 repeats).
- The one local run of `ruler_audit challenge` used `output/hks_rules/live/hks-1125-v1-verify.prproj`.
  Its "1 YOUTUBE final" reads a same-frame share of 0.705, the value of the 1125 v1 draft, so it is
  the agent's draft under another name. That run proves the code end to end. It is not a result.

## Splits are by source day

The unit is the source day, which is one episode's footage. The drafts of one day are one cluster.
No day sits on both sides of a split.

- **Fault test.** The tuning side is the 11 tuning finals. The heldout side is 1002, 1109, and
  1118, which no gate line and no dose used. The overnight study read them for principles HKS-11
  to HKS-13, so they are heldout for gates only.
- **Prediction test.** The tuning side is the four days with handed-over drafts (1123, 1124, 1125,
  and 1126). The heldout side is every HKS day after 2026-11-29 that has a draft in
  `CutDeck/Drafts` and a final save. `hks_handover` already copies each handed-over draft there,
  so the heldout set grows with no extra work from you.

Two limits apply to the tuning pairs:

- **1125 is a floor.** You edited `1 YOUTUBE agent v1` in place, and the earliest save left is
  from 19:46, about 20 minutes into your edit.
- **The 1123 and 1124 drafts are read from 0 s.** The backtest gives them no body start. If a
  draft carries a hook, the hook's edges count as edits.

## Each round's pass line is fixed before its data is run

1. Write `projects/hks/gates/prereg/round-NN.json`. It holds the questions, the pass lines, the
   split, and what was seen before writing.
2. Run `python tools/ruler_audit.py lock projects/hks/gates/prereg/round-NN.json`. The command
   stores a hash of every file listed in the round's `frozen_code`. Round 1 freezes the outcome,
   the audit, the fault code, the gate code, the backtest's draft list, and the gate lines in
   `registry.json`. It then writes `round-NN.lock`, the hash of the round file.
3. Commit the round file and its lock in a commit of their own.
4. Run the data. Commit the results as `round-NN.results.json` in a later commit.

`tests/test_prereg.py` fails when a locked round file changes. It also fails when a frozen file
changes while the round has no results file. After the results land, the code may move on, and
the next round freezes the new code. A lock that is not committed proves no order, so step 3
comes before any run.

Round 1 asks five questions (`round-01.json`). The two that decide a gate's fate are these:

- **Q3, kills.** The gate kills its own fault at every flagged draft's dose on 90% or more of the
  heldout finals where the fault reaches its dose, and it passes every real heldout final.
  `same_frame_share` is expected to fail Q3, because the 0.371 dose sits under its line.
- **Q4, prediction.** Spearman rho of 0.3 or more, with the interval's lower end above 0. The gate
  fails Q4 when the interval's upper end is below 0.3. With fewer than 6 source days with pairs,
  Q4 is inconclusive by rule. Round 1 has 4 such days, so no gate can pass or fail Q4 yet.

Only a gate that passes Q3 and Q4 is kept as a validated surrogate. A gate is removed when it
fails a real heldout final or fails Q4. Any other gate is "not validated". It keeps running with
its current kind until you decide what a control that is not validated may do.

**Round 1 result (2026-12-01, `projects/hks/gates/prereg/round-01.results.json`).** Every gate
passes the 3 real heldout finals. On Q3, `same_frame_share` kills 6 of 9 heldout pairs and fails,
as expected: the 0.371 dose sits under its line. `source_repeats`, `draft_labels` and `body_range`
kill 3 of 3. `near_miss_covers` is unmeasured, because no final has enough covers to shift 20% of
its sound cuts. No gate kills `dropped_context` on any of 15 finals, and the outcome sees it on all
15. Q4 is inconclusive by rule, with 3 paired days. No gate is validated or removed; `draft_labels`
passes as a process gate.

## Where your labelling time shrinks an MDE the most

The MDE falls with the square root of the number of source days. Today the binding limit is the
number of days with a draft and a final: 4 HKS days, against the 6 that round 1 needs. Ranked by
how far each item moves an MDE per minute of your time:

1. **Give the gates their sources.** The outcome needs only the saves, and those are on
   F:\Me\Works on this machine; its numbers are in (above). The gates also read every source's
   transcript and levels. The projects link their media on G:, and this machine's database holds
   no HKS transcript (wrong: checked 2026-12-01, it holds all 17 HKS days). `load_sources` skips a missing file, so `ruler_audit challenge --root
   F:\Me\Works` run here measures every gate on no sources: zero kills, a false Q3 fail. The
   challenge, `backtest.json` and `table --outcomes` need G: resolving and the HKS transcripts.
2. **Name your final for each agent build on the 1RaceClub days.** The 1121, 1122, 1124, and 1126
   projects hold `(Claude)` builds next to your own sequences, but nothing records which sequence
   you cut from which build. One answer per build adds source days to the prediction test. This is
   the cheapest item that adds days.
3. **Keep editing HKS episodes as you do now.** Each one adds a heldout day at no labelling cost.
4. **Say which gold SRTs you re-timed by hand.** One line per clip. This answer removes the
   transcript gate's partial circularity. It does not move the outcome's MDE.
5. **The Praat marks (0 of 26).** These remove the timing judge's dependence on agent marks. They
   do not move the outcome's MDE either, so they wait until the outcome is measured.

No new hand labelling is worth asking for until item 1 runs. That run shows whether the MDE is
bound by the number of days, by the between-build spread, or by the reference.
