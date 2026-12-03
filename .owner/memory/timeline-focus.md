---
name: timeline-focus
status: worked
updated: 2026-12-03
---

# How CutDeck focuses a sequence's timeline before a menu, key or Bridge command

## What we know

- Premiere 27.0.0.88's Window > Timelines submenu goes stale: Premiere's own on-screen submenu, not
  only the Win32 copy, kept closed projects' timelines and never listed sequences made since, though
  their tabs were open. Re-reads, WM_INITMENUPOPUP and a real keyboard menu open (Alt+W, Up x3,
  Right) did not refresh it. PREMIERE_FACTS "Window > Timelines lists stale timelines".
- `open_sequence` (UXP) moves keyboard focus to that sequence's own timeline window, from any panel
  and with Premiere in the background. PREMIERE_FACTS "open_sequence focuses its timeline".
  `keys.run_focused` uses it since 2026-12-03.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-03 | Refresh Window > Timelines (re-read, front, WM_ENTERMENULOOP, menu-bar click) | list unchanged | failed | `output/verify-cutdeck/runs/20261203-122500-bridge-copy` |
| 2026-12-03 | Real menu open by keys (Alt+W, Up x3, Right) | the on-screen submenu itself was stale | failed | `output/verify-cutdeck/runs/20261203-124355-focus-timeline` |
| 2026-12-03 | `open_sequence` then act, no menu list | 7 focus starts, all cut the named sequence only; paste_from + paste_attributes pass live on new sequences | worked | same run |

## Retry when

- A Premiere build changes how `openSequence` treats focus (an older note, 2026-11-21, said it took
  focus away from the timeline): re-run the probe scripts' cases before trusting run_focused.
- Not live-proven through the new focus yet: the `dialog` command, `set_speed`. `multicam_cut` and
  `srt_subtitles` passed live 2026-12-03 (`output/verify-cutdeck/runs/20261203-131817-multicam-srt-focus`).
