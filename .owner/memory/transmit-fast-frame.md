---
name: transmit-fast-frame
status: open
updated: 2026-12-03
---

# Program Monitor frames from a Transmit plugin (issue 308)

## What we know

Measured 2026-12-03 on Premiere 27.0.0.88 with a throwaway probe plugin (`CutDeckProbe.prm`, a
copy of the 22:30 idle-repro fixture copy at `output/transmit/proj/`, scratch sequence 1080x1920
30 fps, 6 s synthetic test clip). Evidence: `%TEMP%\cutdeck_probe.log` copied to the run folder
`output/verify-cutdeck/runs/20261203-001740-transmit-probe` of the worktree.

- No push unless the plugin's Video Stream box is ticked in Preferences > Playback (Transmit
  Device Playback). Then Premiere makes one instance per open sequence and activates only the
  one in the Program Monitor.
- A paused `set_playhead` pushes one stopped frame (`playmode_Stopped`, quality 3, sequence size)
  whose `inTime` equals the playhead ticks exactly (4 of 4 ticks).
- Premiere sends the pixel format the plugin asks for: BGRA_4444_8u, rows bottom-up with a
  positive rowbytes padded to 64 bytes (4352 for 1080 px). Flipped, it equals export_frame's PNG
  at the same tick pixel for pixel (MAE 0.0, 1 tick).
- **With "Disable video output when in the background" ticked (the user's setting) nothing is
  pushed while Premiere is not the foreground window.** Premiere calls ActivateDeactivate
  (event ApplicationLostFocus, video 0) on focus loss and pushes the current frame on refocus.
- **set_playhead to fresh frame is Premiere's render, not the reader:** send to push p50 64 ms,
  p90 145 ms, max 254 ms over 30 random ticks; it follows the frames to decode since the last
  position or the keyframe (the test clip has one keyframe), not the position itself.
  The reader's copy is ~0.3 ms.
- An edit at the same tick pushes a new frame 4-17 ms after the command returns; a second push of
  the same pixels follows ~250 ms later.
- Playback pushes `playmode_Playing` frames at the monitor's playback resolution (540x960 at
  1/2), 30.4 per second on a 30 fps sequence. An empty frame (past the last clip) comes as 1x1.
- After a UXP `open_sequence` to another sequence and back, the scratch instance stayed
  deactivated (no push, even focused) until playback started.
- Copying 1080x1920 BGRA in PushVideo takes 0.6-3 ms.
- PIL encode + write of a 1080x1920 frame (synthetic image): PNG 30 ms, PNG level 1 23 ms, JPG 4 ms,
  plus 6 ms BGRA bottom-up to RGB.

## Tried

- Probe plugin, 2026-12-03: answered the four premise questions above.
- CutDeck Frame plugin installed and ticked, 2026-12-03 (`tools/native-transmit/live_proof.py`,
  evidence `runs/20261203-001740-transmit-probe/live`): 5 of 5 ticks equal to export_frame's PNG
  (same pixel sha256); the read p50 1.85 ms with 0 bytes written; set_playhead to fresh frame
  p50 73-118 ms vs export_frame p50 127-199 ms on the same ticks (3 paired runs); the seek
  time follows the frames Premiere must decode from the clip's one keyframe; playback on vs
  off within the meter's noise; a reader killed while reading never stopped playback. Pass line 1 as worded
  (15 ms from set_playhead) fails on Premiere's render, not on the read.
- The playback meter's first runs failed every other time: tapping Alt while Premiere was
  already in front opened its menu bar, and the next space opened the window menu. Tap Alt only
  when focus has to move.

- export_frame served from memory, 2026-12-03: correct but no faster (PNG encode ~80 ms in the
  helper eats the saving); reverted. Kept instead: `cutdeck.program_frame.read_frame`, pixels
  for Python callers, p50 38.5 ms vs export_frame + decode 115.6 ms, 32/32 equal.

## When to retry

- The user turned "Disable video output when in the background" off (2026-12-03), so pushes
  come while an agent drives from a terminal.
- export_frame from memory: only if PNG encoding gets much cheaper than ~40 ms for 1080x1920, or
  if the helper's 2x slower encode is explained (it runs as a background process).
