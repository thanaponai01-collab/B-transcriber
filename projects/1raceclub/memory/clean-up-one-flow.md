---
name: clean-up-one-flow
description: What "clean up the words" means on 1RaceClub: one flowing sentence (restarts, repeats, fragments and slivers cut), with numbers from the Qatar day-one pass
type: feedback
status: current
updated: 2026-11-28
---
On 2026-11-28 the agent handed over Qatar day-one v3 with only fillers cut and restarts marked. The user said: "you left
small pieces in the video, instead of cleaning them, and i want it like one flow sentence, not like repeat one".
Measured: v3 had 65 A1 pieces of 3 frames or less that the rough cut didn't have (80 wordless pieces of 6 frames or less),
left by cut_copy at joins; restarts were only markers.
Fix (v6, 42:08): one cut_words list on v3: 23 fragment lines, 24 restarts, 75 back-to-back repeats, keeping only the
ones whose both edges land on a quiet frame (58 removals, 0 new cuts in sound). Then a cut_copy removed 123 agent-made
wordless slivers of 6 frames or less. 84 repeats said inside one breath were left: their onsets are never quiet (3 of 84
under 0 dB), so a whole-frame cut would clip the word.
**Why:** principle RC-1d (one flow, no repeats). **How to apply:** for any clean-up, do the RC-1d check before
handover; cut restarts (cut_restarts) rather than mark them; remove slivers last. Two cuts can together remove both
copies of a phrase ("ปีปกติ"): read every join after the pass.

In-breath repeats (v8, 41:41): a matched splice (cut one copy's length where the sound at both ends matches) works on
about half; judge each on a re-transcribed dry-run WAV by diffing before/after text, because the window check alone
passed splices that ate a neighbour word. 39 of 84 were kept clean; 26 stutters left are REPEAT markers.
Locate in-breath repeats from the cut's own fresh transcript words (engine_result raw words of its transcribe job),
not the source-mapped words: the two ASR runs disagree on where a word is doubled. Each round finds new ones (ASR
varies), so count by the same scan each time. Qatar: 32 → 26 → 14 over two rounds.
Faster test: put the original and 4–5 splice variants of each repeat (±4 s) in one WAV with 2 s silences and
transcribe that, instead of the whole cut. A phrase said twice cuts best from the end of copy 1 to the end of copy 2.
The user edits the agent's latest copy by hand while the agent works: re-read it and compare audio before every
cut_copy, and shift planned frames by the user's edit.
