# Transcript engine: an ear and a reader

Design proposal, 2026-11-28. One part is measured (the reader, below). The rest is not built.

## The idea

Today one model is asked to do two jobs: hear the sound and write the right word. Every fix on
record tried to make that one model write better from inside the decode: name prompts and hotwords
(they invent speech), a second engine, a self-vote, a 3b tiebreak. All failed
(`docs/ENGINES.md`, `TODO_LEDGER.md`, `.owner/memory/`).

Split the jobs:

| Part | Job | Knows | Status |
|---|---|---|---|
| **Ear** | Sound to Thai text, word times, confidence. No prompts, no name lists. | Audio only | Engine A as it is today |
| **Reader** | Reads the whole transcript and repairs words the ear wrote wrongly: English names and terms written in Thai letters, or misheard as a Thai word. Returns span substitutions only. | The file name, the show, the season, the whole text. No audio. | **Measured, below** |
| **Check** | For a repair that changes the sound (not just the script), asks the ear how well the audio fits the new words. | Audio + the proposed words | Not built. The route exists: `ctranslate2.models.Whisper.align` scores given text against audio; its result has `text_token_probs` (fields listed from the installed 4.8.0; not yet called). |
| **Memory** | Every accepted repair is stored with the original text. A repair seen often becomes a fixed substitution for that show, applied with no model. | Past repairs | Not built. The `correction` table exists and is empty (0 rows). |

The reader is a strong language model with context: an agent, the same thing that already fixes
transcripts by hand while building cuts.

## What was measured

Set: the 85 held-out cues of the F1 term recall eval (61 English terms) and the 4 gold clips. The
reader was a fresh agent that saw only the cue text and file names: no audio, no reference, no term
list. Pass line written before the run. Everything is in `transcribe/eval/text_repair/`
(`PASSLINE.md`, the blind inputs, `edits_blind.json`, the two scorers). It is one run of one reader
(a Claude Fable 5.2 sub-agent), so the interval covers the cues, not run-to-run change.

| | Before | After repair | Pass line | |
|---|---|---|---|---|
| English terms kept in Latin (61) | 0.082 (5) | **0.377 (23)**, paired gain CI [+0.17, +0.42] | gain CI above 0, at least +0.10 | pass |
| Same, script repairs only (18 of 26 edits) | 0.082 | 0.311 | | |
| Latin runs matching no reference term | 1 | **10** | at most 3 | **fail** |
| Gold `cer_thai` (4 clips) | 0.0530 | 0.0553 (1 edit) | at most 0.058 | pass |

For comparison, the best decoder prompt reached 0.180 with 16 invented runs, or cost `cer_thai`
0.053 -> 0.077.

The 10 unmatched runs, read against the references afterwards:

- 4 are names the speaker said, which the reference has in Thai: "พี่แม็ก", "พี่จอร์จ" (twice),
  "คิมมี่". The same references write `Max` and `Oscar` in Latin, and the recorded policy says names
  are Latin only. Either nicknames stay Thai, or the owner did not touch those names when correcting.
  **Open question for the owner.** The gold `cer_thai` change is this same case (จอร์จ -> George).
- 3 fall outside the scored cue (Max, Leclerc, and "Verstappen" after a cue that ends on "Max").
  Not checkable from text.
- 2 are probably wrong: "เปรต" -> "Perez", confidence 0.4.
- 1 was there before.

Line 2 is a fail. At least 2 inventions are real, 3 are unknown, and 4 wait on the question above.
A confidence floor of 0.5 would drop both Perez edits, จอห์น -> George, and two correct repairs
(ด่า -> dive, แฮม พิวเตอร์ -> Hamilton); that floor was not chosen before the run, so it is not a result.

## After the owner's ruling (2026-11-28): nicknames are Latin too

Five references changed to match (`f1_terms.json`: purity-043, -067, -119, -122, singapore-19), so
the set is now 66 terms and the baseline is 5 of 66. A second blind reader ran with the ruling and
"replace only what was heard" added to its instructions.

| | Baseline | Run 1 (rescored) | Run 2 |
|---|---|---|---|
| Latin recall (66) | 0.076 | 0.409 (27) | 0.394 (26), gain CI [+0.20, +0.44] |
| Unmatched Latin runs | 1 | 6 | 4 |
| Gold `cer_thai` | 0.0530 | 0.0553 | 0.0553 |

- The two runs made the same 23 edits. Run 1 alone had Perez (twice) and ด่า -> dive; run 2 dropped
  all three by itself, so no confidence floor was set.
- Run 2's 3 new unmatched runs are the same in both runs and all sit outside the scored reference
  span: "Max" before purity-073, "Leclerc" before purity-112, "Verstappen" after a cue that ends on
  "Max". None is shown wrong; none is checkable from text. The line of 3 is still missed by one.
