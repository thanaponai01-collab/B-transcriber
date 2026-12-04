---
name: cold-open-titles
description: How CFD cold-open titles are made: pink caller / blue host text from the template .mogrt, transcribed from the user's In/Out
type: preference
status: current
updated: 2026-11-27
---
- **The user builds the cold open** on `Editing` (CFD 99: 0–16.06, six pieces of clip 06), marks it In/Out and
  leaves a sample title. The agent transcribes the marked span and puts one title per piece. *(confirmed 2026-11-27)*
- **Colour by speaker:** caller = **pink**, host = **blue**. *(confirmed: "the host is the blue one, caller is pink")*
  On CFD 99 every piece was the caller, so all five titles were pink.
- **How it was placed (CFD 99):** `place_text` from `6. ASSETS\20261111 - template.mogrt`, with `styles` on all
  4 text layers: fill #FF37F3, stroke #FFDEFD. Vector Motion scale 82. Position (0.6556, 0.315) on the close-up
  and (0.6556, 0.145) on wide shots, so the text clears the caller's head. The user's sample title was then removed.
  *(seen: the user's own pink title has a different layout, so the agent matched it on screen and didn't copy it)*
- `place_text` refuses if any clip sits later on the track: place in time order, then trim each title to its piece.

**Why it matters:** the cold open is the long form's hook; the wrong colour reads as the wrong speaker.
**How to apply:** read which speaker each piece is before choosing a colour, check one frame per title, and
put the wording through [[wording-check]]. Related: [[host-quote-style]], [[long-form-layout]]

**CFD100 (2026-12-04, agent-typed, user asleep):** 5 V5 titles at the In/Out 0-18.2 s, one per line spoken, from
the user's two samples (pink caller: light line 1 `...` + line 2 big|small; blue host: two big lines). Line 2 grows
right from the left edge: keep big + small about as long as the sample's or it leaves the frame. Retyping a two-run
line safely: Ctrl+Home, Right × bold graphemes, Shift+End, type the light run; then Ctrl+Home, Shift+Right × the
same count, type the bold run (Premiere steps ำ as its own grapheme). The first double-click after set_playhead
sometimes doesn't enter text editing (the Type tool icon lights when it does).
CFD100 wide two-host shot: the sample's pink position (Vector Motion 0.757, 0.425, scale 100) covered the
right host's face. The agent moved it to the wall right of her (0.84, 0.42, scale 66); **the user moved it
again, to the TV screen between and above both hosts**: Vector Motion (0.47-0.50, 0.24-0.30), scale 66, and
the blue host title to the left wall beside the เจ้าสัว sign (0.129, 0.217, scale 57.7). The user also put
each closing ” about 20 px after the end of line 2 (Text layer Position x 0.60-0.67, by title) and scaled
line 1 per title (66-80, line 2 80.6) so the lines balance. *(seen 2026-12-04, the user's fixes; why the TV
and not the wall: guess, the block stays centred in the 16:9 frame; ask)* Rule: CFD-R12; gate:
`tools/title_check.py`. Text layers in the template Graphic, by component index: pink 4 “, 5 ”, 6 line 1,
7 line 2; the blue host one is ordered 4 line 2, 5 line 1, 6 “, 7 ”. The ” is the “ rotated 180°.
