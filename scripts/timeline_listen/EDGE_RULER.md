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
