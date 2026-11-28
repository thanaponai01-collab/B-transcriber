# Gold-set source videos (contamination guard)

**Why this file exists** (docs/archive/HANDOFF_ONE_ENGINE.md §3.4): the gold set is a
**test** set. The moment fine-tuning starts (Phase C), no clip in this
directory — nor any clip from the **same source video** — may enter training
data, even if the training clip covers a different time range. Silent
contamination here would invalidate the regression gate without anyone
noticing. Phase C's data-engine tooling (`tools/make_finetune_set.py`, not
yet built — TODO_LEDGER) must read this file and refuse any training
candidate whose source matches a row below.

Provenance was reconstructed from commit messages (`git log`), since no gold
JSON stores a source field. Where a relationship is stated below without a
`CONFIRMED` tag, it was **not** independently verified against the user's raw
footage — treat it as the conservative default (assume distinct source) but
double-check with the user before relying on it for a real fine-tune
exclusion decision.

| Gold clip | Source video | Status |
|---|---|---|
| `Bangkok Festivals_CT6_Short1_D5` | `SOUND FINAL.mp3` / `SOUND FINAL mine.srt` raw interview — intro teaser 0:00-0:15 + main occurrence 27:37-33:35 | **CONFIRMED** (commit `4e87034`/`6543249`); media trimmed to 45.96 s and reference cut to its first 10 cues on 2026-10-07: the original 71.6 s ran past the reference, and the reference's last two cues (after 45.9 s) did not match the audio |
| `Bangkok Festivals_CT6_Short2_D1` | same `SOUND FINAL` raw interview — ~48:55-50:10 | **CONFIRMED** (commit `4e87034`, same interview as Short1_D5) |
| `Bangkok Festivals_CT6_PeterWolf` | same `SOUND FINAL` raw interview — 23:43-27:23 | **CONFIRMED** (commit `4e87034`, explicitly trimmed to avoid overlapping Short1_D5/Short2_D1's ranges above) |
| `Bangkok_Festivals_orchestra_sections` | Bangkok-Festivals-themed footage, added independently (commit `2378d3f`) | Unconfirmed whether this is the same raw interview as the three rows above (no "CT6" tag, added separately) — **treat as its own exclusion group by default**, verify before assuming independence |
| `Short1` | `20260713 - CFD 90` project export folder (`.../5. EXPORTS/audio/Short1.mp3`) | **CONFIRMED** (Phase C step-1 probe, 2026-08-05: sha256 byte-identical to the user's `F:\Me\Works\20260713 - CFD 90\5. EXPORTS\audio\Short1.mp3`) |
| `Short2` | same `20260713 - CFD 90` project export folder (`Short2.mp3`) | **CONFIRMED** (same probe, sha256 byte-identical) |
| `Short3` | same `20260713 - CFD 90` project export folder (`Short3.mp3`) | **CONFIRMED** (same probe, sha256 byte-identical) |
| `shorts` | `F:/Me/Works/20260917 - CFD 95/5. EXPORTS/audio/shorts.mp3`, with user-corrected `shorts_mine.srt` | **CONFIRMED supplied pair** (2026-09-17). Used to diagnose trailing-word caption splits; this is now a development/regression sample, not an untouched holdout. Relationship to older CFD source episodes is unverified. Exclude this source from fine-tuning. |
| `หายไปนานเลย กลับมา DCA ต่อ ｜ 26 Month Update ｜ Wealthy 40 - [j6IECK-D-D8]` | standalone finance-vlog YouTube upload (commit `9705e70`), first 2 min | Distinct creator/channel from the Bangkok Festivals rows — no overlap expected. **Full source video also confirmed present** at `D:\YT DLP\yt-zero-touch-clean\downloads\...[j6IECK-D-D8].mp4` (Phase C step-1 probe, 2026-08-05) — its `.th.srt` there is a raw yt-dlp auto-caption, not a hand-recut, so it was never a usable Phase C candidate regardless of contamination. |
| `yt t1 singapore first min` | `E:\Me.Tasks61011 - 3. EXPORTS\yt t1 singapore.mp4` (F1 Singapore GP analysis, Thai + English terms), first 60.2 s, hand-edited by the owner (`mine first min_yt t1 singapore.srt`, cues 1-24, cue boundaries edited too) | **CONFIRMED** supplied pair (2026-10-12). Audio is a 16 kHz mono WAV cut; the rest of the video has no hand-corrected reference. Exclude this source video from fine-tuning. |

**Exclusion groups for Phase C tooling:** `{Short1_D5, Short2_D1, PeterWolf}`
is one group (same raw interview — exclude ALL THREE if any one is
suspected to overlap a training clip's source). `{Short1, Short2, Short3}` is
a second group — same `20260713 - CFD 90` project, sha256-confirmed — so a
training candidate from that project folder (including `Short4.mp3`, which
has no gold-set counterpart but lives in the same folder) is **not**
automatically clean; verify it isn't a re-edit of an already-frozen clip
before ingesting. Every other row is its own singleton group until proven
otherwise.

## F1 term-recall cues (`transcribe/eval/termset/f1_terms.json`)

The `purity-*` items are 61 owner-corrected Engine A cues (purity review, 2026-11-27) from 17
1RaceClub videos under `E:\Me\2.Tasks\` that are also in the footage pseudo-label pool. **Owner
decision (2026-11-28): exclude the cue spans plus a 2-minute margin, not the whole videos.** A training
clip from one of these videos is refused if it overlaps `[start_ms - 120000, end_ms + 120000]` of any
item with that `source`; the file itself is the span list. The rest of each video stays usable. Same
speaker and episodes, so this eval reads somewhat optimistic for a model fine-tuned on that footage.
The `singapore-*` items are the `yt t1 singapore first min` gold clip above (whole source excluded).