- Gold `cer_thai` moves only because the Singapore gold reference still has "จอร์จ" in Thai. Under
  the ruling that reference is the error; changing it needs a re-baseline, not done here.

## Second listen in English (2026-11-28)

Engine A decoded the same windows again with `language: en`. On Thai speech that decode is a loose
English translation, not a transcript, but the English words the speaker really said show up in it:
alone it contains 35 of the 66 terms (Singapore 16 of 19) among 252 unmatched Latin runs. A blind
reader got each cue's Thai text plus that English listen, and could now insert a term where the Thai
is missing a word. Pass line written before the English decode ran.

The numbers below are run 4. Run 3 scored about the same (43 of 66) but its instructions quoted a
Singapore test cue as the example, so it does not count; run 4 used invented examples only.
Compared with the text-only reader, run 1 rescored (run 2's instructions quoted two test nicknames).

| | Text-only (run 1) | + English listen (run 4) | Pass line | |
|---|---|---|---|---|
| Latin recall, all 66 | 0.409 (27) | **0.636 (42)**, paired gain CI [+0.11, +0.35] | gain CI above 0 | pass |
| Singapore clip (19) | 1 | **13**, gain CI [+0.47, +0.80] | at least 5 | pass |
| Purity cues (47, 17 videos) | 26 | 29, gain CI [-0.04, +0.18] | | not shown |
| Unmatched Latin runs | 6 | **8** | at most 6 | **fail** |
| Gold `cer_thai` | 0.0553 | 0.0553 | at most 0.058 | pass |
| Gold `wer_latin` (26 words) | 0.923 | 0.231 | not in the line | |
| Gold `boundary_error_rate` | 1.000 | 0.313 | not in the line | |

- **The gain is one clip.** The second listen brought back the dropped words on the Singapore minute
  (13 inserts). On the 17 other videos it made 6 inserts and a net gain of 3 terms, which is not
  distinguishable from none. Singapore recall and the gold `wer_latin` / `boundary_error_rate` are
  that same clip: one piece of evidence, not three. I read that clip's references before runs 3 and
  4, so it is not a clean test for anything I write after that.
- Unmatched runs in run 4: "Max", "Leclerc", "Late", "Qualifying" and "Monza" sit outside the scored
  reference span; "จุด Start ก่อน" is inside it and the gold reference has "จุดก่อน"; "Qualifying"
  where the reference has "Qualify". None is shown wrong, none shown right. They need a listen.
- Still missed on purity, because the English listen did not carry them or carried them outside the
  cue: Highspeed, Speed, Session, Track, Steering Wheel, Full Lock, Decreasing Radius, Run Off.
- Inserted terms are in the cue text only. The word timeline (`raw["words"]`) has no entry or time
  for them, so word-level cutting does not see them.
- The English decode ran on every window here. Decoding only the spans the reader marks is untested;
  decoding everything twice doubles Engine A's time.

## What the reader cannot do

- (Before the second listen.) Words the ear dropped. Singapore stays 0 of 18. Read against the references, the 13 cues with
  terms show the English words simply missing, with the Thai around them intact ("ใน Racing line
  ที่สอง" came out as "ใน ที่สอง"; "ที่ไม่มี rubber เลย" as "ที่ ไม่ มี เลย"); one is a Thai
  fragment ("ไลน์"). `cer_thai` is also mostly deletions (0.028 of 0.053). Only another listen
  fixes those. The gaps are readable, though: "ใน นะ ครับ ใน" is not a sentence, so the reader can
  point at where to listen again.
- It was tested on scattered single cues. A whole transcript gives it more context; that is untested.
- The evidence is for a strong model. A small local model was already rejected as a tiebreak.

## Next steps, in order

1. Done: nickname ruling applied, second run made (section above). Still open: listen to the 3
   unmatched names, and fix the Singapore gold reference with a re-baseline.
2. First test done (section above). It needs a second referenced clip with dropped English before
   it is believed: the owner would have to correct one more minute of footage. Also open: the
   unmatched runs, and limiting the listen to marked spans. Original note: `docs/ENGINES.md` records that this same checkpoint writes
   correct English when told `language: en`. That was an all-English broadcast; single English
   words inside Thai speech are untested. Re-decode only the spans the reader marks as broken, in
   English, and hand both readings to the reader. Target: Singapore above 0 of 18.
3. Check: score sound-changing repairs with `Whisper.align` and see whether the score separates the
   right ones (dive, Hamilton, pit) from the wrong ones (Perez).
4. Memory: store repairs in `correction` with a new source; build the per-show substitution list.

## Rules this crosses

- "The reconciler selects, never generates" stays true. The reader is a separate stage after
  reconcile; it generates, so every repair keeps the original text, its kind and its confidence.
- Who runs the reader is the owner's call: the session agent through a tool (no added cost, not
  automatic), or a paid API call inside the pipeline (automatic). Not decided.
