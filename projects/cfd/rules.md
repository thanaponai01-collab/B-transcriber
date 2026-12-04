# Club Friday (CFD) rules (how, today)

How each principle is applied today. Values are examples, not presets.

## Long form (16:9)

| # | Rule | Principle | Status |
|---|---|---|---|
| CFD-R1 | Put every clip of the batch (about 5–10) on one timeline, in file order 01…10. | — | confirmed |
| CFD-R2 | In each clip, cut off the show's opening and ending; keep everything between. A clip usually runs **highlight → topic/intro (intro sound or SFX) → body → outro**. The body starts when a host greets the caller ("hello, what's your name…"); some clips jump straight to the body. Cut before the body and after it ends, at the outro. | CFD-1 | confirmed |
| CFD-R3 | Find each host's advice (from the transcript) and pick at most one line per host. One quote is fine when only one host advises. Only encouragement or information, no advice → no text for that clip. | CFD-3 | confirmed |
| CFD-R4 | Place the quote as text over the video while the host says it, word for word, in the **blue-green host style** (pink is for callers, only in the highlight: skip). A long quote splits into graphics of about 3–5 s each. Style and place: [memory/host-quote-style.md](memory/host-quote-style.md). | CFD-2 | confirmed (colours); place and timing seen |
| CFD-R5 | Before handover, check every clip with advice has its quote, no host has more than one, and list the clips left without text (no advice) for the user. | CFD-3, CFD-4, M-6 | confirmed (rule); check not built yet |

## Shorts (9:16)

| # | Rule | Principle | Status |
|---|---|---|---|
| CFD-R6 | Pick **3** clips from the batch (fixed now); each makes **its own Short**, never mixed. | — | confirmed |
| CFD-R6a | Pick by **story**, not advice: the most dramatic or the most unusual compared with the others; plus a caller line that catches and makes the viewer ask a question. | CFD-5 | confirmed |
| CFD-R6b | Open on that catching line or question so the viewer wants the answer. | CFD-5 | seen (user's words; how it's placed: guess) |
| CFD-R6c | **After the hook, tell the story in order with its setup**: who, the situation, what led up to it (what changed, what each side wanted or asked for), then the twist. Never jump from the hook to the conclusion. Before handover, read the Short's transcript alone: every line must make sense without the long form. | CFD-5 | confirmed 2026-12-04 ("u missed like main context before going in to story … it jumps to like conclude") |
| CFD-R6d | Tighten pauses inside a Short's pieces (the user removed the gaps between lines and before the hook's payoff line). | CFD-5 | seen 2026-12-04 (user's Short 1 edit, 59.5 → 52.4 s) |
| CFD-R7 | Reframe vertical on a video-only copy of each piece (V2 in CFD 99; V3 in CFD100 where V2 holds source pieces): one person in frame; switch who is in frame by **cutting** the copy, never keyframes. **Place by the guide layer (`guideline.png`): top of the hair on the guide's top edge (y≈191 of 1920), nose centred, judged on the LAST frame of each cut.** **One Scale per person for the whole Short, and the head line the same in every cut**: the top of the hair stays on the guide's top edge through the whole video, so set Position y per **shot** (the hosts sit higher or lower between parts of the source); **cuts of the same shot (same person, head at the same place in the source) share exactly the same values**; never shift size cut by cut. Sizes are what fills that: CFD100 wide ~350–440, close-up ~241–270 (on the native source; copies are not fit to frame). Check a frame per piece (M-5). How: [memory/shorts-reframe.md](memory/shorts-reframe.md). | M-5 | confirmed 2026-11-27 (cut not keyframe, copies); guide-top head, last-frame centre, one scale per person and a constant head line confirmed 2026-12-04 ("the headline is not the same through the video so it jumping around"; "the value needs to be the same if there is a same shot"; "you still did the same like cut between cut it jumping around"; "top of the head need to be on the edge from the top … last frame of each cut need to be centered … same size and position, so its not jerky") |
| CFD-R8 | Add subtitles as **captions** (style CFD SUBTITLE), full, exact words; one line (≤19 chars) by default, two only when too long, all inside the guide window; never shortened. The user recolours and re-times them; never touch their caption tracks. How: [memory/shorts-captions.md](memory/shorts-captions.md). | — | confirmed 2026-11-27 |
| CFD-R9 | One advice text per Short, the one that fits its story; it comes near the end. | CFD-2, CFD-5 | confirmed |
| CFD-R10 | End each Short with the template ending: 3.84 s sting (adjustment layer, film damage, boom), CG transition + SFX, 5 s end card comp; music under all. Layout: [memory/shorts-layout.md](memory/shorts-layout.md). | — | seen (CFD 99, user-built) |
| CFD-R11 | Export only when asked: BAS7, one In/Out per Short incl. end card, `Short<k>_ClubFriday EP.<ep> D<n>.mp4`. How: [memory/shorts-export.md](memory/shorts-export.md). | — | confirmed 2026-11-27 |
| CFD-R12 | **Titles fit the shot (cold open, clip titles, host quotes).** After any text is placed or retyped: (1) no text over a head; (2) inside the 5% title-safe margin; (3) the opening “ about 20 px before line 1 and the closing ” about 20 px after the **end of line 2**: move the ” (its Text layer's Position) each time the words change, since the template keeps it where the sample's line ended; (4) scale line 1 so the two lines are about the same width. **Gate:** `python tools/title_check.py --track V5 --from 0 --to 20` (cold open) and `--track V9 --from 20 --safe 0` (clip titles, inside the banner) → 0 FAIL, then look at its `sheet.jpg` for (3)-(4). Where the user put them: [memory/cold-open-titles.md](memory/cold-open-titles.md). | CFD-6, M-5, M-6 | confirmed 2026-12-04 (rule); quote and size spacing seen from the user's fixes |

## Scope today

The agent does the mechanics only: clips in order (R1), trims (R2), host quotes (R3–R5), and the
3 Shorts (R6–R9). The cold open, intro, title banners and transitions come from the user's template
project; leave them for now. *(confirmed, user 2026-11-26: "all that I have is on my template
project … just do the mechanic first")*
