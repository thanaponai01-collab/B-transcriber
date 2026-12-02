---
name: acoustic-hotwords
status: failed
updated: 2026-12-03
---

# Can hotwords grounded in the audio fix names without the invented speech a Whisper glossary causes? (issue 302)

## What we know

They are safe but fix almost nothing. CTC beam search with hotwords never invents speech: text stays
99.8% identical and character count moves by 0.1% at most. It also cannot fix the names Whisper gets wrong.
In this window the speaker says "ราเซล" and "แฮมบริตัน", and the acoustic model hears the same sounds. A boost
grounded in the audio cannot change sounds the speaker made, so the misses are spelling, not hearing.
That points back to the rule in `file:docs/ENGINES.md`: fix names after decoding, with a reviewed
substitution list. Both Thai acoustic paths we have also lack Latin, so neither can move `wer_latin` or
Latin term recall.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-03 | Path A: pyctcdecode 0.5.0 beam search with hotwords over both Thai wav2vec2 CTC checkpoints. Window: the 15-min F1 glossary window, cut into its 130 Whisper cues. Arms: 19 in-vocabulary glossary terms, beam {20, 50, 100} x weight {0, 1, 2, 4, 8}, no KenLM. Pass line set first (`file:transcribe/eval/prereg/ctc-hotwords-01.json`): invented <= 1, chars within 5%, recovered >= 3 | The model writes word gaps every 3.6-3.9 chars, so hotwords can match. Greedy output has 0 glossary names. Best arm (airesearch, beam 20, weight 8) changes 5 cues: recovered 2 (เซ็ตชัน -> เซสชัน, "รัส เซลล์" -> รัสเซล), invented 1 (แม็กซ์ where Whisper heard nothing but the CTC heard เม็ก), chars +0.04%, agreement 0.998. Of the window's 7 Whisper name misses (ราเซล x3, รัสเซีย, รัสเซลล์, แฮมบริตัน, เซ็นชั่น) it fixes none. The sakares checkpoint adds no name in any arm | failed (recovered 2 < 3) | `file:tools/ctc_hotwords.py`, `file:transcribe/eval/prereg/ctc-hotwords-01.results.json`; emissions and sweeps in `output/ctc_hotwords_302/` |
| 2026-12-03 | Path B gate: sherpa-onnx with hotword biasing needs a Thai model. The only one found is the GigaSpeech2 zipformer (`yfyeung/icefall-asr-gigaspeech2-th-zipformer-2024-06-20`, 663 MB release tarball) | Its 2,000 BPE tokens hold no Latin letter and no digit, so it writes every English term in Thai script, the failure that removed `qwen3_asr` | failed at the first gate; no download, no adapter | `data/lang_bpe_2000/tokens.txt` of that repo |

## Retry when

- A Thai acoustic model with Latin in its vocabulary appears (CTC or transducer). Then hotwords could move Latin recall, which is the real gap (#95).
- A KenLM wheel builds on Python 3.13 for Windows and a Thai word-level LM is at hand. This round tested hotwords alone, and an LM may shift the beam more.
- Never to fix names Whisper misspells but hears right. That is a substitution-list job.

<!-- Index line in INDEX.md, under 150 characters:
- [failed] [Acoustic hotwords](acoustic-hotwords.md) — CTC hotwords invent nothing but fix 0 of 7 name misses; no Thai sherpa-onnx model has Latin
-->
