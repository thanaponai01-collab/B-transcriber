# Pause ruler: Rough Cut's silence plan against the user's own hand cuts

`pause_ruler.py` scores a Rough Cut preset by how many pause edits the user would still make after
it. The reference is cuts the user made by hand in projects with no CutDeck rough cut (the
sources of `edge_set.json`), so no reference cut can be the Rough Cut's own.

## What it measures

For each source, `pause_set.json` pins one sequence the user finished (picked by hand, not by a
rule). The user's pieces of that source on audio track 1, in timeline order, give the user's keep
mask in source time. Rough Cut's plan for the same span, run through the production path
(`cutdeck.rough_cut.analyze` on a one-clip sequence, speech protection on, transcripts read from the
store, never transcribed), gives the plan's keep mask.

Only time where the user's choice is about a pause is scored:

- inside each piece, from its first word to its last;
- the silence at a piece's edge, when the next piece on the timeline continues the same source
  forward and the source the user removed between them holds no word (a removed pause);
- removed pauses themselves.

Not scored: a removal with words in it (a content choice), a reordered or non-adjacent join, the
silence touching either, and pieces with no words.

In the scored time, a disagreement is a run longer than one frame of the source where the masks
differ: **over** (the plan cuts what the user kept: the user would re-open it) or **under** (the
user cut what the plan keeps: the user would tighten it). The outcome is disagreement runs per
minute of the user's kept, scored time: **pause edits per minute**. Lower is better; 0 means the
plan matches the user's pauses to within a frame.

The pause list comes from the user's own edges and the transcript, not from a silence detector,
so the ruler does not share a rule with what it scores (`.owner/memory/measure-before-faster.md`).

## Whose taste the set holds

| family | sources | what the pinned sequences are |
|---|---|---|
| `1raceclub` | 10 files, 7 days | vertical 9:16 cuts (`tt`, `Editing 3`, ...), 24-500 s kept per file; one 16:9 cut exists (0627) but the 9:16 one is pinned so the family is one format |
| `hks` | 14 files, 10 days | `1 YOUTUBE D1` (`D2` on 1003): the YouTube long form, heavily content-cut |

Neither is the long-form YouTube talk Rough Cut is mostly used on. Those finals were cut from a
CutDeck rough cut, so they are anchored on it and are left for a later round (the job's `cuts.json`
against the day's final). The two families never pool. HKS is described, not tuned on.

Halves are `edge_set.json`'s: split by recording day, a day never in both. 1raceclub: tune 0627,
0712, 0808, 1117; heldout 0706, 0713, 1116. HKS: tune 1001, 1003, 1020, 1112, 1117, 1120;
heldout 1002, 1012, 1109, 1118.

## Round 1 (ruler round, 2026-12-01): pass lines, written before any run

Hypothesis: the ruler counts pause disagreements exactly and can tell Rough Cut's two presets apart.

- **P1 identity.** Fed the user's own keep mask as the plan, every scored source scores 0 runs.
- **P2 planted.** Into the user's own mask, plant 10 extra cuts (in kept, wordless scored silence,
  3 frames each, apart) and 10 re-opens (scored removed pauses of 3 frames or more kept): every
  source with room for them scores exactly 10 over and 10 under.
- **P3 resolution.** `aggressive` against `standard`, pause edits per minute, paired, bootstrap over
  days, opened once on each family's heldout half: the 95% interval excludes 0 on at least one
  family.
- **Size.** At least 5 scored minutes and 50 scored pauses (user-cut or plan-cut) per half per family.

Wrong if: P1 or P2 miss by any run (the counting is broken), or P3's intervals all contain 0 (the
ruler cannot tell the presets apart at this set size, and that is the result).

Tuning a preset on this ruler: develop on tune, open heldout once per preregistered contrast, as
EDGE_RULER.md does.

### Amendment (2026-12-01, before heldout was scored; one tune source, 1117, had been)

- **HKS is out of round 1.** Its pinned finals (`1 YOUTUBE D1`) keep the raw broadcast on audio
  track 1 after the cut: on 1118 the cut plays at 0-1118 s of the timeline and the whole broadcast is
  parked from 2132 s in four pieces of 10-29 min. The longest chain is then the parked raw, and 12 of
  the 14 HKS sources scored 0 removed pauses, the other two 1 each. The ruler cannot yet tell the cut
  from the parked raw. Retry with a rule that drops pieces after the first long timeline gap on A1.
- **P2 with 5 plants, not 10.** The vertical 1raceclub cuts keep no pause over 190 ms and the shortest
  file has 3 removed pauses, so 10 plants fit nowhere. Room for a plant is a kept wordless stretch of
  5 frames (was 7).
- **Whole-file pieces are dropped**, as in `edge_ruler.pieces`: 0706 parks the whole 424 s file at the
  end of `Editing 3`, which hid every removed pause of that source.
- **Chains.** Pieces joined by removed pauses are scored as one chain, longest first, and a chain whose
  source span overlaps one already taken is left out: a stretch played twice (a hook, then the body)
  otherwise marks the body's removed pauses as kept.

### Result (2026-12-01): pass, on 1raceclub only

Stores: the main checkout's `transcriber.db` and `output/pause_ruler/store-rsi-loop.db`, a copy of the
`rsi-loop` worktree's store (the 8 sources transcribed for EDGE_RULER round 1, jobs 125-132); both are
the defaults when run from the main checkout. From a worktree, pass them:

