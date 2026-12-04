# System memory

What was tried on this system and what came of it. Read before starting a task; open the topics that touch it.

## Before 2026-11-28

- [closed] [TODO_LEDGER](../../TODO_LEDGER.md) — 55 dated entries on engine probes, metrics, cue splitting and early CutDeck, each with its verdict; closed to new entries 2026-12-02

## Repo layout

- [open] [One home per kind of knowledge](knowledge-homes.md) — ledger closed, not retired (code cites it); goldens stay in docs/research until re-recorded (624 files store their own path)

## Transcript engine

- [failed] [Second opinion from one engine](second-opinion-from-one-engine.md) — shifted or pooled decodes differ, but a vote gains only 4%
- [worked] [Windows cut at the token limit](window-token-cap.md) — 224-token cap cut dense Thai mid-word; limit 880 + loop fallback; four failed variants
- [failed] [CTC aligner model](ctc-aligner-model.md) — Dolphin CTC (Thai CER 0.19 vs 0.48) times words no better: judge tune 67.9 → 67.5%
- [failed] [Acoustic hotwords](acoustic-hotwords.md) — CTC hotwords invent names from music/silence at w16, fix 2 of 9+ at w8; Latin CTCs fail w0 gate

## CutDeck speed

- [open] [Program Monitor frames via Transmit](transmit-fast-frame.md) — probe 2026-12-03: exact pixels at the exact tick, but no push in the background (user setting) and set_playhead to fresh frame p50 64 ms (Premiere render)
- [open] [Where a command's wait goes](cutdeck-command-speed.md) — reads -43%, transcripts -36%, select -75%, menu -68%; frame batching not worth it

## Command reach

- [open] [How agents reach a command](command-reach.md) — MCP unused; 2.29 s floor per tool call; pp.py one way in; helper queues panel calls (busy 7/8 -> 0)
- [worked] [Focusing a timeline](timeline-focus.md) — Window > Timelines goes stale (Premiere's own menu too); open_sequence focuses the named timeline, live 2026-12-03

## Command table

- [open] [Cheaper to grow and to use](command-layer.md) — oracle at 0 differences; shared check helpers and a words family built; schema, typed params, batch, idempotency key, spec hash not worth it

## CutDeck Bridge

- [open] [Bridge full potential, issue 324](bridge-epic-324.md) — probes a-d live 2026-12-03 (Suite3/ColorGrade reads, background panel focus, non-atomic batch, callback threads); plan with C1/S1 bug fixes first

## Premiere crashes

- [open] [Premiere dies after a panel command](premiere-crash-after-command.md) — remove-then-build recipe 3 times, exact replay passed twice; helper now keeps Premiere's crash data (output/premiere/crashes); first dump read 2026-12-02: WININET called a pointer that was not code, 9 ms after a read began; no scripting thread or napi frame on the faulting stack; the call is a completion callback for 95 bytes, the exact size of the list_project WebSocket frame, after 55 idle min; 56 idle min alone did not reproduce it (7 runs on a small project, two Premiere starts); untried: an HKS project with media

## Premiere command coverage

- [open] [Internal command layer](premiere-command-coverage.md) — menus/dialogs are plain .eve text; .kys lists all 1,516 commands; LIVE-MODELLED 5; UXP sees transitions as nulls; idle clock counts own keys

## Timeline (CutDeck)

- [mixed] [Piece edge placement](piece-edge-placement.md) — In pad 30 +16 pts (1RaceClub); shot-change rule and HKS pads failed, CTC swap unscored (moves ~10% of edges); ceiling unmeasured

## Rough Cut

- [open] [Apply engines](rough-cut-apply-engines.md) — clone razor vs In/Out+Extract vs Add Edit+batch on 1,407 cuts; Add Edit failed (30-50x slower)
- [open] [Rough Cut presets](rough-cut-presets.md) — aggressive beats standard on vertical 1RaceClub; smaller pads fail; HKS now countable, presets not separable there

## Word clean-up (CutDeck)

- [open] [clean_speech against the user's hand clean-up](clean-speech.md) — word ruler built 2026-12-02; default finds 1 of 111 HKS heldout stumbles, 0 wrong cuts, 10x line 0.24/min; 1RaceClub not scorable (raw recordings deleted); round 3: user cuts at level dips (48% vs 17%), not word edges; round 4 dip placement failed heldout on residue (21.5% > 20%); round 6 wordless reach did not lower it (stored word edges are the cause); round 7 word-level finder reaches 7% of stumbles; round 8: floor ~80%, HKS stumbles are discourse particles; round 9/11 agent judge (zero- or few-shot) stays at ~7% precision, also on CTC-retimed words (round 12): text finding on HKS closed; round 14: removed particles are drawn out (AUC 0.70 from sound); round 21 source_gaps PASSED heldout; round 23 live-proved it, now the clean_speech default

## HKS covers

- [mixed] [Static-person finder](static-person-finder.md) — thumb motion failed (rank 0.55); MediaPipe lip gap AUC 0.83; hks_still_people finds 86% tuning / 74% holdout of the user's studio covers but flags 65% of studio time; eye check stays

## Measurement

- [open] [Timing references](timing-references.md) — no user-made timing reference yet: Praat 1 point in 35 files; caption tracks hold no clean user re-timing (CFD99 ~5 cues)

- [open] [Public Thai test sets](public-thai-test-sets.md) — TVSpeech rank-2 ruler (MDE 0.004-0.008); Typhoon re-probe failed; decoder drops ruled out; CTC re-rank of top-5 -0.004, under the bar
- [open] [Measure before faster](measure-before-faster.md) — post-edit distance is the outcome; gates are surrogates; HKS outcomes now in the outcome table (tools/harvest.py); round 1 (2026-12-01): no gate validated, none removed
- [partial] [Text repair after decode](text-repair-after-decode.md) — blind reader 0.08 -> 0.39 Latin recall; English second listen 0.64 (one clip carries it); unmatched line failed
