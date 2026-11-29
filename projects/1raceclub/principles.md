# 1RaceClub principles (the why)

The F1 channel's own principles. Read [the main principles](../PRINCIPLES.md) first; where this file
departs from them, this file wins for 1RaceClub. Moved word for word on 2026-11-22 from the "Editing
principles" section of [workflow-log.md](workflow-log.md), which holds the evidence.

**IDs:** `RC-<n>` = principle *n* below (RC-5 = principle 5). Rules and code cite these IDs.
**Shorts:** [shorts-rules.md](shorts-rules.md) is the later, consolidated version of principles 5–14
(principle, rule today, status). Where the two differ, shorts-rules.md wins; its section 0 (watch time)
is the Short's top principle.


Status: **confirmed** = the user said so; **guess** = inferred from the timeline, needs the user.

### The channel
- **What the viewer comes for:** the user's live reaction to an F1 session. The face and voice
  are the product; F1 footage is context. *(guess)*

### Long reaction video
1. **Keep the moments worth knowing and the hot spots: action, something happening, the
   climax.** Cut everything that isn't one of those (waiting, repeats, setup, off-topic).
   *(confirmed: "pick one that's worth knowing, and the hot spots like action, something
   happened, climax")* Evidence: 80 min → 15 min; cuts heaviest in slow stretches (~40–55%),
   lighter during the action (~27%); whole blocks dropped (pre-show, a 10.7 min gap, post-show).
   Still to learn from the transcript: what "worth knowing" looks like in the user's words.
2. **Chronological, no hook at the start: the session itself is the story arc; the title
   and thumbnail do the hooking.** *(confirmed: "no HL, just plain cutting"; reason is a guess)*
3. **F1 footage is there to give a sense of the moment, as pictures, not as video.** Reason:
   **copyright** (confirmed). Posterize Time 0.2 turns the broadcast into a still image that
   changes every 5 s. That's a **shortcut**: the honest goal is "a still picture of each
   highlight", and capturing a still by hand for every HL took too long. Small + blended for
   the same reason. *(confirmed)*
   - **Also a rate limit** *(confirmed)*: when highlights come close together, posterize
     guarantees the picture changes **at most once every ~5 s**, so it never turns into a
     rapid stream of pictures (which would read as video again).
   - **For the agent:** the goal is *one clear still per highlight, no running broadcast
     video, and never pictures changing faster than ~every 5 s*. Posterize gets both for
     free; picking the frames myself is allowed ("if you want to pick it yourself that's up
     to you") but must keep that minimum gap, e.g. merge highlights that are close together
     under one picture.
1a. **Follow every story along the live, not only the lead fight.** A side story (the Ferraris fighting each other,
   a penalty, a driver coming through the field) keeps each of its beats in the long video: the start of it, each
   turn, and how it ends. *(confirmed: user, 2026-11-22, on the agent's first race cut: "you miss some story there
   like contact of ferrari, dont miss those along the live")* How to check: list every storyline from the
   transcript (driver/team names), then make sure each one's beats are in the keep list.
1b. **Every kept moment is a whole sentence: never cut out mid-sentence or inside a word.** A moment starts
   and ends at a real pause in the voice (on this channel a gap of 0.6 s or more between transcript lines, where the
   median gap is 0.19 s). The silence cut then runs with speech protection on. *(confirmed: user, 2026-11-22, on the
   agent's v3 race cut: "dont cut the sentence out like mid way, finish it")* How to check: extend each keep range
   back and forward to the nearest pause, then read the final with `premiere_timeline_transcript`; its
   `cuts_in_sound` must show no cut with a word in it.
1c. **Order: rough cut the whole live first, then pick moments, then effects last with Paste Attributes.** The rough cut
   is made once per episode and kept. The moments are whole pieces of it, so cuts fall at pauses. Each round of
   feedback re-cuts from the rough cut. The F1 layer goes on at the very end: style one feed piece, then
   `premiere_paste_attributes` onto all the others (one Premiere action, never set_param per piece). *(confirmed:
   user, 2026-11-22: "use the rough cut first, then transcribe it there, then work from there"; "the effects on F1
   logo... should be the last step"; "the last part I use paste attributes... select the whole live broadcast, then
   I just paste it all")* There is no re-transcription: `premiere_timeline_transcript` maps the one source
   transcript onto any cut.
1d. **A clean-up plays as one flowing sentence: no repeats, no left-over fragments, no slivers.** Cutting fillers is
   not enough: a restart, a word said twice, a half-sentence the user then rephrases, and a 1–6 frame piece left between
   joins all break the flow, and the slivers flash on screen. *(confirmed: user, 2026-11-28, on the Qatar day-one v3:
   "you left small pieces in the video, instead of cleaning them, and i want it like one flow sentence, not like repeat
   one")* Why (agent's reading): the viewer should hear the point said once, smoothly, as if he never stumbled.
   How to check before handover: (1) no agent-made A1 piece of 6 frames or less (source in/out not in the rough cut)
   and no wordless one; (2) the back-to-back repeat scan and the short/dangling-line list are read, and each
   stutter, restart and fragment is cut (keep the complete take) unless it is on purpose (numbers read out, sound
   effects, Thai reduplication, emphasis said three times); (3) a cut that removes words is gated on a quiet frame at both edges (1b);
   a word said twice in one breath has no pause, so it is cut as a matched splice (cut exactly one copy's length
   where the sound at both ends matches best), tried on a dry-run WAV, re-transcribed, and kept only if nothing
   but the repeat is gone. The ones that fail are marked and counted in the handover, never clipped. Remove slivers last: each new cut makes more.
4. **Cut method: delete pieces and leave gaps, close them in batches.** Keeps the timeline
   readable against the source while reviewing. *(guess)*

### Short
5. **The first 1–2 s must stop the scroll before anything is explained.** Two ways seen:
   (a) move the peak to the front, then play the build-up (Ferrari: the "oh no" reaction);
   (b) open on the strongest *source* moment itself when the story starts with it (Russell:
   the real team radio plays first, nothing moved). Not a rule that the peak always goes
   first. **The opener can be anything; the principle is watch time: choose whatever will
   make people keep watching. (a) and (b) are examples, not a menu.** *(confirmed)*
6. **Prove the claim on screen, readable on a phone:** zoom into the timing tower so the
   viewer sees LEC/HAM in the drop zone in under 2 s. *(guess)*
7. **Title text on the hook = the story in a few words, for viewers with sound off.**
   *(guess)*
8. **Shorts frame layout** *(confirmed)*:
   - **With an image/video under me:** the top part (face cam) ends at **~740 px from the
     top**, and **my chin must sit above that line**. The image below fills the rest
     (740–1920). Today's file matches: F1 at 109%, bottom-anchored = 1177 px tall, so its top
     edge is at 1920 − 1177 = **743 px**.
   - **Only me on screen:** fill the visible Shorts frame with the face cam (the full-screen
     face beat at ~0:12.5 today).
   - Why (guess): face is the reaction, F1 is the cause; the face stays big and readable, and
     the chin above the seam keeps the face from being cut by the image.
   - **The image below is full:** it fills the whole part under the seam; never a dimmed or blurred
     background with a smaller picture over it. *(confirmed, 2026-11-22: "I don't like the blackout … I want
     it to be full at the bottom part")*
   - The face-cam position is re-set per Short to put *this* chin above the line (y 0.257 in
     Ferrari, 0.273 in Russell): the rule is the chin line, not a number. *(seen in both)*
   - The "picture changes at most every ~5 s" limit (principle 3) is a **long-video** rule.
     In a Short the still changes with each spoken line, every 1–2 s at the fast part.
     *(seen in both)*
9. **Shorts copyright limits:** F1 video **at most 3 s**; normally a **frame hold / captured
   still** stretched across the whole part where the user commentates on it. **Cut out every
   F1 logo** (F1 / F1 TV bugs in the corners: the 109% framing crops ~500 px off each side).
   *(confirmed)* **As little F1 video as possible; a Short with none is fine.** *(confirmed, 2026-11-22: "I want
   the least video as much as possible … even if we don't have video, that's okay")*
10. **What to show below is a story choice, not a fixed crop:** the timing tower, sector
   times, the onboard, whatever proves what the user is talking about at that moment. Crop
   and zoom it to follow the story. The agent decides this itself. *(confirmed: "as you want,
   following the story")*
11. **SFX mark emotional beats and never compete with the voice:** a boom on the hook and the
    payoff, a ticking clock for suspense before a reveal, a meme sound on a reaction. They sit
    well under the voice. *(guess)*
12. **Punch-in = point the viewer at one thing** (the full Q2 tower at that beat). *(guess)*
13. **Pick the Short while cutting the long video:** a self-contained ~20–25 s moment with
    setup, peak and payoff that needs no context. *(guess)*

14. **Controversy is a top Short pick.** A moment people will argue about (team orders, a
   radio row, a driver told "no") is worth a Short on its own, e.g. Russell on the Mercedes
   radio wanting to go after Antonelli and the team saying no. *(confirmed: user, 2026-11-21:
   "that's a controversial clip, put that in principle")*

15. **Always keep the raw footage.** The synced source stays on the timeline under every edit; holds, crops and
   titles go on the layers above it, never in its place. *(confirmed, 2026-11-22: "always keep the raw footage")*
   Why (guess): the edit stays re-workable (slip, re-capture a hold, change the crop) without re-finding the sync.
16. **Work from what is already in the project.** The synced footage is in the base; use it on the timeline
   (slip it to the moment) instead of rendering new media, and keep anything the agent must make beside the
   .prproj (the `CutDeck` folder). *(confirmed, 2026-11-22: "you just copy the footage from the base … I already
   synced it"; "I want it to be there … alongside the Adobe Premiere project file")*

