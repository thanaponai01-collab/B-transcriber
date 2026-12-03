---
name: premiere-command-coverage
status: open
updated: 2026-11-30
---

# Mapping Premiere's internal command layer (coverage ledger, Round 1)

## What we know

- Premiere ships its menus as plain text: `Settings/EveScripts/Menus/*.eve` map every menu label to its internal command (`idName: 'cmd.sequence.lift'`, or a numeric `id:`). `*.adam.eve` beside them are the dialog and preferences templates, each control in file order. No decompiling is needed for names, ids or dialog fields.
- The user's `.kys` lists every bindable command (1,516 on 27.0.0.88), bound or not; the factory `.kys` lists only bound ones (410). `cutdeck.keys.load` skips unbound items, so it is not a catalogue.
- Non-menu commands have no display name keyed by command name in the zdictionary; that join lives in code. Leave `display` empty rather than guess.
- The live Win32 menu (462 items) joins the `.eve` by path for 70% of items (308 of 440 kept); the rest are added at runtime (File > New > Project..., Team Project, labels renamed by the user). They keep their Win32 id as `menu:<path>` rows. `list_menu` caps its reply at 400 items; `cutdeck.menu.items()` does not.
- Live menu items hold private data (recent file paths, sequence names under Window > Timelines, the account email under Help > Sign Out): `catalogue.PRIVATE` drops them. Never commit a raw live menu read.
- The command log is a weak use signal for internal commands (16 Undo calls is the top): it records CutDeck calls, not hand edits. Agent use by CutDeck command: hks_status, list_project, then set_param (762).
- `GetLastInputInfo` counts the agent's own keys (2026-11-29, user idle 325 s: 5/5 F24 presses reset it to 0.05 s, control grew 2 s). Fixed 2026-11-29: `cutdeck.win_input.send_input` records each send; `user_idle_s` skips it (live: idle kept growing through 5 F24 sends). Every SendInput must go through `send_input`, or the gate breaks again.
- The 1,417-command Control Surface read of 2026-10-16 is gone; the `harness-temp/commands-*.json` files are the synthetic harness's own output (`test.command.N`), not that read.

