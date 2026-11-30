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
