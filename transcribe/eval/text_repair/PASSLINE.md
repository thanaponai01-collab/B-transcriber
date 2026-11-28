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
