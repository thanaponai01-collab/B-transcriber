# Word ruler: CutDeck's word clean-up against the user's own hand clean-up

`word_ruler.py` scores `clean_speech` (and the `cut_words` planner under it) by the stumbles the
user still removes by hand after it, the cuts it makes that the user would undo, and the markers it
leaves. It is the fast stand-in. The judge of "better" is `cutdeck.edit_distance` from a cleaned
sequence handed to the user to the user's final save, on days that have both. Until such a day is
scored, every claim here is ruler-only.

This file is the loop's round log. Each round writes its hypothesis, change, pass line and "wrong
if" here and commits them before any run, then writes its result under them.

## What it measures

For each source file, `word_set.json` pins two sequences of one project: the **final** (the one the
user finished) and the **base** (the one the user started it from: a CutDeck rough cut, or none,
meaning cut from the raw file). Both are read with `prproj_reader`; nothing is re-transcribed.

- **Chains.** The final's pieces of the file on audio track 1, in timeline order. Pieces that play
  back to back and continue the file forward form a chain. Chains are taken longest first; one whose
  source span overlaps a chain already taken is left out (a hook played again in the body), as in
  PAUSE_RULER.md. Pieces that are the whole file are dropped. The scored region is each chain's
  source span.
- **The user's removals.** Each gap between two pieces of a chain is one removal. Its **own** part
  is the part the base still plays (the rough cut's own removals are subtracted). A gap that
  straddles a pause the rough cut removed is one removal.
- **The plan.** `speech_clean.find` and `speech_clean.plan` with the driver's defaults, on the base
  (on raw days, a one-clip timeline of the file over the chain spans plus 2 s), from the stored words
  and the level envelope, exactly as `clean_speech` runs them. Its frame cuts and markers are mapped
  back to source time through the base's clips.

### The stumble scope rule (fixed before any scoring)

A removal is a **stumble** when its own part is at most **4000 ms** long and holds at least
**100 ms** of sound. Sound is a 10 ms window over the quiet rule's line (`levels.QUIET`, the same
envelope `timeline_transcript` uses). Size, position (between two pieces of a chain) and the level
envelope only: no transcript text, no word count, no pattern the detector uses.

- A removal with less than 100 ms of sound is a **pause**: out of scope (that is PAUSE_RULER's).
- A removal over 4000 ms with sound is a **content** removal: counted and reported apart, never a miss.

Named reading (a question for the user): the brief says "size and position only". This rule also
uses the level envelope, to tell a removed pause from a removed stumble without reading words. It
counts the stumbles the engine dropped (no stored word), which a word rule could not see. Whether
the stored words hold a stumble at all is reported per stumble (`stumbles_with_words`), not used.

### Counts (per kept minute of scored time, per family, never pooled)

- **wrong**: a run where the plan cuts what the user kept, longer than one frame, with at least
  100 ms of sound in the kept part. Runs split only by a rough-cut join are one run. A plan cut that
  trims only kept pause is not counted.
- **misses**: a stumble whose sound the plan removes less than half of.
- **markers**: plan markers (`CHECK <kind>`) inside the scored region; each is a trip back to the
  user. `missed_but_marked` says how many misses a marker sits on.
- **joins heard** (guard, must not rise): plan cut edges inside the scored region with sound within
  20 ms in the source.
- **sum** = wrong + misses + markers. The 10x line is the round-2 default's sum on heldout, per
  family, divided by 10.

Ideal point: 0 wrong, 0 misses, 0 markers, 0 joins heard, one call, no trip back.

## Round 1 (ruler round, 2026-12-02): pass lines, written before any run

Hypothesis: the ruler counts wrong cuts and misses exactly, and can tell two clean-up settings apart.

- **P1 identity.** The user's own removals as the plan: every scored source scores 0 wrong, 0 misses.
- **P2 planted.** Into the identity plan, leave 3 stumbles uncut and add 3 cuts of 200 ms in kept,
  unbroken sound (one of them straddling a rough-cut join when the source has one with sound on both
  sides): every source with room scores exactly 3 wrong and 3 misses.
- **P3 resolution.** `fillers` (kinds = filler only) against `default` (all kinds), `sum` per kept
  minute, paired, bootstrap over recording days, opened once on each family's heldout half: the 95%
  interval excludes 0 on at least one family. Fillers-only differs from the default mainly in the
  markers and the repeat cuts, so "does not separate" is a possible result and would be reported as such.
- **Size line.** Per half per family: at least 3 recording days, 10 kept minutes and 30 stumbles. A
  family under it is described, not scored. If no family passes it on both halves, round 1 is
  **not scorable**: the loop stops and asks the user.

Wrong if: P1 or P2 miss by any count (the counting is broken), or P3's intervals all contain 0.

Heldout budget. Round 1's P3 opens heldout for the contrast fillers vs default. A later contrast
spends heldout once more; "spent" means a contrast's heldout score was read. The stop rule's
"unspent heldout days" counts days of the family on which the next contrast has not been read.

### Which finals qualify (filled in from the survey, before any scoring run)

A final qualifies when nothing but the user removed words between its base and the final: no
`clean_speech`, `cut_words`, `cut_restarts`, matched splice or agent clean copy. Provenance is
taken only from hard evidence (a project log or memory entry that names who cut what, or a hand cut
made before CutDeck existed). Sequence names ("v3", "clean") are not evidence; a day whose
provenance rests on them is a question for the user, not a qualifying day. The command log starts on
2026-12-01, so its silence proves nothing for earlier days.

Starting sequence per family: the base is the rough cut the user started from where one exists
(production runs `clean_speech` after the rough cut); on raw days a one-clip timeline, which has more
quiet frames than a rough cut and so flatters the plan's placement.

Frame grid: the base timeline uses the file's frame rate (prproj_reader gives no sequence rate);
checked on one rough-cut base before scoring.

### Amendment 1 (2026-12-02, after P1/P2 ran on the 10 hand-cut Shorts, before any plan was scored)

Code changes before the first P1/P2 run: a removal is one gap even across a rough-cut join (it was
split there), and P2's straddling plant. P1/P2 then passed on the 10 hand-cut Shorts sources (below).

**Provenance from code history, not names.** `cut_words` first landed on 2026-11-22 (9cb9f338),
`clean_speech` on 2026-11-25 (8716da16). A final saved before 2026-11-22 cannot hold a CutDeck word
cut, so it qualifies. Other agent tools of that time (the story-pipeline skill, the Phase 2 XML
export) are not ruled out by this: a question for the user. Every final saved on or after 2026-11-22
is left out unless a project log names who cut it.

**What is transcribed decides this round's set** (the store copies `output/word_ruler/store-*.db`;
this round transcribes nothing):

| family | sources | base | halves |
|---|---|---|---|
| `hks` | `pause_set.json`'s 14 files, 10 days (`1 YOUTUBE D1`, `D2` on 1003) | raw | `edge_set.json`'s |
| `1raceclub` | `pause_set.json`'s 10 Shorts sources, 7 days | raw | `edge_set.json`'s |
| `1raceclub` | 20261119 tiw `yt` (28.1 min kept), harvest copy | `… — CutDeck 601f9179` (the rough cut) | tune (no 1RaceClub long-form heldout day is transcribed) |

The 33 other qualifying 1RaceClub long-form finals (Feb to Nov, 8-74 min each, one source file
each) are not transcribed in either store. Transcribing them into the copy is the next step for this family.

**Parked raw.** Pieces of the final that start after the first stretch of 60 s or more with no
enabled clip on audio track 1 are dropped: HKS finals park the whole broadcast there
(PAUSE_RULER.md's amendment). Applies to every family.

The 20261119 tiw day was dropped before scoring: its footage is no longer on disk (`1. FOOTAGE`
holds only stills), so it has no level envelope. Its rough cut and final are still in the harvest
copy, if the file comes back.

### Result (2026-12-02): pass on HKS; 1RaceClub under the size line (described only). Ruler-only.

Stores: copies of the main store and `store-rsi-loop.db` in `output/word_ruler/` (the defaults).
Levels: the main checkout's `output/timeline_transcripts/levels` cache (read; no file was decoded
new).

```bash
python scripts/timeline_listen/word_ruler.py self --plant 3
python scripts/timeline_listen/word_ruler.py run --setting default --setting fillers
python scripts/timeline_listen/word_ruler.py compare fillers default --family hks --split heldout --count sum
```

- **P1**: 24 of 24 sources score 0 wrong, 0 misses with the user's own removals as the plan.
- **P2**: 19 sources have room; each scores exactly 3 wrong and 3 misses. 5 have no room (0706 11-39-11, 1117, HKS 1112 files 2, 4, 5).
  `tests/test_word_ruler.py` covers a plan cut across a rough-cut join (one wrong cut, not two); with
  the join merge removed, that test fails.
- **Mapping check** (not preregistered): on hks-20261012 each of the plan's 10 cuts, mapped back
  to source time, holds exactly the words the planner found ("อืม", "ถูกต้องครับ"...).
- **Size line**:

| family | half | days | kept min | stumbles (with a stored word) | content removals | size line |
|---|---|---|---|---|---|---|
| hks | tune | 6 | 97.1 | 310 (293) | 326 | pass |
| hks | heldout | 4 | 53.8 | 111 (104) | 144 | pass |
| 1raceclub | tune | 4 | 5.0 | 37 (21) | 40 | fail (kept min) |
| 1raceclub | heldout | 3 | 4.5 | 38 (37) | 48 | fail (kept min) |

- **P3**, fillers against default, per kept minute, bootstrap over days:

| family | half | count | fillers | default | default minus fillers [95%] |
|---|---|---|---|---|---|
| hks | heldout | sum | 2.05 | 3.70 | +1.66 [+0.98, +3.07] |
| hks | heldout | misses | 2.05 | 2.05 | 0 [0, 0] |
| hks | heldout | markers | 0 | 1.66 | +1.66 [+0.98, +3.07] |
| hks | tune | sum | 3.18 | 5.14 | +1.96 [+1.47, +2.57] |
| 1raceclub (described) | heldout | sum | 8.71 | 10.27 | +1.56 [+0.65, +4.44] |

P3 passes as written, but only through the markers: fillers-only makes none. On misses the two
settings are the same, because both miss almost everything. The ruler has not yet shown that it
separates two settings on misses. Round 2's oracles test that.

**The baseline, `clean_speech` defaults** (the round-2 table re-reads these numbers):

| family | half | wrong /min | misses /min | markers /min | sum /min | joins heard | stumbles found |
|---|---|---|---|---|---|---|---|
| hks | tune | 0.01 | 3.18 | 1.95 | 5.14 | 0 | 1 of 310 |
| hks | heldout | 0 | 2.05 | 1.66 | 3.70 | 0 | 1 of 111 |
| 1raceclub | tune | 0 | 7.25 | 2.01 | 9.26 | 0 | 1 of 37 |
| 1raceclub | heldout | 0.22 | 8.49 | 1.56 | 10.27 | 0 | 0 of 38 |

10x line: superseded by amendment 2 below.

What the numbers say:

- `clean_speech` almost never removes what the user removed. On hks-20261012 it found 127 things:
  it cut 10, marked 46 and skipped 71 fillers that had no quiet frame. Across HKS, its markers sit on
  6 of the 419 missed stumbles (`missed_but_marked`). The rest mark lines the user kept.
- Joins heard: 0, because the planner marks or skips anything with no quiet frame. The guard is weak: the
  user's own cut (P1's plan) scores 368 joins heard on HKS heldout, so "sound within 20 ms of an edge"
  is not what a listener hears. It only shows that the plan never cuts in sound.
- **The scope is wider than disfluency.** A read of 15 random HKS tune stumbles (1117) and 20
  1RaceClub ones (0808): real stumbles (a phrase said twice, "ตีหนึ่ง20นาที / ตีหนึ่ง20นาที", that
  `clean_speech` missed because both copies are in one cue; "นะครับ", "เมื่อกี้"), but also short side remarks,
  and removals whose printed words were empty (guess: breath, a laugh, a clipped word; the sample
  printed only words that start inside the removal, so a clipped word reads as empty). Stored words touch
  94% of HKS stumbles, 57% of 1RaceClub tune's. So "misses" overstates what clean-up should find, by
  an unmeasured share. The floor (the user's self-agreement on stumbles) is not measured yet.

Caveats: HKS is a TV broadcast cut by the user, not the 1RaceClub talk `clean_speech` was built
for. 1RaceClub's scorable long-form days are not transcribed yet (33 finals saved before 2026-11-22,
one source file each). Raw bases have more quiet frames than a rough cut, which flatters placement.

### Amendment 2 (2026-12-02, after heldout was read for P3; same contrast re-read, no new heldout spent)

Markers were counted anywhere in a chain's source span. On HKS that span is most of the broadcast,
and the user keeps 10-19 minutes of it: of 89 heldout markers, 18 touch time the user kept and 1
touches a stumble; the rest sit in content the user dropped anyway. From here, **a marker counts
when it touches time the user kept or a stumble's own part** (`markers`); the old count is
`markers_in_region`. Both are reported. This changes `sum` and so the 10x line.

| family | half | wrong /min | misses /min | markers /min (in region) | sum /min |
|---|---|---|---|---|---|
| hks | tune | 0.01 | 3.18 | 0.47 (1.95) | 3.67 |
| hks | heldout | 0 | 2.05 | 0.33 (1.66) | 2.38 |
| 1raceclub (described) | tune | 0 | 7.24 | 0.60 (2.01) | 7.85 |
| 1raceclub (described) | heldout | 0.22 | 8.49 | 0.22 (1.56) | 8.93 |

P3 under amendment 2, fillers against default, `sum`: HKS heldout +0.34 [+0.25, +0.42] (4 days), tune
+0.48 [+0.37, +0.58]: still a pass, still only through markers.

**10x line: HKS heldout 2.38 / 10 = 0.24 per kept minute** (round 2 re-reads the baseline).

