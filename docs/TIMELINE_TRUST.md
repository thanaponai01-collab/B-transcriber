# Timeline transcript at the cut: how far to trust each word edge (2026-11-28/29)

Question: for any sequence, is each word's start and end on the timeline within a stated
tolerance of the sound, with an error bar per edge, and is speech with no word reported?
No cut audio is transcribed again at any step. Branch `timing/cut-trust` (it carries all of
`timing/judge`, which is not on master yet).

**The reference is still provisional.** Every timing number below scores against the timing
judge's agent marks (726 edges, `transcribe/eval/judge/`, judge.lock). The owner's Praat files
(`E:/Me/5.Claude/timing-judge-labels`, 26 clips) have 0 marks so far. When they are marked:
`python -m transcribe.eval.judge.praat collect`, re-lock, then `python tools/timing_options.py fit`
rescores the table and refits the bars. The judge marks only onsets after and offsets before a
pause of 100 ms or more: **edges inside running speech are not measured by anyone yet.**

## 1. Where today's error comes from (heldout, 279 marked edges, within one frame)

| Part | Measure | Result |
|---|---|---|
| Source time, stale transcript | most stored jobs predate word_align (2026-11-24) or its tuned knobs (11-28); the tool served Engine A times + `tighten` | **45.5%** vs 77.1% with CTC + snap: 32 points |
| Source time, `tighten` over CTC words | the tool re-fitted CTC-timed words to the level envelope | −6.1 points, all on ends (68.8% → 55.8%) |
| Source time, CTC + snap itself | `causes.py` on the 61 misses | placement 54 (CTC 22, snap 22, snap broke a good CTC start 10), collisions 2 |
| Text | marks with no word, VAD cuts | 5 of 279 (1.8%); wrong text: CER_thai 0.053 on the gold set (not split per edge) |
| Mapping | Premiere's own render vs the mapping (below) | 0.0 ms on a WAV render (the 21.33 ms was the AAC export's); a 150% clip +4 ms |

## 2. Mapping round trip (`tools/mapping_roundtrip.py`)

`yt` (20261124, 873 clips on A1) through `timeline_from_prproj` + `audio_clips`, each clip
cross-correlated against the owner's own render `yt las.mp4`: 812 clips checked (61 under 0.6 s
skipped), all at **+21.33 to +21.40 ms**, one constant: 1024 samples at 48 kHz, AAC priming.
Removed, the residual is ≤ 0.07 ms (0.002 frame). If the constant belongs to Premiere's playback
of AAC sources rather than to the render, every edge is 21 ms off and every bar under ~45 ms is
wrong: a WAV render settles it.

**Settled live (2026-12-01, run `output/verify-cutdeck/runs/20261201-122041-pr198-timeline-trust`,
master 7799bff3, Premiere 27.0.0.88).** Scratch sequence, A2: two PCM WAV sources, one AAC
(4-stream OBS .mp4) source, a cut through one source, and one clip at 150% speed, read with the
live `read_timeline` and rendered by `export_sequence` with Premiere's "Waveform Audio 48kHz 16-bit"
preset. `mapping_roundtrip.py`: every clip at normal speed at **0.0 ms, NCC 1.00, the AAC source
included**, so the 21.33 ms belonged to the earlier render's AAC encode, not to Premiere's playback,
and the mapping needs no offset. The 150% clip does not correlate by waveform (NCC 0.11: Premiere
keeps the pitch, the tool resamples it), so it was checked by loudness envelope (10 ms window,
source steps 1.5× the timeline's): peak 0.997 at **+4 ms** of timeline (0.12 frame).
`timeline_transcript` on that sequence: both sources `timing: "ctc"` with no retime note (job 126
new, with `start_by`; job 122 placed before word_align recorded it), 112 / 101 of 159 lines with
start / end bars, 13 holes; the 150% clip's lines at 300 + source / 1.5 s (worst 0.33 ms, rounding
of `start_s`) and its bars equal the 1× bars / 1.5 (14 of 14). The owner's projects (18 saved, 2026-11-10 on) have 0 reversed clips and
0 nested speech clips; the only real speed change is a 29× race feed. Found:
`timeline_from_prproj` infers speed 0.83–1.10 on 557 SFX clips with no speed tag (none speech).

