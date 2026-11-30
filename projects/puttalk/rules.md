# Puttalk rules (how, today)

How each principle is applied today. Values are examples, not presets. Where a rule says "as CFD-Rn",
the CFD rule in [cfd/rules.md](../cfd/rules.md) is the how.

| # | Rule | Principle | Status |
|---|---|---|---|
| PT-R1 | Long form only; make no Shorts. | — | confirmed 2026-11-30 |
| PT-R2 | Put the batch's clips on one timeline in order, as CFD-R1. | CFD-1 | confirmed 2026-11-30 |
| PT-R3 | Trim each clip's opening and ending, as CFD-R2; cut nothing of the body. Then render the first and last frames of each clip: the show's poster card (and at a tail, an ad card) can run a few frames past the jingle's sound; cut those frames too. | PT-2 | confirmed 2026-11-30 (card frames: user, 241) |
| PT-R4 | Silence inside the body may be cut. When and how much: not set. Until then, list long silences for the user rather than cutting them. | PT-2 | confirmed (may cut); the rest guess |
| PT-R5 | Expect about three hosts (CFD usually has two), so up to three quotes per clip. | PT-3 | confirmed 2026-11-30 (three hosts) |
| PT-R6 | Find each host's advice and pick at most one line per host, as CFD-R3; check every clip before handover, as CFD-R5. | PT-3 | confirmed 2026-11-30 |
| PT-R6a | Place each quote as in CFD-R4 (over the video while the host says it, word for word, long quotes split into graphics of about 3–5 s), but as **clean text**: Premiere's default text, **centred** on the frame, without CFD's blue-green host style. | PT-3 | confirmed 2026-11-30 |
| PT-R7 | **On hold.** Text built in After Effects. Route was open: CutDeck has no proven Dynamic Link or After Effects route yet (none in [PREMIERE_FACTS.md](../../docs/PREMIERE_FACTS.md)); its proven route is placing a `.mogrt` (After Effects-made ones included) with the texts filled in and read back. Don't use Dynamic Link until it is built and proven live (CLAUDE.md rule 2). | PT-3 | open (ask) |
| PT-R8 | **On hold.** For each quote, read its words for an image the motion can play on (water → wave warp). When one fits, propose that technique next to the quote; when none fits, use the plain Puttalk motion. Never pick one the words don't support. | PT-4 | confirmed (the idea); proposing and approving guess |

**PT-R7 and PT-R8 together:** with the `.mogrt` route, each technique would be its own template
(plain, wave, …) made once in After Effects, and the agent picks which to place per quote. A
technique tailored to a single quote needs the After Effects route, which isn't built yet.
