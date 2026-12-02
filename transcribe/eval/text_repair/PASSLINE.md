# Text repair stage: pass line (written 2026-11-28, before any corrector ran)

Stage under test: after decoding, a strong language model reads the hypothesis text plus the file
name and returns span substitutions (misheard or Thai-spelled F1 names and terms -> Latin). It never
sees the audio or the reference.

Pass, all three:
1. All-61 Latin term recall: paired delta vs `baseline.json` has a 95% CI lower bound above 0, and
   the point gain is at least +0.10 (baseline 0.082).
2. Spurious Latin runs on the 85 items: at most 3 (baseline 1; the decoder prompt lever made 16-43).
3. 4-clip gold `cer_thai` with the repaired cues: at most 0.058 (baseline 0.0530, gate band
   max(2%, 0.005)).

Known ceiling, stated first: any-script recall is 0.246 and Singapore is 0/18 in either script, so a
script-restoring pass alone cannot pass line 1 by much. A pass needs repaired mishearings.

# Second listen in English: pass line (written 2026-11-28, before the English decode ran)

Stage under test: Engine A decodes the same windows again with `language: en`. The blind reader gets
each cue's Thai text plus the English-decode words over the same time span, and may now also insert
an English term the Thai text dropped. It still sees no reference and no term list.

Compared with run 2 of the text-only reader (`repair2_all.json`: 26 of 66, 4 unmatched). Pass, all:
1. All-66 Latin recall: paired delta vs run 2 has a 95% CI lower bound above 0.
2. Singapore: at least 5 of 19 (run 2: 1).
3. Unmatched Latin runs: at most 6.
4. Gold `cer_thai` with the repaired cues: at most 0.058.
