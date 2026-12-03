# Slice 4: audio, captions, monitor QC, history

Facts: ExecuteCommand returns 0 on a no-op and follows panel focus (FACTS:108). Working recipe: `open_sequence`, focus null. `read_timeline effects:"params"` shows clip Volume Level (linear, 0 dB = 0.1778; FACTS:490). `list_menu` reports check marks (FACTS:388). Already PROVEN: `increase/decreaseclipvolume`, monitor playback/paused 1/4-1/16, output alpha/red/green/blue.

## Audio
| id (ctx) | does | read-back | focus | tier |
|---|---|---|---|---|
| cmd.clip.audiooptions.nudgevolumeup/down (global) | +/-1 dB on selected A clip | select_clips, then read_timeline effects:"params" Volume Level x 1.122 | null | allow (same effect as proven `]`/`[`; guard: skip if Level unchanged, then no Undo) |
| ...nudgevolumeup3/down3 | +/-3 dB | same, x 1.413 | null | allow |
| cmd.clip.audiooptions.breakouttomono | breakout | none: menu route did nothing (FACTS:392) | - | deny (no effect proven) |
| ...gain, sourcechannelmappings, cmd.clip.audiocategorization | open dialog / Auto-Tag (analysis, may spawn a dialog or job) | dialog; none | - | deny |
| cmd.audio.mute.programmonitor / sourcemonitor / all (global) | mute monitoring | none known; the toggleaudio check mark if menu-listed | null | allow-with-guard: needs a check-mark or monitor read first; probe 1 id, report the read-back |
| cmd.audiomixer.* (ctx audiomixer: fadersafe, pannersafe, sendsafe, effectsafe, loop, meterinput, pre/post, touchafterwrite) | mixer-panel state toggles | `native_mixer` reads faders/mute only; no field for these | audiomixer panel | deny until a read exists (state toggles with no trace). `uif.window` focus move would be needed. |
| audiomixer edit, audiounits, copy/pastetrackeffects, showhidetracks | dialog / effect copy | none | - | deny |

## Captions
| cmd.caption.add.trackitem (global) | add caption segment at playhead | read_timeline captions on C track, count +1 | timeline; needs a caption track | allow-with-guard: sequence has caption track, copy only; Undo only if count rose |
| cmd.caption.edit.split / merge | split/merge segment | read_timeline caption count and times | timeline | allow-with-guard: same, plus playhead inside a caption / 2 selected |
| cmd.caption.edit.trackitem | edit text | opens editing UI | - | deny |
| cmd.caption.add.track ("...") | dialog | - | - | deny |
| cmd.graphicsinspector.* (bold, italic, align, caps, underline, sub/superscript, rtl) | text style on selected graphic | none: ExtendScript Source Text read is BROKEN (FACTS:157); only pixel diff via read_frame (weak) | needs graphicsinspector focus | deny for now |
| cmd.titler.misc.size/kern/lead.* | font size, kerning, leading | read_frame pixel diff of the text box region only | Essential Graphics/titler focus | allow-with-guard only if focus proved; else deny |

## Monitor QC
Check-mark route (list_menu View): cmd.monitor.guides (Show Guides), rulers, snapping, togglesafearea (Safe Margins), playback.qualityishigh, loop, output.composite, output.zoom.*. These are Prefs-file keys with no project trace, so the check mark is the only read (FACTS:388, :431 round 31 toggles were fine).
- allow (check mark; undo = same id again): guides, rulers, snapping, togglesafearea, output.composite (restores display mode), qualityishigh, loop.
- cmd.monitor.fx.mute (program.monitor ctx): read_frame diff on a sequence with an effect plus check mark. Allow-with-guard: context must be program.monitor; restore by the same id.
- output.zoom.*: allow, check mark "Fit" or percentage; context global.
- addguide / manageguides / saveguides / lockguides: dialog or file write; deny (lockguides allow with check mark).
- toggle transmit / output channels: no clear id found ("outputs" are output.red etc., proven). Toggle transmit: deny, no id in table; do not guess.
- split.screen (comparison) greyed, no trace (FACTS:389); deny. paused.resolution.eighth/sixteenth did nothing; deny.
- force.media.refresh: no read, deny. nudge.* act on selected object: deny.

## History
cmd.history.step.backward / forward (ctx history): deny. They move the History panel state, not an edit, so there is no proof of what they undid. Undo with nothing to undo takes another open project's step (FACTS:444 inferred). They would be safe only with all of: (1) exactly one open project (list_project), (2) a history length read before and after (no pp.py field today; needs the History panel via read), (3) a read_timeline diff proving that exact step, and (4) forward as the paired undo. Today (2) is missing. clearhistory and settings: deny (clearhistory destroys Undo; in the grounding deny audit).

## First proof batch (8 ids, focus null, fixture copy, one project open)
1. cmd.clip.audiooptions.nudgevolumeup (Level x1.122)
2. cmd.clip.audiooptions.nudgevolumedown (x0.891)
3. cmd.clip.audiooptions.nudgevolumeup3
4. cmd.clip.audiooptions.nudgevolumedown3
5. cmd.monitor.guides (check mark; repeat to restore)
6. cmd.monitor.togglesafearea
7. cmd.monitor.rulers
8. cmd.monitor.output.composite (after proven output.red)
Next: cmd.monitor.snapping, qualityishigh, loop, fx.mute, caption.edit.split (on a scratch caption track).
Open question: do the monitor toggles act in global ctx without Program Monitor focus? Probe with focus null first.