Outcome days exist, unscored: the survey found agent-cleaned sequences followed by a user final on
1RaceClub 20261126 (Qatar), 20261124-4 and 20261122-3, and on HKS 1123-1126. Which final came
from which build is the user's to say (a question in the round report).

## Round 2 (baseline and oracles, 2026-12-02): written before any run

Question: is the gap between `clean_speech` and the user's hand clean-up in **finding** (which
words) or in **placement** (where and whether the cut lands)? Four plans on each source, all mapped
to source time and scored as in round 1 (amendment 2):

- **B, baseline**: `clean_speech` defaults (round 1's `default`).
- **O1, the user's removals through the real cut planner**: every stumble's words (base timeline
  words whose middle lies in the stumble's own part) cut with `word_cut.plan` (keep_ms 250, quiet
  frame search on), with no quiet-frame gate: a cut with no quiet frame is still cut. Stumbles with
  no such word cannot be stated as words and stay misses.
- **O2, perfect finding with today's placement**: the same findings through `speech_clean.plan`,
  so a cut with no quiet frame becomes a marker, as today.
- **O3, today's finding with perfect placement**: `speech_clean.find`'s findings whose action is
  cut (whatever `plan` later does with them) are cut exactly: a finding whose words touch a stumble
  cuts that stumble's own part; any other cuts its words' source span exactly. Findings marked by
  kind stay markers.

Read on **tune only** (heldout stays closed for the next contrast). Per family, per kept minute:
wrong, misses, markers, sum, and joins heard. Also reported: the share of stumbles that hold a base
timeline word (the most any word-based finder can reach).

Pass lines:
- **R1 determinism**: B on tune reproduces the round-1 amendment-2 table exactly.
- **R2 oracle sanity**: O1's misses equal the stumbles with no word (to within the stumbles whose
  words reach past the removal, counted and reported); O1 makes no more wrong cuts per minute than
  the user's 4 s scope allows (it cuts only words inside stumbles, so wrong cuts are keep_ms and
  frame rounding spilling into kept sound).

Next round takes the largest of: B minus O2 (finding), O2 minus O1 (the quiet-frame gate), B minus
O3 (placement), on `sum`. Wrong if R1 fails (the scorer or plans are not deterministic).

The 10x line stays round 1's amendment-2 baseline on HKS heldout: 0.24 per kept minute.

### Result (2026-12-02): R1 pass; R2 half (misses pass, wrong cuts far over). Tune only, ruler-only.

```bash
python scripts/timeline_listen/word_ruler.py run --split tune --setting default --setting oracle_planner \
  --setting oracle_find --setting oracle_place --out output/word_ruler/runs-r2.json
```

Fixed before the counted run: the plan cache key left out the setting name, so every oracle (no
arguments) read the default's cached plan. Round 1 was not affected (its two settings had different
arguments).

- **R1**: B on tune matches round 1's amendment-2 rows exactly (0 rows differ).
- **R2**: O1 misses 77 of 310 on HKS tune; 73 stumbles hold no base-timeline word, so 4 more are
  words that reach past the removal (pass). O1's wrong cuts are not small: 190 runs, every one beside
  a user removal, median 240 ms of kept sound (p90 520 ms). Cutting the user's stumbles at the stored
  word edges removes about a quarter second more than the user did. Either the user cuts inside what
  the store calls a word, or the word edges sit late or early by that much (not yet told apart).

Oracle table, tune, per kept minute:

| family | plan | wrong | misses | markers | sum | joins heard | stumbles missed (n) |
|---|---|---|---|---|---|---|---|
| hks | B (today) | 0.01 | 3.18 | 0.47 | 3.67 | 0 | 309 of 310 |
| hks | O1 user's removals, planner, no gate | 1.96 | 0.79 | 0 | 2.75 | 3.35 | 77 |
| hks | O2 perfect finding, today's placement | 0.04 | 2.84 | 2.09 | 4.97 | 0 | 276 |
| hks | O3 today's finding, perfect placement | 0.09 | 3.17 | 0.44 | 3.71 | 1.75 | 308 |
| 1raceclub (described) | B | 0 | 7.24 | 0.60 | 7.85 | 0 | 36 of 37 |
| 1raceclub (described) | O1 | 1.41 | 3.82 | 0 | 5.23 | 2.41 | 19 |
| 1raceclub (described) | O2 | 0.20 | 5.63 | 1.81 | 7.65 | 0 | 28 |
| 1raceclub (described) | O3 | 0.20 | 7.24 | 0.60 | 8.05 | 4.43 | 36 |

Gaps on `sum` (HKS tune): finding, B minus O2 = -1.30 (perfect finding alone makes it worse: the
gate turns the found stumbles into markers); the quiet-frame gate, O2 minus O1 = +2.22; placement of
today's findings, B minus O3 = -0.04 (today's findings almost never touch a user stumble, so placing
them better changes nothing).

What it says:

- **The binding limit is placement, not finding.** With every stumble found, today's gate still
  misses 276 of 310 (89%): the user's stumbles sit in speech with no quiet frame at a word edge.
  Without the gate (O1), misses fall to 77, but the cuts land on stored word edges, which costs
  1.96 wrong cuts and 3.35 joins in sound per minute. The guard (joins heard) rises, so O1 is not a
  usable plan; it bounds what finding is worth.
- **Finding is also near zero today** (O3: today's cut findings touch 2 of 310 stumbles), but it is
  worth nothing until placement can cut inside speech.
- **What the stored words hold**: 237 of 310 HKS tune stumbles (76%) and 17 of 37 1RaceClub
  tune ones (46%) hold a base-timeline word. The rest are beyond any word-based finder from this
  store (Thai CTC re-listening of those is a later round).

Next (round 3): the largest gap is the gate (+2.22). Hypothesis to preregister: with no quiet
frame, cut at the user-like edge, the lowest point of the level envelope within the word gap
(sub-frame where a route exists), instead of marking. Pass if O2 with that placement lowers `sum`
on tune without joins heard rising above B's. First, tell apart "the user cuts inside words" from
"the word edges are off": compare the user's stumble edges with the envelope's nearest dip and with
the stored word edges, on tune.

## Round 3 (where the user cuts a stumble, 2026-12-02): written before any run

Round 2 named the quiet-frame gate as the largest gap (O2 minus O1 = +2.22 sum/min, HKS tune) and
sketched a dip placement for round 4. That idea was already tried once: 325c6820 (2026-11-22)
moved a cut with no quiet frame up to 2 frames inward to the quietest frame, and dropped it after a
live run left part of a removed filler behind ("said 3 -> 1") and removed no cut in sound. Before
building it again, this round measures where the user's own stumble edges sit. It changes no
planner code. It is descriptive, tune only, and opens no heldout.

Population: every HKS tune stumble (round 1's scope rule), both edges: the start and the end of its
own part. 1RaceClub tune is reported alongside but decides nothing (under the size line). Edges
that fall on a rough-cut join or outside the level envelope are dropped and counted.

Per edge, in source ms, from the stored words of the base's transcript job and the 10 ms level
envelope (dB):

- **word offset**: the user edge minus the nearest stored word boundary (any word start or end),
  signed so that positive means toward the removed side (into the stumble). Also: the share of edges
  that sit more than one frame inside a stored word (a word that spans the edge by more than one
  frame on both sides).
- **dip offset**: the user edge minus the lowest envelope point within 100 ms of it, same sign;
  and the edge's level minus that lowest level, in dB.
- **control**: the same two counts for the same edges moved by a seeded uniform shift of 60 to 200
  ms either way (one draw per edge, seed 0). "At a dip" means more often than a cut placed nearby
  by chance.
- **matched join** (a level-only stand-in; no audio is decoded): per stumble, the level just
  before the start edge against the level just after the end edge (|dB difference|, 20 ms means),
  for the user's pair and for the 48 pairs with each edge moved by -3 to +3 frames (excluding 0,0).
  Reported: the user's pair's rank among the 49 (1 = best matched).
- **O1 spill split**: per stumble with words, O1's planner edge (round 2's oracle_planner, as
  stored) minus the user edge, split into (stored word edge minus user edge) and (planner edge minus
  stored word edge: keep_ms, frame rounding, quiet search).

Also added to the scorer, so round 4 can preregister on it (P1 identity must give 0): **residue**,
the stumble sound a plan leaves on stumbles it counts as found (ms in all, and the hits with more
than one frame of sound left). Round 2's rows must reproduce exactly apart from the new fields.

Decision rule (HKS tune, both edges pooled, then start and end apart):

- **D1, the user cuts at level dips**: the share of user edges within one frame of the 100 ms dip
  is at least 15 points over the control's share, and the median edge level over the dip is under
  the control's. Then round 4 may build a dip placement, in the direction the signed offsets show,
  and must preregister the residue count with its own pass line.
- **D2, the stored word edges are off**: the median |word offset| is over one frame and over a
  third of edges sit inside a stored word. Then word edge placement, not the gate, is part of the
  gap (CTC re-timing is a candidate for a later round).
- **D3, the user's joins are matched**: the median rank of the user's pair is at most 10 of 49
  (chance: 25). Then a matched-point join is a candidate (level-only; spectral match needs decoded
  audio, a later round).
- None of D1 to D3: the dip is not built. Round 4 takes the next gap in the oracle table.

Wrong if: the control and the user's edges give the same shares on every count (the counts cannot
tell placements apart), or P1 gives a residue above 0.

### Result (2026-12-02): D1 and D2 hold, D3 does not. Tune only, ruler-only, no heldout opened.

```bash
python scripts/timeline_listen/word_ruler.py self --plant 3        # P1 with residue
python scripts/timeline_listen/word_ruler.py run --split tune --setting default --setting oracle_planner \
  --setting oracle_find --setting oracle_place --out output/word_ruler/r3/runs-r3-repro.json
python scripts/timeline_listen/word_ruler.py edges --split tune    # -> output/word_ruler/edges-r3.json
```

- **Checks**: P1 passes on 24 of 24 sources with residue 0; P2 as in round 1. Round 2's 64 tune rows
  reproduce with 0 differing fields (the new code changed the plan cache key, so every plan was
  recomputed). No edges dropped.
- **Residue** (new; stumble sound left on hits, HKS tune): O1 leaves 12.1 s on 57 of its 233 hits,
  O2 0.72 s on 5 of 34, B and O3 none. Round 4 preregisters on it.

HKS tune, 620 edges of 310 stumbles (user edge / shifted control):

| count | both | start | end |
|---|---|---|---|
| within one frame of the 100 ms dip | **47.9% / 16.8%** | 41.0% / 13.9% | 54.8% / 19.7% |
| level over the dip, median dB | **4.4 / 9.8** | 4.8 / 8.9 | 4.1 / 11.2 |
| dip offset, median ms (+ = dip is outward) | -15 / -50 | -45 / -73 | +15 / -29 |
| abs offset to the nearest stored word boundary, median ms | 120 / 132 | 180 / 147 | 80 / 121 |
| signed word offset, median ms (+ = edge into the stumble) | +60 / +50 | +50 / +44 | +70 / +52 |
| more than a frame inside a stored word | 60.8% / 71.1% | 73.5% / 72.6% | 48.1% / 69.7% |

Matched join (level only): the user's pair ranks a median 17 of 49 (chance 25); 30.6% rank in
the top 10 (chance 20%).

O1 spill split (HKS tune, 236 stumbles with words; ms, + = O1 cut wider than the user): start
+120 = word edge +130, planner 0; end +40 = word edge +35, planner +10.

1RaceClub tune (described, 74 edges): at the dip 33.8% / 20.3%, level over the dip 3.9 / 6.9 dB,
join rank median 13, O1 spill at the start +33 (word edge +43).

Decision:
- **D1 holds**: user edges sit within one frame of the 100 ms dip 31 points more often than the
  control (needed 15), and 5.4 dB nearer its level. On both sides.
- **D2 holds as written** (|word offset| 120 ms, 61% inside a word), **but it does not separate**:
  the control sits inside a word 71% of the time and is 132 ms from a boundary. Stored word edges say
  almost nothing about where the user cuts. The spill split says the same from the other side: O1's
  extra 120 ms at a stumble's start is the stored word start (130 ms early), not keep_ms or frame
  rounding (0).
- **D3 fails**: a level-only matched join is weak (rank 17 of 49).

What it says: the user cuts at level dips, and the stored word edges are the wrong anchor. The
dips sit inward of the user's start edges (45 ms median, toward the removed side) and slightly
outward of its end edges (15 ms). That is not "always inward": 325c6820's dip searched only toward
the dropped words, at most 2 frames. Round 4 may build a dip placement anchored on the envelope,
not the word edge, with the residue count preregistered (the 2026-11-22 failure: a filler left
half heard). Wrong-if check: the control differs from the user on every dip count, so the counts
tell placements apart.

The guard: as written ("joins heard must not rise"), any cut in sound fails it, because B scores 0
by construction; the user's own cuts score 368 on HKS heldout. Proposed for round 4, not adopted
here: joins heard per minute not above the user's own (P1) rate on the same sources. The user's to decide.

## Round 4 (dip placement, 2026-12-02): written before any run

