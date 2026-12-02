# Public Thai test sets as a rank-2 text reference

The gold harness has 4 clips with audio from 2 sources; its `cer_thai` MDE is about 0.029, larger
than any Thai-only headroom found (N-best oracle 0.005, 2026-11-30). A public set that neither the
engine's training nor any tuning here touched is a rank-2 reference.

## Which sets are clean for the incumbent (`biodatlab/whisper-th-medium-combined`)

| Set | Verdict | Why |
|---|---|---|
| Common Voice Thai test | not clean | the model card lists `common_voice_13_0` as training data and reports its test WER |
| FLEURS-th test | not clean or unknown | the model card lists `google/fleurs`; splits not stated |
| GigaSpeech2 Thai test | likely clean | not on the card; gated on Hugging Face (the account must accept its terms) |
| TVSpeech (`typhoon-ai/TVSpeech`) | clean for the incumbent | released January 2026 with arXiv 2601.13044, after the model; CC-BY YouTube media, 570 utterances, 3.75 h |

## Round 1 (ruler round, 2026-12-01; loop round 2): pass line, written before any run

Hypothesis: TVSpeech gives a text ruler whose MDE is at most a third of the gold set's, and our
scoring reproduces a published number, so results can be compared with the outside world.

- Ruler: CER over Thai characters on TVSpeech `test`, production config (Engine A as shipped; text
  only, no `word_align`). Both sides normalised with `pythainlp.util.normalize`, then spaces and
  punctuation removed. Unit of resampling: the YouTube video (the `audio_id` prefix), not the utterance.
- Instrument check: `typhoon-ai/typhoon-whisper-large-v3` (converted to CTranslate2, decoded the same
  way) against its published TVSpeech CER of 6.32% (arXiv 2601.13044, Na-Thalang normalisation).
- Pass line: (a) A/A difference 0 or its interval within ±0.002; (b) the paired MDE (two-sided alpha
  0.05, power 0.8, video-clustered) at most 0.010 absolute CER; (c) Typhoon large-v3 reproduces
  within 1.5 points of 6.32%.
- Wrong if: (b) fails (the set is too small or too clustered to help), or (c) fails, in which case
  our normalisation or decode differs from the paper's, and numbers here are not comparable with it.
- Descriptive only (no system change in this round): the incumbent's CER and the Typhoon large-v3 CER
  side by side. A model swap would be a later system round with its own prereg.

### Result (2026-12-01): pass on (a), (b) and (c)

570 utterances, 3.75 h, 18 YouTube videos (the id is `audio_id.rsplit('_', 2)[0]`). Production
pipeline per utterance (`run_file_job`, resident Engine A, `word_align` off, no bias prompt, fresh
scratch store). Intervals are 95% bootstraps over videos.

| Model | Thai CER | 95% interval | Notes |
|---|---|---|---|
| incumbent, beam 5 (production) | 0.1490 | [0.1173, 0.1805] | A/A byte-identical on all 570 |
| incumbent, beam 1 | 0.1595 | [0.1284, 0.1909] | the noise model for the MDE |
| `typhoon-ai/typhoon-whisper-large-v3` | 0.0604 | [0.0516, 0.0698] | published 6.32%; lower than the incumbent on 18 of 18 videos |

- (a) A/A difference 0. (b) Paired MDE for a decode-parameter change: 0.004 to 0.008 (t-based 0.0042,
  unweighted per video 0.0084), against the gold set's 0.029. For a model swap the per-video spread is
  wider and the MDE is 0.028 to 0.040. (c) 6.04% against 6.32%.
- Incumbent error buckets: deletion runs of 3 or more characters are 46% of edits (Typhoon 12%); numerals
  4.6% (the incumbent writes digits where the reference spells numbers).
- Independence: clean for the incumbent. Not independent for Typhoon: its card lists GigaSpeech2,
  CommonVoice and "Internal Curated Public Media" from the team that published TVSpeech, normalised by
  the same pipeline. The Typhoon contrast here carries a home advantage; GigaSpeech2 is not clean for
  Typhoon either. FLEURS-th is the adverse check (in the incumbent's training, not in Typhoon's card).

Rerun: `tools/tvspeech/` (`extract.py` the parquet into `$TVSPEECH_DIR/wav`, `run_pass.py` one decode,
`score.py`, `aa_mde.py`, `buckets.py`), with `TVSPEECH_DIR=output/tvspeech` and `PYTHONPATH=.`.

## Round 2 (system round, 2026-12-01; loop round 4): Typhoon large-v3 as Engine A, pass line before any run

