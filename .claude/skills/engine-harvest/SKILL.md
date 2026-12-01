---
name: engine-harvest
description: Run the episode harvest (tools/harvest.py, issue #256). It snapshots every day folder's Premiere saves, scores the HKS agent builds into the outcome table, and cuts caption gold clips with audio. Use when the user types /engine-harvest or asks to run the harvest.
---

# Run the harvest

Run it from the current checkout, but always write to the main checkout's store and database. A worktree
would otherwise keep its own copy:

```bash
PYTHONIOENCODING=utf-8 python tools/harvest.py --root "G:\Me\Works" --root "E:\Me\2.Tasks" \
  --store "E:\Me\5.Claude\Transcriber_v2\output\harvest" --db "E:\Me\5.Claude\Transcriber_v2\transcriber.db"
```

- It reads the drives and never writes to them. A root that isn't mounted prints `not found, skipped`.
- The first run copies about 2.9 GB of saves. Later runs copy only new saves, so a second run with nothing new prints
  `0 new`, `0 scored` and `gold: 0 folders written`.
- A project saved today is skipped as still being edited, and the next run takes it.
- Gold lands in `output\harvest\gold\<folder>\<final sha16>\` (`<n>.wav`, `<n>.json`, `manifest.json`). It is
  not in the eval gate (`transcribe/eval/goldenset/`). Only the user promotes clips into the gate.
- `--list` prints the outcome table.

Report back:
- the `snapshot`, `outcome` and `gold` total lines;
- each folder that got new gold, with its clips, cues and drop reasons;
- any root that was skipped.
