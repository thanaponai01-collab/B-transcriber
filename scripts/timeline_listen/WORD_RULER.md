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