## 3. Options on the same judge (tool view: pieces merged into Thai words)

| Option | tune w1 | heldout w1 | starts / ends (heldout) | ≤20 / 40 / 80 ms | \|err\| median / p90 | vs current, heldout (95% CI; edges better/worse) |
|---|---|---|---|---|---|---|
| Engine A only | 18.1% | 12.5% | 21.3 / 3.6 | 11 / 23 / 47% | 85 / 255 ms | −64.5 [−74.6, −54.5]; 25/176 |
| Engine A + tighten (tool before, stale job) | 41.7% | 45.5% | 61.7 / 29.0 | 43 / 51 / 67% | 35 / 215 | −31.5 [−45.0, −16.5]; 33/101 |
| Energy-only snaps on Engine A | 59.0% | 75.3% | 80.9 / 69.6 | 65 / 81 / 86% | 15 / 132 | −1.8 [−7.9, +4.4]; 27/22 |
| CTC (sakares) + snap + tighten (tool before, fresh job) | 61.3% | 71.0% | 85.8 / 55.8 | 65 / 77 / 82% | 15 / 170 | −6.1 [−15.7, +2.1]; 18/28 |
| **CTC (sakares) + snap (current pipeline)** | **67.2%** | **77.1%** | 85.1 / 68.8 | 67 / 83 / 87% | 15 / 105 | — |
| **…and `tighten` on the edges word_align left at the engine's time (`fit_to_sound`, shipped)** | **67.5%** | **78.1%** | 85.1 / 71.0 | | | +1.0 (3 heldout ends) |
| CTC (airesearch) + snap | 69.7% | 78.1% | 84.4 / 71.7 | 68 / 84 / 88% | 15 / 80 | +1.1 [−1.4, +4.0]; 13/11 |

Tune is where the options were chosen; heldout was already seen by two earlier keep decisions
(T2, T5). Per-edge confidence, 90% bars fitted on tune, checked on heldout (refitted with `fit_to_sound`). A bar is given only
to an edge with a pause beside it (100 ms of PAUSE-rule quiet within 300 ms outside the edge);
22 of 274 matched marked edges get none (a word-gap gate left 55 without one).

| Error bar | heldout coverage | mean bar | signal AUROC for "within one frame" |
|---|---|---|---|
| one constant bar | 98.8% | 167 ms | |
| CTC margin (top-1 minus top-2 log-prob at the letter) × placement | 94.5% | 85 ms | 0.52 (no signal) |
| **energy step across the edge × placement (snap / ctc / tightened / collapsed)** | **93.3%** | **62 ms** | 0.88 |
| same bars on a stale (tightened) transcript | 91.9% | 126 ms | |

**Recommendation, from these numbers:** keep the current pipeline (CTC sakares + snaps), stop
`tighten` from re-fitting CTC-timed words, re-time stale transcripts with CTC (no new ASR), and
put the energy-step × placement bar on every edge beside a pause. The airesearch checkpoint is
ahead on both splits but its heldout CI includes 0 and its edges split 13/11; energy-only is close
on heldout but 8 points behind on tune (CI below 0).

## 4. Holes: speech no word covers

Picked on tune, checked on heldout, against marked speech (onset to next offset): sound under
the PAUSE rule (skips breaths and room tone) ≥ 100 ms that no word covers. Heldout: 14 of 14
reported holes were speech, 4 of 5 wordless speech runs found; tune 26 of 30 and 7 of 10.
VAD-based detectors were noisier (precision 0.27–0.66). On real sequences the holes are a mix,
and each says which kind it may be:

