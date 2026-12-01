# Premiere coverage rounds: what each live probe should show, written before it ran

## Round 2b (tool): ledger model from goldens

Offline only. The two LIVE-MODELLED rows had null preconditions, effect, undo and cost although their
goldens hold them; the four Effect Controls goldens (`cutdeck:*`) were in no table.
Pass: `ledger.py --check`, the features drift test and the offline replay all pass after regeneration.

## Round 3 (command): transitions in Effect Controls, read and set in place

Written 2026-11-29 before the live run, on a fresh fixture copy, `fixture simple` (V1 0-6 s, A1 0-6 s).

| Probe | Expect | Pass line | Wrong if |
| --- | --- | --- | --- |
| P1 read: `add_transition` Cross Dissolve (`AE.AE_Impact_Dissolve`) on V1@0 end, then `read_timeline effects=params` | V1 lists one transition `V1~<5 s>`, 5.0-6.0 s, with a name and match name; its effects show the 19 params the save holds (Ease In 34) | id and times equal the save's transition start/end | no transition listed, or times differ from the save |
| P2 set own setting: `set_param` on `V1~<start>`, component `AE.AE_Impact_Dissolve`, Ease In -> 50 | the save's transition Ease In 34 -> 50, nothing else; one Undo returns the save to the state before | save diff = one changed transition param; Undo diff empty | getComponentChain is null or throws on a transition item; or the save does not change (DID-NOTHING) |
| P3 audio transition: `menu_command` `Sequence > Apply Audio Transition` (`cmd.sequence.applydefaultaudiotransition`), `focus: null`, after `open_sequence`; grid: playhead on an A1 edit (after Add Edit at 3 s) or not, A1 targeted or not | an audio transition at the A1 edit in the save | save diff adds an A1 transition; Undo diff empty | empty save diff in every cell (DID-NOTHING), or a change off A1 |

### Round 3 results (live 2026-11-29, 27.0.0.88, run 20261129-193026-round3-transitions)

| Probe | Result | Evidence |
| --- | --- | --- |
| P1 read | Wrong premise. `getTrackItems(TRANSITION)` gives one `null` per transition: UXP knows how many, nothing else. `read_timeline` now reports that count per track; times, kind and own settings come from the save only. | probe `transitionitems`; FACTS "getTrackItems(TRANSITION) entries" |
| P2 own setting in place | Not reachable without input: UXP has no handle to the transition. Routes left: patched donor + `import_sequences` (a copy, LIVE), the Effect Controls UI (input queue). | same |
| P3 Apply Transition grid | 3 commands LIVE-MODELLED on the no-input menu route. Audio/Video: the edit nearest the playhead with nothing selected, every edge of the selected clips otherwise. Default to Selection: needs a selection (empty diff without one). One Undo restores in all 12 cells. | `output/coverage/apply-transition-grid/report.json`; goldens `transitions-*` |
| Idle clock (Round 1 experiment) | `GetLastInputInfo` counts the agent's own keys (5/5 reset to 0.05 s; control grew 2.0 s). The input-queue gate must subtract the agent's own sends before any key or click route runs from the queue. | `output/coverage/idle-clock.json` |

Checks: live replay `transitions` PASS 3/3 on a fresh copy; `effect-controls` 4/4 after re-recording only
`add_transition` (its timeline effect now shows the count); planted breaks caught live (audio drive
swapped to video: CHANGED) and offline (`prproj_reader` start +0.5 s: the offline replay FAILED, every pair with a clip or transition start CHANGED).

Next round faster: sample a frame inside each golden's transition (the snapshot renders only 0 s, so
the video-at-edit golden records no frame change), and fix the idle gate before any input-route round.

## Round 4 (tool): the idle gate subtracts the agent's own input

`win_input.send_input` is the one SendInput call and records each send's tick window;
`win_input.user_idle_s` attributes input in that window to the agent. Pass line: five F24 sends
leave the user's idle growing. Live: 68.8 -> 73.1 s while the raw clock read 1.06 s. PASS.

## Round 5 (command): a transition's own settings through Effect Controls (input queue), and gold actions

Written 2026-11-29 before running. Runs only while the queue may (user idle 5 min, no other session,
a fixture copy active), one gated step at a time (`tools/premiere/ui_step.py`).

| Probe | Expect | Pass line | Wrong if |
| --- | --- | --- | --- |
| E1 Ease In: Cross Dissolve (`AE.AE_Impact_Dissolve`) on V1 5-6 s; click it on the timeline, Effect Controls, Ease In 34 -> 50 by click, type, Enter | the save's transition Ease In 50, nothing else changes; one Undo restores | save diff = that one param | the row is not shown, the typed value lands elsewhere, or the save does not change |
| Gold a/b: Add Edit at 3 s, nothing selected, playhead 3 s, timeline focused, key Ctrl+Shift+D (audio) / Ctrl+D (video) | save diff equal to golden `transitions-apply-audio-at-edit` / `-video-at-edit` (menu route) | identical effect | a different placement (the key acts on another target) |
| Gold c: all four halves selected, key Shift+D | equal to golden `transitions-apply-default-to-selection` | identical effect | different |
| Gold d = E1 | equal to what E1 recorded on a second fresh copy | identical effect | different |

### Round 5 results (live 2026-11-29, run 20261129-195213-round5-ec-ui, all from the input queue)

