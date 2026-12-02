---
name: command-layer
status: open
updated: 2026-12-02
---

# Making the command table cheaper to grow and to use

## What we know

- Ruler: `file:tools/command_oracle.py` (baseline table vs candidate, same input, same moment, through
  `Jobs.premiere`; inputs from `file:tools/command_oracle_inputs.py`; strength from
  `file:tools/command_oracle_selftest.py`: held-out samples flag 145 and 148 of 150 check mutants, every miss read). Evidence:
  `file:docs/debloat/evidence/command-layer.md`.
- Owner (2026-12-02): error wording stays exact; uncalled commands stay; descriptions stay in Python.
- Marginal cost of one command (5 commits, median): 24 table lines in 4 files (validator 12, doc 5,
  entry 6, doc rows 2). Feature code median 254.
- Import time of the table is feature modules (asyncio, premiere_ui -> numpy, keys), not the table.
- 17 of 64 commands check fields in another order than their params: any params-driven check
  changes which message a doubly bad input gets.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-02 | JSON Schema per command (5 commands) | 79 differences, 1,221 messages changed, +67 ms import | failed | evidence file |
| 2026-12-02 | typed params, parse don't validate | 5 differences (null vs absent), 47 messages (order) | failed | evidence file |
| 2026-12-02 | shared check helpers (`_flag`, `_nonblank`, `_optional_ticks`) | 0 differences, -57 lines | worked | evidence file |
| 2026-12-02 | word commands to commands/words.py, shared steps | 0 differences; composites equal on recorded live data | worked | evidence file |
| 2026-12-02 | batch request (N commands, one panel turn) | 1.4% of wait per goal (median) | failed | evidence file |
| 2026-12-02 | idempotency key on writes | works; no unintended double write in logs | failed (no need) | evidence file |
| 2026-12-02 | spec hash at register_driver | works; both real skews already caught, silently | failed; build the loud refusal instead | evidence file |
| 2026-12-02 | output schemas | logged and fake results fit; 9 fake/real gaps in tests/fakes/premiere.cjs | not built (adds lines) | evidence file |

## Retry when

- A command arrives that checks fields in params order with no null-vs-absent difference: typed
  params pay off only if new commands are written that way from the start.
- Agents run many independent reads in one goal (batch gains past 10% of wait per goal).
- An unintended double write appears in the helper log (idempotency key).
