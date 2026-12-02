---
name: knowledge-homes
status: open
updated: 2026-12-02
---

# One home per kind of knowledge

## What we know

- `TODO_LEDGER.md` cannot be retired or renamed cheaply: 12 files under `transcribe/`, `tests/` and `uxp/` cite it (`transcribe/config.yaml` ten times), and five current docs do. It was closed to new entries instead (2026-12-02).
- `docs/research/premiere-goldens` is test data (1,000 files under `pairs/`, 624 golden JSON files), not docs. 624 of the JSON files store their own repo path (`docs\research\premiere-goldens\pairs\<case>\before.prproj`), which `tools/premiere/replay.py` resolves. 17 path lines in 11 files point at the folder.
- The JSON data files beside it are read at run time (`cutdeck/commands/dialog.py` reads `premiere-dialogs.json`), so moving them changes `cutdeck/` and owes a live proof.

## Tried

| Date | Tried | Result | Verdict |
|---|---|---|---|
| 2026-12-02 | Close the ledger with a header line, point the memory index at it, move `MAINT_LOG.md` to `docs/archive` | 13 Python and 12 panel tests that read these docs pass | worked |
| 2026-12-02 | Move the goldens to `tests/` | not a pure rename: 624 recorded files would need their stored paths rewritten | not done |

## Retry when

- The goldens are re-recorded anyway (a Premiere update): record them into `tests/` then, and change the 17 path lines in the same commit. Take test pass and skip counts first, because a wrong path gives fewer tests, not a failure.
