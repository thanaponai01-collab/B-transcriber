---
name: premiere-crash-after-command
status: open
updated: 2026-12-01
---

# Premiere dies after a CutDeck panel command

## What we know

- Ledger of 2026-11-25 to 11-30 (command logs of every checkout, UXP logs, Sentry, Windows events): 18 panel losses, 11 with a write in flight, none with only a read. Premiere's exit is known only for the 30 Nov runs.
- The three latest crashes share one recipe: `edit_clips` remove of a V5 still at a cut, then 13-17 ms later `build_sequence` (`into`, `import`, a PNG still) into the same slot; a single-sided Film Impact transition sits at that cut; the panel log ends at "placed at 180 ms" (next step: the read-back of ~334 clips).
- Older rows in `file:docs/PREMIERE_FACTS.md` ("Native Rough Cut, Premiere crash", "Short built piece by piece") put the fault in the UXP script engine during a garbage collection (`libdynamic-napi.dll`), at a rate of about one per 20-40 edit-and-read cycles. The 30 Nov crashes may be the same fault; no dump survived to say.

## Tried

- [failed] Replaying the exact two calls on a copy of the save from 50 s before the crash: passed twice (Premiere 33 min old; fresh Premiere, panel loaded 16 s earlier). The original died 2 of 2. So the call alone does not reproduce it. Retry with the original project folder (its recovery files) or under background load, one factor at a time.
- [worked] Crash capture in the helper (`file:cutdeck/crash_capture.py`, 2026-12-01): on a panel loss with a command in flight it keeps Premiere's Sentry folder (polled 30 s for the dump), UXP log tails and `lost.json` under `output/premiere/crashes/<time>/`. Proven live with a killed Premiere; a real crash's dump has not been caught yet.

## Next

- Read the first real capture: the dump (`external/*.envelope.acr`, minidump inside) names the faulting thread and module. Tools for the ledger and replays: `output/premiere/crash-evidence/tools/` (not in git).
- Not built: refusing an identical retry of the call that just took Premiere down.
