# MGI rules (how, today)

How each principle is applied today. Values are examples, not presets.

| Rule | Principle | Status |
|---|---|---|
| Work on the `Editing` sequence: split the live footage in place, one section per contestant | MGI-1 | confirmed |
| A contestant's section is their walk, with the name call before it. A contestant can walk more than once (e.g. 2 outfits); each walk is its own section under the same name | MGI-1 | confirmed |
| Ads and sponsor spots get their own sections; never delete them | MGI-2 | confirmed |
| Find boundaries from camera scene cuts, then read the on-screen name to label the section; don't transcribe the whole live (too long, and background music) | MGI-3 | guess: the agent's choice, the user left the method open ("use what you think is best"); prove it on the first footage. Tool: `find_camera_cuts` (MCP) or `python -m cutdeck.camera_cuts <video>`: hard cuts, dissolves, fades through black, flashes through white (the user: the live has dissolves and fades, 2026-11-30); checked by eye on another variety show, not yet on MGI footage. Use `frame`, not `seconds`, to split |
| Label each section with a marker carrying the contestant's name (or "Ad / sponsor") | MGI-1 | guess: ask |
