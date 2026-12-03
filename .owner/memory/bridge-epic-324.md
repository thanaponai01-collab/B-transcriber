# CutDeck Bridge full potential (issue 324)

Status: open. Plan only, 2026-12-03: `docs/plans/bridge-epic-324/PLAN.md` on branch `plan/bridge-epic-324`.

What was tried, live on a scratch copy with a separate probe plugin beside v0.1 (Premiere 27.0.0.88):
- Suite3 + ColorGrade: loads, ColorGrade ref works, 19 Adjust params listed. Values on a graded clip untried.
- `uif.window.<Panel>` through `cmd.run`: moves panel focus with Premiere in the background, no foreground change. Bare Timelines on a focused timeline switches sequence; `.0.0` forms of Timelines/Program do nothing; Color Controls.0.0 opens a floating window.
- Batch of N verbs in one `Update()`: 50 no-ops 15.6 ms vs 520 ms single. Not atomic: earlier ops stay applied when op k fails. Same-tick reads are stale.
- Callbacks: `Update()` runs on a thread pool; `SetTimeDisplay` once per frame from many threads; no ParameterValueChanged/ColorGrade/AppMode/marker callbacks seen.

Found, not yet fixed (model plus code reading, not reproduced live):
- client: a pipe closed after the request is reported `unavailable`, which falls back to the menu, so a command can run twice (PR C1).
- plugin: the pipe thread's wait after a failed expire has no deadline, and `disconnect()` frees the bridge while `update()` may hold it (PR S1, TLA+ in `design/tla/`).

Retry when: before writing any v0.2 C++, re-read PLAN.md "What stays unproven". The "10.45 ms per action" figure is one tick wait for a no-op, not an action's confirmed effect.