| Sequence | holes | between two words (`between_words`) | holding a collapsed word (`untimed_words`) | other |
|---|---|---|---|---|
| Qatar Rough Cut | 399 (81 s) | 153 | 30 | 216 |
| `yt` 20261124 | 164 (36 s) | 60 | 17 | 87 |

8 of 8 sampled `yt` holes (spectrogram) were voiced speech with the next word's start placed
100–370 ms late inside running speech: a word-edge error of the unmeasured kind, not missing
text. "Other" holes are not characterised.

## 5. Audit and back-test (saved projects, a copy of the store, the two sources re-timed)

Flags fixed before opening the cuts. F1: sound within 20 ms of the cut (the tool's existing
`severity: "sound"`). F2: F1 and the cut inside a word by more than that edge's bar.

| Sequence | edges | F1 | faint tail | F2 |
|---|---|---|---|---|
| Qatar Rough Cut `2026-11-28 14-04-01_Synced — CutDeck 583e212f` | 3,272 | 50 | 189 | 7 |
| `yt` (20261124), the owner's final | 1,738 | 53 | 112 | 8 |
| …of which the owner's own edges (not in the agent's `clean v2` at 00:54) | 7 | 3 | 1 | 1 |

**The back-test is not passed, and it is too small to pass.** Only 7 owner-made edges had their
voice file online (older voice files are deleted; the HKS footage on G: is not mounted). Every flag
on them, from the spectrogram: (1) out at 27:04:24 on the last 12 ms of ตัวเอง's fade; (2) in at
27:04:24 exactly on ซึ่ง's onset: its CTC start is 53 ms early, outside its 25 ms bar, so F2 fires
on a tool error; (3) out at 27:32:25 on the word boundary of ที่สาม, cutting the restart
"เป็น เอ้ย เป็น" with 18 ms between words: sound at the cut, deliberate. F1 flags 3 of 7 (none an
audible clip), F2 flags 1 (a placement error).
Rough Cut F2 (7): each sits in a quiet or faint stretch while the word's engine end or early start
reaches over it: word-span errors, not cuts in speech. `yt` inherited F2 (7): 3 are real cuts inside
speech made by agent edits and kept (a held เอ่อ, between Mirror's syllables, โอเค); 4 are
word-span errors.

**Back-test on the owner's HKS cuts (2026-12-01, G: mounted; `output/backtest-20261201-hks/REPORT.md`).**
The owner's finals of 20261124-26 (YT, FB, 1-min) against the agent-built states they came from;
every flagged owner edge judged from a spectrogram of the source (rubric written first). F1: 24 of
419 owner edges are audible clips of voiced speech (**6% precision**). F2: 6/66 on the stored times,
5/42 after `transcribe.retime` (same within rater noise), and it catches only 5-6 of those 24.
**The back-test fails.** F1's sound line (floor + 6 dB, floor the 5th percentile: -61 to -65 dB) sits
under the studio's room tone: 326 of 424 flags are cuts in pauses at -45 dB or quieter. A line at
floor + 24 dB kept all 24 and cut the flags to 89 (29%), but it was found on these same edges: a
lead for a preregistered round, not a result.

**Held-out round `cut-in-sound-01` (2026-12-01, `output/cut-in-sound-01/`).** Preregistered before
any held-out edge was seen (commit 5d4e97e7 on `eval/cut-in-sound-prereg`): 8 owner-cut HKS days,
2,345 edges, 1,323 at floor + 6, a seeded sample of 400 judged blind (no levels on the pictures).
**PASS** by its own line: recall 16/16, precision 16/48 at floor + 24 vs 16/394 at floor + 6. A blind
re-judge agreed on 35 of 44 and still passes (13/13, 0.25). Fragile; see section 7 and
`transcribe/eval/judge/prereg/cut-in-sound-01.results.json` (deviations listed there).

## 6. What was built

- `word_align.retime_words` records `start_by` (snap / ctc / engine) and `end_by` (snap / engine).
- `python -m transcribe.retime MEDIA`: CTC + snaps on a stored transcript's own words, same job;
  text, cues and corrections untouched; ~45 s per 1.5 h source. One model on the GPU: not while
  a transcribe job runs. It writes the shared store, so every reader of the stored words sees the
  new times. It skips a transcript word_align already placed (`--force` re-times it anyway).
- A transcript word_align placed before it recorded `start_by` (jobs from 2026-11-24 until this
  change) is still read as word_align's: its words moved off Engine A's cue starts, which the
  engine result's `tokens_json` keeps (every earlier job has ≥ 90% of cue starts on a word start,
  every later one ≤ 7%). Which edges it placed is not known, so every edge is tightened: the same
  times as before this change.