Hypothesis: round 3 found the user's stumble edges at level dips (48% within a frame, chance 17%)
and the stored word edges no better than chance. So a cut with no quiet frame should go to the
lowest level near its target instead of becoming a marker. With every stumble found (O2's findings),
that lowers `sum` without leaving the stumble half heard.

Change (code, off by default): `word_cut.plan(..., dip_ms=0)`. When an edge's pause has no quiet
frame, the edge moves to the frame boundary with the lowest level within `dip_ms` of its target,
either way (round 3: dips sit inward of the user's starts and outward of its ends). This differs
from 325c6820's dip, which searched only inward and only 2 frames. The edge's level is still
reported in `no_quiet`. `speech_clean.plan(..., dip_ms=0)`: with `dip_ms` above 0, a finding whose
edges have no quiet frame is cut on the dip, not marked or skipped. With 0, nothing changes (B must
reproduce round 2 exactly).

Settings: `oracle_find_dip<R>` (O2's findings, dip placement) and `default_dip<R>` (today's
findings, dip placement), R in {60, 100, 160} ms; `identity` (the user's removals as the plan, for
the guard's reference rate).

Development on tune: R is the value with the lowest HKS tune `sum` for `oracle_find_dip` among those
meeting the residue line. Pass lines for that R, HKS tune, paired bootstrap over days against
`oracle_find` (O2):

- **T1 sum**: lower, the 95% interval excludes 0.
- **T2 residue**: at most 20% of its hits leave more than one frame of stumble sound.
- **T3 wrong cuts**: per minute under O1's 1.96 (cutting at word edges with no gate).
- **Guard**, two readings, both reported. Strict (the brief: joins heard must not rise against
  B): expected to fail by construction, since B never cuts in sound. Relative (proposed, the user's
  to adopt): joins heard per minute at most the user's own (`identity`) rate on the same days.

If T1-T3 and the relative guard pass on tune, heldout HKS is opened once for this contrast
(`oracle_find_dip<R>` against `oracle_find`), with the same lines. `default_dip<R>` against B is
reported on tune only: today's findings touch 2 of 310 stumbles, so it can only add wrong cuts. It is
not a default candidate this round. Every result is oracle-conditional (perfect finding) and ruler-only.

Wrong if: B or O2 change on tune (the off switch is not off); T1 passes only through markers
turning into misses (misses must not rise); or T2 fails (the 2026-11-22 failure again).

### Tune result and the R chosen (2026-12-02, written before heldout is opened)

R = 160: the only value meeting T2 (45 of 230 hits, 19.6%; R 100: 21.2%, R 60: 22.7%), and the
lowest tune `sum`. It is the edge of the grid tried, and T2 passes by 0.4 points. B and O2 reproduce
round 3 exactly (0 differing fields); tests 30 pass. HKS tune, per kept minute,
`oracle_find_dip160` against `oracle_find`, bootstrap over 6 days:

- T1 sum 4.97 -> 1.99, -2.99 [-4.20, -1.55]: pass. Misses 2.84 -> 0.82 (fall, not rise).
- T2 19.6%: pass. T3 wrong 1.16 [+1.12 over O2, 0.52 to 1.69] under 1.96: pass.
- Guard: relative 2.65 joins heard per min against the user's own 9.86: pass. Strict (B: 0): fails, as expected.

Heldout HKS is opened now, once, for `oracle_find_dip160` against `oracle_find`, same lines.

### Heldout result (2026-12-02): FAIL on T2. Dip placement stays off. Oracle-conditional, ruler-only.

```bash
python scripts/timeline_listen/word_ruler.py run --split heldout --family hks --setting default --setting oracle_find \
  --setting oracle_find_dip160 --setting oracle_planner --setting identity --out output/word_ruler/r4/runs-r4-heldout.json
python scripts/timeline_listen/word_ruler.py compare oracle_find oracle_find_dip160 --family hks --split heldout \
  --runs output/word_ruler/r4/runs-r4-heldout.json --count sum
```

HKS heldout, 4 days, 53.8 kept min, per kept minute:

| plan | wrong | misses | markers | sum | joins heard | hits leaving > 1 frame |
|---|---|---|---|---|---|---|
| B (today) | 0 | 2.05 | 0.33 | 2.38 | 0 | 0 of 1 |
| O2 perfect finding, today's gate | 0.02 | 1.77 | 1.21 | 2.99 | 0 | 3 of 16 (18.8%) |
| **O2 + dip 160** | 0.69 | 0.60 | 0 | **1.28** | 1.47 | **17 of 79 (21.5%)** |
| O1 word edges, no gate | 1.13 | 0.58 | 0 | 1.71 | 1.92 | 20 of 80 (25.0%) |
| the user's own cut | 0 | 0 | 0 | 0 | 6.84 | 0 |

- T1 sum: -1.71 [-2.17, -1.05]: pass. Misses -1.17 [-1.58, -0.78]: fall.
- T3 wrong: 0.69 [+0.67 over O2, 0.43 to 1.17], under O1's (1.96 tune, 1.13 heldout): pass.
- **T2 residue: 21.5%, over the 20% line: fail.** (Tune: 19.6%, a 0.4 point margin at the grid's edge.)
- Guard: relative 1.47 against the user's 6.84: pass; strict (B 0): fail, as expected.

Verdict: the round fails by its own "wrong if" (T2). A dip at 160 ms beats both the gate and the
word edges on every count but residue. About one stumble in five it counts as found still leaves more
than a frame of the stumble audible. That was the 2026-11-22 failure. Heldout is now spent for "dip
placement against O2". The residue rate is near O1's (25%) and O2's (19%) too, so it may come from
the findings' word span (the stored words cover only part of the stumble's sound), not from the dip.
Round 5 tells these apart on tune before any new placement is tried.

Oracle table now (sum per kept minute, HKS): tune B 3.67, O2 4.97, O2+dip 1.99, O1 2.75; heldout B
2.38, O2+dip 1.28. The 10x line is 0.24 (HKS heldout). No system default changed this round.

## Round 5 (where the residue sits, 2026-12-02): written before any run

Round 4 failed on residue: 21.5% of `oracle_find_dip160`'s heldout hits leave more than a frame of
stumble sound. O1 (word edges, no gate) leaves it on 25%, so the cause may be the findings' word
span, not the dip. Descriptive, HKS tune only, no heldout, no code in the planner.

For every tune stumble that `oracle_find_dip160` counts as found and leaves more than a frame of
sound on, split the leftover sound (10 ms windows over the sound line, inside the stumble's own
part and not cut) into:

- **outside the span**: before the first or after the last stored word whose middle lies in the
  stumble (sound no finding word covers: a breath, a clipped word, a word the engine dropped);
- **inside the span**: between those words' outer edges (the cut edge landed inside the words: the dip
  or keep_ms moved it inward).

Also, the same split for O1 (`oracle_planner`) on its residue hits, and per side (leftover at the
stumble's start or end).

Decision rule (HKS tune, share of leftover ms):
- **R1 the span**: 60% or more outside the span. Round 6 widens a finding over wordless sound
  touching it (`word_cut._wordless_reach` exists, off by default) before dip placement.
- **R2 the dip**: 60% or more inside the span. Round 6 limits the dip's direction (round 3: dips sit
  inward of the user's starts, outward of its ends).
- Otherwise mixed: round 6 takes the larger share.

Wrong if: fewer than 20 residue hits on tune (too few to split), or the two shares do not add to the
total leftover (the split is broken).

### Result (2026-12-02): R1, the span. Tune only, ruler-only.

```bash
python scripts/timeline_listen/word_ruler.py residue --split tune   # -> output/word_ruler/residue-r5.json
```

| HKS tune | residue hits | leftover sound | outside the word span | inside | start half | end half |
|---|---|---|---|---|---|---|
| O2 + dip 160 | 45 | 8.56 s | **91.8%** | 8.2% | 66.2% | 33.8% |
| O1 (word edges, no gate) | 57 | 11.50 s | **97.1%** | 2.9% | 70.6% | 29.4% |

Every residue hit has stored words (no_words 0); the 45 hits match round 4's count; the split adds
up. 1RaceClub tune has 1 residue hit per plan (described only).

Verdict: **R1**. The dip is not what leaves the stumble audible: nine tenths of the leftover is sound
next to the stored words that no word covers, mostly before them (two thirds at the start half: a
breath or a clipped onset, or the stored start sitting late on the sound). The 2026-11-22 failure
("said 3 -> 1") fits the same reading. Round 6 widens each finding over the wordless sound touching
it (`word_cut._wordless_reach`, `wordless_ms`, today used only by `plan_pieces`, off by default)
before dip placement, preregistered against residue, wrong cuts and the guard on tune, with fresh
heldout needed (round 4 spent HKS heldout on dip vs O2; a new contrast, dip+reach vs dip, may open it once).

## Round 6 (reach over wordless sound, then the dip, 2026-12-02): written before any run

Hypothesis: round 5 put 92% of the dip's leftover stumble sound outside the stored words' span,
two thirds at the start. Widening each finding over the wordless sound touching it (no word between,
at most 100 ms of quiet inside it, at most W ms in all, never within 30 ms of a neighbour word: the
rule `word_cut._wordless_reach` already holds) before the cut is placed brings the residue under the
line, at a small cost in wrong cuts.

Change (code, off by default): `word_cut.plan(..., wordless_ms=0)` and `speech_clean.plan(...,
wordless_ms=0)` widen each removal's word span by that reach on the sequence's own levels, before
keep_ms, the quiet search and the dip. With 0, nothing changes.

Settings: `oracle_find_dip160_reach<W>`, W in {100, 200, 400} ms (O2's findings, reach, dip 160);
`default_dip160_reach<W>` (today's findings) on tune only.

Development on tune: W is the value with the lowest HKS tune `sum` among those meeting T2. Lines for
that W, HKS tune, bootstrap over days:

- **T2 residue**: at most 15% of hits leave more than a frame of stumble sound (round 4's dip: 19.6%;
  a margin, so the line is not passed by noise again).
- **T1 sum** against `oracle_find_dip160`: not higher (point estimate at most 0).
- **T3 wrong** per minute under O1's 1.96 (tune) / 1.13 (heldout).
- **Guard**: relative (joins heard at most the user's own rate) and strict, both reported.

If tune passes, HKS heldout is opened once for the new contrast `oracle_find_dip160_reach<W>`
against `oracle_find_dip160`, lines T2 at most 20%, T1 and T3 as above. Every result is
oracle-conditional (perfect finding) and ruler-only; nothing becomes a default this round.

Wrong if: B, O2 or `oracle_find_dip160` change on tune (the off switch is not off); the residue
falls only because hits turn into misses (misses must not rise against the dip alone); or the reach
adds more wrong cuts per minute than it removes residue hits per minute.

### Result (2026-12-02): FAIL on tune (T2). No heldout opened. Reach stays off.

```bash
python scripts/timeline_listen/word_ruler.py run --split tune --setting default --setting oracle_find \
  --setting oracle_find_dip160 --setting identity --setting oracle_find_dip160_reach100 \
  --setting oracle_find_dip160_reach200 --setting oracle_find_dip160_reach400 --setting default_dip160_reach100 \
  --setting default_dip160_reach200 --setting default_dip160_reach400 --out output/word_ruler/r6/runs-r6-tune.json
```

B, O2, `oracle_find_dip160` and `identity` reproduce round 4 exactly (0 differing fields); tests 30 pass.

| HKS tune, per kept min | wrong | misses | sum | joins heard | hits leaving > 1 frame |
|---|---|---|---|---|---|
| O2 + dip 160 | 1.16 | 0.82 | 1.99 | 2.65 | 45 of 230 (19.6%) |
| + reach 100 | 1.16 | 0.82 | 1.99 | 2.66 | 45 of 230 (19.6%) |
| + reach 200 | 1.16 | 0.80 | 1.97 | 2.71 | 46 of 232 (19.8%) |
| + reach 400 | 1.16 | 0.80 | 1.97 | 2.71 | 45 of 232 (19.4%) |

T2 (at most 15%) fails for every W; T1 and T3 would pass, but the hypothesis was T2. With today's
findings (`default_dip160_reach*`) nothing moves either (sum 3.71 against B's 3.67, all W).

Why (looked at after the result, not preregistered): of the dip's leftover sound outside the
stumble words' span on tune (7.86 s), **55% lies under a neighbouring stored word**: the user cut
into a word the store places on the kept side (its middle lies outside the stumble). A reach over
wordless sound must stop at that word, so it cannot take it. The other 45% has no word on it, yet the
reach did not take it either; why is not known (more than 100 ms of quiet between it and the words,
or the dip moving the edge back are guesses).

Verdict: the residue is a word-boundary problem: the stored words cover the stumble's edges wrongly.
The two ways at it are re-timing the words around a stumble (the Thai CTC aligner, which the brief
asks to test) or anchoring the cut on the level envelope alone. Both are later rounds. Two system rounds
have now failed (4 and 6, with diagnostic round 5 between). The oracle table still offers new
hypotheses (word re-timing; finding, where B 3.67 against O2+dip 1.99 is now the largest gap on tune),
so the stop rule does not fire.

## Round 7 (finding inside a line, 2026-12-02): written before any run

Hypothesis: placement aside, `find` misses the user's stumbles because it compares whole engine
lines (cues): a filler, a word said twice or a restart inside one line is never seen (round 1's read
found "ตีหนึ่ง20นาที / ตีหนึ่ง20นาที" in one cue). A finder over words, inside and across lines, finds many
more of them for few findings on kept time.

Change (code, not wired into `clean_speech`): `speech_clean.find_words(words, kinds)`, same finding
shape as `find`, every finding a cut:
- **filler**: any word that is a hesitation sound (`FILLER`), anywhere in a line.
- **repeat**: an n-gram of 1 to 4 words said exactly twice back to back (the gap under `MAX_GAP_S`);
  the first copy is found. Three times or more is emphasis; one-letter runs and laughs are left, as
  in `find`.
- **restart**: 1 to 3 words whose text the following words' text starts with and carries on past
  (a char prefix, so the engine's word splits do not matter), within `MAX_GAP_S`, and not a doubling
  (the text twice: Thai reduplication). The first take is found.

Setting `oracle_place_words`: `find_words`' findings placed perfectly, as O3 places today's:
a finding touching a stumble cuts its own part; any other cuts its words' source span. O3
(`oracle_place`) is the comparison: same placement, today's finding. Both are oracle-conditional
on placement; ruler-only.

Lines, HKS tune, per kept minute, paired bootstrap over days, `oracle_place_words` against O3:
- **F1 misses**: lower by at least 0.5 per minute, the 95% interval excluding 0.
- **F2 wrong**: higher by at most 0.5 per minute (a finding on kept time costs a wrong cut).
- **F3 sum**: lower, the interval excluding 0.
Reported per kind: stumbles touched, findings on kept time. Also: the share of tune stumbles each
kind touches (what a text finder can reach at all).

If F1 to F3 pass on tune, HKS heldout is opened once for this contrast (same lines). The scope rule
is unchanged: the finder's text patterns are not used to pick the user's stumbles.

Wrong if: O3 changes on tune (the finding code moved), or F1 passes through findings so broad
that F2 fails (finding everything finds stumbles too).

### Result (2026-12-02): FAIL on tune (F1, F2, F3). No heldout opened. `find_words` is not wired in.

```bash
python scripts/timeline_listen/word_ruler.py run --split tune --setting default --setting oracle_place \
  --setting oracle_place_words --out output/word_ruler/r7/runs-r7-tune.json
```

O3 and B reproduce their earlier counts; the only differing field is O3's new `found.by_kind`.
Tests 31 pass (with `test_find_words_inside_a_line`).

HKS tune, per kept minute, `oracle_place_words` against O3 (6 days):

| count | O3 (today's finding) | word finder | change [95%] | line |
|---|---|---|---|---|
| misses | 3.17 | 2.98 | -0.20 [-0.32, -0.06] | at least -0.5: **fail** |
| wrong | 0.09 | 1.93 | +1.83 [+1.58, +2.22] | at most +0.5: **fail** |
| sum | 3.71 | 4.90 | +1.19 [+0.81, +1.75] | lower: **fail** |

What the finder finds (HKS tune, 310 stumbles): 115 fillers (2 on a stumble), 670 repeats (12), 145
restarts (7). 930 findings touch 21 stumbles. 1RaceClub tune (described): 117 findings, 2 on a
stumble. The "wrong if" fires as well: the findings are broad, and still find almost no stumbles.

Verdict: the user's hand-cut stumbles in this set are almost never a filler, a back-to-back repeat or
a restart in the stored words. The word-level finder reaches 7% of HKS tune stumbles (21 of 310),
which is no more useful than today's 2. Most of its 670 "repeats" are the speaker's own repetitions
the user kept. A text pattern over stored words is not where the missing stumbles are. Round 1
already guessed that the scope holds breaths, side remarks and clipped words, and the floor (the user's
self-agreement) is still unmeasured. So the misses count may not be a target at all.

Three system rounds have failed (4, 6, 7). The stop rule ("two system rounds in a row fail and the
oracle table offers no new hypothesis") is close. What the table still offers: (a) measure what the
stumbles are and the floor before any new finder (a user who cut the same source twice, e.g. the
YouTube and Facebook finals of one HKS day, gives the self-agreement); (b) an agent judge over the
transcript (the takes.py pattern), which can read a side remark as one; (c) CTC re-timing for the
residue.

## Round 8 (the floor, and what the stumbles are, 2026-12-02): written before any run

Rounds 4, 6 and 7 failed, and round 7 found the user's stumbles almost never text-patterned. Before
any new finder, two descriptive questions on the scored sources (tune and heldout together: nothing
here scores a plan, so no contrast spends heldout):

**Q1, the floor (the user's self-agreement on stumbles).** For each source, every other sequence in
the same project that plays the file in chains holding at least 10 pieces (parked raw dropped, as in
round 1) is a second cut. Its stumbles come from the same scope rule against the same base. Per pair:
- **agreement**: the share of the final's stumbles the second cut also removes (half the sound or
  more), and the reverse.
- **derived or independent**: the share of all the second cut's piece edges that sit within one frame
  of an edge of the final. 80% or more means a copy of one cut (the user's habit: split, YT, FB,
  reels): its agreement says nothing about taste and is reported apart. Under 80% is a re-cut.
- **floor**: the median agreement over re-cut pairs, per family. With no re-cut pair, the floor is
  "not measurable from this set", and that is a question for the user.

**Q2, what the stumbles are** (described with text, never used to scope): per family, the share of
stumbles with no stored word overlapping them; with words but none whose middle lies inside (a clipped
word: the user cut part of a word); size under 400 ms; text said again within 3 s after (any
tokenization: the stumble's text found in the next 3 s of text); the 20 most common stumble texts.

Wrong if: a final paired with itself does not give agreement 1 and 100% shared edges (the check runs
first on every source).

### Result (2026-12-02): the floor is roughly 80-90% on HKS (7 small pairs); the stumbles are discourse particles, not hesitations.

```bash
python scripts/timeline_listen/word_ruler.py floor    # -> output/word_ruler/floor-r8.json
```

Check: every final paired with itself gives 100% shared edges and full agreement in both directions (24 of 24).

**Q1, the floor.** One direction is confounded, which the prereg did not foresee: a Facebook or Square
cut is far shorter than the YouTube final, so it removes the final's stumbles as content (100% on
every pair). The direction that carries taste is the second cut's own stumbles that the final also
removes. Re-cut pairs (under 80% shared edges; "Copy 01" duplicates counted once):

| family | re-cut pairs | the second cut's stumbles also removed in the final | median per pair |
|---|---|---|---|
| hks | 7 (1002 FB, 1002 Square, 1012 FB, 1020 Square, 1020 FB, 1117 Square, 1118 FB) | 18 of 23 (78%) | 0.89 |
| 1raceclub | 1 (0627) | 7 of 7 | 1.0 |

Derived copies (80% or more shared edges): 1001 FB (exactly 0.80), 1003, 1109, 1112 x2, 1117 FB,
1120 FB; 1RaceClub 0706 x2, 0712. Caveat: the FB and Square cuts may start from the YouTube cut
and drop only some of its edges, so even the re-cuts are not fully independent. 23 stumbles is small.
Reading: when the user cuts the same stretch again, about 1 in 5 of its stumble removals differs.
A finder cannot be held to more than about 80% recall on this family, and on misses alone the
10x line (0.24/min, under a tenth of today's misses) is below the floor.

**Q2, what the stumbles are** (all 24 sources):

| family | stumbles | no stored word | a clipped word only | under 400 ms | said again within 3 s | median size |
|---|---|---|---|---|---|---|
| hks | 421 | 5.7% | 18.8% | 17.8% | 9.0% | 960 ms |
| 1raceclub | 75 | 22.7% | 16.0% | 13.3% | 9.3% | 1300 ms |

Most common HKS stumble texts: ครับ 14, ว่า 9, แบบ 9, นะครับ 5, ก็ 5, แล้ว 4, เนี่ย 4 (เอ่อ: 2).
1RaceClub's are mostly half-phrases ("เพื่อที่จะ", "เนี่ยแน่นอนว่าอาจจะ", "คันเร่งอาจจะ").

Verdict: on HKS, the user mostly removes **discourse particles and markers** (ครับ, ว่า, แบบ, ก็,
เนี่ย), which `FILLER` does not hold (it holds only hesitation sounds), and only 9% are said again.
These words are everywhere, and most are kept, so a text rule alone would cut too much (round 7's
repeats: 670 findings, 12 on stumbles). Telling a removed particle from a kept one needs context: the
agent judge (takes.py pattern: returns only word ids to delete) is the next hypothesis. On
1RaceClub the stumbles are abandoned half-phrases (restarts in the user's sense), and a quarter have no
stored word.

8 rounds are done (the brief's stop rule); the user asked to keep looping until told to stop.

## Round 9 (an agent judge, 2026-12-02): written before any run

Hypothesis: round 8 found HKS stumbles to be mostly discourse particles (ครับ, ว่า, แบบ, ก็, เนี่ย) and
1RaceClub's to be abandoned half-phrases. Which particle goes and which stays depends on context, so
a language-model judge reading the transcript, returning only word ids to delete (the takes.py
pattern: it selects, never writes text), finds far more of them than any text rule, for few cuts on
kept time.

Input to the judge, per tune source: the stored source words whose middle lies within 5 s of time
the user kept, in order, one per line as `id<TAB>text`, with a `[...]` line where more than 2 s of
source passes between two lines. Stumbles (at most 4 s between two kept pieces) sit inside this, and
nothing marks them. This reveals which content the user kept, so the result is conditional on
content selection as well as placement; ruler-only.

The judge: one sub-agent per group of sources (Claude Sonnet, the same brief for each, written once
in `scripts/timeline_listen/judge_brief.md` before any run). It is told the show (a Thai TV news talk
show, or a Thai F1 YouTube talk) and the goal (RC-1d: one flowing sentence, no fillers, no
restarts, no repeats, no left-over fragments, keep every point made, keep emphasis on purpose), and
returns a JSON list of ids. No examples from the user's cuts are shown.

Setting `oracle_place_judge`: the judge's ids, consecutive ids grouped, placed perfectly as O3
places (touching a stumble: its own part; otherwise its words' span). Against O3 on HKS tune, per
kept minute, bootstrap over days, the round 7 lines:
- **F1 misses** lower by at least 0.5, the interval excluding 0.
- **F2 wrong** higher by at most 0.5.
- **F3 sum** lower, the interval excluding 0.
Also reported: recall (stumbles found / stumbles), against round 8's floor (about 0.8), and
precision (judge groups on a stumble / groups touching scored time).

If F1 to F3 pass on tune, HKS heldout is opened once for this contrast, with the same judge brief.

Wrong if: the judge returns text that is not an id in its input (it must select only); or F1 passes
with F2 failing (deleting broadly).

### Result (2026-12-02): FAIL on tune (F2, F3; the "wrong if" fires). No heldout opened.

```bash
python scripts/timeline_listen/word_ruler.py judge-export --split tune   # -> output/word_ruler/r9/in, manifest-tune.json
# six Sonnet sub-agents, judge_brief.md, one per HKS day group and one for 1RaceClub -> output/word_ruler/r9/out
python scripts/timeline_listen/word_ruler.py run --split tune --setting oracle_place --setting oracle_place_judge \
  --out output/word_ruler/r9/runs-r9-tune.json
```

Every returned id is in its input (the ruler refuses any other). One judge reported that a scratch
file it found already held ids from another source. It discarded it and rebuilt its list. Its output
passes the id check.

| HKS tune, per kept min | O3 (today's finding) | judge | change [95%] | line |
|---|---|---|---|---|
| misses | 3.17 | 2.41 | -0.76 [-1.11, -0.39] | at least -0.5: **pass** |
| wrong | 0.09 | 6.86 | +6.77 [+5.86, +7.74] | at most +0.5: **fail** |
| sum | 3.71 | 9.27 | +5.56 [+4.58, +6.71] | lower: **fail** |

Recall: HKS 24.5% of stumbles found (O3: 0.6%), against round 8's floor of about 80%. Precision:
of 1,113 judge groups inside scored time, 79 touch a stumble (7%); 666 wrong cuts. 1RaceClub tune
(described): recall 8.1%, 3 of 69 groups on a stumble, 4.83 wrong per minute.

Verdict: the judge does what the brief asks, and the brief is not what the user does. It finds far
more of the user's particle stumbles than any rule did, but it deletes about 13 particles and
fragments for each one the user removed. The user keeps most discourse particles in this broadcast
material, so "one flowing sentence" (RC-1d, written for 1RaceClub talk) is not the HKS user's
standard. The "wrong if" (F1 with F2 failing: deleting broadly) fires. A judge would need the user's
own examples (few-shot from tune finals) or a risk-coverage line on a confidence it gives, and
precision would have to rise about tenfold before F2 could pass.

Where the loop stands (system rounds 4, 6, 7 and 9 failed; 3, 5 and 8 were diagnostic):
- On HKS, the ruler's stumbles are mostly editorial tightening of broadcast speech, not the
  disfluencies `clean_speech` targets. The family it was built for (1RaceClub talk) is not scorable:
  its 33 long-form finals saved before 2026-11-22 are untranscribed.
- Next: make 1RaceClub scorable (transcribe those sources into a store copy, one GPU model at a
  time), then re-run the round-2 oracle table on it; or a few-shot judge on HKS. Both are open; the
  first is a question of the user's scope (round 8's question) as much as a data step.

## Round 10 (a 1RaceClub pilot, 2026-12-02): data round, no plan scored

Plan (advisor, after round 9): before transcribing the 1RaceClub long-form finals, list them with a
content-blind rule, check their footage exists and the GPU is free, then transcribe 4-5 days per
half into a store copy with a kill line. And build a one-glance table for the user to label the outcome days.

### Result: 1RaceClub long-form is not scorable (the footage is gone); one clean_speech outcome candidate.

```bash
python scripts/timeline_listen/survey_longform.py         # -> output/word_ruler/r10/survey.json
python scripts/timeline_listen/outcome_pairs.py <projects> # -> output/word_ruler/r10/outcome_pairs.md
```

- **Survey** (projects saved before 2026-11-22, no CutDeck sequence, a final keeping 8 min or more
  of one source in 20 pieces or more): 31 projects (one more, 20260603 tiw monaco, does not parse).
  **In all 31, the source the final plays on A1 (the OBS / camera recording) is no longer on
  disk.** `1. FOOTAGE` holds only downloaded clips. No levels, no transcription: the kill line is hit
  before any GPU work. The GPU was free (1.5 GB, no compute process); nothing was run on it.
- **Outcome-day table** (unconfirmed: which sequence is an agent build and which the user's final
  is the user's to say). The only `clean_speech` pair is 1RaceClub 20261124-4:
  `yt clean speech (Claude)` (875 pieces) and `yt` (873), 0.49 edits per minute apart over 28.7 min,
  100% shared edges; `yt clean speech v2 (Claude)` is 0.70 from the first. The piece counts suggest
  `yt` was the base the clean copies were made from, not a later final. The Qatar day (20261126 - Teng) holds
  `clean v10`/`v11 (Claude)` and the rough cut, and no user final among sequences of 20+ pieces. The
  HKS 1123-1126 rows are paper-edit builds (`agent v1`...`v7`), not `clean_speech`.

Verdict: the family `clean_speech` was built for cannot be scored from old finals, because the raw
recordings are deleted after editing. The outcome needs the user's label on 20261124-4 (and a final
after `clean v11` on Qatar, if one was saved elsewhere). From here, 1RaceClub can only be scored on
new days whose raw recording is kept until the final is saved.

## Round 11 (a judge shown the user's own cuts, 2026-12-02): written before any run

Hypothesis: round 9's zero-shot judge found 24.5% of HKS tune stumbles at 7% precision. It applied
the RC-1d brief ("one flowing sentence"), not the HKS user's taste. Shown the user's own removals
from other days, with the words the user kept around them, the same judge cuts far fewer kept
particles: precision rises, and wrong cuts fall to near O3's.

Split (inside tune; heldout stays closed): the examples come from HKS tune days **1001 and 1117**
(the two largest, 145 stumbles). The judge is scored on the other HKS tune days: **1003, 1020, 1112
(5 files), 1120**. The example days are never scored here.

Examples: 40 stumbles drawn with seed 0 from the example days' stumbles that hold a stored word.
Each is a snippet of the 15 stored words before and after it, the removed words in `[[ ]]`, every other
word kept by the user. Plus one line of counts from the example days: how many of the commonest
removed texts (ครับ, ว่า, แบบ, ก็, เนี่ย, นะครับ) the user removed against how many were kept near
kept time. Brief: `judge_brief.md` plus a section saying "this editor's own choices, follow them, not a
general rule" (`judge_brief_fewshot.md`, written before any run). Three Sonnet sub-agents (1003;
1120; 1020 and 1112).

Settings: `oracle_place_judge_fs` (these ids, placed as O3), against O3 and round 9's zero-shot
`oracle_place_judge` on the same four days, per kept minute, bootstrap over days:
- **F1 misses** lower than O3 by at least 0.5, the interval excluding 0.
- **F2 wrong** higher than O3 by at most 0.5.
- **F3 sum** lower than O3, the interval excluding 0.
- **G precision** (groups on a stumble / groups in scored time) at least twice the zero-shot judge's
  on the same days.

If F1-F3 pass, HKS heldout is opened once for "few-shot judge against O3", with examples from all
six tune days.

Wrong if: an example snippet comes from a scored day; or precision rises only because the judge
returns almost nothing (F1 failing with G passing is reported as "too cautious", not a pass).

### Result (2026-12-02): FAIL on all four lines. The examples make the judge cautious, not accurate.

```bash
python scripts/timeline_listen/word_ruler.py judge-examples --family hks --split tune --source hks-20261001 --source hks-20261117
# three Sonnet sub-agents, judge_brief_fewshot.md + output/word_ruler/r11/examples.txt -> output/word_ruler/r11/out
python scripts/timeline_listen/word_ruler.py run --family hks --split tune --source hks-20261003 --source hks-20261020 \
  --source hks-20261112 --source hks-20261120 --setting oracle_place --setting oracle_place_judge \
  --setting oracle_place_judge_fs --out output/word_ruler/r11/runs-r11.json
```

The example counts the judge saw (1001 + 1117): ครับ removed 33 / kept 250, ว่า 4 / 106, แบบ 6 / 41,
ก็ 6 / 195, เนี่ย 2 / 38.

HKS tune, 1003 + 1020 + 1112 + 1120 (60.8 kept min, 165 stumbles), per kept minute:

| plan | wrong | misses | sum | recall | judge groups in scored time | on a stumble (precision) |
|---|---|---|---|---|---|---|
| O3 (today's finding) | 0.08 | 2.70 | 3.24 | 0.6% | - | - |
| zero-shot judge (round 9) | 6.53 | 2.07 | 8.60 | 23.6% | 661 | 42 (6.4%) |
| few-shot judge | 2.63 | 2.42 | 5.05 | 10.9% | 265 | 18 (6.8%) |

Against O3: misses -0.28 [-0.55, -0.08] (F1 needs -0.5: **fail**); wrong +2.55 [+1.67, +3.75] (F2: **fail**);
sum +1.81 [+1.06, +2.74] (F3: **fail**). Precision 6.8% against 6.4% (G needs 2x: **fail**).

Verdict: the user's examples cut the judge's deletions by 60%, and its hits by about as much.
Precision does not move. From the text, a judge cannot tell the particle the user removed from the
ones the user kept: about 1 in 15 of its picks lands on a removal in both modes. Two readings, not
told apart here:
(a) the user's choice depends on how a word sounds (a stumbled ครับ, a breath), which the text does
not hold;
(b) the stored word times do not line up with the user's cuts (round 3: stored edges no better than
chance; round 6: 55% of leftover stumble sound sits under a neighbour word), so a right pick can land
beside the stumble. Example snippet 2 shows this: the removed "word" is จีน in the middle of a river's
name, almost surely a mistimed word, not a choice.

System rounds 9 and 11 have failed in a row (10 was a data round). What is left that is not blocked
on the user: re-timing the stored words around stumbles with the Thai CTC aligner (one GPU model),
which tests (b) and answers the brief's question of whether the CTC model hears what the engine
drops. If (b) holds, every text finder (rounds 7, 9, 11) is scored against misplaced words and must
be re-read.

## Round 12 (CTC re-timing of the HKS words, 2026-12-02): written before any run

Hypothesis (reading b of round 11): the HKS tune transcripts' word times are "tightened", never
CTC-aligned (only the 1RaceClub Shorts' jobs are "ctc"). If the stored word edges are what keeps
finders and judges from landing on the user's stumbles, the pipeline's own CTC step
(`word_align.align_words`, config `word_align`, model `models/wav2vec2-th-ctc.pt` from the main
checkout, passed by path) moves the word edges toward the user's cuts.

Run: per HKS tune source, the engine's raw words and cues of its transcript job (read from the
store copy, never written back), only the cues overlapping time within 5 s of kept time (the
judges' input scope), audio decoded at 16 kHz; one GPU model; re-timed words matched back to the
ruler's words by text and original start. Output: `output/word_ruler/r12/ctc/<key>.json`. The
ruler reads them with `--ctc DIR` (the words' times are replaced; text and order unchanged).

Counts (HKS tune; descriptive, then a decision):
- **M1, word edges against the user's edges** (round 3's `edges`, re-run with CTC words): median
  |user edge − nearest word boundary| and the share within one frame, user against shifted control.
- **M2, the judges re-read**: rounds 9 and 11's ids (same words, new times) re-scored; precision and recall.
- **M3, the scored rows unchanged where they must be**: B and O3 scored with CTC words (findings change
  only through times).

Decision:
- **(b) holds** if, with CTC words, the user's edges sit within a frame of a word boundary at least
  15 points more often than the control (round 3 with tightened words: 120 vs 132 ms median, no
  separation), or the judges' precision at least doubles. Then the text finders (rounds 7, 9, 11) are
  re-scored on CTC words before anything else.
- **(b) fails** otherwise: the HKS user's particle choices are not readable from the transcript text, and
  text-based finding on HKS is closed (reading a).

Not tested here: whether the CTC model hears words the engine dropped. A forced aligner places given
text and cannot add words. That needs free CTC decoding of the no-word stumbles, a later round.

Wrong if: the CTC run changes any word's text or order; or the run is not one model at a time.

### Result (2026-12-02): (b) fails. The words were mistimed, but that is not why the finders miss.

```bash
bash output/word_ruler/r12/wait_and_run.sh   # waits for a free GPU, then:
python scripts/timeline_listen/ctc_retime.py --family hks --split tune --model E:/Me/5.Claude/Transcriber_v2/models/wav2vec2-th-ctc.pt
python scripts/timeline_listen/word_ruler.py edges --family hks --split tune --ctc output/word_ruler/r12/ctc
python scripts/timeline_listen/word_ruler.py run --family hks --split tune --ctc output/word_ruler/r12/ctc \
  --setting default --setting oracle_place --setting oracle_place_judge --out output/word_ruler/r12/runs-ctc-all.json
```

The run waited about 18 minutes for another session's GPU job (`rsi-20261202`'s retime arm) to end,
then loaded one model per source and released it (nvidia-smi after: no Python process). Words re-timed:
29,326 in the 10 sources' kept neighbourhoods; 97% of starts moved; text and order unchanged (asserted).
Fixed during the round: the judges' allowed ids now come from the input file they read, not from the
re-timed words (a moved word left the 5 s window and was refused).

**M1, word edges against the user's edges** (HKS tune, 620 edges):

| words | median abs offset, user / control | within one frame, user / control | margin |
|---|---|---|---|
| tightened (as stored) | 120 / 132 ms | 20.6% / 13.5% | +7.1 |
| CTC re-timed | **70 / 108 ms** | **31.6% / 17.3%** | **+14.3** (line: 15) |

**M2, the judges re-read with CTC words** (precision = judge groups on a stumble / groups in scored time):

| judge | tightened words | CTC words |
|---|---|---|
| zero-shot, all HKS tune | 7.1% (recall 24.5%) | 6.7% (recall 23.2%) |
| zero-shot, the 4 days | 6.4% | 5.9% |
| few-shot, the 4 days | 6.8% (recall 10.9%) | 6.4% (recall 10.3%) |

**M3**: B 3.67 -> 3.64 and O3 3.71 -> 3.68 sum/min on HKS tune (through times only, as expected).

Decision: **(b) fails**: M1 misses its line by 0.7 points and precision does not double (it does not
move). Reading (a) stands: on HKS the user's choice of which particle to remove is not readable from
the transcript text, with any word timing. **Text-based finding on HKS is closed** (rounds 7, 9, 11, 12).

What CTC does show: the HKS words were mistimed (its edges sit 50 ms nearer the user's cuts, and
nearly half again as often within a frame). That matters for placement: round 6 found 55% of the
dip's leftover sound under a neighbour word. A dip-plus-reach run on CTC words is the one untried
placement contrast, but it only pays if something finds the stumbles. The brief's other question
(does CTC hear words the engine dropped) is still open: a forced aligner cannot add words.

## Round 13 (dip and reach on CTC words, 2026-12-02): written before any run

Hypothesis: round 6 found 55% of the dip's leftover stumble sound under a mistimed neighbour word,
and round 12 found CTC re-timing moves the word edges 50 ms nearer the user's cuts. With CTC words,
O2's findings (perfect finding) placed by the 160 ms dip, alone and with the wordless reach, leave the
stumble audible less often.

Settings on HKS tune with `--ctc output/word_ruler/r12/ctc`: `oracle_find`, `oracle_find_dip160`,
`oracle_find_dip160_reach100/200/400`, `identity`. Same lines as round 6, against the same
settings on stored words (round 6's rows):
- **T2 residue**: the best of these leaves more than a frame of stumble sound on at most 15% of its
  hits (stored words: 19.4% to 19.8%).
- **T1 sum** not higher than `oracle_find_dip160` on stored words (1.99); **T3 wrong** under 1.96.
- **Guard**: joins heard at most the user's own rate (relative) and strict, both reported.

If T1 to T3 pass, HKS heldout is opened once for "dip on CTC words vs dip on stored words", same lines,
after CTC re-timing of the heldout words (one more GPU run). Oracle-conditional: nothing finds these
stumbles today (round 12), so no default changes either way.

Wrong if: `identity` changes with CTC words (it must not: it uses no words).

### Result (2026-12-02): FAIL on T2. CTC words make the residue worse, not better.

```bash
python scripts/timeline_listen/word_ruler.py run --family hks --split tune --ctc output/word_ruler/r12/ctc \
  --setting oracle_find --setting oracle_find_dip160 --setting oracle_find_dip160_reach100 \
  --setting oracle_find_dip160_reach200 --setting oracle_find_dip160_reach400 --setting identity \
  --out output/word_ruler/r13/runs-r13-tune.json
```

`identity` is unchanged with CTC words (9.86 joins heard per min, 0 residue): the "wrong if" check passes.

| HKS tune, per kept min | words | wrong | misses | sum | joins heard | hits leaving > 1 frame |
|---|---|---|---|---|---|---|
| O2 + dip 160 | stored | 1.16 | 0.82 | 1.99 | 2.65 | 45 of 230 (19.6%) |
| O2 + dip 160 | CTC | 0.86 | 1.15 | 2.02 | 1.95 | 54 of 198 (27.3%) |
| O2 + dip 160 + reach 400 | stored | 1.16 | 0.80 | 1.97 | 2.71 | 45 of 232 (19.4%) |
| O2 + dip 160 + reach 400 | CTC | 0.91 | 1.11 | 2.02 | 2.07 | 50 of 202 (24.8%) |

T2 (at most 15%) fails for every setting; T1 (sum at most 1.99) fails narrowly (2.02); T3 passes. No heldout opened.

Verdict: CTC words are tighter around the sound. Cutting a stumble's words cuts less of the stumble: fewer
wrong cuts (-0.3/min), more misses (+0.3/min), and more leftover sound on hits. The leftover is not a
word-timing problem that CTC fixes. Round 5's "outside the words' span" is sound the user removes and no
word holds (a breath, a lead-in), whichever aligner places the words. Placing on words, stored or CTC,
dip or reach, stays near a 20-25% residue under perfect finding.

What is left that is not blocked on the user: (1) whether the CTC model, decoding freely, hears
anything in the stumbles with no stored word (the brief's question; a GPU round); (2) whether the
removed particles differ from the kept ones in sound (length, level, place in the breath), which would
let an audio rule find what the text cannot (round 12). Both are diagnostics.

## Round 14 (do removed particles sound different?, 2026-12-02): written before any run

Question: round 12 closed text-based finding on HKS. If the particles the user removes (ครับ, ว่า,
แบบ, ก็, เนี่ย, นะครับ, แล้ว) differ from the kept ones in sound or place, an audio rule could find
them. Descriptive, HKS tune only, CTC-timed words (round 12; tighter around the sound).

Population: every instance of those words whose middle lies in kept time (kept) or in a stumble's
own part (removed), on the 10 HKS tune sources.

Features (from the CTC word times and the 10 ms level envelope; no text beyond the word's identity):
duration; mean and peak level minus the median level of the 2 s around it; pause before and after
(to the neighbouring words); first or last word of its engine cue; the word identity (one-hot).

Measure: a logistic regression, trained leave-one-day-out (each day scored by a model fitted on
the other days), pooled out-of-fold scores:
- **A1**: ROC AUC, against a model of the word identity alone (the base rate per word).
- **A2**: precision at 25% recall, against the base rate (removed / all instances).

Decision: an audio rule is worth a system round if A1 is at least 0.75 and at least 0.10 over the
identity-only AUC, **and** A2 is at least 4x the base rate. Otherwise audio features over these words do
not find what the user removes, and finding on HKS is closed for sound as well as text.

Wrong if: removed and kept counts do not match the ruler's stumble and keep spans (checked by count
per day).

### Result (2026-12-02): FAIL on both lines, narrowly. A real but weak sound signal: removed particles are drawn out.

```bash
python scripts/timeline_listen/particle_sound.py --ctc output/word_ruler/r12/ctc   # -> output/word_ruler/r14/particles.json
```

1,752 instances on 10 HKS tune sources (CTC words), 93 removed (base rate 5.3%). Per word, removed of
all: ครับ 42/516, ว่า 7/257, แบบ 10/85, ก็ 14/512, เนี่ย 8/86, แล้ว 12/296 (นะครับ: none; the engine
splits it). Counts come from the same stumble and keep spans the ruler scores; that the two halves add up
per day was not checked separately.

| leave-one-day-out | AUC | precision at 25% recall |
|---|---|---|
| word identity only | 0.605 | 6.3% |
| identity + sound and place | **0.698** (line 0.75; +0.093, line +0.10) | **17.8%** (3.4x base; line 4x) |

Removed vs kept (means): duration 425 vs 233 ms; pause before 139 vs 64 ms; pause after 135 vs 102 ms;
mean level vs the 2 s around it -3.3 vs -0.5 dB; peak +12.2 vs +9.7 dB; last word of its cue 0.5 vs 0.3.

Verdict: **fail as preregistered**, by a small margin on each line. But unlike text (round 12: precision
did not move with any timing), sound carries part of the user's choice. The particles the user removes
are drawn out (about twice as long), sit after a pause and end a cue: hesitation-shaped particles
("ครับ..." said slowly before going on), not every ครับ. At 25% recall, 18% precision is still about 4
wrong cuts per right one, which an automatic cut cannot carry, but a marker could (the risk line is
the user's). Next, if pursued: more features of the same kind (pitch fall, the word's own length
against the speaker's norm), or the same feature set as a **marker** rule with a risk-coverage curve,
not a cut.

## Round 15 (richer sound features for the particles, 2026-12-02): written before any run

Hypothesis: round 14 showed removed particles are drawn out and follow a pause. Features that
describe that against the speaker's own habits separate them past the lines: AUC 0.75 and precision
at 25% recall 4x the base rate.

Same population, words, CTC times and leave-one-day-out split as round 14 (HKS tune, 1,752
instances). Features added to round 14's:
- **dur_z**: the word's duration against the median duration of the same word on the same day (ratio).
- **rate**: words per second in the 3 s around it (excluding the word).
- **slope**: level over the word's last third minus its first third (dB; a falling, trailing particle).
- **pause_next_ms**: the pause after it, capped at 2 s (round 14 had it; kept).
- **again**: the same word said within the 3 s before it.
- **cue_pos**: the word's position in its engine cue (0 = first, 1 = last).

Models, both reported: **primary** `HistGradientBoostingClassifier` (sklearn defaults,
random_state 0); logistic regression as in round 14. Lines (primary): AUC at least 0.75 and at least
0.10 over word identity; precision at 25% recall at least 4x the base rate.

If both lines pass, HKS heldout (4 days; CTC re-timing of their words first, one GPU run) is opened
once for this model, trained on all of tune, with the same lines. A pass would make a **marker** rule
the candidate (the cut/mark risk is the user's), not a cut.

Wrong if: the round-14 logistic on round-14 features does not reproduce AUC 0.698 (the data moved).

### Result (2026-12-02): FAIL. Richer features add nothing; the sound signal plateaus near AUC 0.70.

```bash
python scripts/timeline_listen/particle_sound.py --ctc output/word_ruler/r12/ctc   # -> output/word_ruler/r15/particles.json
```

Round 14's logistic reproduces exactly (AUC 0.698, precision 17.8%): the "wrong if" check passes.

| leave-one-day-out, 1,752 instances, 93 removed (base 5.3%) | AUC | precision at 25% recall |
|---|---|---|
| word identity only | 0.605 | 6.3% |
| logistic, round-14 features | 0.698 | 17.8% |
| logistic, round-15 features | 0.692 | 16.3% |
| **boosted, round-15 features (primary)** | **0.635** | **13.0%** |

New feature means, removed vs kept: duration against the day's median for that word 2.1 vs 1.3x; words
per second around it 2.6 vs 3.2; level slope over the word -7.6 vs -4.7 dB; said again within 3 s 0.2
vs 0.2; place in its cue 0.7 vs 0.5. Each points the same way as round 14 (slow, trailing, late in the
line), so none adds new information. The boosted model overfits 93 positives across 10 days.

Verdict: on HKS, a removed particle is a slow, trailing one more often than chance, but that is about
all the sound says: about AUC 0.70 and 1 right pick in 6 at a quarter of the removals. With 93 removals
in tune, a better model is not in reach of this data. Finding on HKS stays closed for an automatic cut;
a marker at that precision is the user's call (round 14's question).

## Round 16 (does the CTC model hear the wordless stumble sound?, 2026-12-02): written before any run

Question (the brief's): rounds 5 and 13 found the sound left on hits lies outside every stored word.
Is it speech the engine dropped (the CTC model, decoding freely, hears letters), or non-speech (breath,
lip noise, a held sound) that no word finder could ever hold?

Runs: contiguous 10 ms frames above `levels.QUIET`, at least 100 ms long, under no stored word
(stored times, as the ruler uses them), in three places on HKS tune:
- **stumble**: inside a stumble's own part;
- **kept** (control): inside kept time;
- **worded** (positive control): the same size of run, but under a stored word in kept time (one per
  word, its middle 100-300 ms), so the decoder is known to hear words.

Each run: greedy CTC decode (argmax per frame) of the run plus 500 ms each side, with the pipeline's
CTC model (`models/wav2vec2-th-ctc.pt`, one model at a time, after the other session's GPU job ends);
a run "has letters" if any frame inside it decodes to a non-blank letter.

Lines:
- (s) **speech the engine dropped**: stumble runs with letters at least 50%, and at least 20 points over
  kept runs. Then a CTC-letters finder is the next round.
- (n) **non-speech**: stumble runs with letters at most 10 points over kept runs. Then the wordless
  stumble sound is out of reach of any word finder, and its placement is a sound-edge question only.
- Between the two: reported as mixed, with the decoded letters for the stumble runs.

Wrong if: worded runs have letters less than 80% of the time (the decoder, not the sound, is deaf).

### Result (2026-12-02): (n) by its line, but the "wrong if" trips by 0.4 points: provisional. Mostly not speech, with a telling remainder.

```bash
bash output/word_ruler/r16/wait_and_run.sh   # waits for a free GPU (about 11 min, another session's nbest decode), then:
python scripts/timeline_listen/ctc_hear.py --model E:/Me/5.Claude/Transcriber_v2/models/wav2vec2-th-ctc.pt
# -> output/word_ruler/r16/ctc_hear.json; GPU released after (nvidia-smi: no Python process)
```

| runs (HKS tune) | n | median | with letters |
|---|---|---|---|
| stumble, under no stored word | 80 | 170 ms | **43.8%** |
| kept, under no stored word (control) | 183 | 220 ms | 66.7% |
| worded (positive control) | 878 | 200 ms | **79.6%** (wrong-if line: 80%) |

By size, stumble vs kept: 100-200 ms 34% vs 45%; 200-400 ms 46% vs 77%; 400 ms+ 89% vs 91% (9 and 35 runs).
One tune day (20261020) has no such stumble run. (The per-source counts printed in the log add up across
sources of the same day; the totals above are right.)

Verdict: stumble sound under no word is **less** speech-like than the gaps the user keeps (-23 points),
so line (n) holds: most of it is breath, lip noise or held sound, out of reach of any word finder. But
the decoder heard only 79.6% of 200 ms slices of real words, 0.4 points under the preregistered 80%, so
this verdict is provisional: a 200 ms greedy window is a weak ear.

What it did hear in the 35 stumble runs with letters is telling: hesitation sounds the engine never
wrote (อ่า x3, อือ, อ่อ, อะ, อ้า, อี, อิ) and dropped ครับ tails (ตะขับ, ตะคับ, ขับ, กับ, ับ). The filler
rule only sees what the engine wrote, so these hesitations can never be found by text. That is a small
share of the stumbles (35 runs over 10 sources, about 0.2 per kept minute), but it is the one source
of fillers the text side has never had.

## Round 17 (risk-coverage curve for a particle marker, 2026-12-02): written before any run

Question (the brief's "cut/mark line from a risk-coverage curve, not constants"): rounds 14-15 found
one usable signal, round 14's logistic over sound and place (AUC 0.698). What would a cut or a marker
built on it cost and win? The answer is a table for the user's risk question, not a default.

Method: round 14's model and features exactly (logistic, leave-one-day-out, CTC words, HKS tune),
out-of-fold scores. For every threshold: coverage (removed particles caught / all removed),
precision, and wrong picks per kept minute (kept minutes: round 13's `identity` rows, HKS tune).

Lines:
- **Cut viable** if some threshold gives precision at least 90% with coverage at least 10%.
- **Marker viable** if some threshold gives precision at least 33% (at most 2 wrong markers per right
  one) with coverage at least 20%.
- Otherwise neither; the curve is still reported for the user's risk question.

Wrong if: the scores do not reproduce round 14's AUC (0.698).

### Result (2026-12-02): neither a cut nor a marker is viable. Round 14's AUC reproduces (0.698).

```bash
python scripts/timeline_listen/particle_sound.py --ctc output/word_ruler/r12/ctc   # curve_r14 in output/word_ruler/r17/particles.json
```

HKS tune, 97.1 kept min, 93 removed of 1,752 particle instances (0.96 removals per kept minute: the
most any particle rule could ever take off the 3.18 misses per minute).

| picks | coverage | precision | wrong picks per kept min |
|---|---|---|---|
| 15 | 6.5% | 40% | 0.09 |
| 30 | 11.8% | 37% | 0.20 |
| 60 | 17.2% | 27% | 0.45 |
| 100 | 19.4% | 18% | 0.84 |
| 150 | 26.9% | 17% | 1.29 |
| 300 | 44.1% | 14% | 2.67 |

Cut line (90% precision at 10% coverage): fails; the best precision anywhere is 40%. Marker line (33% at
20% coverage): fails; at 20% coverage precision is about 18%. The one corner worth naming: the top 30
picks are right 37% of the time and cost 0.2 wrong markers per kept minute, but they catch only 12% of the
removed particles (about 0.11 per kept minute).

Verdict: on HKS no automatic rule found in rounds 7-17 reaches a usable risk for particles. The table is
for the user's risk question; nothing is wired in.

## Round 18 (restarts cut or marked, per family, 2026-12-02): written before any run

Question (the brief's "restarts cut or marked, per family"): `clean_speech` marks restarts unless
`cut_restarts`. Settings `default` and `cut_restarts` on tune, both families (1RaceClub described only,
under its size line). Per family, per kept minute: wrong, misses, markers, sum, joins heard, and the
restart findings that land on a user stumble (hit) or on kept speech (wrong).

Lines: cutting restarts becomes the candidate for a family if its `sum` is lower than `default` by at
least 0.10 per kept minute, its wrong cuts rise by at most 0.05, and joins heard do not rise. Then
heldout once. Otherwise restarts stay marked.

Wrong if: `default` does not reproduce round 2's B row (HKS 3.67).

### Result (2026-12-02): restarts stay marked, in both families. `default` reproduces round 2 (HKS 3.67).

```bash
python scripts/timeline_listen/word_ruler.py run --split tune --setting default --setting cut_restarts \
  --out output/word_ruler/r18/runs-r18-tune.json
```

| tune, per kept minute | setting | wrong | misses | markers | sum | joins heard |
|---|---|---|---|---|---|---|
| HKS (97.1 min) | default | 0.010 | 3.181 | 0.474 | 3.665 | 0 |
| HKS | cut_restarts | 0.021 | 3.161 | 0.443 | 3.624 | 0 |
| 1RaceClub (5.0 min, described) | default | 0 | 7.245 | 0.604 | 7.849 | 0 |
| 1RaceClub | cut_restarts | 0.201 | 7.245 | 0.402 | 7.849 | 0 |

HKS: cutting restarts turns about 3 markers into 2 caught stumbles and 1 wrong cut over 97 minutes
(sum -0.04, line -0.10): fail. 1RaceClub: the one restart cut is a wrong cut (it catches nothing).
No heldout opened. This matches the owner's LV GP 2026 finding in `speech_clean.find`'s docstring (11 of 13
restarts kept): restarts stay marked by default for both shows.

## Round 19 (plan in source time or on the rough cut?, 2026-12-02): written before any run

Question (the brief's): `clean_speech` finds on the rough cut's timeline words. Planning in source time
would differ only where the rough cut changes what `find` sees: a finding whose words, or the line it is
compared with, sit on two sides of a rough-cut join (two clips brought together by a removed silence).
In source those may be more than `MAX_GAP_S` (1.5 s) apart, or have a removed stretch between them.

Measure, tune, both families, all kinds (`cut_restarts` off): every `find` finding plus the next word
after it; a finding **crosses a join** if those words come from more than one timeline clip. Report:
findings, findings crossing a join, and of those how many have a source gap of at least 1.5 s
(which source-time finding would not have made), and how many touch a user stumble.

Lines: if findings crossing a join are at most 5% of findings, the two plans differ too little to
matter and the rough cut stays (it is what the editor sees). If more, report which of them are hits and
which wrong, and source time becomes the next round's contrast.

Wrong if: the finding counts differ from round 18's `default` plan's `found` counts.

### Result (2026-12-02): not measurable on these days. Every scored tune base is a raw one-clip timeline.

```bash
# inline script, output/word_ruler/r19/joins.json
```

The "wrong if" check passes: finding counts match round 18's `default` plans on all 16 tune sources.
0 of 271 HKS findings and 0 of 24 1RaceClub findings cross a join, because there is no join: every
tune source's starting sequence has one clip on A1 (checked on all 16). Round 1 chose this for raw
days and warned that it "flatters the plan's placement". So the ruler has so far scored
`clean_speech` **before** a rough cut, while production runs it **after** one.

What that means for the source-time vs rough-cut question: on this data, rough-cut planning *is*
source-time planning, so the two cannot be told apart, and every number in rounds 2-18 is a
source-time number. The rough cut changes two things `find` and `plan` depend on: it shortens gaps
(so lines more than 1.5 s apart in source can become a repeat or restart on the timeline), and it removes
pauses (fewer quiet frames at word edges, so more cuts turn into markers). Both make the production
numbers differ from the ruler's in a direction this round cannot size.

Next: simulate the rough cut offline (`cutdeck.rough_cut.analyze` with the show's preset on the one-clip
sequence, VAD on the source) and score B and the oracles on the cut timeline. Then source time vs rough
cut becomes a real contrast, and the ruler matches production order.

## Round 20 (clean-up after a simulated rough cut, 2026-12-02): written before any run

Round 19 found the ruler scores `clean_speech` on a raw one-clip base, while production runs it after a
Rough Cut. Change (ruler only): `run --rough-cut aggressive` applies Rough Cut's plan to the one-clip base
first (the production path, `pause_ruler.plan_cuts`: `rough_cut.analyze` on the source span, speech
protected by the stored transcript, `aggressive`, the panel's preset), one clip per kept piece, then
plans clean-up on that timeline. Settings on tune, both families: `default`, `oracle_find`,
`oracle_find_dip160`, `identity`.

Hypothesis (h): with pauses removed, fewer cuts find a quiet frame, so B and O2 keep fewer cuts and
mark more, and repeats/restarts across shortened gaps appear. Lines, HKS tune, against the raw base (rows
of rounds 2, 4 and 18):
- (h) holds if O2's markers rise by at least 20% relative, or B's findings change by at least 10%.
- Source time vs rough cut: if B's `sum` differs by at most 0.10 per kept minute and O2+dip160's by at
  most 0.20, the two plans are equivalent for the ruler, and source time (what the ruler has used) stays;
  else the rough-cut base becomes the ruler's base from here on.

Wrong if: `identity` changes (it uses no base), or any source's simulated rough cut keeps less than
50% or more than 98% of its span (a broken simulation).

### Result (2026-12-02): (h) holds; the plans are not equivalent. The rough-cut base becomes the ruler's base (HKS).

```bash
python scripts/timeline_listen/word_ruler.py run --split tune --rough-cut aggressive --setting identity \
  --setting default --setting oracle_find --setting oracle_find_dip160 --out output/word_ruler/r20/runs-r20-tune.json
```

Checks: `identity` is unchanged (HKS 9.864 joins heard per min, 0 mistakes). The simulated rough cut keeps
82-93% of each HKS source (232-1,456 pieces): within the 50-98% line. On 1RaceClub it keeps 31-33% of two
sources (20260627, 20260712; their raw holds long stretches with no speech), so the "wrong if" fires for
1RaceClub. Its rows below are void, and it was described-only anyway.

| HKS tune, per kept minute | base | wrong | misses | markers | sum | joins heard | findings |
|---|---|---|---|---|---|---|---|
| B (today) | raw | 0.010 | 3.181 | 0.474 | 3.665 | 0 | 271 |
| B (today) | rough cut | 0.031 | 3.181 | **1.174** | **4.386** | 0.072 | **699** |
| O2 perfect finding | raw | 0.04 | 2.84 | 2.09 | 4.97 | 0 | |
| O2 perfect finding | rough cut | 0.041 | 2.883 | **2.873** | 5.797 | 0.072 | |
| O2 + dip 160 | raw | 1.16 | 0.82 | 0 | 1.99 | 2.65 | |
| O2 + dip 160 | rough cut | 1.163 | 0.968 | 0 | 2.131 | 3.161 | |

Findings by kind, B, raw to rough cut: filler 64 to 86, repeat 29 to 103, restart 50 to 370, near
restart 128 to 140.

- **(h) holds**: O2's markers rise 37% (the rough cut leaves fewer quiet frames: 203 of 234 found
  stumbles are marked for no quiet frame), and B's findings rise 158%.
- **Not equivalent**: B's sum moves +0.72 (line 0.10). O2+dip160 moves +0.14 (line 0.20) but its joins
  heard rise 2.65 to 3.16. **From round 21 on, HKS is scored on the rough-cut base** (`--rough-cut
  aggressive`), the order production runs in. Earlier rounds' raw-base numbers flattered `clean_speech`.
- **What the rough cut does to today's clean-up**: every added finding is a marker or a wrong cut. Misses
  do not move, so none of the 428 new findings lands on a user stumble. They are lines that sat more than
  1.5 s apart in source and are brought within 1.5 s by the removed pause, then read as a restart or a
  repeat. In production that is 0.7 extra CHECK markers per kept minute (about 40 on a one-hour HKS
  source) that the editor must clear for nothing.

Next (round 21), a system change this points straight at: `find` measures the gap between two lines on
the timeline. Measuring it in source time instead (each word's `src_start_ms`/`src_end_ms`, same media)
should remove the 428 join-made findings and leave the real ones. Planning in source time for *finding*,
on the rough cut for *cutting*, is the round-19 question's likely answer.

## Round 21 (find's line gaps in source time, 2026-12-02): written before any run

Hypothesis: round 20's 428 extra findings after a rough cut are lines brought within `MAX_GAP_S` by a
removed pause. Change (off by default): `speech_clean.find(..., source_gaps=True)` measures the gap
between two lines in source time (the words' `src_start_ms`/`src_end_ms`; lines from different media,
or out of source order, are never one repeat or restart). Cutting stays on the rough cut.
Ruler setting `source_gaps`.

Tune, HKS, rough-cut base (`--rough-cut aggressive`), `source_gaps` against `default`:
- **S1**: findings fall by at least 300 (of round 20's 699; raw base had 271).
- **S2**: misses do not rise (at most 3.181 per kept min), wrong cuts do not rise (at most 0.031).
- **S3**: markers at most 0.60 per kept min (raw base 0.474, rough cut 1.174).
- **Guard**: joins heard at most round 20's `default` (0.072).
If S1-S3 and the guard pass, HKS heldout (rough-cut base, simulated the same way) is opened once for
`default` vs `source_gaps`, same lines scaled to heldout's own `default`: markers fall by at least 40%
relative, misses and wrong do not rise. Then the default changes only after the tests, a mutation
check and verify-cutdeck live.

Wrong if: on the raw one-clip base (no rough cut) `source_gaps` changes any finding (one clip at
speed 1: timeline gaps are source gaps).

### Result (2026-12-02): PASS on tune and heldout. Default waits only on the live check.

```bash
python scripts/timeline_listen/word_ruler.py run --family hks --split tune --rough-cut aggressive \
  --setting default --setting source_gaps --out output/word_ruler/r21/runs-rc.json
python scripts/timeline_listen/word_ruler.py run --family hks --split tune \
  --setting default --setting source_gaps --out output/word_ruler/r21/runs-raw.json      # the "wrong if" check
python scripts/timeline_listen/word_ruler.py run --family hks --split heldout --rough-cut aggressive \
  --setting default --setting source_gaps --out output/word_ruler/r21/runs-heldout-rc.json   # opened once
```

"Wrong if" check: on the raw one-clip base `source_gaps` changes nothing (271 findings, every count
identical).

| HKS, rough-cut base, per kept minute | setting | wrong | misses | markers | sum | joins heard | findings |
|---|---|---|---|---|---|---|---|
| tune (97.1 min) | default | 0.031 | 3.181 | 1.174 | 4.386 | 0.072 | 699 |
| tune | source_gaps | **0.021** | 3.181 | **0.535** | **3.737** | **0.062** | **324** |
| heldout (53.8 min) | default | 0 | 2.046 | 0.967 | 3.013 | 0.149 | 423 |
| heldout | source_gaps | 0 | 2.046 | **0.409** | **2.455** | 0.149 | **243** |

Tune: S1 (findings -375, line -300), S2 (misses equal, wrong down), S3 (markers 0.535, line 0.60) and the
guard pass. Heldout: markers -58% (line -40%), misses and wrong unchanged, joins heard unchanged, and
markers fall on every one of the 4 heldout days (17 to 11, 9 to 4, 11 to 4, 15 to 3). Findings by kind,
heldout: repeats 43 to 16, restarts 202 to 50; fillers and near restarts are unchanged.

What it is and is not: it removes CHECK markers the rough cut made for nothing (0.56 per kept minute on
heldout, about 34 on a one-hour source); it finds no new stumble (misses do not move). Against the 10x
line (0.24 on heldout) it closes 0.56 of the 2.77 between today's production score (3.01, rough-cut base)
and the line.

Tests: `tests/test_cutdeck_speech_clean.py` has a test for it (10 pass); mutation check: with
`_source_gap` replaced by the timeline gap, that test fails (1 failed, 9 passed), restored and green.
**Default not changed yet**: the brief requires verify-cutdeck live, and Premiere is down (it crashed
at 01:09 in another session's `hks_status`; not relaunched). Next step when Premiere is up: flip
`source_gaps` on in the `clean_speech` driver, prove it live on a copied project after a rough cut,
record the PREMIERE_FACTS row.

Answer to "plan in source time or on the rough cut": **find in source time, cut on the rough cut**.

## Round 22 (plumbing, 2026-12-02): `clean_speech source_gaps=true`, off by default, ready for the live proof

No experiment: Premiere is still down (crashed 01:09 in another session; not relaunched), so the live
proof round 21 needs cannot run. Prepared it instead: the `clean_speech` command takes
`source_gaps` (bool, default false), passed to `speech_clean.find`. Help text says it is not yet proved
live. `driver_commands.py` grows by 1 line. Its size test (`tests/test_command_file_size.py`, limit 1,690)
already fails on master at 1,744 lines; this branch makes it 1,745. Pre-existing, not fixed here.
Related tests pass (49).

The live proof, when Premiere is up, on a copied project after a Rough Cut:
`python pp.py clean_speech apply=false source_gaps=true` against `source_gaps=false` on the same
sequence (CHECK counts drop, cut counts equal). Then `apply=true` makes the copy and reads back
`new_cuts_in_sound` empty. Then the PREMIERE_FACTS row, then flip the default.

## Round 23 (live proof of `source_gaps`, 2026-12-02): pass line written in round 22 above

Pass line (round 22): on one Rough Cut sequence, `source_gaps` true vs false gives equal cuts and fewer
CHECK markers; `apply=true` reads back `new_cuts_in_sound` empty. Wrong if cuts differ or a new cut lands in sound.

Setup: Premiere back up at 09:42; the live helper (main checkout) had no other caller. The open project was a
1RaceClub long-form day (task folder `20261130 - 4`, F1 recording 2026-12-01 21-40-29, 72 min, Abu Dhabi
preview), with a Rough Cut copy `... — CutDeck 34faea04`. No store held it, so it was transcribed into a
copied store (`output/word_ruler/r22live/store.db`, absolute model paths in a copied config, GPU free). This
branch's `_clean_speech` ran in-process (scratch runner `cs_live.py`), every Premiere call through the live
helper; no helper restart. Dry runs read the user's project only; the apply ran on a copied `.prproj`
opened with `cmd start` (commands act on the active project).

### Result (2026-12-02): PASS. `source_gaps` is now the `clean_speech` default.

| run | cuts | skipped | CHECK markers | new cuts in sound |
|---|---|---|---|---|
| dry, source_gaps false | 20 (19 filler, 1 repeat) | 19 | 15 (11 restart, 1 near, 3 repeat) | n/a |
| dry, source_gaps true | 20, the same set | 19, same | 12 (10 restart, 1 near, 1 repeat) | n/a |
| apply, source_gaps true, on the copy | 20 | 19 | 12 added | `[]` |

The 3 dropped markers were line pairs neighbouring only because the Rough Cut removed the pause between them
(สำหรับ / สำหรับ at 1129 s, ปั๊บปั๊บ at 1692 s, จอห์น at 1788 s of the rough cut). The user's project file
was not written (mtime 00:17 unchanged). Evidence: `output/word_ruler/r22live/` (dry and apply JSON),
PREMIERE_FACTS "Clean speech in source time", helper log `cut_copy` call `a3d49043`.

Default flipped in the driver (`source_gaps` true; `speech_clean.find` keeps false for callers that pass
timeline words only). Test: the command test asserts the default; mutation (default back to false) fails it
(1 failed, 9 passed), restored, green. Related suites 531 pass; route proof 3/3. The `driver_commands.py`
size test still fails as on master (line count unchanged by this round, 1,745).

Ideal point (HKS heldout, ruler-only, from round 21): markers 0.967 → 0.409 per kept min, sum 3.013 → 2.455;
10x line 0.24. Not the 10x line. Live use score (a fresh agent with help + skill) not run yet.

This day is the first new 1RaceClub long-form day with its raw kept: when the user saves a final from it,
it is a candidate outcome day (`cutdeck.edit_distance` from a cleaned copy to the final), if the user agrees
to be handed a cleaned copy.

## User answers (2026-12-02, after round 23)

- **Particles** (ครับ, แบบ, ก็...): "it depends on the context; keeping them is fine, but sometimes they can
  also be deleted". The ruler treats a particle as neutral from now on: a user-removed particle is not a miss,
  a CutDeck-removed particle is not a wrong cut. Rounds 14-17 (particle sound) scored them as misses; that
  share of the HKS miss count is not a miss under this answer.
- **Risk accepted for an automatic cut**: "you can cut if it all saves for context of that sentence to
  understand the same". The line is meaning kept, not a precision constant: a cut is wrong only if the
  sentence no longer says the same thing. Restart first takes and repeats fit this; a cut inside content does not.
- **Reference**: score against the user's finals (not principle 1d).

Next round re-scores the round-21 default under these rules (particles neutral), written before the run.

## Round 24 (the ruler under the user's particle rule, 2026-12-02): written before any run

Question: how much of the HKS gap was particles the user may keep or cut? The user's answer (above): a
particle is neutral. Change (ruler only, flag `--particles-neutral`, off by default so earlier rounds
reproduce): a stumble whose stored words (middle inside its own part) are not empty and are all particles
is neutral: not a stumble, not a miss, counted apart as `particle_stumbles`. A plan's wrong-cut run on kept
time whose words are all particles is neutral too (`particle_cuts`). The particle list is the fixed one
from round 14 (`particle_sound.WORDS`: ครับ ว่า แบบ ก็ เนี่ย นะครับ แล้ว), not tuned here. Stumbles with
no stored word or with any other word stay stumbles. This scopes the reference by text, which the brief's
scope rule forbids for the detector; it is the user's own rule for what counts, and the detector does not
use this list.

Runs: HKS tune and heldout, rough-cut base, `default` (= `source_gaps`, now the driver default: the
`source_gaps` setting) and `default` on the raw base (the round-2 base that defines the 10x line). This
is a re-scoring of the reference, not a contrast of systems: it spends no heldout.

Predictions: misses on tune fall by 0.5 to 1.0 per kept minute (round 17: 0.96 particle removals per
kept minute, some inside larger stumbles); wrong cuts change by at most 0.01 (no default finding cuts a
lone particle). The 10x line is re-based: round-2 `default` heldout sum rescored under the rule, / 10.
Both lines are reported.

Wrong if: the identity proof (`self`) no longer scores 0 wrong / 0 misses with the flag; or misses fall
by more than the particle stumbles counted; or misses rise anywhere.

### Result (2026-12-02): the rule holds, but particles are a smaller share than predicted. Misses fall 0.40 per kept minute on tune, not 0.5-1.0.

```bash
python scripts/timeline_listen/word_ruler.py self --family hks --particles-neutral
python scripts/timeline_listen/word_ruler.py run --family hks --split tune --rough-cut aggressive --particles-neutral \
  --setting default --setting source_gaps --out output/word_ruler/r24/tune-rc.json     # and heldout; raw base: no --rough-cut
```

| HKS, per kept minute | base, setting | particle stumbles | wrong | misses | markers | sum | joins heard |
|---|---|---|---|---|---|---|---|
| tune (97.1 min) | rough cut, source_gaps (driver default) | 39 of 310 | 0.021 | 3.181 → **2.780** | 0.535 | 3.737 → **3.336** | 0.062 |
| heldout (53.8 min) | rough cut, source_gaps (driver default) | 11 of 111 | 0 | 2.046 → **1.841** | 0.409 | 2.455 → **2.250** | 0.149 |
| heldout | raw, default (round-2 base) | 11 of 111 | 0 | 2.046 → 1.841 | 0.335 | 2.381 → **2.176** | 0 |

Wrong-if checks: identity still scores 0 wrong / 0 misses on all 14 sources; misses fall by exactly the
particle stumbles (39 tune, 11 heldout), never more; nothing rises. No default finding cut a lone
particle (`particle_cuts` 0). Side effect: the planted proof now counts 1-2 fewer misses on 3 sources,
because a planted miss can land on a particle stumble, which is now neutral. The proof is only exact
without the flag; with it, planted misses should skip particle stumbles (not changed here).

Prediction missed (0.40, line 0.5-1.0): round 17's 0.96 per minute counted every removed particle,
and most sit inside a stumble that also holds other words or wordless sound, so it stays a stumble.

New 10x line under the user's rule: round-2 `default` heldout sum 2.176 / 10 = **0.218** per kept minute
(old 0.24). Today's driver default on heldout: **2.250** (wrong 0, misses 1.841, markers 0.409). Misses are
82% of what is left; 89 of the 100 heldout stumbles are not particles, and round 8 found most of those hold
no detectable word pattern.

Ideal point: 0 / 0 / 0 / 0, one call, no trip back. Today: 0 wrong, 1.84 misses, 0.41 markers, 0.15
joins heard per kept min (heldout, ruler-only), one call.

## Round 25 (first outcome reading: the user's hand pass over CutDeck's output, 2026-12-02): descriptive, NOT preregistered

Written after looking: another session (d006a062) worked with the user in round 23's copied project
(`output/word_ruler/r22live/proj/`). The user renamed CutDeck's output `r22 clean source_gaps` to
`... mine` and cleaned its first ~7.4 min by hand; that session then made `... mine finished` (an agent
pass, not the user's). No hypothesis was written first, so nothing here passes or fails; it is the
first number on the brief's outcome scale. Build = Premiere's auto-save at 09:54 (CutDeck's output,
before any hand edit: 23 removed spans from the rough cut, the 20 planned cuts). User = `mine` in the
10:19 save. Range = the user's part only (build timeline 0 to 443.3 s, the last hand removal).

```bash
python -m cutdeck.edit_distance "<auto-save 09-54>.prproj" "r22 clean source_gaps" \
  "output/word_ruler/r22live/proj/r22 clean_speech copy.prproj" "r22 clean source_gaps mine" --build-to 443.3 --final-to 412.7
# and the same from the rough cut "2026-12-01 21-40-29_Synced — CutDeck 34faea04" (--build-to 450.6)
```

| 1RaceClub 20261130-4, user's part (6.9 final min) | edits | per final min |
|---|---|---|
| rough cut → user's pass | 64 | 9.31 |
| CutDeck clean (driver default) → user's pass | **50** | **7.27** |

- CutDeck's clean saved 14 of 64 edits (22%) in this part. Range edges are matched by hand to about 2 s.
- **No CutDeck cut was undone**: the user's pass adds nothing back (0 added spans), so 0 wrong cuts on
  the 7 cuts in this part.
- The user removed 24 more spans (0.51 min, 3.5 per final minute), all at most 4.5 s: stumbles in size.
  Per the other session's notes (memory `clean-up-cut-rules`): restarts, off-mic asides, and เอ่อ
  glued to the next word.
- CutDeck's 2 CHECK markers in this part: the restart สตริน (43 s) was cut by the user; เพื่อ (327 s)
  was kept.

Ruler vs outcome: the ruler on this family (rounds 1-2) could not score 1RaceClub long-form for lack of
kept raw. This day gives one. Misses dominate here as on HKS: the user's 24 removals against CutDeck's 7
cuts. It is one day, 7 minutes, and one user pass; the brief's outcome needs the user's final save.

Next: score the rest of this day when the user's final is saved, and take the user's 24 removals here as
the first 1RaceClub tune set for a finder (restarts and glued เอ่อ first).

## Round 26 (what the user's 1RaceClub hand removals hold, 2026-12-02): written before any run

Question: round 25's user pass removed 24 spans on top of CutDeck's clean (1RaceClub 20261130-4, first
7.4 min). For each: does the copied store (`output/word_ruler/r22live/store.db`) hold a word whose middle
lies in it; does any `clean_speech` finding (all kinds, cut, marked or skipped, from round 23's dry run
with source_gaps) overlap it; and what is it, described from the words (restart = the same first word or
syllables said again within 3 s after; filler = เอ่อ/อืม/อ่า; other). Description only, no change.

Predictions: at least 18 of 24 hold a stored word (the HKS share was 93%, round 1); clean_speech
findings overlap at most 4 (HKS: about 7% of stumbles, rounds 7-12); restarts are the largest described kind.

Wrong if (for the predictions, not a system): the 24 spans do not map to source (then round 25's diff is wrong).
Use: if restarts are the largest kind and clean_speech already finds them (marked), the next round tests
`cut_restarts` for 1RaceClub on this day; if it does not find them, the next round looks at why
(source_gaps, line rules, word edges).

### Result (2026-12-02): words are there (19 of 24), but the removals are mostly asides and abandoned phrases, not restarts. 2 of 3 predictions hold.

Script: `r26.py` (scratch) over round 25's diff; rows in `output/word_ruler/r26-removals.json`.

| what the user removed (24 spans, 7.4 min) | n | found by clean_speech |
|---|---|---|
| asides and abandoned phrases ("where are you / โอเค", "ลูกกี้ถามทีมว่า...", "ยิงดูตอนดึกดึกอีกยิ่งง่วงไปใหญ่", "ก่อนจะพูดถึง / ไอ้โค้งแรก ... / เรื่องสนามนะ", "โอเคมา / ตัวนอกตัวนะ") | 16 | 2, only as the edge of a CutDeck filler cut the user widened (หืม → +"โค้งหกอ่ะ", เอ่อ → +"ก็มีรูปอยู่") |
| no stored word (breath, noise, 0.03-1.0 s) | 5 | 1 (the same widened cut) |
| filler เอ่อ at a line start | 2 | 2, both **skipped** by CutDeck (no quiet frame to cut on) |
| restart (the same start said again) | 1 | 1, marked (สตริน) |

Predictions: words held 19 of 24 (line 18: holds); clean_speech overlaps 6 (line 4: missed, because widened
cuts and skipped fillers count as overlaps); restarts the largest kind (missed: 1 of 24).

Reading: on this 1RaceClub day the misses are mostly meaning-level: talk to someone off mic, a tired
aside, a section intro dropped and started again. Round 8 described 1RaceClub stumbles the same way
(abandoned half-phrases). No line rule in `speech_clean` sees them: they are not repeats of the next line.
Two cheaper gaps: line-start เอ่อ that CutDeck finds but skips for lack of a quiet frame (the user cut
both), and the user widening a CutDeck filler cut to take the aside around it.

Next (prereg's "use" rule: restarts are not the main kind, so look at why the rest is missed): an agent
judge for 1RaceClub asides and abandoned phrases (the takes.py pattern, word ids out), which failed on
HKS particles (rounds 9-12) because particle choice is not in the text; asides are in the text. It
needs more than this one 7-minute pass: the user's finished day as tune.

User answer (2026-12-02, after round 26): line-start เอ่อ that has no quiet frame may be cut, "as long as the
words still understand or hear the same without" it. The line is the next word left whole and heard the same:
no clipped syllable, no click. Round 27 tests cutting skipped line-start fillers at the word edge under that guard.

## Round 27 (cut a filler with no quiet frame at the word edge, 2026-12-02): written before any run

Hypothesis: the user cuts fillers CutDeck skips for lack of a quiet frame (round 26: both on 1RaceClub,
and the user's answer above). Change (off by default): `speech_clean.plan(..., filler_edges=True)` cuts
such a filler (whole line or line start: the only fillers `find` reports) at its word boundary, the frame
`word_cut` already computes, instead of skipping it. No dip search (round 4's residue). Ruler setting
`filler_edges` = `source_gaps` + this.

Tune, HKS, rough-cut base, `filler_edges` against `source_gaps` (the driver default), particles neutral:
- **F1**: misses fall (any amount; HKS fillers are few).
- **F2 (next word heard the same)**: wrong cuts rise by at most 0.02 per kept minute (a cut that eats more
  than a frame of kept sound counts as wrong), and of the stumbles newly hit at most 20% leave more than a
  frame of stumble sound (round 4's residue line).
- **Guard**: joins heard rise by at most the number of newly cut fillers per kept minute (a cut on a word
  edge in sound is heard by the ruler's definition; the user accepted that when the words sound the same).
If F1, F2 and the guard pass: HKS heldout once, same lines. Also, described: does the new plan cut the 2
line-start เอ่อ the user cut on 1RaceClub 20261130-4 (round 26)?

Wrong if: `filler_edges` changes anything other than fillers that `source_gaps` skipped (cut counts of
other kinds or markers move).

### Result (2026-12-02): FAIL on tune (F2 and the guard). No heldout opened. The switch stays off.

```bash
python scripts/timeline_listen/word_ruler.py run --family hks --split tune --rough-cut aggressive --particles-neutral \
  --setting source_gaps --setting filler_edges --out output/word_ruler/r27/tune-rc.json
```

| HKS tune (97.1 min), per kept minute | plan cuts | wrong | misses | markers | joins heard | sum |
|---|---|---|---|---|---|---|
| source_gaps (driver default) | 73 | 0.021 | 2.780 | 0.535 | 0.062 | 3.336 |
| filler_edges | 118 | **0.113** | 2.770 | 0.535 | **0.659** | 3.418 |

- F1 holds, barely: 45 more filler cuts hit 1 more user stumble (misses 270 to 269; its residue 70 ms).
- F2 fails: wrong cuts rise 0.092 per kept minute (9 cuts), line 0.02.
- Guard fails: joins heard rise 0.60 per kept minute (58 edges), line 0.46 (45 new cuts).
- Wrong-if check: markers and other kinds unchanged; only fillers moved.

Reading: on HKS the user kept 44 of the 45 line-start เอ่อ CutDeck skips. Cutting them makes the
plan differ from the finals more, not less. On 1RaceClub 20261130-4 the user cut both such fillers in
their 7-minute pass, so the two shows differ, as with restarts (round 18) and particles (rounds 14-17). The
setting cuts those 2 by construction (same findings, word-boundary frames). One day is not a tune set.

Open for the user: on HKS you kept nearly every line-start เอ่อ that has no pause after it. Is that a choice
for HKS (keep them), or would you have cut them too if CutDeck had? The ruler counts a cut you would
not have made as wrong; your rule says a cut is fine if the meaning stays. If the HKS ones are fine
to cut, the wrong count here is meaning-neutral, and only the joins heard (0.60 per kept minute) remain.