| Probe | Result |
| --- | --- |
| E1 Ease In via Effect Controls | PASS. Save diff exactly `Ease In` 34.0 -> 50.0; one Undo: empty diff. The panel shows the same setting names the save holds. |
| Gold a / b / c (Ctrl+Shift+D, Ctrl+D, Ctrl+A + Shift+D) | PASS, each equal to its menu-route golden; each Undo restored the base. |
| Gold d (E1 on a second fresh copy) | PASS, identical diff to E1. |

The idle gate held: every step re-checked user idle >= 300 s, and the agent's own clicks and keys did
not reset it. Not done: a CutDeck command for transition settings (it would locate the transition and
the row by pixels; `cutdeck/ocr.py` is not in this checkout), so these are probes, not replayable goldens.
Next round faster: build `premiere_set_transition_setting` on the Premiere UI route with the row found
by label, and give the replay an `input` case for it.

## Round 6 (command): `set_transition_setting`, a CutDeck command for a transition's own settings

Written before running: on a fresh copy with a Cross Dissolve on V1 5-6 s, `set_transition_setting`
V1 / 5.5 s / "Ease In" / 50 must give a save diff of exactly Ease In 34 -> 50, Undo empty, and replay
as an input case. Wrong if the click lands on anything but the transition, or the value lands elsewhere.

