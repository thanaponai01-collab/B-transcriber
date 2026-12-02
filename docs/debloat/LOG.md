# Debloat decision log

| Date | Decision | Evidence |
| --- | --- | --- |
| 2026-11-29 | Count = tracked .py/.js/.cjs/.mjs/.css/.html minus `reference/`: 96,737 (product 55,723, tests 41,014). The brief's 93,000 matches no exact definition; this one is closest and excludes vendored Adobe typings, which Rule 2 needs. | `tools/debloat/count.py` |
| 2026-11-29 | Helper command logs reach back only to 2026-11-25 (10 MB roll, one backup), so 30-day usage comes from transcripts, sessions and subagents both. | `premiere_commands.jsonl.1` first line |
| 2026-11-29 | Evidence ceiling is about 10-12k product lines; the target needs about 50k. Owner chose evidence-only cuts plus four retired areas (research tools and gate scripts, flywheel and editor, unbuilt engines, SubtitleDesk) and a reported gap. | AskUserQuestion answer |
| 2026-11-29 | No agent called the CutDeck MCP server in 30 days (35,274 tool calls); Premiere work runs through `premiere_cli` and Python. 13 table commands had no call by any route. `hks_handover` also had none but the HKS skill requires it, so it stays. | `usage.py`, transcript search |
| 2026-11-29 | Golden master is per-clip harness metrics; two baseline runs matched exactly. | `golden_base_1.json`, `_2.json` |
| 2026-11-29 | Adding subagent transcripts moved 17 files from unreached to used (`hks_reels.py`, `preview.py`, `hks_piece_ends.py`, `host/components.js` among them). They stay. | `reach.json` before and after |
| 2026-11-29 | Pass 3 kill matrix runs natively on Windows (mutmut needs fork). Prototype: `transcribe/timebase.py`, 55 mutants, 0 survived, about 3 s each. | `tools/debloat/mutants.py` |
| 2026-12-02 | Command layer: error wording stays exact, uncalled commands stay (all added 11-26..30), descriptions stay in Python; desired state decided after the evidence. | AskUserQuestion answer; `docs/debloat/evidence/command-layer.md` |
