# Cut-edge ruler: the planner's piece edges against the user's own hand cuts

Reference rank 1: cuts the user made by hand. A cut counts only when its project has no CutDeck
rough cut (so no edge can be the Rough Cut's) and its edges are on a speech source.

## Round 1 (ruler round, 2026-11-29): pass line, written before any run

Hypothesis: the edge ruler can grow from 2 independent cuts (150 edges) to a set big enough to
separate two planner settings on a held-out half, using the user's hand cuts from before CutDeck.

- Set: every cut in `E:/Me/2.Tasks` whose project has no CutDeck rough cut and whose audio-track-1
  source is speech. Sources are transcribed into a worktree copy of the store, never the shared one.
- Split: by source file (one source never in both halves), fixed by sorted source name before scoring.
- Pass line: at least 500 scored edges in at least 6 cuts, at least 3 sources in each half; and the
  known contrast (pad 60 ms against pad 120 ms, share of edges within one 30 fps frame) resolves on
  the held-out half: the 95% bootstrap interval over sources excludes 0, same sign as on the two
  original cuts (pad 60 better).
- Wrong if: fewer edges than that, or the contrast's interval contains 0 or flips sign on held-out.
  Then the ruler cannot tell these settings apart, and that is the result.

### Result (2026-11-29): pass

`python scripts/timeline_listen/edge_ruler.py run --pads 60,120`, then `compare 120/0 60/0 --split heldout`.
The 8 new sources were transcribed into a worktree copy of the store (jobs 125-132; 20260808's three
iPhone files are VFR). Each edge is planned from its own edge word, as `keep_ranges` does, because a
piece the user kept may hold a pause of more than a second, which `plan_pieces` refuses as one stretch.

| half | days (files) | edges | pad 60: within 1 frame / 100 ms / off >200 ms | pad 120 |
|---|---|---|---|---|
| tune | 4 (6) | 444 | 52.0% / 85.1% / 43 | 26.4% / 70.7% / 43 |
| heldout | 3 (4) | 420 | 42.6% / 83.1% / 42 | 13.8% / 57.6% / 43 |

Contrast pad 120 → 60, within one frame, bootstrap over days: heldout +29.0 pts [+12.5, +38.5]
(122 better, 4 worse; 407 paired edges), tune +24.9 [+10.3, +42.5]. The two original cuts score as
before (16/46, 31/104). Caveats: 3 heldout days make a coarse bootstrap; the 0712 and 0713 sources
were both recorded on 2026-07-12 and sit in different halves.

Where pad 60 misses on tune: In edges are planned a median 33 ms early (66 of 222 more than a frame
early, 22 late); Out edges are centred (median 0; 37 early, 45 late). 43 edges are off by more than
200 ms, mostly cuts inside a word.

## Round 2 (system round, 2026-11-29): pass line, written before any run

Hypothesis: the user starts a piece closer to its first word than they end it after its last, so
a shorter pause before the In (the Out keeps 60 ms) puts more In edges within a frame of theirs.

- Change: `plan_pieces` takes the pause before the In apart from the pause after the Out. The In
  value is picked on tune only from {0, 20, 30, 40, 50} ms; heldout is scored once, with that value.
- Ruler: this edge ruler, reference rank 1 (the user's hand cuts), heldout half.
- Pass line: on heldout, the within-one-frame share of all edges rises, with a 95% bootstrap
  interval over days above 0; Out edges are unchanged; and the share of planned In edges that land
  in sound (level over the quiet threshold) rises by no more than 2 points.
- Wrong if: the heldout interval contains 0, or In edges move into sound by more than 2 points.

### Result (2026-11-29): pass on the ruler; proved live in Premiere

`edge_ruler.py run --pads 60:60,0:60,20:60,30:60,40:60,50:60 --out output/edge_ruler/r2.json`.

| In pad (Out 60) | tune: all edges within 1 frame | tune In hits / 222 | In planned in sound |
|---|---|---|---|
| 60 (before) | 52.0% | 121 | 30 |
| 0 | 58.6% | 150 | 30 |
| 20 | 58.8% | 151 | 30 |
| **30 (picked)** | **59.0%** | **152** | 30 |
| 40 | 57.7% | 146 | 30 |
| 50 | 56.8% | 142 | 30 |

Heldout, scored once with 30: all edges 179 → 246 of 420 (42.6% → 58.6%); paired change +16.0 pts
[+10.6, +20.0] over days, 65 better, 0 worse. In 81 → 148 of 210, Out 98 → 98 (unchanged), planned In
edges in sound 42 → 42 (this guard cannot move: the planner's own quiet-frame step reads the same
level, so it is no evidence about clipped onsets; the evidence is the match to the user's edges).
Per day (all edges, pad 60 → In 30): 0627 74 → 80%, 0712 60 → 73%, 0808 38 → 37% (iPhone VFR), 1117
35 → 48% (tune); 0706 39 → 58%, 0713 56 → 72%, 1116 30 → 40% (heldout). The gain holds on the
low-scoring days, not only on the three high ones (0627, 0712, 0713), whose folders hold no XML/EDL
and whose names look hand-made; that those three were cut by hand is still an assumption. `PAD_IN_MS = 30` is now the default; `pad_in_ms` is a new argument of
`plan_pieces`, `keep_words` and their helper commands, and `pad_ms` is now the pause after the Out only.
Live Premiere proof (2026-11-29, verify-cutdeck run `20261129-093046-pad-in-30`, helper from this
branch, on a copy of the 20260713 project): `plan_pieces` on 6 of the user's pieces gave the same In as
the offline ruler on all 12 edges (pad_in_ms 30 and 60); 4 of 6 Ins within a frame of the user's at 30,
2 of 6 at 60; `build_sequence` of the 30 ms plan read back with In/Out ticks equal (0 mismatches).

## Round 3 (system round, 2026-11-29): pass line, written before any run

Hypothesis: the pause after the Out (60 ms, set on two cuts) is not the best value on ten.
- Change: `PAD_MS`, picked on tune only from {40, 50, 80, 100} against 60, In fixed at 30.
- Pass line: same as round 2, for Out edges: heldout within-one-frame share of all edges rises with
  a 95% interval over days above 0; In edges unchanged; planned Out edges in sound rise by no more
  than 2 points. If no value beats 60 on tune by at least 2 points, heldout is not scored and the
  round ends "no change".

### Result (2026-11-29): no change

Tune, In 30: Out 60 → 59.0% of all edges (Out hits 110/222); 40 → 59.9% (114); 50 → 59.0% (110);
80 → 56.5% (99); 100 → 54.5% (90). Best gain +0.9 pts, under the 2-point bar: heldout not scored,
`PAD_MS` stays 60.

## Round 4 (ruler round, 2026-12-01; loop round 1): pass line, written before any run

Why: the Out edge is the largest timing gap on this ruler (In 69-70% within a frame, Out 47-50%) and
on the timing judge (ends 66% against a marker ceiling of 87-91%). At 7 days the day-clustered MDE of a
paired contrast is about 6 to 14 points, and the Out-pad question's heldout was read on 2026-11-30 (a
round-0 survey scored 30:40 and 30:100 there), so it is spent. HKS finals on G: are hand cuts with
transcripts in the store.

Hypothesis: the ruler grows with the HKS days that hold no CutDeck build, and on those days it sees
the known In-pad effect (round 2) with the same sign.

- Set: add every HKS day folder on `G:/Me/Works` with no `CutDeck` folder and no agent-named sequence:
  1001, 1002, 1003, 1012, 1020, 1109, 1112, 1117, 1118, 1120 (1110 and 1123-1126 are agent builds).
  Each entry is (final project, the speech source on audio track 1). `source` is `hks-<day>`.
- Split, fixed before any score: heldout `hks-20261002`, `hks-20261012`, `hks-20261109`,
  `hks-20261118`; tune the other six. The 7 existing days keep their halves.
- Store: a copy of the `rsi-loop` worktree store (jobs 1-132: the 8 sources of round 1 and the HKS
  jobs). Words as stored; nothing is re-transcribed.
- Pass line: (a) at least 2,000 new scored edges on at least 8 HKS days, at least 3 in each half;
  (b) on the HKS heldout days the contrast In 60 → In 30 (Out 60) gives a 95% interval over days
  above 0. The run also reports, on tune, the day-clustered MDE of a paired Out-edge contrast,
  and on both halves In and Out hit shares.
- Wrong if: fewer edges, or the HKS heldout interval contains 0 or flips sign. Then HKS cuts follow
  another rule than the 1RaceClub cuts, they stay out of the shared set, and that is the result.

### Round 4 revised before any score (2026-12-01): what an adversary broke, and the new pass line

An adversary pass over the prereg above (no HKS edge scored) proved seven faults. The plan changes so:

- Ruler fixes, applied to every entry (the 7 existing days are rerun and reported before and after):
  a piece edge where the neighbouring clip continues the same source at the same time (a razor cut
  that removed nothing) is not an edge; a clip spanning the whole source file is not a piece; edges
  are counted once per (source, side, time). The hit window is one frame at the source's own frame
  rate (40 ms at 25 fps, 34 ms at 30 fps), and pieces are planned on that frame grid.
- Words: the HKS sources are re-timed at the current pipeline version (1.0.3, CTC re-timing on) into
  the store copy before scoring. The existing days stay as stored (1.0.2) and that is stated.
- Halves: unchanged (heldout 1002, 1012, 1109, 1118). None of the ten HKS days is a clean heldout
  in general: 1002, 1109 and 1118 were read for HKS principles, 1012 is an `hks_gold` tuning day, and
  `levels.QUIET` was swept on 1109 and 1118. No edge rule or pad was ever read on any of them, so
  they are heldout for edge placement only, with `QUIET` held fixed and not under test.
- Pass line (a): at least 2,000 unique edges after the fixes, on at least 8 HKS days.
- Pass line (b), on rows whose source starts with `hks-` and whose split is heldout only:
  `compare 60/60/0 30/60/0` gives a positive change on every one of the 4 heldout days, and the pooled
  change is at least +5 points. Under no effect, all four days positive has probability 1/16, so the
  false-pass rate is under 6.25%; the day bootstrap is reported but does not decide (at 4 days it
  excludes 0 about 20% of the time under the null).
- Wrong if: (a) or (b) fails. A failed (b) with re-timed words means HKS edges follow another rule;
  they then stay a separate set.

### Result (2026-12-01): (a) pass, (b) fail. HKS stays a separate set

The 14 HKS sources were first re-decoded at 1.0.3 (CTC re-timing on) into the store copy (14 new jobs,
55 min). Then `edge_ruler.py run --pads 60:60,30:60 --db <store copy> --levels <levels>` ran once.

- (a) 3,188 unique HKS edges on 10 days (tune 2,171 on 6 days, heldout 1,017 on 4). Pass.
- (b) HKS heldout only, In 60 → In 30 (Out 60): -1.1 pts [-1.8, -0.4], 19 better and 30 worse.
  Per day: 1002 -1.0, 1012 -2.3, 1109 -1.5, 1118 0.0. No day is positive. Fail.
- HKS hit shares within one frame at In 30 / Out 60: In 61.3% tune, 65.5% heldout; Out 37.6% tune,
  46.5% heldout. The 7 earlier days at the same pads: 59.2% tune, 60.0% heldout, all edges.
- Where HKS edges miss, on tune (planned minus the user's, ms). In: median +40, so the planner
  starts a piece later than the user does. Out has two groups. 23% are planned more than 240 ms early;
  37% of HKS Outs fall inside a word, so the user ran on into the next word, which no pad reaches. 34%
  are planned 40 to 120 ms late, so the user ends sooner than the word's end plus 60 ms.

Verdict: the In pad that the 1RaceClub cuts chose does not carry over to HKS. In 30 is the default
in production, including for HKS builds, so HKS pieces start one to two frames after the user's.
The HKS days are kept in `edge_set.json` with source `hks-*`; a pooled hit share mixes two editing
rules and is not reported. The HKS heldout half has now been read for the In 60 / In 30 contrast only.

## Round 5 (system round, 2026-12-01; loop round 3): pass line, written before any run

Hypothesis: HKS pieces need their own pads. The user starts an HKS piece earlier than 30 ms before its
first word (In edges planned a median 40 ms late) and often ends it sooner than 60 ms after its last
word (34% of Outs planned 40-120 ms late).

- Options, a grid picked on HKS tune only: In in {30, 60, 90, 120} by Out in {0, 20, 40, 60} ms.
  The best by HKS tune within-one-frame share of all edges wins; ties go to the setting nearest 30:60.
- Ruler: this edge ruler, HKS rows only (source `hks-*`), heldout half scored once with the winner
  against production 30:60. Reference rank 1.
- Already seen on HKS heldout before writing this: In 60 vs In 30 (Out 60) is +1.1 pts there, with 3
  of 4 days positive (round 4).
- Pass line: every one of the 4 HKS heldout days improves, and the pooled gain is at least +3 points.
  The guard: the share of planned Outs that fall inside a word rises by no more than 2 points.
  Under no effect the per-day rule passes 1 time in 16. Day-clustered MDE from the tune day spread
  (SD of day deltas about 2.8 pts, 4 days): about 6 points, so a gain of 3 to 6 points passes only on
  the per-day rule.
- If no setting beats 30:60 on tune by at least 2 points, heldout is not scored and the round ends
  with no change.
- Wrong if: any heldout day gets worse, or the pooled gain is under +3 points.
- Ship path if it passes: HKS builds pass `pad_in_ms` and `pad_ms` to `plan_pieces` and `keep_words`,
  arguments proved live on 2026-11-29. The 1RaceClub default stays 30:60.

### Result (2026-12-01): fail, no change

Tune grid (HKS, within one frame, all edges): 30:60 49.4% (production); best 60:0 53.6% (+4.2), then
60:20 53.3%, 60:40 52.6%, 30:0 51.8%, 90:0 51.8%; In 120 is worst at every Out (43-45%).
Heldout, scored once, 30:60 → 60:0: 55.9% → 57.0%, +1.1 pts [-0.2, +2.9], 60 better and 49 worse.
Per day: 1002 0.0, 1012 -0.6, 1109 +0.8, 1118 +3.7. Fails both lines (one day worse, pooled under +3).
In edges 65.5% → 67.7%; Out edges 46.5% → 46.5%: Out 0 moved 208 of 510 planned Outs, 30 into a hit and 30 out of one, so the tune gain from Out 0 did not replicate.
Planned Outs inside a word 12.0% → 11.2% (guard held).

What it says: on HKS a longer In pad (60) helps by about 2 points on In edges in both halves, too
little to clear a 4-day heldout. The Out pad is not the Out problem: on heldout the one Out pad scored (0) gains as many hits as it loses, and the misses are the user running on past the planned word or cutting inside the next
one. Retry when: a fresh HKS day with a hand-cut final exists (each adds a heldout day), or the Out
rule changes shape (it would need to read the next word or the picture, not a pad).

### Rerunning with the HKS entries (2026-12-01)

The HKS halves are labelled `hks-tune` and `hks-heldout`; `run` prints one summary per label and
`compare --split hks-heldout` reads HKS only. The HKS words are the 1.0.3 jobs in the store copy
`output/loop-20261201/r1/build/store.db` (levels in `.../r1/build/levels`); pass both with `--db` and
`--levels`. Against the main `transcriber.db` the HKS sources resolve to their 1.0.1 jobs, which predate
CTC re-timing, and the numbers above would not reproduce.

## Caveat (2026-12-02): the ruler's words may take a path production no longer takes

The store words the ruler reads (`output/loop-20261201/r1/build/store.db`, and the older 1RaceClub
jobs) carry no `start_by` label, so `fit_to_sound` tightens every planned edge. A transcript made at
master writes `start_by` (`transcribe/pipeline/word_align.py`), and then CTC and snap edges are kept:
on job 88, planned In moved on 13 of 24 edges when only the labels differed
(`output/loop-20261202/r2/adv/p8_plan.py`). The starting line and the In-pad 30 result were measured
on the label-less path. Next ruler check: score the master pads on words re-timed at master, and
compare with the label-less line.
