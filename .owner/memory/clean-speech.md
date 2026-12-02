---
name: clean-speech
status: open
updated: 2026-12-02
---

# How much of the user's hand clean-up does clean_speech do?

## What we know

The ruler is `file:scripts/timeline_listen/word_ruler.py` over `file:scripts/timeline_listen/word_set.json`
(finals saved before `cut_words` existed, 2026-11-22, so no CutDeck word cut is in them). A stumble
is a removal between two pieces of a chain, at most 4 s long, with 100 ms of sound or more (no
text). Counts per kept minute, per family: wrong cuts, misses, markers. Rounds:
`file:scripts/timeline_listen/WORD_RULER.md`. Every number is ruler-only until an outcome day (an
agent-cleaned sequence and a later user final) is scored with `cutdeck.edit_distance`.

User answers (2026-12-02):
- Particles (ครับ, แบบ, ก็...): context decides. Keeping them is fine; sometimes they can be deleted. So a
  particle is neutral: the user removing one is not a miss, CutDeck removing one is not a wrong cut.
- Risk for an automatic cut: a cut is fine if the sentence still says the same thing to a listener
  (meaning kept). A wrong cut is one that changes or loses the sentence's sense, not just any cut the user didn't make.
- Score against the user's own finals, not principle 1d.
- Line-start เอ่อ with no quiet frame (2026-12-02): cut it, as long as the words after it are still heard and understood the same without the เอ่อ.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-02 | Round 1: build the ruler; default vs fillers-only | P1/P2 exact on 24 sources; HKS heldout default 2.38 sum/min (0 wrong, 2.05 misses, 0.33 markers on kept time or a stumble), finds 1 of 111 stumbles; fillers-only separates only by markers | worked (ruler); clean_speech finds almost none of the user's removals | WORD_RULER.md round 1 |
| 2026-12-02 | 1RaceClub in the ruler | 4.5-5 kept min per half (Shorts only): under the size line | not scorable yet | same; 33 long-form finals before 11-22 are untranscribed |
| 2026-12-02 | Round 2: oracles on tune (O1 user's stumbles through word_cut.plan, O2 perfect finding + today's gate, O3 today's finding + perfect placement) | HKS sum B 3.67, O1 2.75 (but 1.96 wrong/min, joins heard 3.35), O2 4.97, O3 3.71; 76% of HKS stumbles hold a stored word | placement is the limit: the quiet-frame gate turns found stumbles into markers; word-edge cuts spill a median 240 ms into kept sound | WORD_RULER.md round 2 |
| 2026-12-02 | Round 3: where the user's stumble edges sit (620 HKS tune edges vs a shifted control) | 47.9% within a frame of the 100 ms level dip vs 16.8%; stored word edges no better than chance (120 vs 132 ms); O1's spill is the stored word start (130 ms early), not the planner; level-only matched join weak (rank 17/49) | worked (diagnostic): anchor cuts on level dips, not word edges; the old dip (325c6820, inward only, 2 frames) is not this | WORD_RULER.md round 3 |
| 2026-12-02 | Round 4: with no quiet frame, cut on the lowest level within R ms either way (`dip_ms`, off by default), perfect finding | tune passes at R 160 (sum 4.97 -> 1.99); heldout sum 2.99 -> 1.28 but 21.5% of hits leave > 1 frame of stumble sound (line 20%) | failed (residue, the 2026-11-22 failure again); heldout spent for dip vs O2 | WORD_RULER.md round 4 |
| 2026-12-02 | Round 5: where round 4's leftover stumble sound sits (45 tune hits) | 91.8% lies outside the stored words' span (O1: 97.1%), two thirds at the stumble's start | worked (diagnostic): the residue is wordless sound beside the words, not the dip | WORD_RULER.md round 5 |
| 2026-12-02 | Round 6: widen each finding over wordless sound (`wordless_ms` 100/200/400, off by default) before the 160 ms dip | residue 19.4-19.8% on tune for every W (line 15%); nothing else moves. After the fact: 55% of the leftover lies under a neighbouring stored word, which a reach must stop at | failed; heldout not opened | WORD_RULER.md round 6 |
| 2026-12-02 | Round 7: a word-level finder (`speech_clean.find_words`: fillers anywhere, n-grams said twice, char-prefix restarts), perfect placement | HKS tune: 930 findings touch 21 of 310 stumbles; misses -0.20/min, wrong +1.83/min, sum +1.19 | failed: the user's stumbles are rarely text-patterned disfluencies; not wired in | WORD_RULER.md round 7 |
| 2026-12-02 | Round 8: the floor from the user's second cuts of a source (FB/Square vs YouTube), and what the stumbles hold | HKS re-cuts: 18 of 23 (78%) of the second cut's stumbles also removed in the final (7 pairs, median 0.89); HKS stumbles are mostly discourse particles (ครับ, ว่า, แบบ, ก็, เนี่ย), 9% said again; 1RaceClub's are half-phrases, 23% with no stored word | worked (diagnostic): misses have a floor near 80% recall; the next finder must tell a removed particle from a kept one | WORD_RULER.md round 8 |
| 2026-12-02 | Round 9: an agent judge (6 Sonnet sub-agents, `judge_brief.md`, returns word ids only) on words within 5 s of kept time, perfect placement | HKS tune recall 24.5% (today 0.6%), but 7% precision: +6.77 wrong cuts/min, sum 3.71 -> 9.27 | failed: the RC-1d brief deletes ~13 particles per one the HKS user removes; needs the user's own examples or a confidence line | WORD_RULER.md round 9 |
| 2026-12-02 | Round 10: make 1RaceClub long-form scorable (survey `survey_longform.py`), and list outcome-day pairs (`outcome_pairs.py`) | 31 qualifying projects; in all 31 the A1 camera/OBS recording is deleted (only downloaded clips remain); one clean_speech outcome candidate, 20261124-4 `yt clean speech (Claude)` vs `yt` at 0.49 edits/min, direction unconfirmed | not scorable: footage gone; outcome waits on the user's label | WORD_RULER.md round 10 |
| 2026-12-02 | Round 11: the judge shown 40 of the user's own HKS removals and particle counts (examples 1001/1117, scored on 1003/1020/1112/1120) | groups 661 -> 265, recall 23.6% -> 10.9%, precision 6.4% -> 6.8%; wrong +2.55/min vs O3 | failed: examples make it cautious, not accurate; text alone cannot tell a removed particle from a kept one, or the stored word times are off | WORD_RULER.md round 11 |
| 2026-12-02 | Round 12: CTC re-time (word_align, models/wav2vec2-th-ctc.pt) of the HKS tune words (stored as 'tightened', never CTC) | user edges within a frame of a word boundary 20.6% -> 31.6% (control 13.5% -> 17.3%), median 120 -> 70 ms; judges' precision unchanged (~6-7%) | failed (b): words were mistimed, but that is not why finders miss; text-based finding on HKS closed | WORD_RULER.md round 12 |
| 2026-12-02 | Round 13: dip 160 (+ reach) placement on CTC-retimed words, perfect finding | residue 24.8-27.3% (stored words: 19.4-19.6%); wrong -0.3/min, misses +0.3/min | failed: CTC words are tighter, so word-based cuts leave more of the stumble; leftover is wordless sound, not mistiming | WORD_RULER.md round 13 |
| 2026-12-02 | Round 14: do removed HKS particles (ครับ, ว่า, แบบ, ก็, เนี่ย, แล้ว) sound different? logistic, leave-one-day-out, CTC words | AUC 0.698 (identity only 0.605); precision 17.8% at 25% recall (base 5.3%); removed ones are drawn out (425 vs 233 ms) after a pause (139 vs 64 ms) | failed narrowly (lines 0.75 AUC, 4x base); sound carries some signal, text none: a marker rule, not a cut, is the candidate | WORD_RULER.md round 14 |
| 2026-12-02 | Round 15: richer sound features (duration vs the day's norm, speech rate, level slope, repeats, cue place), logistic and boosted | boosted AUC 0.635, logistic 0.692 (round 14: 0.698) | failed: the particle sound signal plateaus near AUC 0.70 with 93 removals | WORD_RULER.md round 15 |
| 2026-12-02 | Round 16: greedy CTC decode of stumble sound under no stored word (ctc_hear.py) | letters in 43.8% of stumble runs vs 66.7% of kept gaps; positive control 79.6% (line 80%) | mostly non-speech (provisional: control 0.4 pt short); what it hears is unwritten hesitations (อ่า, อือ) and dropped ครับ tails, ~0.2/kept min | WORD_RULER.md round 16 |
| 2026-12-02 | Round 17: risk-coverage curve of round 14's particle model as a cut or marker | best precision 40% (6.5% coverage); 18% at 20% coverage; particles are 0.96 removals/kept min of 3.18 misses | failed both lines (cut 90%@10%, marker 33%@20%); nothing wired in | WORD_RULER.md round 17 |
| 2026-12-02 | Round 18: cut_restarts vs default (restarts marked), tune, both families | HKS sum 3.665 -> 3.624, wrong +0.011; 1RaceClub the one restart cut is wrong | failed (line -0.10): restarts stay marked by default for both shows | WORD_RULER.md round 18 |
| 2026-12-02 | Round 19: source time vs rough cut (findings crossing a rough-cut join) | 0 of 295 findings cross a join: every tune base is a raw one-clip timeline | not measurable; the ruler has scored clean_speech BEFORE a rough cut, production runs it after; simulate rough_cut.analyze next | WORD_RULER.md round 19 |
| 2026-12-02 | Round 20: ruler with a simulated aggressive Rough Cut before clean_speech (`--rough-cut`) | HKS B sum 3.67 -> 4.39, findings 271 -> 699 (restarts 50 -> 370), misses unchanged; O2 markers +37% | rough-cut base is now the ruler's HKS base; the rough cut makes find read lines brought together by removed pauses as restarts/repeats (0.7 useless CHECK markers per kept min) | WORD_RULER.md round 20 |
| 2026-12-02 | Round 21: speech_clean.find(source_gaps=True): line gaps measured in source, cuts on the rough cut | HKS rough-cut base: markers tune 1.17 -> 0.54, heldout 0.97 -> 0.41 (every day), misses/wrong/joins unchanged | PASSED tune + heldout + test + mutation; default flip waits on verify-cutdeck live (Premiere down after 01:09 crash) | WORD_RULER.md round 21 |
| 2026-12-02 | Round 22: clean_speech command takes source_gaps (default false), ready for the live proof | 49 related tests pass; driver_commands.py size test already failing on master (1,744 > 1,690) | plumbing; live proof pending Premiere | WORD_RULER.md round 22 |
| 2026-12-02 | Round 23: live proof of source_gaps on a 1RaceClub Rough Cut copy (in-process branch code, live helper, copied project + store) | same 20 cuts, CHECK 15 -> 12, apply on copy: new_cuts_in_sound [] | passed; source_gaps is the clean_speech default | WORD_RULER.md round 23; PREMIERE_FACTS "Clean speech in source time" |
| 2026-12-02 | Round 24: ruler with particles neutral (user's rule, `--particles-neutral`) | 39/310 tune and 11/111 heldout stumbles are particle-only; heldout driver default sum 2.455 -> 2.250, misses 1.841; new 10x line 0.218 | measured (prediction 0.5-1.0/min missed: 0.40) | WORD_RULER.md round 24 |
| 2026-12-02 | Round 25: first outcome reading, user's hand pass (~7 min) over CutDeck's clean on 1RaceClub 20261130-4 | edit_distance 9.31 -> 7.27 per final min (64 -> 50 edits, 22% saved); 0 CutDeck cuts undone; user removed 24 more spans (all <= 4.5 s) | descriptive, not prereg; one day, partial | WORD_RULER.md round 25; output/word_ruler/r22live/proj |
| 2026-12-02 | Round 26: what the user's 24 hand removals on 1RaceClub 20261130-4 hold | 19/24 have stored words; 16 asides/abandoned phrases, 5 wordless, 2 line-start เอ่อ CutDeck skipped (no quiet frame), 1 restart | described; restarts are not the gap, asides are (text-visible: agent judge candidate for 1RaceClub) | WORD_RULER.md round 26 |
| 2026-12-02 | Round 27: cut no-quiet fillers at the word edge (`filler_edges`, off) | HKS tune: +45 cuts hit 1 stumble; wrong 0.021 -> 0.113, joins heard 0.062 -> 0.659 per kept min | failed (F2, guard); HKS user keeps 44/45 such เอ่อ, 1RaceClub user cut 2/2 | WORD_RULER.md round 27 |

## Retry when

- Agent judge: with few-shot examples from the user's tune finals, or with a per-group confidence for a risk-coverage line; zero-shot RC-1d over-deletes 13:1 on HKS; few-shot (round 11) only deletes less, precision unchanged (~7%). Re-checked with CTC words (round 12): precision still ~6%. Closed on HKS.

- A text-pattern finder (line or word level): only after the stumbles are classified and the floor measured; on this set it reaches 7% of them.

- Wordless reach before the dip: not without re-timed word edges (55% of the leftover is under a neighbour word).
- Dip placement (`dip_ms`): when the residue's source is known (round 5: the words' span, 92% of it) and a fix brings it under 20% on tune; needs fresh heldout days.

- 1RaceClub long-form: the raw recordings of all 31 pre-11-22 finals are deleted; score only new days whose raw is kept until the final is saved.
- 20261119 tiw (a rough cut + a hand final, both saved): its footage is gone from disk; rescore if it comes back.
- The floor is measured (round 8, ~78-89% on 7 small HKS pairs); remeasure when a day has an independent second cut.
