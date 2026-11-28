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

## What the reader cannot do

- Words the ear dropped. Singapore stays 0 of 18. Read against the references, the 13 cues with
  terms show the English words simply missing, with the Thai around them intact ("ใน Racing line
  ที่สอง" came out as "ใน ที่สอง"; "ที่ไม่มี rubber เลย" as "ที่ ไม่ มี เลย"); one is a Thai
  fragment ("ไลน์"). `cer_thai` is also mostly deletions (0.028 of 0.053). Only another listen
  fixes those. The gaps are readable, though: "ใน นะ ครับ ใน" is not a sentence, so the reader can
  point at where to listen again.
- It was tested on scattered single cues. A whole transcript gives it more context; that is untested.
- The evidence is for a strong model. A small local model was already rejected as a tiebreak.

## Next steps, in order

1. Get the owner's answer on nicknames, set the confidence floor on a part of the set, then score
   on the rest. Run the reader twice to see how much one run differs from the next.
2. Second listen for dropped English: `docs/ENGINES.md` records that this same checkpoint writes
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
