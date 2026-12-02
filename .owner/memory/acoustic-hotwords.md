---
name: acoustic-hotwords
status: failed
updated: 2026-12-03
---

# Can hotwords grounded in the audio fix names without the invented speech a Whisper glossary causes? (issue 302)

## What we know

They are safe at moderate weights but fix little. CTC beam search with hotwords (weight up to 16) changes
at most 7 of 130 cues and moves character count by 0.1%. In this window Whisper misspells at least 9 names.
The preregistered best arm fixed 2, both names the CTC had split across a word gap (เซ ส ชั่น, ราส เซล).
The Russell and Hamilton misses stay at every weight up to 32, because the CTC hears the same sounds Whisper
wrote ("ราดเซ ล", "ราราเซล", "ละ เซล", "แฮม ปริตัล"). Those are spellings of what the speaker said, so they
need a reviewed substitution list after decoding (`file:docs/ENGINES.md`). Weight 32 starts corrupting text:
33-38 cues change, with partial names like "เรดบู" and "นอราเซล".
Both Thai CTC checkpoints and the only Thai sherpa-onnx transducer have no Latin, so none can move
`wer_latin` or Latin term recall.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-03 | Path A: pyctcdecode 0.5.0 beam search with hotwords over both Thai wav2vec2 CTC checkpoints. Window: the 15-min F1 glossary window, cut into its 130 Whisper cues. Arms: 19 in-vocabulary glossary terms, beam {20, 50, 100} x weight {0, 1, 2, 4, 8}, no KenLM. Pass line set first (`file:transcribe/eval/prereg/ctc-hotwords-01.json`): invented <= 1, chars within 5%, recovered >= 3 | Word gaps every 3.6-3.9 chars, so hotwords can match. Greedy output has 0 glossary names. Best arm (airesearch, beam 20, weight 8) changes 5 cues: recovered 2 (เซ็ตชัน -> เซสชัน, "รัส เซลล์" -> รัสเซล), invented 1 (แม็กซ์ where the CTC heard เม็ก and Whisper wrote nothing), chars +0.04%, agreement 0.998. The sakares checkpoint adds no name in any arm | failed (recovered 2 < 3) | `file:tools/ctc_hotwords.py`, `file:transcribe/eval/prereg/ctc-hotwords-01.results.json`, `output/ctc_hotwords_302/` |
| 2026-12-03 | Post-hoc, exploratory (beam 50, weight 16 and 32), plus the CTC text at every Whisper name-miss cue | Weight 16: airesearch adds แฮมิลตัน at cue 55 (Whisper "แฮร์", CTC w0 "แฮ มิ ตัน", maybe a real Hamilton Whisper lost); sakares fixes เซ็นชั่น -> เซสชัน and invents รัสเซล at cue 87 (Whisper "แม็ก ที หนึ่ง"). Weight 32: 33-38 cues change, text degrades. Cues 26, 88, 90, 100 and 51 stay wrong at every weight | cause supported: acoustics, not the weight cap | `output/ctc_hotwords_302/posthoc_cues.txt` |
| 2026-12-03 | Path B: sherpa-onnx hotwords. All 563 assets of its `asr-models` release listed; hotwords exist only for `from_transducer`, `from_funasr_nano` and `from_qwen3_asr` | The one Thai transducer (GigaSpeech2 zipformer, `yfyeung/icefall-asr-gigaspeech2-th-zipformer-2024-06-20`) has 2,000 BPE tokens with no Latin letter or digit. funasr_nano has no Thai. Qwen3-ASR was removed for writing loanwords in Thai script. The multilingual CTC models (omnilingual-asr, dolphin) get no hotwords in sherpa-onnx | failed at the gate; no download, no adapter | `data/lang_bpe_2000/tokens.txt` of that repo; `sherpa_onnx/offline_recognizer.py` factory signatures |

## Retry when

- Pair a Thai-capable CTC model that has Latin characters (sherpa-onnx `omnilingual-asr-1600-languages` or `dolphin` CTC, after checking its tokens and its Thai CER) with pyctcdecode hotwords. That could move Latin recall, the real gap (#95). It is the only untried combination here.
- A KenLM wheel builds on Python 3.13 for Windows and a Thai word-level LM is at hand. This round tested hotwords alone.
- Cue 55 (a Hamilton Whisper may have lost) is worth a listen if anyone revisits name proposals from the CTC.

<!-- Index line in INDEX.md, under 150 characters:
- [failed] [Acoustic hotwords](acoustic-hotwords.md) — CTC hotwords safe but fix 2 of 9+ name misses (same sounds heard); sherpa-onnx has no Thai+Latin hotword model
-->
