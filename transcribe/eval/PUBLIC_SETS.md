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
