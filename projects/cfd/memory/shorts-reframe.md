---
name: shorts-reframe
description: How the user reframes 16:9 CFD footage for a 9:16 Short: V2 copies cut at each switch, Scale 374 on one host, face centred, never keyframes
type: preference
status: current
updated: 2026-12-04
---
- **Where:** V1 keeps the clip at 100% (linked to A1). Framing goes on a **video-only copy on V2**, one per V1 piece,
  for every Short. *(confirmed by the user's redo, 2026-11-27: Short 3 was moved from V1 to V2 copies)*
- **Switching who is in frame:** **cut the V2 copy** at the switch and give each piece its own Motion. **Never
  Position keyframes.** *(confirmed, 2026-11-27: "on the key frame i dont want that, when i change i cut … if
  keyframe … if cut, so its complicated")* Cut V2 only, never V1/A1.
- **Shot sizes:** studio wide two-shot → Motion Scale **374**, one host in frame. Single-person close-up camera
  → Scale **241–246**. *(seen, Shorts 1–3)*
- **Placement:** face **centred horizontally** (nose at x ≈ 0.5 of the frame), nose at about **42% of frame
  height**. *(seen: the user re-set every position the agent gave; the agent had faces slightly left and high)*
  The user's CFD 99 values: Short 2, left host about [1.57, 0.29], right host about [-0.80, 0.43]. Short 3,
  left host about [1.62–1.75, 0.29–0.33], right host about [-1.04 to -1.25, 0.35–0.44]. Values depend on the
  camera and where people sit, so check a frame.
- **Who's in frame:** the host who is talking, or reacting, in that stretch; while the phone caller talks,
  a listening host. Hold a framing for one to three pieces. *(seen; the user changed several of the agent's picks)*
- **Guide placement (CFD100 Short 1, user's fix, 2026-12-04):** top of the hair on the guide's top edge (y≈191), nose centred,
  on the **last frame** of each cut; **one Scale/Position per person for the whole Short** (2nd fix, 2026-12-04: the agent's
  re-centring of cuts whose last frame was >50 px off still jumped; the user set all of a host's cuts to one value); 3rd note: the **head line** must also stay level
  through the Short — with one fixed Position the hair top ran from y −15 to 256 in Short 2, so Position y is set per cut
  (scale and x stay per person); 4th note (user: "remember the value needs to be the same if there is a same shot"): cuts of the
  same shot get IDENTICAL values, never a per-cut nudge. Same shot = same person whose head sits within ~45 px in the source
  framing; give the group the y that puts its median hair top at 191. Script: `output/cfd100_shorts/headline.py`) (the user gave the right host
  Scale 442, Position [-0.802, 0.448] in every cut). Measured: hair top ≈ face-landmark top − 0.56 × landmark face height;
  nose ≈ 600 px below the hair top. Script: `output/cfd100_shorts/reframe_guide.py`.
- **Check:** export a frame per piece and compare it with Short 1's frames.

**Why it matters:** keyframes break when the user cuts the clip later. Off-centre faces were all redone by hand.
**How to apply:** if no proven route razors only V2, give the user the cut list (times plus framing per piece),
or ask, instead of keyframing. Related: [[shorts-layout]], CFD-R7, M-5