```bash
python scripts/timeline_listen/pause_ruler.py self --plant 5   --db E:/Me/5.Claude/Transcriber_v2/transcriber.db   --db E:/Me/5.Claude/Transcriber_v2/output/pause_ruler/store-rsi-loop.db   --levels E:/Me/5.Claude/Transcriber_v2/output/timeline_transcripts/levels
python scripts/timeline_listen/pause_ruler.py run --family 1raceclub   # same --db / --levels
python scripts/timeline_listen/pause_ruler.py compare aggressive standard --family 1raceclub --split heldout
```

A plan whose speech protection did not come from the stored transcript stops the run (analyze would
otherwise transcribe the window into the store). Rerun from an empty plan cache after that check was
added: the same numbers.

- **P1**: 24 of 24 sources score 0 runs with the user's own cut as the plan.
- **P2**: 4 sources have room for 5 plants (0712, 0808 x3); each scores exactly 5 over, 5 under. The
  other 1raceclub sources and every HKS source have no room (see the amendment). No source missed.
- **Size**: 1raceclub tune 4 days, 6.6 scored min, 83 removed pauses; heldout 3 days, 5.9 min, 74.
- **P3**, pause edits per minute of kept, scored time, bootstrap over days:

| half | days | aggressive | standard | standard minus aggressive [95%] |
|---|---|---|---|---|
| tune | 4 | 19.7 | 24.5 | +4.8 [+1.3, +9.0] |
| heldout | 3 | 16.9 | 23.8 | +6.9 [+1.6, +11.8] |

`aggressive` is the better of the two for this taste, and both leave a lot. Over all 10 files
(9.7 kept min): aggressive makes 47 over runs (cuts the user kept, average 114 ms) and 131 under
(pauses the user cut that it kept, average 117 ms); standard 22 over (152 ms) and 212 under (140 ms).
So the user's vertical cuts are tighter than either preset: most of what is left is about a tenth of a
second of pause the user removed and Rough Cut keeps, either a pause under 250 ms (which it never cuts)
or its 40/60 ms pads around a pause it did cut. Split from the plans: for aggressive, 97 of the 131
under runs are pad left beside a pause it cut (average 96 ms), and 34 are pauses it never cut (average
175 ms); standard 158 and 54. So the next contrast is smaller pads, not a lower pause threshold (and
pads trade against the 47 over runs). With 3 heldout days the interval says the three days agree in
sign (6 of 7 days overall), not much more.
Caveats: 3 heldout days make a
coarse bootstrap; 0712 and 0713 were recorded the same day and sit in different halves (as in
EDGE_RULER.md).

## Round 2 (system round, 2026-12-02): smaller pads for vertical 1RaceClub, failed on tune

Prereg `prereg/pause-02.json` (written before any score); result `prereg/pause-02.results.json`.
Arms were full copies of `transcribe/config.aggressive_cut.yaml` with only the pads (and in one arm
`cut.min_silence_ms`) changed. Tune, pause edits per kept minute: aggressive 19.7, pads 20/30 19.9,
10/15 20.7, 0/0 21.9, 20/30 with a 150 ms threshold 22.5. Under runs fall 58 to 28 from aggressive to
0/0, but over runs rise 41 to 82: the user keeps about as much sound around words as they trim. No arm
cleared the 2.0 edits/min tune gate, so heldout stayed closed.

Ruler faults the round's adversaries proved (fix before the next preregistered contrast):

- With 3 heldout days the day bootstrap's interval is [worst day, best day]: write the pass line as
  a day-sign rule plus a minimum effect, not "the interval excludes 0".
- A padded cut scores two runs where no cut scores one; report disagreement time beside the count.
- `run` with no `--split` scores heldout; always pass `--split tune` while developing.
- Only `aggressive` is tested for no cut under 150 ms; a new preset needs the same check.
- The panel's Rough Cut button always sends `aggressive`, so a new preset reaches the user only
  through an agent (`pp.py rough_cut preset=...`).

## Round 3 (ruler round, 2026-12-02): HKS finals without the parked raw

Prereg `prereg/pause-hks-01.json` with amendment 1 (written after the adversary review, before any
preset was scored on HKS); result `prereg/pause-hks-01.results.json`. `cut_end` drops the HKS pieces
that start after the pinned sequence's first A1 gap of 30 s or more (the raw broadcast parked after
the cut). HKS only: two 1raceclub cuts hold a 30 s gap inside the cut.

- P0: the 20 1raceclub rows are unchanged. P1: 14 of 14 HKS sources score 0. P2: 10 sources score
  exactly 5 and 5 (four 1112 files have no room). Kept clips start at 0 s and span 16.7-19.7 min.
- Size (1.0.3 words, store copy of `output/loop-20261201/r1/build/store.db`): tune 108.9 scored min,
  266 removed pauses; heldout 72.5 min, 116. The 1.0.1 words in the main store give far fewer.
- Not validated: P1 cannot fail under any rule (it reads 0 with no rule and with the rule inverted), and removed pauses swing 53 to 116 per heldout half between the 1.0.1 and 1.0.3 words.
- P3 fails: standard minus aggressive per heldout day -1.77, +0.76, -0.06, -0.56 (tune 2 of 6 days
  positive). The ruler cannot tell the two presets apart on HKS.
- What it shows: on HKS both presets leave 6-10 pause edits per kept minute, 85-95% of them over runs
  (pauses the preset cuts that the user kept). The 1raceclub direction is reversed.

HKS runs need `--db` with the 1.0.3 store copy; without it every HKS source prints SKIPPED and exits 0.