Why a retry: large-v3 checkpoints were rejected in October on the gold set (cue_BER a confirmed
regression, `cer_thai` unresolved), before CTC re-timing existed and on references edited from the
incumbent's own output. TVSpeech is new evidence (14.9% → 6.0%, 18 of 18 videos), but it carries a home
advantage for Typhoon. The change is a YAML edit: `engines.faster_whisper.model_id` set to a
CTranslate2 conversion of `typhoon-ai/typhoon-whisper-large-v3` (float16, 128 mel bins). Nothing is tuned.

Order (stop at the first fail): kill test, adverse text, rank-1 timeline, then descriptive.

1. Kill test, gold harness, production config at 1.0.3, scratch store, both engines.
   Pass: no gated signal is a confirmed regression. A confirmed regression rejects the swap per
   `CLAUDE.md`; if TVSpeech and the gate then disagree, the user decides. Typhoon's gold errors are
   bucketed: convention (numerals, ๆ, spaces) or substance.
2. Adverse text, FLEURS-th test (in the incumbent's training data, absent from Typhoon's card).
   Same scorer as TVSpeech, bootstrap over speakers if ids allow, else utterances.
   Pass: Typhoon's CER is lower, with the 95% interval of the difference below 0.
3. Rank 1, the edge ruler on the 10 HKS days, both engines at 1.0.3 in separate store copies, 30:60.
   An edge whose piece has no word under one engine counts as a miss for that engine.
   Pass (non-inferiority): the pooled change, Typhoon minus incumbent, has a 95% day-bootstrap lower bound
   of at least -3 points, and no more than 7 of the 10 days are worse.
4. Descriptive, not gated: Latin term recall on the 61 owner-corrected terms (`eval/f1-term-recall`),
   speech that VAD heard but no cue covers on the HKS sources, RTF and peak VRAM on a long file.

Wrong if: 1, 2 or 3 fails. If all pass, the swap goes to the user as a decision (accuracy against
speed and VRAM), with these numbers. No baseline is set and nothing is merged here.

### Result (2026-12-01): fail at step 2, swap not supported

1. Gold harness at 1.0.3, 4 clips: no confirmed regression, but every point estimate is worse for
   Typhoon (`cer_thai` 0.0507 → 0.1064 [−0.010, +0.148], cue_BER 0.318 → 0.465 [−0.040, +0.349], both
   unresolved). On the three Thai-only clips its extra edits are spaces; on the singapore clip it writes
   English terms in Thai script ("Start" → สตาร์ท, "Sprint Race" → สปรินเรส), where the incumbent drops them.
   Pass by the line, weak as evidence.
2. FLEURS-th test (1021 utterances): incumbent 0.0679 [0.0607, 0.0759], Typhoon 0.0935 [0.0850, 0.1030];
   Typhoon minus incumbent +0.0256 [+0.0210, +0.0306]. Fail. Post hoc (not a pass line): Typhoon spells
   numbers out where FLEURS writes digits; on the 801 utterances with no digit in the reference the two
   tie (+0.0010 [−0.0017, +0.0036]).
3, 4: not run (stopped at the first fail).

Post hoc on TVSpeech, utterances where neither engine wrote a digit (328): incumbent 0.1239, Typhoon
0.0623. So the TVSpeech gap is not a numeral convention: on in-the-wild audio the incumbent drops speech
(deletion runs are 46% of its edits). On clean read speech the two engines tie.

RTF 0.105 → 0.148 (1.4× slower); VRAM about 4.8 → 7.0 GB in use.

Retry when: Typhoon's numerals and Latin terms are normalised to the project's rules (digits and Latin
script) before scoring, so the comparison is on words rather than conventions; or the user's material
shows the incumbent dropping speech the way TVSpeech does.

## Round 3 (system round, 2026-12-01; loop round 5): the engine VAD threshold, pass line before any run

Why: on TVSpeech, 46% of the incumbent's edits are deletion runs of 3 or more characters, and Typhoon
in the same pipeline drops far less, so the audio carries the words. If the engine's own VAD pass
(`engines.faster_whisper.vad_threshold` 0.35) marks soft or noisy speech as silence, those words are
never decoded.

- Options, picked on tune only: engine `vad_threshold` 0.35 (production), 0.20, 0.10. The top-level
  `vad_threshold` is left alone (it does not touch this whole-file engine). Nothing else changes.
- Split by video, fixed before any run: the 18 video ids sorted, odd positions tune, even heldout (9 and 9).
- Tune bar: the best option must beat 0.35 on tune by at least 0.008 CER (the MDE for a small change);
  otherwise heldout is not opened and the round ends with no change.
- Pass line on heldout, opened once with the tune winner against 0.35: (a) the paired change in Thai
  CER has a 95% video-bootstrap interval below 0 and at least 6 of 9 videos improve; (b) gold harness at
  1.0.3 shows no confirmed regression on any gated signal; (c) the HKS edge ruler (rank 1, 10 days, 30:60,
  both arms at 1.0.3 in separate stores, an edge with no word counted as a miss) has a pooled change with a
  95% day-bootstrap lower bound of at least -3 points.
