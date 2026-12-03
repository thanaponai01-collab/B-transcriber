# Slice 1: track and timeline editing (Bridge background routing)

Recipe for all: `open_sequence`, focus null (never `project`/`timeline`: wrong-project catch), `cmd.run`, read back, one Undo (only after a confirmed change). Table rows are only rows in the 1,486-row table; ids not listed there do not exist.
RB = read-back. `rt` = `pp.py read_timeline`, `rs` = `read_sequence` (track counts). `save` = save_project then `prproj_reader` (tracks: `locked` = IsLocked; clip `label`; raw `<MZ.TrackTargeted>` not yet read).

| id (ctx) | does | RB | focus | tier | FACTS evidence |
|---|---|---|---|---|---|
| cmd.sequence.addvideotrack (global) | adds V track | rs counts | null | allow | row 440: V3->V4, Undo restored |
| cmd.sequence.deletetracks.empty (global) | deletes empty tracks | rs counts | null | allow | row 440: 3V/4A -> 1V/1A |
| cmd.timeline.nudge.right.one / left.one (timeline) | +/-1 frame of selection | rt clip start/end ticks | null (timeline ctx) | allow-guard: selection must be non-empty, RB | row 437: right.one +1 frame |
| cmd.timeline.nudge.up / down (timeline) | moves selection a track | rt track of clip | null | allow-guard: same | row 437: up V1->V2 |
| cmd.timeline.nudge.*.several (timeline) | 5 frames | rt ticks | null | allow-guard | none (sibling of .one) |
| cmd.timeline.togglelockvideotracks / audiotracks (timeline) | lock all V/A | save: track `locked` (rt shows none) | null | allow-guard: lock hides from rt and API ignores locks (rows 493, 536), so toggle back in same call; RB only by save | row 437: locked in save |
| cmd.tlnav.toggle.target.video.N / audio.N (global) | track targeting | save raw `MZ.TrackTargeted`; or behavioral (Lift/Add Edit hits) | null | allow-guard: needs save + reader field | row 440: saved 1->0, toggled back |
| cmd.tlnav.toggle.all.target.video / audio | all targets | same | null | allow-guard | row 494 (key route) |
| cmd.tlnav.select.clip.at.playhead, select.next.clip, select.previous.clip | selection | rt clip `selected` | null | allow | row 437 (first two) |
| cmd.tlnav.next.edit(.any.track), prev.edit(...) | playhead move | `transport.get` time / read_sequence | null | allow | row 487 (key route), no Bridge run |
| cmd.tlnav.go.to.next/prev.selected.edit | playhead | transport.get | null | allow, unproven | none |
| cmd.tlnav.select.nearest.edit.as.* | trim-mode selection (Program Monitor enters trim) | none (mode state) | null | deny for now: no read-back, mode sticks (row 541) | row 541 |
| cmd.tlnav.trim.in.to.cti / trim.out.to.cti | trim to playhead | rt ticks | null | allow-guard: playhead on an edit | none; compare with rippletrim rows 512/535 |
| cmd.tlnav.move.all.source/target.*, toggle.all.source.*, targets.snap.to.edits, zoomto.*, reveal.nested.sequence, add.tracks.to.match.source | source/target patching, view | none or save-only | null | deny for now (no RB; zoom is view only) | none |
| cmd.edit.label.0..15 (global) | clip label color N | save: prproj_reader clip `label` (rt has none) | null | allow-guard: selection first; N is label index, not menu name (Teal=7, not 10) | row 437 (0/7/15), row 436 |
| cmd.edit.labelgroup | opens label picker? | none | | deny: "Select Label Group" may be a dialog/ selection | none |
| cmd.timeline.paste.to.same.track (timeline) | paste onto source track | rt clip count/track | null | allow-guard: copy first (Edit>Copy is PROVEN) | row 437: copy then paste worked |
| cmd.timeline.pasteinsert.to.same.track | same, insert | rt ripple | null | allow-guard, unproven | none |
| cmd.sequence.rippletrimpreviousedittoplayhead (global) | ripple trim | rt ticks | null | allow (row 437); `...next...` already PROVEN | rows 437, 512 |
| cmd.sequence.trimforward/backward(many), trim.restore | needs trim mode | rt ticks | null | deny: needs prior Trim Edit state | rows 475, 484 |
| cmd.sequence.jointhroughedits / joinallthroughedits (timeline) | join through edits | rt clip count | null | allow-guard: jointhroughedits DID NOTHING with both halves selected (row 437); try `joinallthroughedits` | row 437 |
| cmd.sequence.addtrack | add track | rs | | DID NOTHING (row 437): deny | row 437 |
| cmd.sequence.addtracks, deletetracks, deletetrack, audiotrackoutputassignments, captiontracksettings, customizetrackheaders, renameaudio/videotrack, voiceoversettingtrackheader | "..." dialogs | none | | deny: dialog | name "..." / no label |
| cmd.sequence.addaudiosubmixtrack | adds submix | rs audio count | null | allow-guard, unproven | none |
| cmd.roughcut.addmonoaudiotrack / addstereoaudiotrack / add51audiotrack | adds A track | rs counts | null | allow-guard (name suggests roughcut ctx; test) | none |
| clip.replaceclip.frombin / fromsourcemonitor(.matchframe) (global) | replace clip | rt source | null | deny: depends on Project/Source Monitor selection, focus-sensitive, destructive | none |
| cmd.sequence.toggleaudiotrackmutes (global) | mute targeted A | rt tracks[].muted | null | allow; undo step (row 437) | row 437 |
| cmd.sequence.snap / linkedselection | toggles | none (pref) | null | allow, no RB; ran | row 437 |

Already PROVEN in this slice: rippletrimnextedittoplayhead, slide.right.one, slip.left.one.

## Gaps and notes
- Locks: rt shows no lock and the API ignores locks, so RB for lock is save only.
- No tlnav read-back exists for targeting except save; add `MZ.TrackTargeted` to prproj_reader first.
- Deny rule v0.1 refuses `close.gaps`, nestify; keep.
- Undo only after RB confirms (grounding guardrail).

## First proof batch (10)
1. cmd.sequence.addvideotrack (rs)
2. cmd.sequence.deletetracks.empty (rs)
3. cmd.timeline.nudge.right.one (rt)
4. cmd.timeline.nudge.up (rt)
5. cmd.sequence.rippletrimpreviousedittoplayhead (rt)
6. cmd.tlnav.select.clip.at.playhead (rt selected)
7. cmd.tlnav.select.next.clip (rt selected)
8. cmd.timeline.paste.to.same.track after PROVEN copy (rt)
9. cmd.edit.label.7 (save, label=7)
10. cmd.timeline.togglelockvideotracks (save locked; toggle back)
Next: toggle.target.video.1 once the reader reads TrackTargeted; nudge.left.one; joinallthroughedits.