- `timeline_transcript.build` (`premiere_timeline_transcript`), additive fields: `start_err_ms` /
  `end_err_ms` on each line and on every word in the full file (with `start_by` / `end_by`), only
  beside a pause; `cut_err_ms` on each cut edge; `holes` (with `between_words` / `untimed_words`);
  per source `timing` ("ctc" or "tightened", the latter with the retime command).
- Behaviour change, one rule for every caller (`timeline_transcript.fit_to_sound`): on a
  transcript made from now on, or re-timed, an edge word_align placed (start by snap or CTC, end
  by snap) keeps its time; every other edge is tightened, as before. `build` (`cut_words`,
  `clean_speech`, `keep_words`, `plan_pieces`, `split_pieces`) and Rough Cut read the same times.
  The HKS gates read `source_words` without a level envelope: stored times, as before. Edges inside
  running speech that word_align left at the engine's time are tightened as before; those it
  placed are not measured. Tests pass; not yet run live.
- Bars live in `cutdeck/edge_bars.json`, written by `python tools/timing_options.py fit`.
- Gates: harness experiment on a copy of the store vs eval_run 13: every paired delta 0
  (CER_thai 0.0530, cue_BER 0.333, 0 overlaps), pass. pytest 1827 passed; node 849 passed.
- Audit/back-test: `python tools/cut_audit.py` (on a copy of the store; it re-times nothing itself).

## 7. Not proven yet

- Every timing number and every bar against the owner's Praat marks (0 of 26 marked).
- Edges inside running speech: no reference marks them, so they get no bar; the hole sample
  suggests their errors reach 100–370 ms. Marking them needs a different Praat task (word
  boundaries inside phrases, not only pause edges).
- Speed-changed clips other than 150% (one clip measured live), and reversed clips.
- The word-cutting commands are each proven live once on the new times, in a throwaway project copy
  (they save the open project): `cut_words` (run `20261201-122846-pr198-cut-words`) removed the first
  เอ่อ and reported the one new cut in sound (the filler runs into the next word); `keep_words` (run
  `20261201-134724-pr198-clean-keep`) kept two lines with no cut in sound; `clean_speech` found one
  standalone filler and skipped it, the same plan as the code before PR #198 (start 19.43 vs 19.44 s).
  Not run with `apply` on material that has fillers it would cut.
- Whether to change the cut-in-sound flag: round `cut-in-sound-01` (preregistered,
  `transcribe/eval/judge/prereg/`) passed on 8 held-out owner HKS days. Floor + 24 dB kept 16 of 16
  edges that clip voiced speech (Wilson 95% 0.81-1.00) and was right on 16 of 48 flags (0.22-0.47)
  against 16 of 394 (0.04) at floor + 6. It is fragile: the lowest kept clip sits at 24.12 dB, two
  UNSURE edges at 17.0 and 22.4 dB would make it fail if they were real, and 7 of the 8 days tuned
  the +6 line and the floor clamp before. Not changed in code: it moves `cuts_in_sound`, which
  `cut_words`, `keep_words` and Rough Cut report as their goal, so it is the owner's call.
- Bars for collapsed words (2 tune edges: they get the global 165 ms) and for corrected cues whose
  words are shared out by character count (no bar: never measured).
- Holes with a word on one side or none (216 / 87): not characterised.
- Text errors per edge (no reference transcript on the timing clips).