- Also reported, not gated: insertion runs (a lower threshold could decode noise as words) on TVSpeech,
  and cue count on the HKS sources.
- Wrong if: the tune bar fails, or (a), (b) or (c) fails.

### Result (2026-12-01): fail at the tune bar, no change

Tune (9 videos, 249 utterances): 0.35 0.1379; 0.20 0.1387 (−0.0008 [−0.0016, 0.0000], 0 better, 3 worse);
0.10 0.1384 (−0.0005 [−0.0015, +0.0008], 1 better, 2 worse). Deletion-run characters 4,089 in all
three arms; insertion runs 357 → 408 / 386. Output text changed on only 4 and 5 of 249 utterances.
Heldout not opened.

Correction after the run (explain the number): the knob was mostly inert on this route. `run_file_job` passes
the ingest VAD spans (top-level `vad_threshold`, 0.35) to the engine as `speech_spans`
(`transcribe/pipeline/run.py` ~185, `transcribe/engines/faster_whisper.py` ~600), and the engine then
windows on those, not on its own VAD. The stored speech spans are identical in the 0.20 and 0.10 arms. So this
round does not rule VAD out; it shows only that `engines.faster_whisper.vad_threshold` is nearly a no-op when
ingest spans exist. The `config.yaml` comment saying ingest VAD never touches this engine is stale.
Retry when: the same round with the top-level `vad_threshold` (the one that sets the spans), after checking
that the stored spans change between arms.

## Round 4 (system round, 2026-12-01): the ingest VAD threshold, pass line before any run

Why: round 3 changed the engine's own `vad_threshold`, which is a near no-op when ingest spans exist.
The spans come from the top-level `vad_threshold` (0.35). Checked before writing: in the production run
(`A.db`, 570 utterances) the speech spans cover a median 86% of each utterance's audio, under 80% on 30%
of them, so the spans can be hiding speech.

- Options, picked on tune only: top-level `vad_threshold` 0.35 (production, the existing `A` run), 0.20,
  0.10. Also 0.02 as a headroom probe: it is not a candidate to keep, it says how much any VAD change could
  gain. Nothing else changes; `engines.faster_whisper.vad_threshold` stays 0.35.
- Check before scoring: an arm counts only if its stored speech spans differ from production on at least
  20% of tune utterances and its median coverage rises. An arm that fails this is reported as inert, not scored.
- Split, tune bar and pass lines: as round 3 (same 9/9 video split; best kept option must beat 0.35 on tune
  by at least 0.008 CER, else heldout stays closed; heldout lines (a), (b), (c) unchanged).
- Also reported, not gated: deletion-run and insertion-run characters, median span coverage per arm.
- Wrong if: the tune bar fails, or (a), (b) or (c) fails. If 0.02 also fails to cut deletion runs, the VAD
  is ruled out as the cause of the dropped speech.

### Result (2026-12-01): fail on (a), no change

Span check (tune, ingest only): 0.20, 0.10 and 0.02 change the spans on 90%, 94% and 98% of utterances;
median coverage 0.83 → 0.87 / 0.96 / 0.97. The knob took effect this time.
Tune (9 videos, 249 utterances): 0.35 0.1379; 0.20 0.1355 (+0.0024 [−0.0033, +0.0052], 3 better, 3 worse);
0.10 0.1265 (+0.0114 [+0.0025, +0.0172], 5 better, 1 worse); 0.02 0.1274 (+0.0105). Two videos carry 660 of
the 0.10 arm's net 740 characters. Deletion-run characters 4,089 → 3,531 (−14%); insertion runs 357 → 482.
0.10 cleared the 0.008 tune bar, so heldout was opened once.
Heldout (9 videos, 321 utterances), 0.35 → 0.10: 0.1575 → 0.1556, +0.0019 [−0.0002, +0.0047], 6 better, 2 worse,
1 tied. Deletion-run characters 8,285 → 8,005 (−3%); insertion runs 485 → 567. (a) fails: the interval holds 0.
(b) gold harness: output byte-identical to production on all 4 clips; their spans already cover 95-99% of the
audio, so the gold set cannot see this change. (c) not run, since (a) failed.

What it says: the ingest VAD hides a little speech, and even near-total coverage (0.02) gains at most about
0.011 on tune. Most of the incumbent's dropped speech on TVSpeech is lost inside the decoder, not before it.
Retry when: a fix targets decoder-side drops (segment filters, the hallucination filter on VAD silence,
or a different engine); a VAD change alone is not worth another round.

## Round 5 (system round, 2026-12-01): Typhoon large-v3 retry with numerals scored as words, pass line before any run

Why: round 2 failed at FLEURS on a numeral convention (Typhoon spells numbers out where FLEURS writes digits),
and round 4 showed the incumbent's dropped speech is lost in the decoder, which an engine swap is the
direct fix for. Nothing new is decoded for steps 1-2: the round 2 outputs are re-scored.