Results (live 2026-11-29, run 20261129-203123-round6-transition-setting):
- First tries stopped before typing, as designed: twice "selecting the clip changed nothing" (the
  transition hides the clip next to the playhead: the row is now read across the timeline's width),
  once "the click did not select a transition": Window > Timelines had focused another open copy's
  `fixture simple`. Fix: `cdv.py close-fixture-copies`, run by every `fixture-copy` (13 copies closed).
- Then PASS: Ease In 34 -> 50 in 4.4-4.6 s, one-value save diff, Undo empty; golden recorded.
- Full live replay `--all`: first 8/10 (Add Edit cut only the still-selected V1 clip; bisected to the
  Label Green case's leftover selection), then, with the selection cleared before Add Edit, 10/10 PASS
  twice, 62-63 s each. View state (playhead, selection) is ignored in the replay's effect and Undo diffs.
- Planted break (value 60): CHANGED, `Ease In.value: 50.0 -> 60.0`.

Quick set after a change to a live route: that command's family (3-30 s; the UI case needs the idle
window). Full set after a Premiere update: `replay --live --all`, about 1 min for 10 commands.

## Round 7 (command): dropdown and checkbox rows in `set_transition_setting`

Written 2026-11-29 before running, on fresh fixture copies with a Cross Dissolve (`AE.AE_Impact_Dissolve`)
on V1 5-6 s. Effect Controls shows `Type` as a dropdown (saved range 0-3, value 0 "Cross Dissolve")
and `Invert Focus` as a checkbox (saved False); round 5's screenshot `e1-s3.png` shows both rows.

| Probe | Expect | Pass line | Wrong if |
| --- | --- | --- | --- |
| D0 read the options: click the Type box, screenshot, Escape | a popup lists 4 options, the first "Cross Dissolve" | 4 labels OCR'd; Escape leaves the save unchanged | fewer or more than 4, or the popup is not OCR-readable |
| D1 dropdown: `set_transition_setting` Type -> the 2nd option's label | save diff exactly `Type` 0.0 -> 1.0; one Undo empty | one-value diff | another row changes, or the save does not change (DID-NOTHING) |
| C1 checkbox: `set_transition_setting` Invert Focus -> true | save diff exactly `Invert Focus` False -> True; one Undo empty | one-value diff | the click toggles nothing, or the box reads the same after |
| R replay: both as input cases, twice | PASS, PASS | diffs equal the goldens | CHANGED or DID-NOTHING |

### Round 7 results (live 2026-11-29, run 20261129-215958-round7-ec-dropdowns, input queue)

| Probe | Result |
| --- | --- |
| D0 options | PASS. The Type list is its own foreground window; a screen grab OCR'd 4 options: Cross Dissolve, Film Dissolve (read "film"), Natural Dissolve, Shadow Dissolve. Escape: no change. |
| D1 Type -> Film Dissolve | PASS. Save diff exactly `Type` 0.0 -> 1.0 (the saved value is the option's index); Undo empty; 6.9-7.4 s. |
| C1 Invert Focus -> true | PASS. Save diff exactly `Invert Focus` False -> True; Undo empty; 5.5-7.3 s. |
| R replay `effect-controls-ui` | PASS 3/3 twice (56 s, 60 s wall). Planted break (the option after the asked one): the command's read-back refused ("Type reads 'Natural Di. v'"), so the replay failed. |

Failures on the way, each fixed at its cause: `\` toggles the timeline zoom (the second command in a row
saw the sequence zoomed out: now the playhead's move is checked and `\` pressed again); OCR reads a
checkbox as a trailing "O", "..." as "—" or ".", a chevron as "v" (labels and options now ignore them).

Next round faster: the replay stops on a command's error instead of giving that case a verdict and
going on (a tool round); and the idle gate dominates wall time (each try waited for a 5-min window).

## Round 8 (command): audio transitions in Effect Controls, read and set in place

Written 2026-11-29 before running. Fixture `fixture simple`: Add Edit at 3 s (nothing selected), then
`Sequence > Apply Audio Transition` (menu route, golden `transitions-apply-audio-at-edit`): a Constant
Power on A1, saved 2.967-3.033 s, `cut_at` 0.033, with no own settings (only `AudioChannelLayout`).
UXP adds no audio transition and hands back none (FACTS), so in place means Effect Controls.

| Probe | Expect | Pass line | Wrong if |
| --- | --- | --- | --- |
| A0 read: `read_timeline` A1; select the transition (set_transition_setting's own selection) and screenshot Effect Controls | A1 counts 1 transition; Effect Controls shows Duration (timecode) and Alignment, no own settings | the Alignment row shows (the command's check that a transition is selected) | read_timeline counts none on A1 (the command refuses), or the 2-frame transition is too narrow to click at the fitted zoom |
| A1 Duration: `set_transition_setting` A1 3 s "Duration" -> `00:00:00:10` | the save's A1 transition grows to 10 frames (start/end change, centred or per its alignment), nothing else; Undo empty | one transition's start/end change | a clip changes length, or the value lands elsewhere |
| A2 Alignment: `set_transition_setting` A1 3 s "Alignment" -> "Start at Cut" | the transition moves to start at 3.0 s (`cut_at` 0); Undo empty | start = 3.0 | greyed (no handles past the cut), or nothing changes (DID-NOTHING) |

### Round 8 results (live 2026-11-30, run 20261130-010529-round8-audio-transitions, input queue)

The premise was wrong: a Constant Power has its own settings. Effect Controls shows Fade Shape
(Linear, Cosine) and Fade Value (19). The save stores them only once changed (`FadeShapeType`,
`FadeShapeValue`), and Premiere then renames the transition Custom Fade.

| Probe | Result |
| --- | --- |
| A0 read | PASS. `read_timeline` counts 1 on A1; the click on the 2-frame transition selects it. Alignment lists Center at Cut, Start at Cut, End at Cut, Custom Start. |
| A1 Duration | NO READ-BACK, not modelled. Windows OCR drops every `dd:dd:dd:dd` string (white or blue, any crop or scale) and Ctrl+C in the field copies nothing. Duration stays a GAP. Set it when adding: `add_transition` `duration_ticks`. |
| A2 Alignment -> Start at Cut | PASS. Saved 3.0-3.067 s, `cut_at` 0; Undo empty; 6.0-6.1 s. |
| Fade Value -> 50 | PASS after two fixes: the read-back polls (the panel redraws on the rename) and reads a crop of the panel (whole-window OCR missed "50"). |
| Fade Shape -> Linear | PASS. `FadeShapeType` 0. |
| Replay `effect-controls-ui-audio` | PASS 3/3 (record, then a compare run). `effect-controls-ui` PASS 3/3 after the row-lookup change. |

Failures on the way: the replay stops on a command's error, leaving a dirty copy (still open, tool
round); a replay whose every case was SKIPPED-INPUT printed PASS (fixed: it fails now).

Next round faster: a digit reader for Premiere's timecode font (templates from known values) would
give Duration a read-back. The replay should give an erroring case a verdict and undo its setup.

## Round 9 (command, user's request 2026-11-30): a transition on each of touching clips

The user: many text clips back to back; a transition put between two joins them, so each one cannot
have its own. Written before running: on clips cut at 3 s, the first's end single-sided and the
second's head single-sided must both land (pass), not one shared transition or one refused (wrong).

| Probe | Result |
| --- | --- |
| Tail single-sided (no alignment) | PASS. 2.0-3.0 s, outgoing only. |
| Head single-sided | PASS with alignment 0, which the parser now fills in (without it Premiere moves it to the previous clip's end, FACTS). |
| Both at one cut | PASS. Two transitions, 2-3 s outgoing and 3-4 s incoming. |
| Three clips cut at 2 s and 4 s, 0.5 s each end, tails first and heads first | PASS both orders. Four transitions each on its own clip; frames inside the new ones change; one Undo clean. |

Replay `transitions-single-sided` PASS 3/3 relying on the default, then 5 cases recorded.

## Round 10 (command): a read-back for timecode rows (Duration)

Written 2026-11-30 before running. Windows OCR drops every `dd:dd:dd:dd` string (round 8), so read the
digits from pixels: `add_transition` (UXP, no input) puts a Cross Dissolve of a known N frames at the
3 s cut of `fixture simple`; selecting it shows `00:00:SS:FF` beside Duration. Templates come from
N = 10-29 (every digit in the units slot); the held-out set N = 1, 5, 31, 47, 58, 73, 89 checks them.

| Probe | Expect | Pass line | Wrong if |
| --- | --- | --- | --- |
| H harvest | the blue run right of `Duration` has the same width for every N (fixed-width digits) | slot positions agree across samples | widths differ (proportional digits: slots must be found per image) |
| R read held-out | the reader returns each held-out N's timecode | 7/7 exact | any wrong digit |
| W write: `set_transition_setting` V1 3 s "Duration" "00:00:00:20" on a 10-frame Cross Dissolve | save: the transition is 20 frames (start/end move); Undo empty | one transition's times change | a clip changes, or the read-back disagrees with the save |

### Round 10 results (live 2026-11-30, run 20261130-020130-round10-duration, input queue)

| Probe | Result |
| --- | --- |
| H harvest | PASS. 27 strips; every one's timecode starts at the same column, and digits are fixed-width (6 px digits, 3 px colons). The first attempt stopped: OCR read "Center at Cut" as "Centerat Cut", so dropdown names are now compared without spaces. |
| R held-out | PASS 7/7 exact. Worst in-class distance 12.7k; the nearest two digits are 170k apart; the reader refuses above 4x the worst. |
| W write | PASS. Video 10 -> 20 frames, centred; audio 2 -> 10 frames. Only the transition's times change; Undo empty; 5.0-6.9 s. |
| Replay | `effect-controls-ui-duration` PASS 2/2 after recording; `effect-controls-ui` 3/3 and `-audio` 3/3 still PASS. Planted break (21 frames asked, golden 20): CHANGED. |

Next round faster: the replay still stops on a command error (the next open item), and each UI
family waits for its own idle window; one window could carry all three families.

## Round 11 (tool): the replay gives an erroring case a verdict and goes on

Written before running: a failed setup or drive call gives the case ERROR with its message. The
replay then undoes the drive if the drive changed anything, undoes the setup steps that ran, and
goes on. Pass line: add edit, then a planted error (`add_transition` with an unknown match name after
Add Edit), then label green, run on one copy, gives PASS, ERROR, PASS. The third case's baseline check
proves the copy was restored. Wrong if the run stops at the error or the third case reports drift.

Result (live 2026-11-30, run 20261130-022145-round11-replay-errors): PASS, ERROR
(`AE.no_such_transition`), PASS; the run ends FAIL (1 of 3 not PASS), as it should. Not yet exercised:
a drive that changes the project and then fails. It is undone when the error snapshot differs from
`before`.

## Round 12 (command): rows hidden in closed Effect Controls groups

Written 2026-11-30 before running: Cross Dissolve's `Transition Timing` group is closed and holds
Start and End. P1: OCR shows how a closed header reads. P2: one click on its twirl shows Start and
End, and the save does not change. P3: `set_transition_setting` Start 0 -> 20 gives a one-value diff
and Undo restores it. Wrong if opening is an edit, or the rows stay hidden.

Results (live 2026-11-30, run 20261130-022846-round12-collapsed-groups):

| Probe | Result |
| --- | --- |
| P1 | `> Transition Timing` when closed, `v ...` when open: the twirl is the line's first OCR word. |
| P2 | PASS. Start and End show; save diff empty. |
| P3 | PASS. Start 0.0 -> 20.0, the only change; Undo empty; 7-8.5 s. |
| Regression | The first compare run gave Fade Value ERROR (its number sits ~175 px right of the label, outside the strip). The replay went on (round 11), and the next case's baseline check passed, which proves the "drive changed, then failed" undo path. The strip now spans 260 px, and a number counts only when two of three scales agree. All 9 UI cases PASS. |

Cost: number rows read three times, about +1.5 s per command.
Next round faster: effects (not transitions) open in the same panel; check whether their rows need
the same route, or whether set_param (UXP) already covers each value.

## Round 13 (command): effect value types set_param had not proven

Written 2026-11-30 before running. The value inventory marks all 1,758 effect values as settable by
`set_param`, but FACTS had proven only numbers and points. Checkboxes (397 values) and dropdowns
(index floats) were OPEN (rows 225, 228). Probes: Motion Uniform Scale true -> false, Gaussian Blur
Repeat Edge Pixels true -> false, Blur Dimensions 0 -> 1. Pass: save and timeline change; Undo empty.
Wrong if the value reads back but nothing renders (as Blend Mode did, row 401), or the save does not change.

Results (live 2026-11-30, run 20261130-024952-round13-effect-values, no input): all three PASS,
recorded then compared (3/3). The blur frames changed 5% and 14%. Colour params read back `None`:
the next gap, which needs a panel change (read Color as [r, g, b, a], write `new ppro.Color`) and a
panel reload, so a UXP Developer Tool load of this checkout first.

## Round 14 (command): colour params read and set

Written 2026-11-30 before running: Tint Map Black To and Map White To read `None`. Change the panel
to read a `Color` as [r, g, b, a] and write four numbers as `new ppro.Color`. Pass: the frame turns
and the save changes; Undo empty. Wrong if the read stays `None` or the write throws.

Results (live 2026-11-30, run 20261130-030216-round14-colour, UDT loaded this checkout): PASS on
both; every pixel of the frame changed; replay `effect-controls-colour` recorded. The colour read
changed `effect-controls-add-effect-tint`'s timeline read (`null` -> the colours), so that family was
re-recorded (diff checked: only those two values) and compared PASS 4/4.
Found on the way: the UDT-loaded panel floats over Effect Controls and took the UI route's clicks
(5 UI cases ERROR, the replay went on). Fixed with a click guard plus a window move; 9/9 UI PASS.

## Round 15 (method 5): premiere_dialog

Written 2026-11-30 before running: one command fills any dialog its .eve template describes. Pass:
Sequence > Add Tracks... with video Amount 2 and audio Amount 0 adds exactly V4 and V5, and one Undo
leaves an empty diff. Wrong if a field is typed into the wrong control or the dialog stays open.

Results (live 2026-11-30, run 20261130-032508-round15-dialog): PASS. Save diff: V4 and V5 added,
nothing else. Undo empty. Compare run PASS, 4.6 s. Templates: 144 dialogs, 596 controls
(`docs/research/premiere-dialogs.json`, from `tools/premiere/eve_dialogs.py`).
Three failed tries on the way, each recorded in the run:
1. OCR could not read the number in a focused field. Fixed by reading the field's own Edit control with WM_GETTEXT.
2. Tab after typing moved focus to a popup, and the next click could not take it back. Fixed by dropping Tab.
3. A click 20 px right of the label missed a field that had no focus. Fixed by clicking on the field's blue digits.
Only number fields so far; checkbox and popup fields refuse with Escape until each is proven live.

## Round 16 (method 5): premiere_dialog popups and checkboxes

Written 2026-11-30 before running. Pass: Add Tracks with Placement Before First Track puts the new
track first, so V1's clip moves to V2. Speed/Duration with Speed 50 and Reverse ticked doubles the
clips and sets `reversed`. One Undo empties each. Wrong if the popup or checkbox state read back
differs from what was asked.

Results (live 2026-11-30, run 20261130-034108-round16-dialog-fields): PASS on both. Compare run 3/3
PASS: Add Tracks 4.6 s, Placement 9.1 s, Speed 6.3 s.
On the way:
- The first Placement try, After Video 1, applied, but the save diff could not tell where the track went in. The case now uses Before First Track.
- Speed's Ripple label was found twice, once by each OCR pass. Fixed: one label counts once.
- Ripple was left ticked by an earlier probe. Premiere remembers it, so the replay case sets it back off.

## Round 17 (offline tier): the helper-side fake, menu route

Written 2026-11-30 before running. Pass: every replay case driven by `menu_command` runs through the real
`menu_command`, `keys.run_focused` and `menu.find`/`invoke` code on a fake of the Win32 surface. The fake
holds the rules measured in rounds 2-5, and each case gives its golden save effect, with one Undo
restoring. Each command run without its measured precondition does nothing. A planted break fails the
offline replay.

Results (offline, 2026-11-30):
- PASS on 5/5 menu-route cases: Add Edit, Label Green, Apply Audio, Apply Video, and Default to Selection.
- Without a selection, Default to Selection and Label do nothing.
- Add Edit with one clip selected cuts only that clip.
- A menu item with no measured rule is refused, not guessed.
- Planted break (Apply Audio Transition sent to video tracks): offline replay FAIL on `transitions-apply-audio-at-edit`.
Found: after a DID-NOTHING drive, one Undo undoes the setup's last change. A DID-NOTHING check must not then demand an empty Undo diff.
Not faked yet: key and Premiere UI routes (dialogs, Effect Controls).

## Round 18 (offline tier): the helper-side fake, dialogs

Written 2026-11-30 before running. Pass: the real `premiere_dialog` code runs on a fake dialog surface
and reproduces each `dialogs` golden, with Undo restoring each. The fake's layouts are the live OCR boxes
(`tests/data/dialogs/layouts.json`), and its behaviour is the FACTS dialog rows: default focus,
blue-digit clicks, the popup list window, checkbox pixels, Enter and Escape. A planted break in the real
command fails the offline replay.

Results (offline, 2026-11-30):
- 3/3 dialog cases and 5/5 menu cases PASS.
- An item missing from a popup presses Escape and changes nothing.
- An unknown field is refused before the dialog opens.
- Ripple, which Premiere remembers, is set both ways.
- Planted break (the checkbox click back at 9 px left of its label): offline FAIL on `dialog-clip-speed`.
- The first planted run crashed the replay instead of failing it. Fixed: a command that raises on a fake now counts as a failed case.
The fake's OCR reads every line exactly; live OCR misses some (FACTS). Not faked yet: Effect Controls and keys.

## Round 19 (offline tier): the helper-side fake, Effect Controls

Written 2026-11-30 before running. Pass: the real `set_transition_setting` orchestration and row writers run
on a fake. It models each transition as the save stores it and replaces only the pixel readers, which are
tested on real strips. Each of the 9 Effect Controls goldens comes back key by key (params, settings,
start, end, cut_at, name), with Undo restoring each. A planted break fails the offline replay.

Results (offline, 2026-11-30):
- 9/9 PASS: Ease In, Invert Focus, Type, Start (inside a closed group), audio Alignment, Fade Value,
  Fade Shape, and both Durations.
- With them, all 17 helper-route replay cases run offline.
- An option the list lacks presses Escape and changes nothing.
- A click where no transition is selects nothing and types nothing.
- Opening a group changes no save.
- Planted break (closed groups no longer opened): offline FAIL on `effect-controls-ui-transition-start`.
Found by the fake: when Effect Controls lost the transition, `collapsed_groups` raised a bare StopIteration,
which asyncio reports as an unrelated error. It now says the panel no longer shows the transition.
The fake's panel layout is its own, not measured; the pixel readers keep their real-strip tests.

## Round 20 (coverage): GAP batch 1 on the no-input menu route

Written 2026-11-30 before running. Pass: each command changes what its name says in the save or the
timeline read, and one Undo restores it. Wrong if a command returns DID-NOTHING with the save unchanged,
or if an Undo leaves a change.

Results (live 2026-11-30, run 20261130-043338-round20-gap): 10/10 recorded and compared PASS. The
commands are Clip > Enable, Edit > Clear, Label Blue, Label LIGHT GREEN, Add Marker, Clear Markers,
Mark In, and the three Time Interpolation items. LIVE-MODELLED rose from 7 to 17.
On the way:
- Frame Blending first read DID-NOTHING. The raw XML had `<TimeInterpolationType>1</TimeInterpolationType>`, which
  `prproj_reader` did not read. It reads it now, only when present, so no older pair changed (offline 41 pairs PASS).
- Clear Markers' setup Add Marker needed `undo: true`: without it the next case found the copy off its baseline.
- Mark In shows only in `read_timeline`; the save diff does not read the sequence In point.
The menu fake holds the rules for all 10, so the offline replay runs 27 cases on the fakes.

## Round 21 (coverage): GAP batch 2

Written 2026-11-30 before running. Pass as in round 20: each command changes what its name says, and one
Undo restores it. A DID-NOTHING is checked against the raw XML before it is believed.

Results (live 2026-11-30, run 20261130-045018-round21-gap): 17 recorded and compared PASS on a fresh copy.
They are all 16 label colours, Edit > Cut, Mark Out, Mark Selection, and Clear In and Out. LIVE-MODELLED
rose from 17 to 34, and GAP fell to 635.
DID-NOTHING results, each checked against the raw XML:
- Label G: label 14 is the fixture clip's own. The case now sets Blue first.
- Fit / Fill frame: the raw XML is identical, because the clip is already the sequence's size. Dropped.
- Group: the raw XML gains a Node ID per grouped clip and nothing names the group. Kept as UNSEEN.
One stall: a `save_project` hung on Premiere's "Saving project" window for over 90 s, with the main
window still responding. Escape closed it (fixture copy, user idle 33 min). Each case then ran clean,
alone and in the full family, so the cause is not known.

## Round 22 (coverage): GAP batch 3 and clip links

Written 2026-11-30 before running: as rounds 20-21, with the setup steps (Mark In / Out, Add Edit, Group,
Unlink, Add Marker) undone after each case.

Results (live 2026-11-30, run 20261130-051337-round22-gap):
- 15 recorded and compared PASS on a fresh copy. LIVE-MODELLED rose from 34 to 49.
- Link first read DID-NOTHING, but the raw XML showed the sequence's LinkContainer changing.
  `prproj_reader` now marks a clip in no link `unlinked`. That changed 4 older goldens, each with real
  information: Edit > Clear and Edit > Cut leave A1 unlinked, and a frame-hold part is unlinked. Batches
  1-3 were re-recorded live.
- Ungroup: its setup's Group changed nothing in the raw XML this time, so Group is not reproducible yet.
  Moved to `gap-unseen`.
- The menu fake now models links, the Link/Unlink item (one id, labelled by the selection), Copy / Paste,
  Ripple Delete, Lift / Extract, frame holds, range markers and subsequences. All batch goldens come back
  offline.

## Round 23 (coverage + offline tier): key route replay cases and fake

Written 2026-11-30 before running. Pass: LIVE key commands get a measured model, through the input queue on
a fixture copy, with one Undo restoring each. The key route runs offline through the real `key_command`
code (`keys.run_command`, `run_focused`, `press_command`). The fake's clip comparison is now the save diff's
own pairing rule.

Results (live 2026-11-30, run 20261130-054142-round23-keys): 6/6 recorded and compared PASS. They are
volume up and down, slide right, slip left, ripple trim to playhead, and Mark Clip. LIVE-MODELLED rose
from 49 to 55.
- The fake used to match clips by start time. `save_diff` pairs a removed and an added clip of the same
  name instead (a slid clip is `changed` with a `start` field), so the fake now uses that rule.
- Offline: 79 pairs and 65 cases on the fakes PASS. A key command without its selection changes nothing.

## Round 24 (coverage): GAP batch 4, Graphics and Titles

Written 2026-11-30 before running: graphics menu items on the no-input route. Pass as rounds 20-23.

Results (live 2026-11-30, run 20261130-055432-round24-graphics): 7 recorded and compared PASS. They are
New Layer > Text, Vertical Text, Rectangle, Ellipse, Polygon, and Align to Video Frame > Left and Top.
LIVE-MODELLED rose from 55 to 62. Each New Layer adds a 5 s Graphic on V2 at the playhead.
Results that are not a PASS, each checked against the raw XML:
- Send to Back is UNSEEN: the two Shape components swap, but the reader reads both as the same Shape.
- Reset Duration on a fresh graphic changes nothing.
- File > New > Bin is refused by CutDeck's guard, as it should be.
The menu fake holds the New Layer and Align rules.

## Round 25 (coverage): GAP batch 5, graphics align and distribute

Written 2026-11-30 before running. The remaining Align to Video Frame, as Group and to Selection items
and Distribute (20), on the no-input menu route. Pass as rounds 20-24.

Results (live 2026-11-30, run 20261130-060616-round25-align): 20/20 recorded and compared PASS, with
LIVE-MODELLED now 82. The first run gave 15 DID-NOTHING, and each was a true no-op:
the save was byte-identical.
- Centring an already centred shape changes nothing, so those setups move the shape off centre first.
- After New Layer only the new layer is selected, so Align to Selection and Distribute had one layer to
  work on. Edit > Select All with the Program Monitor focused selects every layer, and those 10 cases
  are now input cases.
- Reset All Parameters changed nothing after Align Left. Dropped.
Review fix: the six as-Group cases were first recorded with one layer selected, which made them the
same as plain Align. They were re-recorded with every layer selected (run 20261130-062926-round25b-group),
and both layers now move together. Left and Top use a mirrored setup, because the box already touched
those edges.
The menu fake models layer positions, the selected layers and the panel focus.

## Round 26 (coverage): View state, sorted by reading files first

Written 2026-11-30 before running. Each View item is classed by reading before anything is toggled: is
its state a key in the Prefs file (read-only rule), saved in the project, or neither? Probe only what
is in the project or unknown, and restore it to the value read before.

Results (live 2026-11-30, runs round26): Playback Resolution and Paused Resolution are saved on the
sequence. 8 items were recorded and compared PASS, with a `restore` step in place of Undo. LIVE-MODELLED
is now 90.
- Display Mode is not saved in the project (UNSEEN), but its menu check mark shows it. `menu.items` now
  reads check marks.
- Rulers, Guides, Snap, Dynamic Waveforms and Magnification are Prefs keys, so they are REFUSED. So are
  Workspaces, Window > Mode > Export / Import and Window > Projects (another project). GAP is now 551.
- The menu fake models the resolutions and runs `restore`.

## Round 27 (coverage + replay tooling): menu check marks in the snapshot

Written 2026-11-30 before running. Pass: view state the save does not hold gets measured from Premiere's
own menu check marks, with the same verdicts as before. The Window lists named after sequences and
projects stop inflating GAP.

Results (live 2026-11-30, run 20261130-070228-round27-menu-checks): 14 view cases recorded and compared
PASS. That is 8 resolutions, now with their check marks, plus 5 Display Mode items and the full set
re-run. LIVE-MODELLED is now 95 and GAP 542.
- The first run gave an empty menu part, because the helper predated round 26. The snapshot now stops
  and says to restart it.
- The baseline check was tripped by marks that follow the open sequence and selection, so it now
  ignores the menu part. A drive's own effect and the restore check still count it.
- Comparison View: the monitor really changes (screenshot), but its own item is greyed and never
  checked.
- Three greyed Display Mode items did nothing on a plain sequence.
- An older family, gap-batch4, was re-run live with the new snapshot: 7/7 PASS.

## Round 28 (ledger): clean rows before the next GAP batch

Written 2026-11-30, no live runs. The GAP count overstated the work, for two reasons.
- Catalogue paths kept the binary's translator notes (`Graphics and Titles#{comment}DVAGE-6442 > ...`),
  so a live menu item could land in a separate `menu:` row. The `cmd.` row stayed GAP while the
  `menu:` row held the golden (Polygon).
- Items the rules never run still counted as GAP: Help, Preferences, Keyboard Shortcuts, About, Team
  Project, and Edit in Audition / Photoshop.

`ledger.py` now strips the notes, merges each `menu:` row into its command and carries the goldens
across, and refuses those items. Result: LIVE-MODELLED stays 95, GAP 493,
REFUSED-by-rule 182.

## Round 29 (coverage): GAP batch 7, the rest of Edit / Markers / Clip / Sequence with no dialog

Written 2026-11-30 before running. Every item was sorted by reading files first:
- Prefs keys, so REFUSED-by-rule (read-only rule): Sequence > Linked Selection
  (`TL.PREFLinkedSelectionState`) and Markers > Ripple Sequence Markers
  (`FE.Prefs.Timeline.SequenceMarker.Ripple.Mode`).
- Not in the Prefs file and not in the fixture XML, so probed with a `restore` step (the second toggle):
  Show Through Edits, Selection Follows Playhead, Copy Paste Includes Sequence Markers.
- Probed with Undo: Edit > Redo (after Add Marker and Undo), Add Color Reference Marker, Remove Unused
  (after clearing the only use of `fixture-clip-2`), Consolidate Duplicates, Generate Source Clips for
  Media, Breakout to Mono, Mark Split > Video In.
- Not probed: they need things the fixture lacks (a multicam clip, captions, a Source Monitor clip,
  an edit-point selection), or the replay ignores their only effect (playhead and selection are
  VIEW state).

Predictions, and the pass line. Redo adds the marker that the setup undid. Color Reference Marker adds
a sequence marker of its own kind. Remove Unused drops `fixture-clip-2` from the project list. Each one
passes if one Undo (or the restore) returns the save to empty. Predicted DID-NOTHING: Consolidate
Duplicates and Generate Source Clips (the fixture has no duplicates and no clip without a source),
and Mark Split (a Source Monitor command). It would show I was wrong if any of these changes the save,
or if Redo or Remove Unused leaves the save unchanged.

Results (live 2026-11-30, run 20261130-234144-round29-gap7). Only 3 of the 10 cases ran. Live work stopped
when the user minimised Premiere and went on with other apps. Opening another copy would have brought
Premiere to the front under them.
- Add Color Reference Marker: RECORDED on two fresh copies. It adds a `ColorGrade` sequence marker at the
  playhead, and one Undo restores it. LIVE-MODELLED is now 96. The menu fake treats it as Add Marker.
- Edit > Redo: RECORDED on the first copy, DID-NOTHING on the second (the save diff was empty around the
  drive). 1 of 2 is not a model, so its golden is held back (not committed).
- Remove Unused: it removes `fixture-clip-2`, and Undo brings it back with an empty save diff. But
  `list_project` then lists it last, and the replay's project part is order-sensitive, so the verdict was
  UNDO-INCOMPLETE and the copy left its baseline. That is a snapshot question (a tool round), not a model.
- A case on `fixture layered` cannot pass the baseline check, because the baseline reads only the case's
  sequence. The Remove Unused case therefore keeps `fixture simple` and runs its setup on `fixture layered`.
- Not run: Consolidate Duplicates, Generate Source Clips, Breakout to Mono, Mark Split > Video In, and
  the three unknown toggles. Their case definitions are in this round's plan above.
- Linked Selection and Ripple Sequence Markers are now REFUSED-by-rule (prefs keys). GAP is 489.

Improve the loop: compare `list_project` items as a set by name (the panel sorts them itself), and let a
case on another sequence take its own baseline. Both are tool changes, for the next tool round.

## Round 30 (replay tooling): project items compare as a set

Written 2026-11-30 before running, offline only. In round 29, Remove Unused's Undo re-added its item
last in `list_project`, with an empty save diff. Pass: on that round's snapshots, the reordered list
diffs empty, the drive still shows the removed item, and every kept pair still turns back into its
golden. It would show I was wrong if any golden changed, or if a removed item stopped showing.

Results: `snapshot.diff` sorts the project part's `items` before it compares them. On the round 29
Remove Unused snapshots, the drive still shows `fixture-clip-2` gone, and the order noise is gone from
the Undo diff. Offline replay PASS (119 pairs, 100 commands, 105 fake cases); no golden changed. A test
holds both directions.

Undo is still not empty, for a second reason: Clip > Enable, Edit > Label > G and Sequence > Captions >
Hide All Caption Tracks change their check marks, because after Undo the re-added item is selected. The
Undo check counts the menu part (the baseline check does not). Next: measure which check marks follow
the selection, by selecting and deselecting with nothing else changed, before deciding to leave them out
of the Undo check.

## Round 31 (coverage): the rest of GAP batch 7

Written 2026-12-01 before running, with round 29's case drafts and predictions unchanged (round 29 above).
The cases are in family `gap-batch8`: Redo, Remove Unused, Consolidate Duplicates, Generate Source
Clips, Breakout to Mono, Mark Split > Video In, and the three toggles with a `restore` step. Pass: a
recorded effect on the first copy, then the same effect and an empty Undo on four more fresh copies.
Redo gets five runs because round 29 saw it work only once in two.

Results (live 2026-12-01, run 20261201-102312-round31-gap8; one recording run, then four compare runs,
each on a fresh copy):
- Edit > Redo: RECORDED, then PASS 4/4. It puts back the marker the setup's Undo took away. Round 29's
  miss on the second copy did not come back, and nothing here says why it happened.
- Show Through Edits, Selection Follows Playhead, Copy Paste Includes Sequence Markers: RECORDED, then
  PASS 4/4. Each turns its own check mark on and changes nothing saved; the restore turns it off.
  The menu fake now holds these three and Redo (an Undo pushes onto a redo stack, any new change
  clears it). Planted breaks: with Redo or a toggle turned into a no-op in the fake, the offline replay
  fails on that case.
- DID-NOTHING 5/5, checked against the raw saved XML: Consolidate Duplicates and Generate Source Clips
  (only the save time and lines that move unchanged); Breakout to Mono and Mark Split > Video In (only a
  `TrackItem` `Node` ID on the selected clip, `NextID` +1, which Undo keeps). Their cases moved to
  family `gap-did-nothing`, and their pairs to `output/round31-held/` (no golden). A Node ID also
  appears when a command does nothing to the clip, so the Node IDs that round 21's Clip > Group left are
  no evidence that Group did anything.
- Remove Unused: UNDO-INCOMPLETE again, now only from the menu part (Clip > Enable, Edit > Label > G,
  Hide All Caption Tracks). Case moved to family `gap-undo-menu` until the check-mark question
  (round 30) is measured.
- LIVE-MODELLED 96 -> 100, DID-NOTHING 3 -> 7, GAP 489 -> 481. Offline replay: 124 pairs, 105 commands,
  110 fake cases.

Setbacks:
- Premiere had crashed at 09:57 during another session's call (crash data in `output/premiere/crashes/`).
  It was started again by opening a fixture copy, and the panel was loaded from UDT once the user had
  been idle for 5 minutes.
- The fixture's media lived in the deleted `premiere-coverage` worktree. Copies opened after that showed
  Link Media and blocked, and four `fixture-copy` calls timed out. The fix: rebuild the two clips with
  `fixture.ready_media` (byte-identical, sha256 checked) in this checkout's `output/verify-cutdeck/media`,
  which the fixture's `RelativePath` (`..\media\...`) finds. The dialog ignored IDCANCEL, so it was
  closed with one click on Cancel, after 5 minutes of no user input.
- `close-fixture-copies` failed once, because a copy was not yet active within 10 s; it worked on the
  retry.

Improve the loop: `fixture-copy` should check the fixture media first (`ready_media`), because a missing
clip turns every new copy into a blocking dialog. That is a tool change, for its own round.

