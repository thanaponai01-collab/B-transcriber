# System memory

What was tried on this system and what came of it. Read before starting a task; open the topics that touch it.

## Transcript engine

- [failed] [Second opinion from one engine](second-opinion-from-one-engine.md) — shifted or pooled decodes differ, but a vote gains only 4%
- [worked] [Windows cut at the token limit](window-token-cap.md) — 224-token cap cut dense Thai mid-word; limit 880 + loop fallback; four failed variants

## CutDeck speed

- [open] [Where a command's wait goes](cutdeck-command-speed.md) — reads -43%, transcripts -36%, select -75%, menu -68%; frame batching not worth it

## Command reach

- [open] [How agents reach a command](command-reach.md) — MCP unused; 2.29 s floor per tool call; pp.py one way in; helper queues panel calls (busy 7/8 -> 0)

## Premiere command coverage

- [open] [Internal command layer](premiere-command-coverage.md) — menus/dialogs are plain .eve text; .kys lists all 1,516 commands; LIVE-MODELLED 5; UXP sees transitions as nulls; idle clock counts own keys

## Timeline (CutDeck)

- [mixed] [Piece edge placement](piece-edge-placement.md) — 10-cut ruler; In pad 30 ms +16 pts heldout; Out pad search no gain

## Measurement

- [open] [Measure before faster](measure-before-faster.md) — post-edit distance is the outcome; gates are surrogates; HKS outcomes now in the outcome table (tools/harvest.py)
