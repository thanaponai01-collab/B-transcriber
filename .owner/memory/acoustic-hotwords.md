---
name: acoustic-hotwords
status: failed
updated: 2026-12-03
---

# Can hotwords grounded in the audio fix names without the invented speech a Whisper glossary causes? (issue 302)

## What we know

They are neither safe nor useful on the Thai CTC models. On audio with no glossary term, weight 16 writes
names out of music and unreferenced gap audio ("นอริส นอริส กาสลี่"), and weight 32 also inside unrelated
speech: the repeated-name failure of the Whisper glossary. Weights 8 and 16 add no name on 927 s of null
speech, but on the F1 window weight 8 fixes only 2 of Whisper's 9+ name misses and invents 1. The Russell
and Hamilton misses stay at every weight up to 32, because the CTC hears the same sounds Whisper wrote
("ราดเซ ล", "ราราเซล", "ละ เซล", "แฮม ปริตัล"); those need a reviewed substitution list after decoding
(`file:docs/ENGINES.md`). Even at weight 0 the CTC writes Thai-looking text over music ("สัังทำำทำทำ").
A hotword scores only as one whole `|`-delimited word (`(?<!\S)w(?!\S)` plus a prefix trie), and the CTC
emits only 60-73% of the word breaks pythainlp finds, so names it splits ("จอ์จละ เซล") never match.
A hotword path beats the acoustic path by up to its weight per name. The acoustic cost does not separate
real names from invented ones: on the window an invention cost 7.63 nats and a recovery 7.0. Both Thai CTC checkpoints have no Latin letter or digit, so this
path cannot move `wer_latin` or Latin term recall at any weight. The two Thai-capable sherpa-onnx CTC models
with Latin labels do not write the English F1 terms in Latin unaided either (0/47 each on the purity terms
vs production 2/47): dolphin small writes them in Thai script, omnilingual-asr 1B mixes stray Latin letters
into Thai words ("ladbo" for RedBull) and spells one term whole in 66. Hotwords on omnilingual were not run;
that they would only force spellings over the acoustics is inferred from ctc-hotwords-02.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-03 | Path A: pyctcdecode 0.5.0 beam search with hotwords over both Thai wav2vec2 CTC checkpoints. Window: the 15-min F1 glossary window, cut into its 130 Whisper cues. Arms: 19 in-vocabulary glossary terms, beam {20, 50, 100} x weight {0, 1, 2, 4, 8}, no KenLM. Pass line set first (`file:transcribe/eval/prereg/ctc-hotwords-01.json`): invented <= 1, chars within 5%, recovered >= 3 | Word gaps every 3.6-3.9 chars, so hotwords can match. Greedy output has 0 glossary names. Best arm (airesearch, beam 20, weight 8) changes 5 cues: recovered 2 (เซ็ตชัน -> เซสชัน, "รัส เซลล์" -> รัสเซล), invented 1 (แม็กซ์ where the CTC heard เม็ก and Whisper wrote nothing), chars +0.04%, agreement 0.998. The sakares checkpoint adds no name in any arm | failed (recovered 2 < 3) | `file:transcribe/eval/ctc_hotwords.py`, `file:transcribe/eval/prereg/ctc-hotwords-01.results.json`, `output/ctc_hotwords_302/` |
| 2026-12-03 | Post-hoc, exploratory (beam 50, weight 16 and 32), plus the CTC text at every Whisper name-miss cue | Weight 16: airesearch adds แฮมิลตัน at cue 55 (Whisper "แฮร์", CTC w0 "แฮ มิ ตัน", maybe a real Hamilton Whisper lost); sakares fixes เซ็นชั่น -> เซสชัน and invents รัสเซล at cue 87 (Whisper "แม็ก ที หนึ่ง"). Weight 32: 33-38 cues change, text degrades. Cues 26, 88, 90, 100 and 51 stay wrong at every weight | cause supported: acoustics, not the weight cap | `output/ctc_hotwords_302/posthoc_cues.txt` |
| 2026-12-03 | Path B: sherpa-onnx hotwords. All 563 assets of its `asr-models` release listed; hotwords exist only for `from_transducer`, `from_funasr_nano` and `from_qwen3_asr` | The one Thai transducer (GigaSpeech2 zipformer, `yfyeung/icefall-asr-gigaspeech2-th-zipformer-2024-06-20`) has 2,000 BPE tokens with no Latin letter or digit. funasr_nano has no Thai. Qwen3-ASR was removed for writing loanwords in Thai script. The multilingual CTC models (omnilingual-asr, dolphin) get no hotwords in sherpa-onnx | failed at the gate; no download, no adapter | `data/lang_bpe_2000/tokens.txt` of that repo; `sherpa_onnx/offline_recognizer.py` factory signatures |
| 2026-12-03 | Premise probes a-d before any sweep (prereg `file:transcribe/eval/prereg/ctc-hotwords-02.json`). a: label sets. b: hotword matching on real cues. c: both checkpoints, beam 50, weights 0/8/16/32 on null audio with 0 glossary terms in its text: 15 min of HKS talk (408 cues), CFD gold Short1-3 (65 reference cues), 22 silence gaps, the music bed (12 x 5 s). d: installs on Python 3.13.4 | a: 73/72 labels, Thai plus [UNK] [PAD] <s> </s>; no Latin, no digit. c: w8 adds 0 names on every null set; w16 adds 11 names in 4 music pieces (sakares) and 'นอริส นอริส' in a gap (airesearch), none in speech; w32 adds names in music, gaps and one HKS speech cue. Acoustic cost overlaps between inventions and recoveries on the window (7.63 vs 7.0 nats). d: pyctcdecode 0.5.0 and sherpa-onnx 2.0.3 install with --no-deps --target; kenlm 0.2.0 builds only from re-cythonized master against a copied pyconfig.h (this Python's header defines Py_GIL_DISABLED; sysconfig says 0); kenlm.Model scores an ARPA. No lmplz binary, so no Thai LM was built | premise false: hotword safety is a weight bound, not a property of CTC | `file:transcribe/eval/ctc_hotwords.py`, `file:transcribe/eval/prereg/ctc-hotwords-02.results.json`, `output/ctc_hotwords_302/null-02b.json` |
| 2026-12-03 | Weight-0 gate on the CTC models with Latin labels (prereg `file:transcribe/eval/prereg/ctc-hotwords-03.json`): sherpa-onnx `dolphin-small-ctc-multi-lang-int8-2025-04-02` and `omnilingual-asr-1600-languages-1B-ctc-v2-int8-2026-02-05`, greedy, on the 85 f1_terms items (66 terms), the CFD and Singapore reference cues for Thai CER, and the gap and music null sets | Production: Latin 2/47 on purity; both models 0/47 there. Dolphin: Latin 0/66 (5 terms in empty hyps, 61 in Thai-only text), any 7/66, Latin present in 0/66, Thai CER CFD 0.190 (sakares greedy 0.479), writes Japanese and Chinese in gaps. Omnilingual: Latin 1/66 ('dry'), Latin letters at 57/66 terms, any 2/66, 90 spurious Latin runs from stray letters inside Thai words, Thai CER CFD 0.285. CERs are over cues padded 250 ms, not comparable with harness cer_thai. Both paired Latin CIs vs production are -0.111 to 0. Setup: sherpa-onnx needs the onnxruntime.dll of `sherpa-onnx-core` beside its extension, or Windows loads System32 onnxruntime 1.17.1 and recognizer creation crashes | failed at the gate (prereg stop rule); hotwords on omnilingual not run | `file:transcribe/eval/prereg/ctc-hotwords-03.results.json`, `output/ctc_hotwords_302/latin-03-*.json` |

## Retry when

- A Thai-capable CTC model appears that writes English terms in Latin at weight 0 (Latin recall on f1_terms above production's 2/47 with a paired CI above 0, the ctc-hotwords-03 gate). Then run the ctc-hotwords-02 null sets on it with hotwords first: the weight bound found there is a property of the decoder, not of the Thai model.
- A Thai word-level LM is at hand, segmented as the CTC emits `|` (newmm keeps 92% of its breaks but finds 27-40% more) with every hotword added to the unigrams as one unit (newmm splits รัสเซล; an out-of-vocabulary unit costs -10). kenlm now builds here (see d); lmplz does not.
- Cue 55 (a Hamilton Whisper may have lost) is worth a listen if anyone revisits name proposals from the CTC.

<!-- Index line in INDEX.md, under 150 characters:
- [failed] [Acoustic hotwords](acoustic-hotwords.md) — CTC hotwords invent names from music/silence at w16, fix 2 of 9+ at w8; Latin CTCs fail w0 gate
-->
