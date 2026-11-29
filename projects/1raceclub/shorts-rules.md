# How to edit a 1RaceClub Short: principles and rules

The working memory for editing the user's F1 Shorts (TikTok, YouTube Shorts, Reels), learned from the user on
2026-11-21 (the Ferrari, Russell/Antonelli, Max-vs-everyone and Turn 14 Shorts). The evidence, step by step, is in
[workflow-log.md](workflow-log.md). Read this file before editing a Short.

**How to read it.** A **principle** is the reason, and it carries over to any footage. A **rule** is how the
principle is applied today, and it can change. Values (109%, −12 dB, 740 px) are examples, not presets
(user: "not copy everything I do… understand why"). Status: **confirmed** = the user said so;
**seen** = read from the user's own timeline; **guess** = inferred, still to confirm.

## 0. The one principle: watch time

**Judge every second by whether it keeps the viewer watching longer.** Anything that only delays the next real
moment goes. *(confirmed, 19:45: "look at the principle of making the audience watch longer")*
Most rules below are this principle applied to one case.

## 1. Pick the story

| Principle | Rules today | Status |
|---|---|---|
| One self-contained moment that needs no context, with a setup, a peak and a payoff | pick it while cutting the long video; 20–45 s so far | seen |
| Controversy is a top pick: something people will argue about | team orders, a radio row, a driver told "no", one driver clashing with everyone | confirmed |
| Verify from the footage which incident each line is about before cutting it | the agent took the 17:20 moment as "the Alpine incident"; the real one was at the start of the session | confirmed (user's cut) |
| The thing the user reacts to can be seconds **before** the reaction | search back from the incident, not only around it: Russell's debris flicked up ~5 s before he hit the wall (user: "rewind 5 seconds from there") | confirmed (2026-11-22) |
| A breakdown Short (the user explaining a race on the board) carries its own context: **what happened → why → result** | open on the moment, then the setup before it, the reason, the outcome. The first LV GP build was good lines in a row and read as "storytelling, I don't understand it" (user: "I want to have context first … why, what") | confirmed (2026-11-25) |

## 2. Open

| Principle | Rules today | Status |
|---|---|---|
| The first 1–2 s must stop the scroll; the opener can be anything that keeps people watching | the peak moved to the front (Ferrari, Max's contact with Russell, Hamilton at T14); or the real source moment itself (the Russell radio) | confirmed |
| When the user names the line and the shot for the hook, that is the opener | Russell wall: "ไปชนอะไรไม่รู้พี่จอร์จครับ" over the debris shot first, the wall hit after (user: "I need that first … I want that shot first") | confirmed (2026-11-22) |
| A title says the story in a few words, for sound-off viewers | yellow or white hook title over the hook only, ending **on a cut** | confirmed (colour, end on cut) |
| Title wording: **driver code + what happened** | the 3-letter code, then the event in Thai: "RUS ชนกำแพง" (the user's rewrite of the agent's "รัสเซลชนอะไร?!") | confirmed (2026-11-22) |
| The title names **what the hook shows**, not the story that comes later | Qatar: hook = Russell's lap, so "RUS เร็วจัด", not the Kimi-radio "ANT โวยทีม" the agent wrote ([memory](memory/qatar-short-user-fixes.md)) | seen (2026-11-29) |

## 3. The speech

| Principle | Rules today | Status |
|---|---|---|
| Every beat is a whole sentence; never cut mid-word | edges in real pauses, set from the audio envelope (10 ms), not from ASR word times (~0.1 s off) | confirmed |
| Say each point once (M-4) | cut a repeated explanation; **cut a repeat at the repeated words** (start the next piece after "รัสเซลบอก"), don't drop the content | confirmed |
| Don't announce or list what's coming: show it | the "with Norris once, with Russell once, Alpine early on" line felt too long to hold, so cut straight to each actual problem | confirmed |
| End where the context of the story closes in the user's own telling | not at a later payoff; a closing joke is a good last line | confirmed |

## 4. The picture

| Principle | Rules today | Status |
|---|---|---|
| The face carries the take; F1 pictures carry the facts | face on top, F1 picture below, with the **chin above the seam at ~740 px** (feed bottom-anchored, filling 743–1920); face-cam y is reset per Short (0.257 / 0.273) | confirmed |
| Face only when it's the user's opinion or taste, or when nothing on screen is about the story | full-frame face (y 0.5) on jokes and reactions ("ยุบหนอพองหนอ ใจเย็น", "ถอยดีกว่า ไปยูเทิร์นดีกว่า", the MVP line) | confirmed |
| The F1 picture fills the whole bottom part | seam (~742 px) to the bottom edge, full; **never a dimmed or blurred still with a smaller box over it** (user: "I don't like the blackout … I want it to be full at the bottom part") | confirmed (2026-11-22) |
| A held still per spoken line, showing exactly what's being said | **frame holds from the synced live feed**, a new hold per line; moving F1 video **at most 3 s**, only where motion is the point. **As little video as possible: a Short with no F1 video is fine** (user: "I want the least video as much as possible … even if we don't have video, that's okay") | confirmed (copyright + "use that footage"; least-video 2026-11-22); Qatar Short 2026-11-29: the user replaced even the 2 s of hook motion with holds, and kept one hold while the topic continued ([memory](memory/qatar-short-user-fixes.md)) |
| **The picture moves with the talk**: never one framing held for a whole block (user 2026-11-25: "seeing the action, not just stay there") | each clip under the face gets a slow push-in or pan towards what the line is about (the car, the graph line, the circled spot): Motion keyframes on scale, anchor and crop top at the clip's start and end (`set_param` with `at_ticks` = media time). It moves the frame, not the footage, so it does not count toward the 3 s of moving F1 | confirmed (the ask, LV GP 2026-11-25); **overridden for the Qatar Short 2026-11-29: "no zoom on the bottom part"**: holds static, no push-in. Ask before adding a move again |
| A move must not drift off the content | when the source itself pans or zooms inside a clip (the user's board moving), an animated frame lands on black or the board toolbar: use a hold of the clip's framed first frame there. Keep frames off the board toolbar (stream y ≤ ~905) and the F1 / F1 TV bugs | seen (LV GP Shorts, 2026-11-25) |
| Use the synced footage that's already in the project, never a render | put the synced feed clip itself on the timeline with its In at the moment (as the user does: slip it left/right, or pick a range from the source); frame it with Motion; slow-mo with Premiere's speed. No ffmpeg-rendered clips or PNGs cut from the source file (user: "instead of rendering … you just copy the footage from the base … I already synced it") | confirmed (2026-11-22) |
| **Always keep the raw footage** | the synced source clip stays on its track (V4) under every part; holds and crops go on the tracks above it, never in its place (the panel's Add Frame Hold works this way: the clip under it stays whole) | confirmed (2026-11-22: "always keep the raw footage") |
| Holds are CutDeck frame holds, kept with the project | the panel's Add Frame Hold: a sequence-size `CutDeck_Hold_<ms>.png` (transparent above the seam) in `<project folder>\CutDeck\` beside the .prproj, imported to the CutDeck > Frame Holds bin, placed on the track above the clip | confirmed (user: "export to … alongside the Premiere project file"; the user's own holds on Russell wall v5) |
| Frame each hold on what proves the line, not the centre | shift the window to the evidence (two cars, the glowing wheel, the TURN label); scale by the **source's real size** (109% for 1080p = 163.5% for the 1280x720 feed) | confirmed ("check the frame") |
| Nothing from a lower layer shows through (user 2026-11-22, Max interview: "the layer behind shouldn't be seen") | an overlay (zoom, crop, hold) must cover its whole panel: let it run past the frame edges and the bottom, and 1–2 px over the seam; a crop at exactly 1080 px wide left a 2 px strip of the raw feed. Check by rendering the frame with the raw layer on and off: they must be identical | confirmed |
| Label who is who when a still shows several cars | 3-letter codes (RUS / ANT) on the still | seen |

## 5. Cropped assets (radio boxes, tower rows)

| Principle | Rules today | Status |
|---|---|---|
| Blow up the piece of broadcast graphic that proves the line | radio caption box cropped (e.g. L83 T43 R5 B36) and enlarged ~333%; a tower row cropped and enlarged | confirmed |
| A callout is a hold, cut, then cropped | capture a frame hold at the moment, cut it to the line, Motion-crop it to the box and scale it; a new hold when the box changes (Max's line, then the team's reply) (user: "just capture, cut that hold, then crop it, and that's it") | confirmed (2026-11-22) |
| Crop **only the part that's needed** | one tower row (e.g. "8 HAM +1.506"), not the whole table; table crops on the left. **Only what the line says**: "21.8" = Antonelli's 1:21.870 box alone, not the Russell box beside it; "sector 2" = the SECTOR 2 cell alone (user 2026-11-29: "if I mention 21.8 don't add other thing") | confirmed |
| All cropped assets on **one layer** | V5 (Russell wall v5: holds on V5, crops on V6, because the user's holds took V5) | confirmed (layer number seen) |
| Keep assets in the **safe zone of every platform** | union of TikTok / Shorts / Reels UI on 1080x1920: keep inside **x 60–890, y 250–1561** (top bar, bottom caption and music bar, right action buttons; Shorts has the widest right column). Check it on a rendered frame with the box drawn; under the seam that leaves y 742–1561 for a box | confirmed (user 2026-11-22: "remember the safe zone, don't forget about it"; bottom raised from the agent's 1440 to 1561 by the user 2026-11-23, matching their own boxes; x and top are still the agent's) |
| A radio line shows the radio box itself, with its caption, blown up (user 2026-11-29: "show the visual more, like radio"); the caption may appear outside the cut's range, so capture the frame where it is complete | confirmed |
| A radio box arrives as a hit the eye follows | **Glitch transition** (Film Impact `AE.AE_Impact_Glitch`, 9 frames) on the box's head, starting on the same frame as the F1 radio notification sound | confirmed (2026-11-29: "glitch is for the radio") |
| Every callout's transition says what kind of fact it is | **Pull Motion** (`AE.AE_Impact_Pull`) on a time or sector number, **Travel Motion** (`AE.AE_Impact_C-Push`) on the timing tower, Glitch on radio; 10 frames, on the callout layer only; **one per callout on its head, never one shared across two touching callouts** ([memory](memory/callout-transitions.md)) | confirmed (2026-11-29) |

## 6. Text

| Principle | Rules today | Status |
|---|---|---|
| One colour per text role | hook title **yellow** (255,234,0) **or white** with a dark outline (Russell wall v5, user: "white is fine too"); **white** = subtitles | confirmed (white title 2026-11-22) |
| Text must stay editable | a Premiere **Text layer** (Graphic), never a PNG; the agent copies the user's own Text layer and changes only the words with `edit_text` (it types in the Program Monitor; live-proven on Russell wall v5) | confirmed |
| The title copies the user's own title exactly: settings and position | copy the user's Text clip (it carries font, outline, size and place; the API can't read the style, so never rebuild from Basic Title). Russell wall v5: bold white, dark outline, centred **just above the seam** (text bottom ~y 700, clip Motion scale 200 at (0.5, 0.102), text layer y 0.637), inside the safe zone (user: "look at the text I replace on top of your text … exact setting and the position as well") | confirmed (2026-11-22) |
| Text ends on a cut | trim the title to the cut it belongs to; no frames hanging past it. **The title is the text that starts on the Short's first frame**; subtitles and driver labels may end anywhere | confirmed (title definition: user 2026-11-23) |
| Words organise a breakdown (user 2026-11-25: "use some word to organize the storytelling") | short chapter words copied from the user's title Text clip, each ending on a cut ("พานที่ 1", "พานที่ 2", "มายด์เกม"); a list the user speaks gets numbered labels on each item ("1 ชาร์จแบต", "2 สลิปสตรีม", "3 Overtake Mode") | confirmed (ask); wording is the agent's, to confirm |
| Translate English radio into natural Thai, one short phrase at a time, on screen exactly while spoken | Prompt-Medium 100, white, black stroke 8, just below the seam | seen (Russell Short) |
| Subtitles from an .srt in one call | `premiere_srt_subtitles` with `style` 1 (the project's saved Style **1RC Subtitle**, made once by the user with Create Style from their subtitle; a new project needs it again), `track` (the subtitle layer), `position` [0.5, -0.0423], `scale` 112.5: lands exactly where the user's subtitles sit (y 819-913). Split long lines in the SRT first: a line over ~700 px wraps upward | seen (live 2026-11-22 on scratch) |
| Translate fully; never shorten or paraphrase to fit (user 2026-11-22, Max interview) | a line too long for the frame is **cut into two subtitles at a natural break, timed to the words** (e.g. "บอกตรงๆ" → "ผมไม่ได้สนใจเลย"), not reworded shorter | confirmed |
| Channel spellings of names | จอร์จ, คิมิ | seen |

## 7. Sound

| Principle | Rules today | Status |
|---|---|---|
| A sound marks each new reason to keep watching, under the voice | Dramatic-Vine boom at the start of each new incident, **~3 frames ahead** of the line (−12 dB on Russell wall); Qatar: one boom 3 frames before **each lap-time callout** (Pull Motion), −15 dB, none on the tower or radio boxes | seen (Qatar 2026-11-29) |
| Announce a radio | F1 Radio Notification (−9 dB) on each radio caption; the real radio boosted (+9 dB) when it plays | seen |
| A meme sound colours a reaction | auughhh (−27 dB), fahhh (−51 dB): low on purpose, still audible | confirmed |
| Set SFX levels by ear against the voice, not by a fixed dB | a file mastered too loud goes very low | confirmed |

## 8. Brand and copyright

| Principle | Rules today | Status |
|---|---|---|
| **No F1 logos anywhere visible** | the F1 / F1 TV bug, the F1 REPLAY tag, the F1 mark on the tower: crop them out, or remove them from the hold (smooth fill from the surroundings), or blur **smoothly** (feathered, no hard box) | confirmed |
| Sponsors are fine | TAG Heuer on the name badge, liveries, track ads stay | confirmed |
| Broadcast video kept to a minimum | holds, moving F1 ≤ 3 s. **Only the race broadcast counts**, not an interview or press-conference clip whose footage is the content | confirmed (race-only: user 2026-11-23) |

## 9. Timeline conventions

| Rule | Status |
|---|---|
| Layers: V1 YT stream layout (on, under the face), V2 face cam (rotation 90), V3 me-with-data (off), V4 F1 synced feed (raw, always kept), V5 frame holds, V6 cropped assets, V7 title text; A1 voice, A2–A6 off (duplicate and silent streams, cam, data), A7 SFX, A8 radio SFX | seen (Russell wall v5, 2026-11-22; earlier Shorts had V4 hold, V5 crops, V6 title) |
| **Copy the rough cut and work from there** (all layers and 6 audio tracks come along), don't rebuild from items | confirmed |
| All Shorts of an episode live in one 9:16 timeline, each parked after the last, exported by In/Out over that Short only. **An empty stretch of the timeline is the parking between two Shorts** | confirmed (gap = boundary: user 2026-11-23) |
| Zero gaps inside a Short | confirmed |
| A Short cut from the long video's `yt` timeline (no synced feed): V1 stream composite (raw, kept), V2 cam on, V4 = a copy of V1 framed on the board area, V5 holds, V7 text | seen (LV GP Shorts, 2026-11-25) |
| A block the user pastes in arrives raw (cam off, unframed): give it the same layout as the blocks around it (user: "frame it … like the block") | confirmed (2026-11-25) |
| The user exports and saves; the agent never runs an export, not even to check (M-2) | confirmed |
| Check every frame before handing over (composited offline from the source files when not rendering) (M-5) | confirmed |
| Export name `YYYYMMDD - TT <topic>.mp4`, 1080x1920 30 fps | seen |

## 10. Agent checklist for a Short

1. Read the rough cut with `premiere_timeline_transcript` ([docs/TIMELINE_LISTEN.md](../../docs/TIMELINE_LISTEN.md)). Pick one story; verify every incident in the synced feed.
2. Choose pieces: whole sentences, edges in pauses, no repeats, no announcing, an opener for watch time, end where the story closes.
   When the user says "I mentioned X" or "the part where I said X", search the long video's transcript for X before deciding the cut already has it (LV GP: the three-bonus recap the user meant was not in the cut).
3. `premiere_paste_pieces` from the parent (the rough cut or `yt`) with `template` = the user's 9:16 template, pieces in play order: one call, a fixed number of edits whatever the piece count (live 2026-11-26: 40 pieces in 47 s, exact). Never paste piece by piece: Premiere crashed every ~20 pastes on 2026-11-25, and `paste_from` refuses a third paste into one Short without a `per_piece_reason`. The template's own clips stay where the Short does not cover them; clear them first if they should not.
4. The synced feed clip on V4 for every piece (never removed), framed on the evidence, filling the bottom part; moving F1 only where motion is the point, ≤ 3 s in total, as little as possible. Frame holds (CutDeck `CutDeck_Hold_*.png` beside the .prproj) on V5 above it, one per line; F1 logos removed; face-only on opinion lines. No renders, no dimmed background.
   Give every clip under the face a slow push or pan towards the line's evidence; where the source pans by itself, a hold instead. Placing a still overwrites at its default length and can wipe the next clip on that track: read the track back after each placement.
5. Crops: hold, cut, crop; on their own layer above the holds, only the needed part, inside the safe zone (check a rendered frame); a glitch and a radio sound on radio boxes.
6. Copy the user's Text layer for the title (`steps: clone` with `tracks`, or `cut_copy` the sequence that holds it), change only the words with `edit_text`, then `trim` it to end on a cut.
7. SFX on A7.
8. Read back: every still ends on its cut. Stills under ~120 frames land one frame short, so pad those by one frame.
9. Save, then run `python -m cutdeck.shorts_check <project.prproj>` (moving race video ≤ 3 s, boxes in the safe zone, title ends on a cut; `--feed` names a date-named race recording). Composite every piece's frame offline: framing, safe zone, no F1 logo. Hand over unsaved and unexported. Render each clip's first and last frame too: a move can start right and end on black. The user may be editing at the same time: re-read the timeline before every write.

## 11. Gaps: what the user hasn't covered yet (notes and questions)
- **Faster subtitle route (user idea, 2026-11-22):** built as `premiere_srt_subtitles` (.srt → caption track → *Upgrade Caption to Graphic*, PR #122); see the §6 row. It replaces retyping copied Text layers one by one (~10 s of mouse/keyboard per subtitle on the Max interview Short).

- **Length.** Shorts so far run 20–45 s. Is there a target, or a cap per platform (Shorts allows up to 3 min)?
- **Subtitles for the user's own Thai speech.** None so far, only translated radio. Does a sound-off viewer need them, and in which style?
- **Title wording.** Answered for the shape (see section 2); still open: should it match the YouTube title?
- **Hook title length.** The user's ran 4.5 s; the agent's ended on the first face cut (4.83 s). Is the rule "until the first cut after ~4 s"?
- **Feed graphics outside the safe zone.** Lap-time boxes, the TURN label and the bottom of the tower inside a 163.5% hold can sit under the platform UI. Crop them, or accept them as background?
- **Transitions.** Hard cuts everywhere except the glitch on radio boxes: is that the rule?
- **Loudness.** Voice measured −18 to −21 dB mean; no LUFS target set for Shorts.
- **Music bed.** None seen in Shorts: never, or not yet?
- **Ending.** No end card, call to action or loop seen: deliberate?
- **Cover frame / thumbnail** for Shorts: not covered.
- ~~**Frame Hold vs PNG still.**~~ Answered 2026-11-22: CutDeck frame-hold PNGs (the panel's Add Frame Hold) kept beside the .prproj, over the untouched feed clip.
- ~~**Hook title colour.**~~ Answered 2026-11-22: white is fine too (see section 6).
- **Feed resolution.** The 1280x720 feed upscaled to 163.5% looks soft. Is a 1080p feed recording possible?
- **Driver labels** (RUS/ANT) seen once: are they needed on every multi-car still?
- **How many Shorts per episode,** and how to rank candidates beyond "controversy".
- **Caption, hashtags and upload** per platform: not covered.
- **Safe-zone values:** bottom 1561 set by the user 2026-11-23; x 60–890 and top 250 are still the agent's union of the platforms.