- Numeral rule, applied the same way to the reference and to both engines' outputs before the round 1
  scorer: Thai digits map to Arabic; every digit run (commas inside it dropped, a decimal point read as
  "จุด") becomes Thai number words (`pythainlp.util.num_to_thaiword`). Nothing else changes.
- Latin terms cannot be normalised: the project writes names and terms in Latin script, and Typhoon writes
  them in Thai script (round 2, gold singapore clip). They are counted and reported, never scored away.
- Seen before writing: on FLEURS utterances with no digit in the reference the engines tie
  (+0.0010 [−0.0017, +0.0036]); on TVSpeech with no digit in either output the incumbent is 0.124 and Typhoon
  0.062. Step 2's line is therefore set knowing roughly where it will land; it is weak evidence, and step 3
  (the user's cuts) is the deciding line.

Order (stop at the first fail):
1. Gold, already run at 1.0.3 (round 2): no confirmed regression. Re-scored with the numeral rule, descriptive.
2. FLEURS-th test, numeral rule, 1021 utterances. The incumbent trained on FLEURS, so the line is
   non-inferiority: the upper end of the 95% interval of Typhoon minus incumbent is at most +0.005.
   Bootstrap over utterances (primary) and sentence ids (sensitivity).
3. Rank 1, the edge ruler on the 10 HKS days at 30:60, both engines at 1.0.3 in separate store copies (the
   incumbent's is `r1/build/store.db`). An edge whose piece has no word under one engine is a miss for it.
   Pass: the pooled change, Typhoon minus incumbent, has a 95% day-bootstrap lower bound of at least −3
   points, and no more than 7 of the 10 days are worse.
4. Descriptive: TVSpeech with the numeral rule; Thai-script English terms in Typhoon's HKS output; speech that
   VAD heard and no cue covers on the HKS sources; RTF 0.105 → 0.148 and VRAM 4.8 → 7.0 GB (round 2).

Wrong if 2 or 3 fails. If both pass, the swap goes to the user as a decision (accuracy against 1.4× time,
2 GB more VRAM, and Thai-script English terms that would need a fix), with these numbers.

### Result (2026-12-01): fail at step 2, swap not supported

1. Gold: unchanged from round 2 (no confirmed regression; every point estimate worse for Typhoon).
2. FLEURS-th, numeral rule (`tools/tvspeech/numwords.py`), 1021 utterances: incumbent 0.0631 [0.0563, 0.0709],
   Typhoon 0.0664 [0.0593, 0.0744]; Typhoon minus incumbent +0.0032 [+0.0006, +0.0060] by utterance,
   [−0.0004, +0.0069] by sentence id. Upper end over +0.005: fail. Per utterance 341 better, 348 worse, 332 tied.
   The rule cut the gap from +0.0256 to +0.0032.
3, 4: not run (stopped at the first fail).

Post hoc (not a pass line): the residual is split between utterances with a digit somewhere (+0.0053, 182
characters; readings such as years differ from the rule's) and utterances with none (+0.0024, 220 characters).
So it is not only a convention. The incumbent trained on FLEURS, which this line cannot separate from accuracy.

What it says: on clean read speech the two engines are within about half a point once numerals are scored as
words; Typhoon's lead is on in-the-wild audio (TVSpeech), where it also has a home advantage. Neither public set
can settle the swap. Retry when: a rank-1 reference on the user's material exists (the HKS edge ruler run with
both engines, step 3 here, is the cheapest; it needs about 80 minutes of GPU), and the user accepts the costs
(1.4× time, about 2 GB more VRAM, Thai-script English terms).

## Round 6 (2026-12-02): re-rank the decoder's top 5 with a Thai CTC model

Prereg `prereg/nbest-ctc-01.json` with amendment 1 (after an adversary review, before any arm was
scored); result `prereg/nbest-ctc-01.results.json`. On tune, the top-5 beam oracle cuts whole-set T2
CER by 0.0125 (a lower bound: 66 seam utterances held at production text), but always taking a lower
rank is worse and the decoder's own margin is 0.007 per token. A Thai wav2vec2 CTC score (numerals
spelled out, spaces and out-of-vocabulary characters removed, ties to the lowest rank) picks better
than rank 1 in every arm. The best, the airesearch checkpoint mixed half and half with Whisper's
log-prob, gives 0.1093 to 0.1053 (-0.0040 [-0.0048, -0.0026], 6 videos better, 1 worse), with
insertion runs 132 to 118. That is under the 0.009 tune bar (the T2 whole-set MDE), so heldout stayed
closed. No change; the per-video signs (6 better, 1 worse, 2 same, best of six arms on the same nine videos) are not a resolved effect.

