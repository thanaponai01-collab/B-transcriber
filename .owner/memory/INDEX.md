# System memory

What was tried on this system and what came of it. Read before starting a task; open the topics that touch it.

## Transcript engine

- [failed] [Second opinion from one engine](second-opinion-from-one-engine.md) — shifted or pooled decodes differ, but a vote gains only 4%
- [worked] [Windows cut at the token limit](window-token-cap.md) — 224-token cap cut dense Thai mid-word; limit 880 + loop fallback; four failed variants

## CutDeck speed

- [open] [Where a command's wait goes](cutdeck-command-speed.md) — reads -43%, transcripts -36%, select -75%, menu -68%; frame batching not worth it

## Command reach

- [open] [How agents reach a command](command-reach.md) — MCP unused; 2.29 s floor per tool call; pp.py one way in; helper queues panel calls (busy 7/8 -> 0)

## Premiere crashes

- [open] [Premiere dies after a panel command](premiere-crash-after-command.md) — remove-then-build recipe 3 times, exact replay passed twice; helper now keeps Premiere's crash data (output/premiere/crashes)

## Premiere command coverage

- [open] [Internal command layer](premiere-command-coverage.md) — menus/dialogs are plain .eve text; .kys lists all 1,516 commands; LIVE-MODELLED 5; UXP sees transitions as nulls; idle clock counts own keys

## Timeline (CutDeck)

- [mixed] [Piece edge placement](piece-edge-placement.md) — 1RaceClub In pad 30 +16 pts; HKS edges follow another rule (3,188 edges), HKS pads fail heldout

## Rough Cut

- [open] [Apply engines](rough-cut-apply-engines.md) — clone razor vs In/Out+Extract vs Add Edit+batch on 1,407 cuts; Add Edit failed (30-50x slower)
- [open] [Rough Cut presets](rough-cut-presets.md) — pause ruler on the user's hand cuts; aggressive 16.9 vs standard 23.8 edits/min (vertical 1RaceClub); HKS not scorable yet

## Word clean-up (CutDeck)

- [open] [clean_speech against the user's hand clean-up](clean-speech.md) — word ruler built 2026-12-02; default finds 1 of 111 HKS heldout stumbles, 0 wrong cuts, 10x line 0.24/min; 1RaceClub not scorable (raw recordings deleted); round 3: user cuts at level dips (48% vs 17%), not word edges; round 4 dip placement failed heldout on residue (21.5% > 20%); round 6 wordless reach did not lower it (stored word edges are the cause); round 7 word-level finder reaches 7% of stumbles; round 8: floor ~80%, HKS stumbles are discourse particles; round 9/11 agent judge (zero- or few-shot) stays at ~7% precision, also on CTC-retimed words (round 12): text finding on HKS closed; round 14: removed particles are drawn out (AUC 0.70 from sound); round 21 source_gaps PASSED heldout; round 23 live-proved it, now the clean_speech default

## Measurement

- [open] [Public Thai test sets](public-thai-test-sets.md) — TVSpeech rank-2 ruler (MDE 0.004-0.008); Typhoon large-v3 re-probe failed on FLEURS
- [open] [Measure before faster](measure-before-faster.md) — post-edit distance is the outcome; gates are surrogates; HKS outcomes now in the outcome table (tools/harvest.py); round 1 (2026-12-01): no gate validated, none removed
