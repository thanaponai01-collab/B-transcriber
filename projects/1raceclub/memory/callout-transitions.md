---
name: callout-transitions
description: Which Film Impact transition the user puts on each kind of callout, and why each stays its own head-only transition
type: fact
status: current
updated: 2026-11-29
---
Read from the saved "mine short" (Qatar Q3 Short), 2026-11-29; meaning confirmed by the user ("all my effects
relate to the story … glitch is for me for the radio"). All sit on the **callout layer only** (V5), never on
holds, cam or feed; each on the callout's **head only** (incoming side), **10 frames** (0.333 s):

| Callout | Transition | Match name | Why (story) |
|---|---|---|---|
| A lap time or sector number (1:21.870, 1:21.695, SECTOR 2 −0.248) | **Pull Motion** | `AE.AE_Impact_Pull` | a number snaps in: "look at this time" |
| The timing tower (fight for P3) | **Travel Motion** | `AE.AE_Impact_C-Push` | the order sliding in: positions, who is where |
| A team-radio box | **Glitch** | `AE.AE_Impact_Glitch` | a radio transmission cutting in (user: "glitch is for the radio") |

**Each transition is individual, never merged** (user, confirmed): when two callouts touch on the same track
(radio 24.97–31.57 then radio 31.57–40.8), a transition dropped on the edit becomes one transition shared by both
clips. The user's is on the incoming clip's head only (saved: HasIncomingClip true, HasOutgoingClip false). Do the same:
one transition per callout, at its start, never centred on the cut between two callouts.
**Route (live-proven 2026-11-29 on this Short):** `premiere_add_transition` with `at_start: true`, `single_sided: true`, `alignment: 0`, `duration_ticks` = 10 frames. Without `single_sided` a callout touching another gets one merged transition; with `single_sided` but no `alignment` Premiere hangs it on the previous clip's end. Both glitches then matched the user's pixel for pixel ([PREMIERE_FACTS](../../../docs/PREMIERE_FACTS.md) row on setForceSingleSided).
**The user's Travel Motion settings** (from the 15:02 auto-save; no route writes them, set them in Effect Controls): Type 1 (default 0), Bounces 2 (default 4), **Angle 90** (default 0); the rest default. Pull Motion and Glitch are at defaults.
**How to apply:** every callout gets the transition its kind calls for; nothing on a callout that doesn't carry
the story. See [shorts-rules.md](../shorts-rules.md) §5, [qatar-short-user-fixes](qatar-short-user-fixes.md).