- Live 2026-11-29: the menu route takes no input once UXP `open_sequence` ran: `Sequence > Add Edit` as WM_COMMAND with `focus: null` worked 5/5 with Premiere in the background (foreground unchanged); without `open_sequence` on a freshly opened copy it did nothing 5/5.
- A fixture copy opens with the shell open verb in ~1.2 s and becomes active; nothing closes it again (no route), so copies pile up open: tell the user.
- The save is the strongest read: it holds labels, transitions (with `cut_at`) and every filter param with its range; `read_timeline` misses labels and transitions; the save missed parameter values until prproj_reader read named video params. Compare save + timeline + changed frames, never one alone.
- Only measured read noise: `read_timeline` `timings`. Baselines ignore view state (active sequence, playhead, selection).
- Value inventory by UXP, no input: 118/118 transitions (2,381 saved values) and 115/115 effects (1,758) read from saves in ~50 s each; one Undo restored every one.
- Shell heredocs through the Bash tool collapse `\` (the `\?\` long-path prefix broke three times): write such code with the Write tool.

- UXP cannot hand back a transition: `getTrackItems(TRANSITION)` gives one null per transition (count only). Own transition settings in place need the Effect Controls UI (input queue); the donor route makes a copy.
- The three Apply Transition menu commands work on the no-input menu route after `open_sequence`: nearest edit to the playhead with nothing selected, every edge of the selection otherwise; Default to Selection needs a selection.

- Transition own settings in place: the Effect Controls UI works (Ease In 34 -> 50, exact one-value diff, Undo clean, repeatable); now a command: `premiere_set_transition_setting` (Premiere UI route, OCR row by label), replayed as an input case.
- The user's shortcuts for the three Apply Transition commands give diffs equal to the menu route.

- Add Edit cuts only selected clips when a selection exists, and a selection survives Undo: clear it before Add Edit.
- Effect Controls dropdowns and checkboxes (round 7): a dropdown's list is its own foreground window (screen grab + OCR, pick by name; the save stores the option's index); a checkbox is a 12x12 outline right of its label, read from pixels. OCR reads a box as "O", "..." as "—" or ".", a chevron as "v". The timeline `\` toggles zoom: check the fit.
- File > Close Project closes the project in front (window title), not the UXP-active one: pick it under Window > Projects first.
- Keep one fixture copy open (alike-named sequences send Window > Timelines to another project); `cdv.py close-fixture-copies`.

## Tried

- 2026-11-29: catalogue + ledger + snapshot/diff + offline replay built, no Premiere used except one read-only `menu.items()`. Ledger baseline: LIVE 30, DID-NOTHING 3, REFUSED-by-rule 82, GAP 665, lead-only 1,001, LIVE-MODELLED 0. Tools: `file:tools/premiere/catalogue.py`, `file:tools/premiere/ledger.py`, `file:tools/premiere/replay.py`.

- 2026-11-29 (live): fixture built (resumable), 5 goldens (3 Effect Controls on UXP, Add Edit and Label on the no-input menu route); full live replay PASS twice unchanged (~40 s); planted breaks (set_param 60, transition at start, a save_diff change) all caught.

- 2026-11-29 (round 2b tool, round 3 command, branch coverage/round2-transitions): ledger model fields from goldens; read_timeline counts transitions; 3 Apply Transition commands LIVE-MODELLED (LIVE-MODELLED 2 -> 5); UXP transition handle tried and failed (null items: `file:uxp/cutdeck/transitionProbe.js`).

- 2026-11-29 (round 4 tool, round 5 command): idle gate fixed; Effect Controls UI sets a transition's own setting; gold a-d all PASS.

- 2026-11-29 (round 6): set_transition_setting LIVE-MODELLED; full live replay 10/10 twice (62 s).

- 2026-11-29 (round 7): set_transition_setting takes dropdowns (Type) and checkboxes (Invert Focus); 3/3 replay PASS twice; planted break refused by the read-back.

## When to retry

- Re-run `tools/premiere/catalogue.py` and `ledger.py` on every Premiere update (27.1 Beta); `cdv.py doctor` flags a changed build or command table.
- Re-run `transitionitems` on every Premiere update: if entries stop being null, a UXP read/set of transition settings becomes possible.
- 2026-11-30 (round 8): audio transition Alignment, Fade Shape, Fade Value set in place (goldens). Duration: no read-back (Windows OCR drops dd:dd:dd:dd timecodes; Ctrl+C in the field copies nothing).
- 2026-11-30 (round 9, user ask): single-sided add_transition gives each touching clip its own transitions, both ends, either order.
- 2026-11-30 (round 10): Duration read back from Premiere's own timecode glyphs (templates from add_transition durations, 7/7 held-out); set in place for video and audio transitions. Retry the template build after a Premiere update or display scale change.
- 2026-11-30 (rounds 11-12): the replay gives errors a verdict and goes on; closed Effect Controls groups open by their `>` twirl (view state). Number read-back needs two agreeing strip reads at x2/x3/x4, because Windows OCR misreads single scales.
- 2026-11-30 (round 13): set_param proven on checkboxes and dropdown indexes (no input). Colours read back None: next.
- 2026-11-30 (round 14): colours read as [r,g,b,a] and written as new ppro.Color. A UDT-loaded panel floats over Effect Controls: guard clicks (_click_main) and move it.
- 2026-11-30 (round 15): premiere_dialog fills number fields of any .eve-described dialog. An unfocused number field is blue text: click the digits, not beside them; don't Tab between fields; read back with WM_GETTEXT.
- 2026-11-30 (round 16): premiere_dialog popups (OS_PopupWindow list, OCR + click) and checkboxes (15 px left of label, pixels). Dialogs remember checkbox state: set it back.
- 2026-11-30 (round 17): tests/fakes/premiere_input.py fakes the menu route at Win32 (menu.items/_user32/premiere_window) with measured rules; offline replay runs menu cases on it. Unmeasured items raise.
- 2026-11-30 (round 18): tests/fakes/premiere_dialogs.py fakes dialog pixels/OCR/clicks from measured layouts (tests/data/dialogs/layouts.json); offline replay runs dialog cases.
- 2026-11-30 (round 19): tests/fakes/premiere_effect_controls.py: all 17 helper-route replay cases run offline. Keys: no case, no fake.
- 2026-11-30 (round 20): GAP batch 1, 10 menu commands LIVE-MODELLED (17 total). Check DID-NOTHING against raw XML: the reader missed TimeInterpolationType.
- 2026-11-30 (round 21): GAP batch 2, 34 LIVE-MODELLED. A save can stick on Premiere's 'Saving project' window: panel goes busy; Escape (gated) clears it.
- 2026-11-30 (round 22): GAP batch 3, 49 LIVE-MODELLED; reader reads clip links (unlinked flag). Group not reproducible.
- 2026-11-30 (round 23): key route replay + fake (keys.press dispatched by name); 55 LIVE-MODELLED. Fake clip diff = save_diff pairing.
- 2026-11-30 (round 24): Graphics New Layer + Align modelled (62 LIVE-MODELLED). Send to Back UNSEEN (reader can't tell shapes apart).
- 2026-11-30 (round 25): all graphics Align + Distribute modelled. Multi-layer select = Edit > Select All, focus program. Check a DID-NOTHING setup isn't already in the target state.
- 2026-11-30 (round 26): read prefs/XML keys BEFORE toggling a View item; resolutions saved on the sequence (restore step, not Undo); prefs toggles refused. menu.items has `checked`.
- 2026-11-30 (round 27): snapshot `menu` part (checked paths); goldens carry menu_effect. Restart the helper after menu.py changes (stale helper gave an empty part).
- 2026-11-30 (round 29): Add Color Reference Marker modelled (96). Redo 1/2 (not reproducible: retry 5x and look for what differs). Remove Unused: Undo re-adds the item last in list_project (save diff empty), so compare project items as a set before retrying. Read prefs before toggling: Linked Selection and Ripple Sequence Markers are prefs keys (refused).
- 2026-12-01 (round 31): Redo + 3 toggles modelled (100), Redo 5/5 this time. 4 DID-NOTHING (raw XML: only a Node ID on the selected clip, which any command touching it adds, so Group's round-21 Node IDs prove nothing). Fixture media lives under the checkout's output/verify-cutdeck/media: if the worktree that held it is gone, rebuild with fixture.ready_media or every new copy blocks on Link Media.
- 2026-12-03 (bridge replay): every menu/key replay case re-driven through the CutDeck Bridge (`native_command`, focus null): 62 of 90 equal the menu golden, none worse for a bridge reason; 23 more commands with no case read back (tracks, nudges, trims, targeting, lock, labels). It needs the timeline focused like the menu. An Undo after a command that did nothing rolled back another open project (inferred): undo only after a read-back shows a change, and keep the fixture master closed. Evidence: PREMIERE_FACTS "Bridge `cmd.run` against the menu route's goldens" and the three rows after it. Not re-run: paused resolution 1/8 and 1/16, Comparison View, Redo (did nothing once).
- Next: GAP queue by family.
